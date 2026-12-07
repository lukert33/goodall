"""The factory's runner: start a free seat on its queue, and settle what its agent session did.

Why this exists. A seat works only while an agent session holds it
(ADR 0032), and until now the owner opened every one by hand. The runner
(ADR 0035) starts one agent session for each free seat whose queue is not
empty, to do the issue at the top of that queue and then hand off. It also
holds the stops that keep the factory from running away.

Who calls it. `tools/factory.py`, for `start`, `stop`, `status`, `tick`,
`run` and `looked`.

How a run goes. `start` begins a loop in a tmux session of its own,
`goodall-factory`. Once a minute the loop makes one pass (`one_pass`): for
each seat it first settles a session that has ended, then starts a new one
if the seat is free and has work. `stop` asks the loop to end. The sessions
already running are separate tmux sessions, so they finish their issue and
hand off; the next run settles them.

Design decisions a reader would otherwise have to reverse-engineer:

- A pass keeps nothing in memory. What is in flight is written on the
  seat's Beads issue (`factory_issue`, `factory_session`,
  `factory_started_at`, `factory_comments_before`), and how many times an
  issue has been tried is written on the issue (`factory_attempts`). So a
  loop that dies, or a run that is stopped, loses nothing.
- An agent session runs in Claude Code's print mode (`claude -p`), so it
  ends when the agent stops. The repository's hooks wake the seat when it
  starts (`GOODALL_SEAT`) and free it when it ends. The owner can watch
  with `tmux attach` and cannot type; to step in, the owner stops the tmux
  session and resumes the agent session by its id.
- An unattended agent cannot answer a permission prompt, so each session
  runs with the permission mode in `PERMISSION_MODE`. Changing it is the
  owner's decision (AGENTS.md, "Git": the checks and hooks themselves).
- Each session gets a worktree of its own, cut from `origin/main`, under
  `.claude/worktrees/` of the main checkout. A second attempt gets a new
  worktree and branch beside the first, so it starts clean and the first
  attempt's work is still there to read.
- The runner's own files (the task given to each session, each session's
  output, and the run's start time) are in `goodall-factory/` inside the
  repository's `.git` folder: shared by every worktree, never committed.
- An attempt succeeded when its session left a handoff note and the issue
  has a pull request linked. Anything else is a failed attempt. A handoff
  note is a comment on the seat's issue, added after the session started,
  that is not one of the seat command's own markers.
- "Until the owner looks" is a time. A seat whose last session left no
  handoff note is skipped until the owner runs `looked <seat>`, which
  writes the time on the seat's issue. A later session that leaves no note
  is later than that time, so the seat is skipped again.
- Standard library only, under whichever `python3` is found, and it calls
  `subprocess` directly (see `tools/seat.py`).
"""

from __future__ import annotations

import calendar
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import seat

# --- The stops, and the settings the owner may want to change --------------------

SESSION_TIME_LIMIT_SECONDS = 3 * 60 * 60
ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED = 2
SECONDS_BETWEEN_PASSES = 60
# A loop whose every pass fails (Beads will not open, say) ends itself after this many in a row.
FAILED_PASSES_BEFORE_A_RUN_ENDS = 5
# How an unattended agent session's permission prompts are answered. Changing this waits for the owner.
PERMISSION_MODE = "auto"

READY_FOR_AGENT = "ready-for-agent"
READY_FOR_HUMAN = "ready-for-human"
PARKED = "parked"
# A review request under the merge rule (`tools/factory_review.py`). Its seat opens no pull request.
REVIEW = "review"
# How the comment begins that says which feedback sent an issue back (`tools/factory_feedback.py`).
SEND_BACK_COMMENT_START = "[factory] Sent back"

LOOP_TMUX_SESSION = "goodall-factory"
COMMAND = "python3 tools/factory.py"
COMMAND_TIMEOUT_SECONDS = 120
MARKER_TIME = re.compile(r"at=(\S+)")

# What a seat can be doing, as `status` reports it.
WORKING = "working"  # the factory's agent session is running
TO_SETTLE = "to settle"  # the factory's agent session has ended and the next pass will settle it
HELD = "held"  # an agent session the factory did not start holds the seat
SKIPPED = "skipped"  # its last agent session left no handoff note, and the owner has not looked
FREE = "free"


class RunnerProblem(Exception):
    """Something the owner has to act on. Its text says what to do next."""


@dataclass
class InFlight:
    """The agent session the factory started for a seat and has not settled yet."""

    issue_id: str
    session: str
    started_at: str
    comments_before: int  # how many comments the seat's issue had when the session started


@dataclass
class PassReport:
    """What one pass did, in sentences for the owner."""

    lines: list[str] = field(default_factory=list)
    changed_beads: bool = False


# --- Other programs ------------------------------------------------------------


def run_program(arguments: list[str], folder: Path | None = None) -> tuple[bool, str, str]:
    """Run a program and return (succeeded, standard output, standard error)."""
    try:
        completed = subprocess.run(
            arguments, capture_output=True, text=True, cwd=folder, timeout=COMMAND_TIMEOUT_SECONDS, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, "", str(error)
    return completed.returncode == 0, completed.stdout.strip(), completed.stderr.strip()


def main_checkout() -> Path:
    """The repository's main checkout, whichever worktree this is run from."""
    succeeded, output, complaint = run_program(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"])
    if not succeeded:
        raise RunnerProblem(
            f"This folder is not inside a git repository ({complaint or 'no reason given'}).\n"
            f"Run `{COMMAND}` from goodall's repository root."
        )
    return Path(output).parent


def factory_folder() -> Path:
    """Where the runner keeps its own files: inside `.git`, so every worktree shares them."""
    folder = main_checkout() / ".git" / "goodall-factory"
    (folder / "sessions").mkdir(parents=True, exist_ok=True)
    return folder


def tmux_session_name(seat_key: str) -> str:
    return f"goodall-{seat_key}"


def tmux_session_exists(name: str) -> bool:
    succeeded, _output, _complaint = run_program(["tmux", "has-session", "-t", name])
    return succeeded


def make_sure_tmux_is_installed() -> None:
    if shutil.which("tmux") is None:
        raise RunnerProblem(
            "tmux is not installed, and the factory starts each seat's agent session in a tmux session.\n"
            f"Install it with `brew install tmux`, then run `{COMMAND} start` again."
        )


# --- Time ----------------------------------------------------------------------


def seconds_since(utc_time: str) -> float:
    """How long ago a time written by `seat.now_in_utc` was. A time that cannot be read counts as just now."""
    try:
        then = calendar.timegm(time.strptime(utc_time, "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return 0
    return time.time() - then


# --- What Beads holds ----------------------------------------------------------


def show_issue(issue_id: str) -> dict[str, object]:
    issues = json.loads(seat.bd_or_problem(["show", issue_id, "--json"]))
    issue: dict[str, object] = issues[0]
    return issue


def metadata_of(issue: dict[str, object]) -> dict[str, str]:
    metadata = issue.get("metadata") or {}
    if not isinstance(metadata, dict):
        return {}
    return {str(key): str(value) for key, value in metadata.items()}


def labels_of(issue: dict[str, object]) -> list[str]:
    labels = issue.get("labels") or []
    assert isinstance(labels, list)
    return [str(label) for label in labels]


def seat_metadata(seat_key: str) -> dict[str, str]:
    """The metadata on a seat's issue. Reading the seat first makes the issue if it is not there yet."""
    seat.read_seat(seat_key)
    return metadata_of(show_issue(seat.issue_id_for(seat_key)))


def in_flight_for(metadata: dict[str, str]) -> InFlight | None:
    if not metadata.get("factory_session"):
        return None
    try:
        comments_before = int(metadata.get("factory_comments_before", "0"))
    except ValueError:
        comments_before = 0
    return InFlight(
        issue_id=metadata.get("factory_issue", ""),
        session=metadata["factory_session"],
        started_at=metadata.get("factory_started_at", ""),
        comments_before=comments_before,
    )


def queue_of(seat_key: str) -> list[dict[str, object]]:
    """A seat's queue, most urgent first: its ready issues labeled ready-for-agent (ADR 0035)."""
    output = seat.bd_or_problem(["ready", "--assignee", seat_key, "--label", READY_FOR_AGENT, "--json", "--limit", "0"])
    queue: list[dict[str, object]] = []
    for issue in json.loads(output):
        if issue.get("issue_type") == "epic" or PARKED in labels_of(issue):
            continue
        queue.append(issue)
    return queue


def add_comment(issue_id: str, text: str) -> None:
    """Add a comment from a file, so no quoting can change the text."""
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as comment_file:
        comment_file.write(text)
    try:
        seat.bd_or_problem(["comments", "add", issue_id, "-f", comment_file.name])
    finally:
        Path(comment_file.name).unlink(missing_ok=True)


def waits_for_the_owner_to_look(seat_key: str, metadata: dict[str, str]) -> bool:
    """Whether the seat's last agent session left no handoff note and the owner has not looked since."""
    comments = seat.read_comments(seat_key)
    _note, ended_without_a_note = seat.latest_handoff_note(comments)
    if not ended_without_a_note:
        return False
    found = MARKER_TIME.search(comments[-1].splitlines()[0])
    marker_time = found.group(1) if found else ""
    looked_at = metadata.get("factory_looked_at", "")
    if not looked_at:
        return True
    # Both times are UTC in one format, so comparing the text compares the times.
    return looked_at < marker_time


# --- Settling a session that has ended -----------------------------------------


def settle(seat_key: str, in_flight: InFlight, report: PassReport) -> bool:
    """Settle the seat's agent session if it is over. Returns whether the seat is still working."""
    name = tmux_session_name(seat_key)
    ran_out_of_time = False
    if tmux_session_exists(name):
        if seconds_since(in_flight.started_at) <= SESSION_TIME_LIMIT_SECONDS:
            return True
        run_program(["tmux", "kill-session", "-t", name])
        ran_out_of_time = True

    # A session that was stopped, or that crashed, may not have freed its seat.
    if seat.read_seat(seat_key).held_session == in_flight.session:
        seat.release(seat_key)

    issue = show_issue(in_flight.issue_id)
    comments_since_it_started = seat.read_comments(seat_key)[in_flight.comments_before :]
    left_a_handoff_note = bool(comments_since_it_started) and not comments_since_it_started[-1].startswith(
        seat.MARKER_PREFIX
    )
    is_a_review = REVIEW in labels_of(issue)
    # A review is done when its verdict is given, which closes the request. Building is done
    # when a pull request is linked to the issue.
    did_what_was_asked = issue.get("status") == "closed" or (not is_a_review and bool(issue.get("external_ref")))

    failure = ""
    if ran_out_of_time:
        failure = "it was still running after three hours and was stopped"
    elif not left_a_handoff_note:
        failure = "it ended with no handoff note"
    elif not did_what_was_asked and is_a_review:
        failure = "it ended without giving its verdict"
    elif not did_what_was_asked:
        failure = "it ended with no pull request linked to the issue"

    seat.bd_or_problem(
        [
            "update",
            seat.issue_id_for(seat_key),
            "--unset-metadata",
            "factory_issue",
            "--unset-metadata",
            "factory_session",
            "--unset-metadata",
            "factory_started_at",
            "--unset-metadata",
            "factory_comments_before",
        ]
    )
    report.changed_beads = True

    if not failure:
        done = "Its verdict is given" if is_a_review else "It has a pull request"
        report.lines.append(f"{seat_key}: finished {in_flight.issue_id}. {done} and the seat was handed off.")
        return False

    attempts = attempts_so_far(issue)
    if attempts >= ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED:
        park(seat_key, in_flight.issue_id, failure)
        report.lines.append(
            f"{seat_key}: attempt {attempts} at {in_flight.issue_id} failed ({failure}). The issue is parked "
            f"for the owner: it is labeled {PARKED} and {READY_FOR_HUMAN}, and a comment on it says why."
        )
    else:
        if issue.get("status") == "in_progress":
            # Back to open, so that it is ready work again and the seat's queue holds it.
            seat.bd_or_problem(["update", in_flight.issue_id, "--status", "open"])
        report.lines.append(
            f"{seat_key}: attempt {attempts} at {in_flight.issue_id} failed ({failure}). It will be tried once more."
        )
    return False


def attempts_so_far(issue: dict[str, object]) -> int:
    try:
        return int(metadata_of(issue).get("factory_attempts", "0"))
    except ValueError:
        return 0


def park(seat_key: str, issue_id: str, last_failure: str) -> None:
    """Take an issue out of its seat's queue and leave it for the owner (ADR 0035)."""
    seat.bd_or_problem(
        [
            "update",
            issue_id,
            "--remove-label",
            READY_FOR_AGENT,
            "--add-label",
            READY_FOR_HUMAN,
            "--add-label",
            PARKED,
        ]
    )
    add_comment(
        issue_id,
        f"The factory parked this issue: two agent sessions in the {seat_key} seat tried it and neither "
        f"finished. The last time, {last_failure}. It stays assigned to {seat_key} and is in no queue.\n\n"
        f"To put it back in the queue once you have looked: `bd update {issue_id} --remove-label {PARKED} "
        f"--remove-label {READY_FOR_HUMAN} --add-label {READY_FOR_AGENT} --unset-metadata factory_attempts`.\n",
    )


# --- Starting a seat on the top of its queue -----------------------------------


def task_for(
    seat_key: str, issue: dict[str, object], session: str, branch: str, attempt: int, branch_to_change: str = ""
) -> str:
    """What the agent session is told. This is its whole first prompt."""
    issue_id = str(issue.get("id"))
    parts: list[str] = []
    parts.append(
        "The factory started this agent session (ADR 0035). No person is watching it, and nobody will answer "
        f"a question.\n\nYou hold the {seat_key} seat. This agent session's id is {session}."
    )
    parts.append(f"Do one issue, and only this one: {issue_id}: {issue.get('title')}")
    if attempt > 1:
        parts.append(
            "An earlier agent session tried this issue and did not finish. Read the issue's comments and the "
            "seat's latest handoff note before you start, and look for the earlier attempt's branch on origin."
        )
    handing_off = (
        "Hand off. Write a handoff note that someone with no memory of this work could continue from. The "
        "next holder is shown only the latest note, so carry forward whatever in the note you were given "
        f"still holds. Then run `python3 tools/seat.py handoff {seat_key} --session {session} --note-file "
        "<file>`."
    )
    if REVIEW in labels_of(issue):
        parts.append(
            f"1. Take it: `bd update {issue_id} -a {seat_key} -s in_progress`. Read it in full with "
            f"`bd show {issue_id}`.\n"
            "2. It is a review request under the merge rule. Do what its description says, and nothing more. "
            "Open no pull request and change no code.\n"
            "3. Give your verdict with the command the issue names. That closes the issue.\n"
            '4. Do not merge anything. Merging a pull request waits for the owner (AGENTS.md, "Git").\n'
            f"5. {handing_off}"
        )
        parts.append("Do not start a second issue. When you have handed off, stop.")
        return "\n\n".join(parts) + "\n"

    if branch_to_change:
        parts.append(send_back_steps(seat_key, issue, branch, branch_to_change, handing_off))
        parts.append("Do not start a second issue. When you have handed off, stop.")
        return "\n\n".join(parts) + "\n"

    parts.append(
        f"1. Take it: `bd update {issue_id} -a {seat_key} -s in_progress`. Read it in full with "
        f"`bd show {issue_id}` and `bd comments {issue_id}`.\n"
        "2. Do the work as AGENTS.md says: test first, the four quality gates, small commits that end with "
        f"your seat's trailer. You are in a worktree of your own, on the branch `{branch}`, cut from "
        "origin/main.\n"
        "3. Push the branch and open the pull request, as a draft if a gate fails. Link it: "
        f"`bd update {issue_id} --external-ref <the pull request's address>`.\n"
        "4. Give your own verdict on the pull request, as its author's seat: does it move the project "
        "forward, and what assumptions does it rest on, each with your confidence? "
        "`python3 tools/factory.py verdict --help` gives the shape of the file to write. Then run "
        f"`python3 tools/factory.py verdict <the pull request's number> --seat {seat_key} --file <file>`. That "
        "posts it on the pull request and asks two other seats to review it.\n"
        '5. Do not merge anything. Merging a pull request waits for the owner (AGENTS.md, "Git").\n'
        f"6. {handing_off}"
    )
    parts.append(
        f"If you cannot finish, say why in a comment on the issue (`bd comments add {issue_id} -f <file>`), "
        "push what you have, and hand off all the same. A decision that is the owner's is not yours to make: "
        "write it on the issue as a numbered question with the answer you recommend, and hand off."
    )
    parts.append(
        "Do not start a second issue, even a small one you notice on the way. File it with `bd create` and "
        "leave it. When you have handed off, stop."
    )
    return "\n\n".join(parts) + "\n"


def send_back_steps(
    seat_key: str, issue: dict[str, object], branch: str, branch_to_change: str, handing_off: str
) -> str:
    """The steps for an issue sent back for feedback on its pull request (`tools/factory_feedback.py`)."""
    issue_id = str(issue.get("id"))
    pull_request_url = str(issue.get("external_ref"))
    number = pull_request_url.rstrip("/").split("/")[-1]
    feedback = "The feedback is in the latest comment on the issue."
    for text in reversed(seat_comments_on(issue_id)):
        if text.startswith(SEND_BACK_COMMENT_START):
            feedback = "The feedback, which the factory quoted on the issue:\n\n" + text
            break
    return (
        f"This issue was sent back: its pull request {pull_request_url} got feedback after you opened it. "
        f"{feedback}\n\n"
        f"1. Take it: `bd update {issue_id} -a {seat_key} -s in_progress`. Read `bd show {issue_id}` and "
        f"`bd comments {issue_id}`, and read each linked comment on the pull request.\n"
        f"2. Change the same branch. Open no new pull request. You are in a worktree of your own on the "
        f"branch `{branch}`, which starts at the tip of `{branch_to_change}`. Make the changes test first, "
        "pass the four quality gates, commit with your seat's trailer, then push with "
        f"`git push origin HEAD:{branch_to_change}`.\n"
        "3. Reply to each piece of feedback on the pull request with `gh pr comment "
        f"{number} --body-file <file>`. Begin every reply with the line `**Reply from the {seat_key} seat:**`: "
        "every comment has the owner's login, and the factory tells the owner's comments from a seat's "
        "replies by that line. A reply without it is taken for the owner's feedback and sends the work back "
        "again.\n"
        "4. Ask the seats for a fresh review: `python3 tools/factory.py review "
        f"{number}`. Then give your own verdict on the changed pull request, as in your first session: "
        f"`python3 tools/factory.py verdict {number} --seat {seat_key} --file <file>`.\n"
        '5. Do not merge anything. Merging a pull request waits for the owner (AGENTS.md, "Git").\n'
        f"6. {handing_off}\n\n"
        f"If you cannot finish, say why in a comment on the issue (`bd comments add {issue_id} -f <file>`), "
        "push what you have, and hand off all the same. A decision that is the owner's is not yours to make: "
        "write it on the issue as a numbered question with the answer you recommend, and hand off."
    )


def seat_comments_on(issue_id: str) -> list[str]:
    comments = json.loads(seat.bd_or_problem(["comments", issue_id, "--json"]))
    return [str(comment.get("text") or "") for comment in comments]


def make_worktree(issue_id: str, attempt: int, branch_to_change: str = "") -> tuple[Path, str]:
    """Make a worktree and a branch for one attempt. Returns (folder, branch).

    The branch is cut from origin's main, or, for an issue sent back for feedback, from the tip of the
    pull request's own branch (`branch_to_change`). The new local branch is named for the attempt, so it
    never collides with the earlier attempt's worktree, which still has the pull request's branch checked
    out; the session pushes it back to the pull request's branch.
    """
    checkout = main_checkout()
    suffix = "" if attempt == 1 else f"-{attempt}"
    worktree = checkout / ".claude" / "worktrees" / f"factory-{issue_id}{suffix}"
    branch = f"factory/{issue_id}{suffix}"
    start_point = f"origin/{branch_to_change}" if branch_to_change else "origin/main"

    fetched, _output, complaint = run_program(["git", "fetch", "origin", branch_to_change or "main"], folder=checkout)
    if not fetched:
        raise RunnerProblem(
            f"`git fetch origin {branch_to_change or 'main'}` failed ({complaint or 'no reason given'})"
        )
    made, _output, complaint = run_program(
        ["git", "worktree", "add", "-b", branch, str(worktree), start_point], folder=checkout
    )
    if not made:
        raise RunnerProblem(
            f"the worktree {worktree} could not be made ({complaint or 'no reason given'}). If an earlier "
            f"attempt left it, remove it with `git worktree remove {worktree}` and `git branch -D {branch}`"
        )
    return worktree, branch


def start_session(seat_key: str, issue: dict[str, object], report: PassReport) -> None:
    """Start one agent session, as the seat, on one issue."""
    issue_id = str(issue.get("id"))
    current = show_issue(issue_id)
    attempt = attempts_so_far(current) + 1
    session = str(uuid.uuid4())
    # Set when `factory_feedback.py` sent the issue back: the pull request's own branch, to change.
    branch_to_change = metadata_of(current).get("factory_send_back_branch", "")
    try:
        worktree, branch = make_worktree(issue_id, attempt, branch_to_change)
    except RunnerProblem as problem:
        report.lines.append(f"{seat_key}: not started on {issue_id}: {problem}.")
        return

    sessions_folder = factory_folder() / "sessions"
    task_file = sessions_folder / f"{session}.task.md"
    output_file = sessions_folder / f"{session}.output.jsonl"
    task_file.write_text(task_for(seat_key, current, session, branch, attempt, branch_to_change))

    shell_command = (
        f"env GOODALL_SEAT={seat_key} claude -p --session-id {session} --permission-mode {PERMISSION_MODE} "
        f"--output-format stream-json --verbose < {shlex.quote(str(task_file))} 2>&1 "
        f"| tee {shlex.quote(str(output_file))}"
    )
    name = tmux_session_name(seat_key)
    started, _output, complaint = run_program(
        ["tmux", "new-session", "-d", "-s", name, "-c", str(worktree), shell_command]
    )
    if not started:
        report.lines.append(
            f"{seat_key}: not started on {issue_id}: tmux could not start a session ({complaint or 'no reason given'})."
        )
        return

    comments_before = len(seat.read_comments(seat_key))
    stamps = ["--set-metadata", f"factory_attempts={attempt}"]
    if "factory_feedback_seen_at" not in metadata_of(current):
        # Feedback on the pull request this session opens is looked for from now on (`factory_feedback.py`).
        stamps += ["--set-metadata", f"factory_feedback_seen_at={seat.now_in_utc()}"]
    seat.bd_or_problem(["update", issue_id, *stamps])
    seat.bd_or_problem(
        [
            "update",
            seat.issue_id_for(seat_key),
            "--set-metadata",
            f"factory_issue={issue_id}",
            "--set-metadata",
            f"factory_session={session}",
            "--set-metadata",
            f"factory_started_at={seat.now_in_utc()}",
            "--set-metadata",
            f"factory_comments_before={comments_before}",
        ]
    )
    report.changed_beads = True
    report.lines.append(
        f"{seat_key}: started on {issue_id} (attempt {attempt}), in {worktree}. Watch with `tmux attach -t {name}`."
    )


# --- One pass ------------------------------------------------------------------


def one_pass() -> PassReport:
    """Settle every agent session that has ended, then start each free seat on the top of its queue."""
    report = PassReport()
    for seat_key in seat.SEAT_KEYS:
        metadata = seat_metadata(seat_key)
        in_flight = in_flight_for(metadata)
        if in_flight is not None and settle(seat_key, in_flight, report):
            continue

        queue = queue_of(seat_key)
        if not queue:
            continue
        if seat.read_seat(seat_key).is_held:
            report.lines.append(f"{seat_key}: has work, but the seat is held by an agent session. Nothing started.")
            continue
        if waits_for_the_owner_to_look(seat_key, metadata):
            report.lines.append(
                f"{seat_key}: has work, but its last agent session left no handoff note, so it is skipped "
                f"until you have looked. Then run `{COMMAND} looked {seat_key}`."
            )
            continue
        start_session(seat_key, queue[0], report)
    return report


# --- Starting and stopping a run -----------------------------------------------


def run_file() -> Path:
    return factory_folder() / "run.json"


def stop_file() -> Path:
    return factory_folder() / "stop-requested"


def run_started_at() -> str:
    """When the run going now started, or "" when the file that says so is not there."""
    try:
        return str(json.loads(run_file().read_text()).get("started_at") or "")
    except (OSError, json.JSONDecodeError):
        return ""


def stop_was_asked_for() -> bool:
    return stop_file().exists()


def start(factory_command: Path) -> str:
    """Begin a run: start the loop in a tmux session of its own."""
    make_sure_tmux_is_installed()
    if tmux_session_exists(LOOP_TMUX_SESSION):
        raise RunnerProblem(
            "The factory is already running. If you have just stopped it, the loop ends within a few seconds: "
            f"run this again then. To stop it, run `{COMMAND} stop`."
        )
    stop_file().unlink(missing_ok=True)
    started_at = seat.now_in_utc()
    run_file().write_text(json.dumps({"started_at": started_at}) + "\n")

    shell_command = f"{shlex.quote(sys.executable)} {shlex.quote(str(factory_command))} run"
    started, _output, complaint = run_program(
        ["tmux", "new-session", "-d", "-s", LOOP_TMUX_SESSION, "-c", str(main_checkout()), shell_command]
    )
    if not started:
        run_file().unlink(missing_ok=True)
        raise RunnerProblem(
            f"tmux could not start the factory's loop ({complaint or 'no reason given'}).\n"
            f"Check that `tmux new-session` works in a terminal, then run `{COMMAND} start` again."
        )
    return (
        f"The factory is on. This run started at {started_at}.\n"
        f"Once a minute it routes ready issues to seats and starts each free seat on the top of its queue.\n"
        f"Watch it with `tmux attach -t {LOOP_TMUX_SESSION}`, see what each seat is doing with `{COMMAND} status`, "
        f"and turn it off with `{COMMAND} stop`."
    )


def stop() -> str:
    """Ask the loop to end. Agent sessions already running finish their issue and hand off."""
    if not tmux_session_exists(LOOP_TMUX_SESSION):
        run_file().unlink(missing_ok=True)
        return "The factory is not running. Nothing to stop."
    stop_file().write_text(seat.now_in_utc() + "\n")

    lines = ["The factory is stopping: its loop ends within a few seconds, and no new agent session will start."]
    still_running: list[str] = []
    for seat_key in seat.SEAT_KEYS:
        if tmux_session_exists(tmux_session_name(seat_key)):
            still_running.append(tmux_session_name(seat_key))
    if still_running:
        lines.append(
            "These agent sessions are still running. Each finishes its issue and hands off, and the next run "
            "settles it: " + ", ".join(still_running) + "."
        )
        lines.append("To end one now, run `tmux kill-session -t <name>`.")
    return "\n".join(lines)


def looked(seat_key: str) -> str:
    """Record that the owner has looked at a seat whose last agent session left no handoff note."""
    seat.read_seat(seat_key)
    seat.bd_or_problem(
        ["update", seat.issue_id_for(seat_key), "--set-metadata", f"factory_looked_at={seat.now_in_utc()}"]
    )
    return f"Noted. The factory will start the {seat_key} seat again when it has work."


# --- Status --------------------------------------------------------------------


def status() -> dict[str, object]:
    """What the factory is doing, in the shape `status --json` prints."""
    seats: list[dict[str, object]] = []
    for seat_key in seat.SEAT_KEYS:
        metadata = seat_metadata(seat_key)
        in_flight = in_flight_for(metadata)
        name = tmux_session_name(seat_key)

        state = FREE
        issue_id = ""
        issue_title = ""
        tmux_session = ""
        if in_flight is not None:
            issue_id = in_flight.issue_id
            issue_title = str(show_issue(issue_id).get("title") or "")
            if tmux_session_exists(name):
                state = WORKING
                tmux_session = name
            else:
                state = TO_SETTLE
        elif seat.read_seat(seat_key).is_held:
            state = HELD
        elif waits_for_the_owner_to_look(seat_key, metadata):
            state = SKIPPED

        seats.append(
            {
                "seat": seat_key,
                "state": state,
                "issue_id": issue_id,
                "issue_title": issue_title,
                "tmux_session": tmux_session,
                "queue_length": len(queue_of(seat_key)),
            }
        )
    running = tmux_session_exists(LOOP_TMUX_SESSION)
    return {"running": running, "run_started_at": run_started_at() if running else "", "seats": seats}


def status_in_words(current: dict[str, object]) -> str:
    lines: list[str] = []
    if current["running"]:
        lines.append(f"The factory is running. This run started at {current['run_started_at']}.")
    else:
        lines.append(f"The factory is not running. Turn it on with `{COMMAND} start`.")

    seats = current["seats"]
    assert isinstance(seats, list)
    for one_seat in seats:
        key = one_seat["seat"]
        queue = f"{one_seat['queue_length']} in its queue"
        issue = f"{one_seat['issue_id']} ({json.dumps(one_seat['issue_title'])})"
        if one_seat["state"] == WORKING:
            detail = f"working on {issue}. Watch with `tmux attach -t {one_seat['tmux_session']}`"
        elif one_seat["state"] == TO_SETTLE:
            detail = f"its agent session on {issue} has ended, and the next pass will settle it"
        elif one_seat["state"] == HELD:
            detail = "held by an agent session the factory did not start"
        elif one_seat["state"] == SKIPPED:
            detail = (
                "skipped, because its last agent session left no handoff note. When you have looked, run "
                f"`{COMMAND} looked {key}`"
            )
        else:
            detail = "free"
        lines.append(f"- {key}: {detail}. {queue}.")
    return "\n".join(lines)
