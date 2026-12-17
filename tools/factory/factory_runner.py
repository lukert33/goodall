"""The factory's runner: start a free seat on its queue, and settle what its agent session did.

Why this exists. A seat works only while an agent session holds it
(ADR 0032), and until the factory the owner opened every one by hand. The
runner (ADR 0035) starts one agent session for each free seat whose queue
is not empty. The session works that queue by its own judgment (ADR 0036):
it decides which issues to do itself and which to give to a subagent, and
when to hand off, unless it is told to. The runner also holds the stops
that keep the factory from running away.

Who calls it. `tools/factory.py`: for the owner, `start`, `stop`, `status`,
`tick`, `run`, `looked` and `ask-handoff`; for a seat's agent session,
`next` and `take`.

How a run goes. `start` begins a loop in a tmux session of its own,
`factory-loop`. Once a minute the loop makes one pass (`one_pass`): for
each seat it first settles a session that has ended, then starts a new one
if the seat is free and has work. `stop` asks the loop to end and asks each
running session to hand off. The sessions are separate tmux sessions, so
they finish what is in hand and hand off; the next run settles them.

How a session goes. Its first prompt (`session_task`) tells it to run
`next`, which shows its queue or says to hand off, and `take <issue>`,
which makes one issue its own and prints the steps for that kind of issue.
It runs `next` again after each issue, so that is where it learns it has
been asked to hand off.

Design decisions a reader would otherwise have to reverse-engineer:

- A pass keeps nothing in memory. What is in flight is written on the
  seat's Beads issue (`factory_session`, `factory_started_at`,
  `factory_comments_before`, the issues the session took in
  `factory_taken`, and a request to hand off in `factory_handoff_asked`),
  and how many times an issue has been tried is written on the issue
  (`factory_attempts`; a take after a send-back for a conflict alone is
  not counted, `CONFLICT_SEND_BACK_KEY`). So a loop that dies, or a run that is stopped,
  loses nothing.
- An agent session runs in Claude Code's print mode (`claude -p`), so it
  ends when the agent stops. The repository's hooks wake the seat when it
  starts (`GOODALL_SEAT`) and free it when it ends. The owner can watch
  with `tmux attach` and cannot type; to step in, the owner stops the tmux
  session and resumes the agent session by its id.
- Each thing that happens to a run or a session is also written to the
  factory's log as an event entry (`record`, `tools/factory/factory_log.py`), so
  the owner can read a run's history afterward. Events are a kind of their
  own: the calibration counts decisions only, so an event never moves a
  decision's number.
- Nobody can type into a print-mode session, so the only way to tell one
  anything is to answer a command it runs. A request to hand off is
  therefore written on the seat's issue and read by `next`: the session
  learns of it between issues, not in the middle of one.
- A session is asked to hand off after three hours. At six hours it is
  asked once more, and only if it is still running half an hour after that
  is it stopped. Being stopped fails only the issues it took and did not
  finish.
- An unattended agent cannot answer a permission prompt, so each session
  runs with the permission mode in `PERMISSION_MODE`. It is set in
  `tools/factory/factory_settings.py`, and changing it waits for the owner (AGENTS.md, "Git").
- A session starts in a worktree of its own, on no branch, at
  `origin/main`. Each issue it takes gets a worktree and a branch of its
  own beside it, under `.claude/worktrees/` of the main checkout, so two
  issues never share a branch and a subagent can be given one folder. The
  session is given that whole folder to work in (`--add-dir`). A second
  attempt at an issue gets a new worktree and branch beside the first, so
  it starts clean and the first attempt's work is still there to read.
- The runner's own files (the task given to each session, each session's
  output, and the run's start time) are in `goodall-factory/` inside the
  repository's `.git` folder: shared by every worktree, never committed.
- Each issue a session took is settled by itself. An attempt succeeded
  when the issue has a pull request linked, or, for a review request, when
  its verdict is given. Anything else is a failed attempt.
- A handoff note is a comment on the seat's issue, added after the session
  started, that is not one of the seat command's own markers. A session
  that leaves none does not fail the issues it finished.
- A session that ends with no handoff note is started again once, by
  itself (goodall-9k6). On 2026-12-07 a session died while two pull
  requests waited on it, and the seat stayed skipped until the owner
  noticed by hand. The new session is told that the last one left no
  note, where its output is, and which worktrees it was given, so it can
  pick up work that was never pushed. Each issue the dead session took and
  did not finish still counts as a failed attempt, so an issue that kills
  two sessions in a row is parked like any other. Only when the session
  started again also leaves no note is the seat skipped until the owner
  looks. A session that was stopped after six hours is not started again:
  it ran away once, and the owner looks first. The dead session's id and
  issues wait on the seat's issue (`factory_restart_after`,
  `factory_restart_taken`) until the seat is next started, and the session
  then started carries `factory_restart_of` while it runs.
- A session may judge that it should take nothing: its issues wait on a
  pull request that has not merged, say. Its seat is then not started
  again until something has changed: the queue holds different issues, or
  origin's main has moved, or the owner runs `looked <seat>`. Without this
  the runner started the seat every minute on a queue each session
  declined (seen on 2026-12-07). What the session declined is written on
  the seat's issue (`factory_declined_queue`, `factory_declined_main`).
- "Until the owner looks" is a time. A seat whose last session left no
  handoff note is skipped until the owner runs `looked <seat>`, which
  writes the time on the seat's issue. A later session that leaves no note
  is later than that time, so the seat is skipped again.
- A print-mode session ends when its turn ends, and what it started in the
  background is killed. It was believed that a session's own background
  command or subagent would wake it; goodall-nh94 (2026-12-09) showed a
  session lose a background subagent's work that way, and goodall-77e
  (2026-12-07, `claude -p`) showed the same for a command a subagent
  started. The task therefore tells each session never to end a turn while
  anything of its own runs, to start subagents with
  `run_in_background: false`, and to have them run every command in the
  foreground.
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

import factory_log
import factory_settings
import factory_snapshot
import factory_usage
import seat

# --- The stops, and the settings the owner may want to change --------------------

# After this long the factory asks a session to hand off. It learns of it the next time it runs `next`.
SESSION_IS_ASKED_TO_HAND_OFF_AFTER_SECONDS = 3 * 60 * 60
# After this long it is asked once more, and told it will be stopped.
SESSION_IS_ASKED_ONCE_MORE_AFTER_SECONDS = 6 * 60 * 60
# How long it has to hand off after that last request before it is stopped.
SECONDS_TO_ANSWER_THE_LAST_REQUEST = 30 * 60
ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED = 2
SECONDS_BETWEEN_PASSES = 60
# A loop whose every pass fails (Beads will not open, say) ends itself after this many in a row.
FAILED_PASSES_BEFORE_A_RUN_ENDS = 5

READY_FOR_AGENT = "ready-for-agent"
NEEDS_HUMAN_INPUT = "needs-human-input"
NEEDS_AGENT_TRIAGE = "needs-agent-triage"
PARKED = "parked"
# A review request under the merge rule (`tools/factory/factory_review.py`). Its seat opens no pull request.
REVIEW = "review"
# How the comment begins that says which feedback sent an issue back (`tools/factory/factory_feedback.py`).
SEND_BACK_COMMENT_START = "[factory] Sent back"
# Set on an issue that `factory_feedback.py` sent back: the pull request's own branch, to change.
SEND_BACK_BRANCH_KEY = "factory_send_back_branch"
# Triage attempts are counted apart from building attempts, so a triage that failed once does not
# leave the building of the same issue with one attempt fewer (ADR 0037).
TRIAGE_ATTEMPTS_KEY = "factory_triage_attempts"
# What the session took an issue for, "triage" or "build", so the next pass knows what to settle.
TAKEN_FOR_KEY = "factory_taken_for"
TRIAGE = "triage"
BUILD = "build"

# Never a name that begins `goodall-`: those are the seats' sessions, and the factory has a seat of its own, so
# `goodall-factory` is taken (goodall-6hme). `goodall-factory-loop` would not do either, because tmux's `-t`
# takes the start of a name: looking for the factory seat's session, or ending it, would reach the loop.
LOOP_TMUX_SESSION = "factory-loop"
COMMAND = "python3 tools/factory.py"
COMMAND_TIMEOUT_SECONDS = 120
MARKER_TIME = re.compile(r"at=(\S+)")
# The longest last result the factory copies into a note it writes for a session that left none.
LAST_RESULT_LIMIT = 2000

# What a seat can be doing, as `status` reports it.
WORKING = "working"  # the factory's agent session is running
TO_SETTLE = "to settle"  # the factory's agent session has ended and the next pass will settle it
HELD = "held"  # an agent session the factory did not start holds the seat
SKIPPED = "skipped"  # its last agent session left no handoff note, and the owner has not looked
WAITING = "waiting"  # its last agent session took nothing, and neither its queue nor main has changed since
FREE = "free"

# Who asked a session to hand off, as written in `factory_handoff_asked` and shown by `status --json`.
ASKED_BY_THE_OWNER = "owner"
ASKED_BECAUSE_THE_FACTORY_STOPPED = "stop"
ASKED_AFTER_THREE_HOURS = "three hours"
ASKED_ONCE_MORE_AFTER_SIX_HOURS = "six hours"
# What `next` tells the session, for each of them.
WHY_HAND_OFF = {
    ASKED_BY_THE_OWNER: "The owner asked this seat to hand off.",
    ASKED_BECAUSE_THE_FACTORY_STOPPED: "The factory was stopped, and a stopped factory starts no new work.",
    ASKED_AFTER_THREE_HOURS: (
        "This agent session has run for three hours, which is when the factory asks every session to hand off."
    ),
    ASKED_ONCE_MORE_AFTER_SIX_HOURS: (
        "This agent session has run for six hours and was asked to hand off at three. This is the last "
        "request: a session still running half an hour after it will be stopped, and every issue it has "
        "taken and not finished will count as a failed attempt."
    ),
}

# Everything the runner writes on a seat's issue about the session in flight. `factory_issue` is what
# it wrote when a session did one issue, and is still cleared so that an old record does not linger.
IN_FLIGHT_KEYS = [
    "factory_session",
    "factory_started_at",
    "factory_comments_before",
    "factory_taken",
    "factory_handoff_asked",
    "factory_last_handoff_asked_at",
    "factory_issue",
    "factory_model",
    "factory_restart_of",
    "factory_restart_reason",
]
# What a session that ended with no handoff note leaves for the session started in its place.
# `factory_restart_reason` is not here: it waits with them, but is also copied into the session's own
# record (IN_FLIGHT_KEYS), and clearing it at the start would clear that copy.
RESTART_KEYS = ["factory_restart_after", "factory_restart_taken"]
# What `factory_restart_reason` holds when the session ended on an API error, and what an issue carries
# (`API_RETRY_KEY`, the dead session's id) from then until the session started in its place takes it again.
API_ERROR_REASON = "api_error"
API_RETRY_KEY = "factory_api_retry_of"
# The number in the folder and branch name of an issue's latest attempt (`worktree_and_branch_names`).
# It is kept apart from `factory_attempts`, the count of attempts that parks an issue, because `take`
# numbers a folder past any an earlier attempt left on this Mac (`first_free_number`), and a leftover
# folder is not a failure (goodall-r0ts). An issue taken before this key existed has the count instead.
WORKTREE_NUMBER_KEY = "factory_worktree_number"
# Set on an issue sent back only because its pull request conflicts with its base (goodall-jjxv). Other
# work merging into the base caused the conflict, not a failed attempt, so the `take` that follows does not
# raise `factory_attempts`, and clears this key. A send-back for anything else clears it too.
CONFLICT_SEND_BACK_KEY = "factory_conflict_send_back"


class RunnerProblem(Exception):
    """Something the owner, or the session that ran the command, has to act on. Its text says what to do next."""


@dataclass
class InFlight:
    """The agent session the factory started for a seat and has not settled yet."""

    session: str
    started_at: str
    comments_before: int  # how many comments the seat's issue had when the session started
    taken: list[str]  # the issues the session took, in the order it took them
    handoff_asked: str  # who asked it to hand off (one of the ASKED_ values), or "" when nobody has
    last_asked_at: str  # when it was asked once more, after six hours, or "" when it has not been
    restart_of: str = ""  # the session that ended with no handoff note, when this one was started in its place
    restart_reason: str = ""  # API_ERROR_REASON when that session ended on an API error, else ""


@dataclass
class PassReport:
    """What one pass did, in sentences for the owner."""

    lines: list[str] = field(default_factory=list)
    changed_beads: bool = False
    a_session_ended: bool = False  # so the pass removes the worktrees that session left (factory_prune)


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


def worktrees_folder() -> Path:
    """Where every factory worktree is made: one for each session, and one for each issue a session takes."""
    return main_checkout() / ".claude" / "worktrees"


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


def name_of(issue: dict[str, object]) -> str:
    """An issue's id and its title, which is how a person is told about an issue (AGENTS.md, "Git")."""
    return f"{issue.get('id')} ({json.dumps(str(issue.get('title') or ''))})"


def seat_metadata(seat_key: str) -> dict[str, str]:
    """The metadata on a seat's issue. Reading the seat first makes the issue if it is not there yet."""
    seat.read_seat(seat_key)
    return metadata_of(show_issue(seat.issue_id_for(seat_key)))


def set_seat_metadata(seat_key: str, values: dict[str, str]) -> None:
    arguments = ["update", seat.issue_id_for(seat_key)]
    for key, value in values.items():
        arguments += ["--set-metadata", f"{key}={value}"]
    seat.bd_or_problem(arguments)


def in_flight_for(metadata: dict[str, str]) -> InFlight | None:
    if not metadata.get("factory_session"):
        return None
    try:
        comments_before = int(metadata.get("factory_comments_before", "0"))
    except ValueError:
        comments_before = 0
    taken: list[str] = []
    # `factory_issue` is the one issue a session was started on before sessions took their own.
    for issue_id in [metadata.get("factory_issue", ""), *metadata.get("factory_taken", "").split(",")]:
        if issue_id and issue_id not in taken:
            taken.append(issue_id)
    return InFlight(
        session=metadata["factory_session"],
        started_at=metadata.get("factory_started_at", ""),
        comments_before=comments_before,
        taken=taken,
        handoff_asked=metadata.get("factory_handoff_asked", ""),
        last_asked_at=metadata.get("factory_last_handoff_asked_at", ""),
        restart_of=metadata.get("factory_restart_of", ""),
        restart_reason=metadata.get("factory_restart_reason", ""),
    )


def model_reported_by(session: str) -> str:
    """The model a session says it is running, read from its output, or "" before it has said.

    Claude Code writes a `system` line with subtype `init` first, naming the model it really runs. That is
    what is recorded, and not the name the factory could have asked for, because an alias such as "opus"
    follows Claude Code to a newer model.
    """
    output_file = factory_folder() / "sessions" / f"{session}.output.jsonl"
    try:
        lines = output_file.read_text().splitlines()
    except OSError:
        return ""
    for line in lines:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue  # `2>&1` can put a warning that is not JSON in the file
        if isinstance(message, dict) and message.get("type") == "system" and message.get("subtype") == "init":
            return str(message.get("model") or "")
    return ""


def ended_on_an_api_error(session: str) -> str:
    """Why a session's output says it ended on an API error, or "" when it did not (or cannot be told).

    Claude Code's print mode ends the output with a `result` line. A session the service cut off (a usage
    limit, an overload) has `terminal_reason` "api_error" there, and one that was killed has no result line
    at all. Neither says anything about the issue the session was on, so neither should count against it
    (goodall-1dw5). An output file that is not there, or is empty, says nothing: the factory could not have
    started the session, so it is not guessed to have failed.
    """
    output_file = factory_folder() / "sessions" / f"{session}.output.jsonl"
    try:
        lines = output_file.read_text().splitlines()
    except OSError:
        return ""
    if not any(line.strip() for line in lines):
        return ""
    result_line: dict[str, object] | None = None
    for line in lines:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue  # `2>&1` can put a warning that is not JSON in the file
        if isinstance(message, dict) and message.get("type") == "result":
            result_line = message
    if result_line is None:
        return "its output has no result line"
    if result_line.get("terminal_reason") == "api_error":
        return "its output ends on an API error"
    return ""


def model_of_session(metadata: dict[str, str], session: str) -> str:
    """The model of a session the factory started: the one recorded on the seat's issue, else the one it reports."""
    return metadata.get("factory_model") or model_reported_by(session)


def model_of_seat(seat_key: str) -> str:
    """The model of the session working a seat, or "" when it cannot be known.

    It cannot be known for a seat held by a session the factory did not start, which leaves no output.
    """
    metadata = seat_metadata(seat_key)
    if not metadata.get("factory_session"):
        return ""
    return model_of_session(metadata, metadata["factory_session"])


def remember_model(seat_key: str, session: str) -> str:
    """Record the session's model on the seat's issue once it has reported one. Returns it, or ""."""
    metadata = seat_metadata(seat_key)
    if metadata.get("factory_model"):
        return metadata["factory_model"]
    model = model_reported_by(session)
    if model:
        set_seat_metadata(seat_key, {"factory_model": model})
    return model


def is_in_the_queue_of(issue: dict[str, object], seat_key: str) -> bool:
    """Whether a ready issue is in a seat's queue: the one definition of a queue (ADR 0035).

    It is assigned to the seat, labeled ready-for-agent or needs-agent-triage (ADR 0037), not an epic and
    not parked. `queue_from` keeps these when it cuts a queue from the ready issues, and the history page
    counts the ready issues with it (`tools/factory/factory_backlog.py`), so the two cannot disagree.
    """
    if issue.get("assignee") != seat_key:
        return False
    if READY_FOR_AGENT not in labels_of(issue) and NEEDS_AGENT_TRIAGE not in labels_of(issue):
        return False
    if issue.get("issue_type") == "epic":
        return False
    if PARKED in labels_of(issue):
        return False
    return True


def queue_of(seat_key: str) -> list[dict[str, object]]:
    """A seat's queue, most urgent first.

    Its ready issues labeled ready-for-agent (ADR 0035), then its ready issues labeled
    needs-agent-triage, which come below building and reviews whatever their priority (ADR 0037).
    """
    ready: list[dict[str, object]] = []
    for label in [READY_FOR_AGENT, NEEDS_AGENT_TRIAGE]:
        output = seat.bd_or_problem(["ready", "--assignee", seat_key, "--label", label, "--json", "--limit", "0"])
        ready += json.loads(output)
    return without_merged_send_backs(queue_from(ready, seat_key), seat_key)


def without_merged_send_backs(queue: list[dict[str, object]], seat_key: str) -> list[dict[str, object]]:
    """A queue without the sent-back issues whose pull request has merged into main, which it closes.

    The trap: the owner merges on GitHub, and the hook that closes the issue
    (`.claude/hooks/pull_request_status.py`) runs only when some Claude session starts or
    prompts. Until then a sent-back issue (goodall-yg9p) is still queued, and a seat that took it
    would re-run the suite on a dead branch. A pull request merged into another branch (a stack)
    leaves its issue queued, as the hook does, and so does a GitHub that does not answer.
    """
    kept: list[dict[str, object]] = []
    for issue in queue:
        pull_request_url = str(issue.get("external_ref") or "")
        if not metadata_of(issue).get(SEND_BACK_BRANCH_KEY) or "/pull/" not in pull_request_url:
            kept.append(issue)
            continue
        succeeded, output, _complaint = run_program(
            ["gh", "pr", "view", pull_request_url, "--json", "state,baseRefName"]
        )
        try:
            answer = json.loads(output) if succeeded else {}
        except json.JSONDecodeError:
            answer = {}
        if answer.get("state") != "MERGED" or answer.get("baseRefName") != "main":
            kept.append(issue)
            continue
        seat.bd_or_problem(
            [
                "close",
                str(issue.get("id")),
                "--reason",
                f"Its pull request {pull_request_url} merged into main.",
                "--actor",
                seat_key,
                "--force",
            ]
        )
    return kept


def queue_from(ready: list[dict[str, object]], seat_key: str) -> list[dict[str, object]]:
    """A seat's queue, cut from a list of ready issues, as `queue_of` asks Beads for it.

    It is the one place the cut is made, so the views' queues (one `bd ready` for every seat) and the
    runner's own (one `bd ready` for each) cannot disagree. `ready` is in Beads' order, and a filter keeps it.
    Which issues belong is `is_in_the_queue_of`; the order is ready-for-agent first, then needs-agent-triage.
    """
    queue: list[dict[str, object]] = []
    for label in [READY_FOR_AGENT, NEEDS_AGENT_TRIAGE]:
        for issue in ready:
            if label not in labels_of(issue) or not is_in_the_queue_of(issue, seat_key):
                continue
            if any(issue.get("id") == queued.get("id") for queued in queue):
                continue
            queue.append(issue)
    return queue


def blockers_of_the_queue(
    seat_key: str, issues: dict[str, dict[str, object]], queue: list[dict[str, object]]
) -> list[str]:
    """The open issues that hold back a seat's work, when it has labeled work and none of it is ready.

    A seat whose queue is empty may still have issues assigned to it and labeled for an agent that are
    waiting on other issues, and `bd ready` leaves those out, so the queue looks empty for no stated
    reason. This names the open issues they wait on. It answers [] when the queue is not empty, because then
    the seat is started anyway. A `blocks` dependency counts while the issue it names is not closed.
    """
    if queue:
        return []
    blockers: list[str] = []
    for issue in issues.values():
        if not is_in_the_queue_of(issue, seat_key) or issue.get("status") == "closed":
            continue
        dependencies = issue.get("dependencies") or []
        assert isinstance(dependencies, list)
        for dependency in dependencies:
            if dependency.get("type") != "blocks":
                continue
            blocker_id = str(dependency.get("depends_on_id"))
            blocker = issues.get(blocker_id)
            if blocker is None or blocker.get("status") == "closed" or blocker_id in blockers:
                continue
            blockers.append(blocker_id)
    return sorted(blockers)


def is_triage(issue: dict[str, object]) -> bool:
    """Whether a seat takes this issue to work out whether it is ready, not to build it."""
    labels = labels_of(issue)
    return NEEDS_AGENT_TRIAGE in labels and READY_FOR_AGENT not in labels


def record(event: str, sentence: str, **details: object) -> None:
    """Add an event to the factory's log, tagged with the run going now (see `factory_log.add_event`)."""
    factory_log.add_event(event, sentence, run_started_at(), **details)


def add_comment(issue_id: str, text: str) -> None:
    """Add a comment from a file, so no quoting can change the text."""
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as comment_file:
        comment_file.write(text)
    try:
        seat.bd_or_problem(["comments", "add", issue_id, "-f", comment_file.name])
    finally:
        Path(comment_file.name).unlink(missing_ok=True)


def waits_for_the_owner_to_look(seat_key: str, metadata: dict[str, str], comments: list[str] | None = None) -> bool:
    """Whether the seat's last agent session left no handoff note and the owner has not looked since.

    A seat waiting to be started again in place of a session that left no note does not wait for the owner.
    """
    if metadata.get("factory_restart_after"):
        return False
    if comments is None:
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


# --- Asking a session to hand off ----------------------------------------------


def is_out_of_time(seat_key: str, in_flight: InFlight, report: PassReport) -> bool:
    """Ask a long-running session to hand off, and say whether it is now to be stopped.

    At three hours it is asked. At six it is asked once more, and it is stopped only when it is still
    running half an hour after that last request.
    """
    age = seconds_since(in_flight.started_at)
    if age <= SESSION_IS_ASKED_TO_HAND_OFF_AFTER_SECONDS:
        return False

    if age <= SESSION_IS_ASKED_ONCE_MORE_AFTER_SECONDS:
        if not in_flight.handoff_asked:
            set_seat_metadata(seat_key, {"factory_handoff_asked": ASKED_AFTER_THREE_HOURS})
            report.changed_beads = True
            report.lines.append(
                f"{seat_key}: its agent session has run for three hours, so it has been asked to hand off. "
                "It learns of it when it next asks for work."
            )
        return False

    if not in_flight.last_asked_at:
        set_seat_metadata(
            seat_key,
            {
                "factory_handoff_asked": ASKED_ONCE_MORE_AFTER_SIX_HOURS,
                "factory_last_handoff_asked_at": seat.now_in_utc(),
            },
        )
        report.changed_beads = True
        report.lines.append(
            f"{seat_key}: its agent session has run for six hours, so it has been asked once more to hand off. "
            "If it is still running in half an hour it will be stopped."
        )
        return False
    return seconds_since(in_flight.last_asked_at) > SECONDS_TO_ANSWER_THE_LAST_REQUEST


def ask_for_handoff(seat_key: str) -> str:
    """The owner asks the factory's session in a seat to hand off. It learns of it when it next runs `next`."""
    in_flight = in_flight_for(seat_metadata(seat_key))
    if in_flight is None:
        if seat.read_seat(seat_key).is_held:
            raise RunnerProblem(
                f"The {seat_key} seat is held by an agent session the factory did not start, and the factory "
                "has no way to reach it. Open that session and ask it for a handoff in its own conversation."
            )
        raise RunnerProblem(
            f"The {seat_key} seat is free, so there is nothing to hand off. See what every seat is doing with "
            f"`{COMMAND} status`."
        )
    if not in_flight.handoff_asked:
        set_seat_metadata(seat_key, {"factory_handoff_asked": ASKED_BY_THE_OWNER})
    return (
        f"The {seat_key} seat's agent session has been asked to hand off. It learns of it when it next asks "
        "for work, which is after the issue it has in hand, so this can take a while. To end it now instead, "
        f"run `tmux kill-session -t {tmux_session_name(seat_key)}`."
    )


# --- Work an ended session left behind -------------------------------------------


def worktrees_of_session(seat_key: str, session: str, taken: list[str]) -> list[Path]:
    """The folders an agent session worked in: the one it started in, then one for each issue it took."""
    folders = [worktrees_folder() / f"factory-session-{seat_key}-{session[:8]}"]
    for issue_id in taken:
        worktree, _branch = worktree_and_branch_names(issue_id, worktree_number_of(show_issue(issue_id)))
        folders.append(worktree)
    return folders


def has_loose_work(folder: Path) -> bool:
    """Whether a worktree holds work that is not committed, or committed and not pushed. Read-only.

    The trap: a branch the factory makes is cut from `origin/main` and so tracks it, which makes
    `@{upstream}` the wrong thing to compare with. A pushed branch is `origin/<branch>`; a branch that was
    never pushed, and a session's own detached worktree, are compared with `origin/main`. A git command
    that fails counts as no loose work: the report must never invent some.
    """
    if not folder.is_dir():
        return False
    succeeded, output, _complaint = run_program(["git", "status", "--porcelain"], folder=folder)
    if succeeded and output:
        return True
    succeeded, branch, _complaint = run_program(["git", "rev-parse", "--abbrev-ref", "HEAD"], folder=folder)
    compare_with = "origin/main"
    if succeeded and branch != "HEAD":
        pushed, _output, _complaint = run_program(
            ["git", "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}"], folder=folder
        )
        if pushed:
            compare_with = f"origin/{branch}"
    succeeded, output, _complaint = run_program(["git", "log", "--oneline", f"{compare_with}..HEAD"], folder=folder)
    return succeeded and bool(output)


def commits_not_pushed(folder: Path) -> list[str]:
    """One line for each commit in a worktree that is on no pushed branch. Read-only; [] when git fails."""
    succeeded, branch, _complaint = run_program(["git", "rev-parse", "--abbrev-ref", "HEAD"], folder=folder)
    compare_with = "origin/main"
    if succeeded and branch != "HEAD":
        pushed, _output, _complaint = run_program(
            ["git", "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}"], folder=folder
        )
        if pushed:
            compare_with = f"origin/{branch}"
    succeeded, output, _complaint = run_program(["git", "log", "--oneline", f"{compare_with}..HEAD"], folder=folder)
    if not succeeded:
        return []
    return output.splitlines()


def last_result_of_session(session: str) -> str:
    """The text of the last `result` line in a session's output, trimmed; "" when there is none."""
    output_file = factory_folder() / "sessions" / f"{session}.output.jsonl"
    try:
        lines = output_file.read_text().splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue  # `2>&1` can put a warning that is not JSON in the file
        if isinstance(message, dict) and message.get("type") == "result":
            text = str(message.get("result") or "").strip()
            if len(text) > LAST_RESULT_LIMIT:
                text = text[:LAST_RESULT_LIMIT] + " [trimmed]"
            return text
    return ""


def worktree_lines(folder: Path) -> list[str]:
    """What git shows of one worktree, as note lines. Read-only: it commits and pushes nothing."""
    lines = [f"### {folder}"]
    succeeded, branch, _complaint = run_program(["git", "rev-parse", "--abbrev-ref", "HEAD"], folder=folder)
    lines.append(f"- Branch: {branch if succeeded and branch != 'HEAD' else 'none (detached)'}")
    unpushed = commits_not_pushed(folder)
    if unpushed:
        lines.append("- Commits not pushed:")
        lines += [f"  - {commit}" for commit in unpushed]
    else:
        lines.append("- Commits not pushed: none")
    succeeded, status, _complaint = run_program(["git", "status", "--porcelain"], folder=folder)
    if succeeded and status:
        lines.append("- Files not committed:")
        lines += [f"  - {changed}" for changed in status.splitlines()]
    else:
        lines.append("- Files not committed: none")
    return lines


def factory_note(seat_key: str, in_flight: InFlight, was_stopped: bool) -> str:
    """The note the factory writes on a seat's issue for a session that ended without one (goodall-aorv).

    Its first line is a seat marker (`seat.FACTORY_NOTE`), so the seat still counts as given up with no note
    and `wake` shows the body as the latest note. Everything in it is read from git, Beads and the session's
    output; the work itself is never committed or pushed.
    """
    ended_how = "was stopped by the factory" if was_stopped else "ended"
    lines = [
        f"{seat.MARKER_PREFIX} {seat.FACTORY_NOTE} session={in_flight.session} at={seat.now_in_utc()} how={seat.ENDED}",
        f"This note was written by the factory, not by the agent session: session {in_flight.session} "
        f"{ended_how} without a handoff note. It shows what git and Beads said afterward. Nothing was "
        "committed or pushed for it.",
        "",
        "## Worktrees the session touched",
    ]
    folders = [
        folder for folder in worktrees_of_session(seat_key, in_flight.session, in_flight.taken) if folder.is_dir()
    ]
    if not folders:
        lines.append("None of its worktrees exist any more.")
    for folder in folders:
        lines += worktree_lines(folder)
    lines += ["", "## Issues it took"]
    if not in_flight.taken:
        lines.append("None.")
    for issue_id in in_flight.taken:
        issue = show_issue(issue_id)
        lines.append(f"- {issue_id} ({issue.get('title', '')}): {issue.get('status', 'unknown')}")
    result = last_result_of_session(in_flight.session)
    lines += ["", "## The session's last result", result or "None was recorded."]
    return "\n".join(lines) + "\n"


def find_loose_work(seat_key: str, in_flight: InFlight) -> list[str]:
    """The worktrees of an ended session, and of one before it that is still loose, that hold loose work."""
    candidates = [str(folder) for folder in worktrees_of_session(seat_key, in_flight.session, in_flight.taken)]
    earlier = seat_metadata(seat_key).get("factory_loose_work", "")
    for path in earlier.split(","):
        if path and path not in candidates:
            candidates.append(path)
    return [path for path in candidates if has_loose_work(Path(path))]


# --- Settling a session that has ended -----------------------------------------


def settle(seat_key: str, in_flight: InFlight, report: PassReport) -> bool:
    """Settle the seat's agent session if it is over. Returns whether the seat is still working."""
    name = tmux_session_name(seat_key)
    was_stopped = False
    if tmux_session_exists(name):
        if not is_out_of_time(seat_key, in_flight, report):
            return True
        run_program(["tmux", "kill-session", "-t", name])
        was_stopped = True
        record(
            "session_stopped",
            f"The {seat_key} seat's agent session was stopped: it was still running after six hours and did not "
            "hand off when asked once more.",
            seat=seat_key,
            session=in_flight.session,
        )

    report.a_session_ended = True
    model = model_of_session(seat_metadata(seat_key), in_flight.session)

    # A session that was stopped, or that crashed, may not have freed its seat.
    if seat.read_seat(seat_key).held_session == in_flight.session:
        seat.release(seat_key)

    loose_work = find_loose_work(seat_key, in_flight)
    set_seat_metadata(seat_key, {"factory_loose_work": ",".join(loose_work)})

    comments_since_it_started = seat.read_comments(seat_key)[in_flight.comments_before :]
    left_a_handoff_note = bool(comments_since_it_started) and not comments_since_it_started[-1].startswith(
        seat.MARKER_PREFIX
    )

    if not left_a_handoff_note:
        add_comment(seat.issue_id_for(seat_key), factory_note(seat_key, in_flight, was_stopped))

    arguments = ["update", seat.issue_id_for(seat_key)]
    for key in IN_FLIGHT_KEYS:
        arguments += ["--unset-metadata", key]
    seat.bd_or_problem(arguments)
    report.changed_beads = True

    record(
        "session_ended",
        f"The {seat_key} seat's agent session ended"
        + (" (stopped)" if was_stopped else "")
        + (" and left a handoff note." if left_a_handoff_note else " and left no handoff note."),
        seat=seat_key,
        session=in_flight.session,
        started_at=in_flight.started_at,
        was_stopped=was_stopped,
        left_a_handoff_note=left_a_handoff_note,
        issues_taken=in_flight.taken,
        loose_work=loose_work,
        model=model,
    )
    to_start_again = not left_a_handoff_note and not was_stopped and not in_flight.restart_of
    # A session cut off by the service says nothing about its issues. It is started again once without
    # counting an attempt; a second one in a row is settled as usual, so a service that stays down parks
    # nothing for ever (goodall-1dw5).
    api_trouble = ended_on_an_api_error(in_flight.session) if to_start_again else ""
    restart_values = {"factory_restart_after": in_flight.session, "factory_restart_taken": ",".join(in_flight.taken)}
    if api_trouble:
        restart_values["factory_restart_reason"] = API_ERROR_REASON
    if to_start_again:
        set_seat_metadata(seat_key, restart_values)
    elif not left_a_handoff_note:
        record(
            "seat_skipped",
            f"The {seat_key} seat is skipped until the owner has looked: its last agent session left no handoff note.",
            seat=seat_key,
            session=in_flight.session,
        )

    until_you_have_looked = f"so the seat is skipped until you have looked. Then run `{COMMAND} looked {seat_key}`."
    if was_stopped:
        report.lines.append(
            f"{seat_key}: its agent session was still running after six hours, did not hand off when asked "
            f"once more, and was stopped. It left no handoff note, {until_you_have_looked}"
        )
    elif api_trouble:
        record(
            "session_retried_for_api_error",
            f"The {seat_key} seat's agent session ended on an API error ({api_trouble}). No attempt is counted, "
            "and the seat will be started once more.",
            seat=seat_key,
            session=in_flight.session,
        )
        report.lines.append(
            f"{seat_key}: its agent session ended on an API error ({api_trouble}), so no attempt is counted and "
            "the seat will be started once more. If that one ends on an API error too, the attempt counts as usual."
        )
    elif to_start_again:
        report.lines.append(
            f"{seat_key}: its agent session ended with no handoff note, so the seat will be started once more, "
            "and the new session told where that one's output and worktrees are. If it also leaves no note, "
            "the seat is skipped until you have looked."
        )
    elif not left_a_handoff_note:
        report.lines.append(
            f"{seat_key}: its second agent session in a row ended with no handoff note, {until_you_have_looked}"
        )
    elif not in_flight.taken:
        line = f"{seat_key}: its agent session took no issue and handed off."
        queue = queue_of(seat_key)
        if queue:
            remember_the_declined_queue(seat_key, queue)
            line += (
                " Its handoff note says why. The seat will not be started again until its queue changes or "
                f"main moves. To start it anyway, run `{COMMAND} looked {seat_key}`."
            )
        report.lines.append(line)

    if loose_work:
        report.lines.append(
            f"{seat_key}: its agent session left work that is not committed or not pushed in: "
            f"{', '.join(loose_work)}. Look there before the worktree is removed."
        )

    for issue_id in in_flight.taken:
        settle_issue(seat_key, in_flight.session, issue_id, was_stopped, report, api_trouble)
    return False


# --- A seat whose session took nothing ------------------------------------------


def ids_of(queue: list[dict[str, object]]) -> str:
    """The ids of a queue's issues, in one fixed order, so that two queues can be compared as text."""
    return ",".join(sorted(str(issue.get("id")) for issue in queue))


def newest_commit_on_origins_main() -> str:
    """The commit origin's main is at, or "" when it cannot be found out."""
    checkout = main_checkout()
    run_program(["git", "fetch", "origin", "main"], folder=checkout)
    found, commit, _complaint = run_program(["git", "rev-parse", "origin/main"], folder=checkout)
    return commit if found else ""


def remember_the_declined_queue(seat_key: str, queue: list[dict[str, object]]) -> None:
    """Write down what a session declined: the queue it was offered, and where main was."""
    set_seat_metadata(
        seat_key,
        {"factory_declined_queue": ids_of(queue), "factory_declined_main": newest_commit_on_origins_main()},
    )


def forget_the_declined_queue(seat_key: str) -> None:
    seat.bd_or_problem(
        [
            "update",
            seat.issue_id_for(seat_key),
            "--unset-metadata",
            "factory_declined_queue",
            "--unset-metadata",
            "factory_declined_main",
        ]
    )


def nothing_changed_since_its_session_took_nothing(metadata: dict[str, str], queue: list[dict[str, object]]) -> bool:
    """Whether a seat's last session declined this very queue, with main where it is now.

    A session that would be offered the same issues on the same main would decline them again, so
    starting it is spending for nothing. A fetch that fails leaves main unknown, which counts as
    not moved: the seat waits one more pass.
    """
    declined = metadata.get("factory_declined_queue", "")
    if not declined or declined != ids_of(queue):
        return False
    return newest_commit_on_origins_main() in ["", metadata.get("factory_declined_main", "")]


def settle_issue(
    seat_key: str,
    session: str,
    issue_id: str,
    session_was_stopped: bool,
    report: PassReport,
    api_trouble: str = "",
) -> None:
    """Say whether the session finished one issue it took, and count a failed attempt if it did not.

    `api_trouble` is set when the session was cut off by the service: an issue it did not finish is then
    put back without an attempt counted.
    """
    issue = show_issue(issue_id)
    if metadata_of(issue).get(TAKEN_FOR_KEY) == TRIAGE:
        settle_triage(seat_key, session, issue, session_was_stopped, report, api_trouble)
        return
    is_a_review = REVIEW in labels_of(issue)
    # A review is done when its verdict is given, which closes the request. Building is done
    # when a pull request is linked to the issue.
    did_what_was_asked = issue.get("status") == "closed" or (not is_a_review and bool(issue.get("external_ref")))
    if did_what_was_asked:
        done = "Its verdict is given" if is_a_review else "It has a pull request"
        report.lines.append(f"{seat_key}: finished {issue_id}. {done}.")
        record(
            "issue_settled",
            f"{issue_id}: the {seat_key} seat's attempt {attempts_so_far(issue)} succeeded. {done}.",
            seat=seat_key,
            session=session,
            issue_id=issue_id,
            attempt=attempts_so_far(issue),
            outcome="succeeded",
        )
        return

    if api_trouble:
        give_back_unfinished_issue(seat_key, session, issue, "factory_attempts", api_trouble, report)
        return
    if session_was_stopped:
        failure = "its agent session was stopped after six hours"
    elif is_a_review:
        failure = "it ended without giving its verdict"
    else:
        failure = "it ended with no pull request linked to the issue"

    attempts = attempts_so_far(issue)
    record(
        "issue_settled",
        f"{issue_id}: the {seat_key} seat's attempt {attempts} failed: {failure}.",
        seat=seat_key,
        session=session,
        issue_id=issue_id,
        attempt=attempts,
        outcome="failed",
        reason=failure,
    )
    if attempts >= ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED:
        park(seat_key, issue_id, failure)
        report.lines.append(
            f"{seat_key}: attempt {attempts} at {issue_id} failed ({failure}). The issue is parked "
            f"for the owner: it is labeled {PARKED} and {NEEDS_HUMAN_INPUT}, and a comment on it says why."
        )
        return
    if issue.get("status") == "in_progress":
        # Back to open, so that it is ready work again and the seat's queue holds it.
        seat.bd_or_problem(["update", issue_id, "--status", "open"])
    report.lines.append(f"{seat_key}: attempt {attempts} at {issue_id} failed ({failure}). It will be tried once more.")


def give_back_unfinished_issue(
    seat_key: str, session: str, issue: dict[str, object], attempts_key: str, api_trouble: str, report: PassReport
) -> None:
    """Put an issue back in the queue, with the attempt its session used not counted, because of an API error.

    The issue is marked (`API_RETRY_KEY`) so that `take` reuses the worktree the attempt made, under the
    number kept in `WORKTREE_NUMBER_KEY`, rather than numbering a fresh one past it.
    """
    issue_id = str(issue.get("id"))
    attempts = attempts_so_far(issue, attempts_key)
    arguments = [
        "update",
        issue_id,
        "--set-metadata",
        f"{attempts_key}={max(attempts - 1, 0)}",
        "--set-metadata",
        f"{API_RETRY_KEY}={session}",
    ]
    if issue.get("status") == "in_progress":
        arguments += ["--status", "open"]
    seat.bd_or_problem(arguments)
    record(
        "issue_settled",
        f"{issue_id}: the {seat_key} seat's attempt {attempts} ended on an API error and is not counted.",
        seat=seat_key,
        session=session,
        issue_id=issue_id,
        attempt=attempts,
        outcome="retried",
        reason=api_trouble,
    )
    report.lines.append(
        f"{seat_key}: attempt {attempts} at {issue_id} ended on an API error, so it is not counted. "
        "It will be tried again."
    )


def settle_triage(
    seat_key: str,
    session: str,
    issue: dict[str, object],
    session_was_stopped: bool,
    report: PassReport,
    api_trouble: str = "",
) -> None:
    """Say whether the session triaged an issue it took for triage (ADR 0037).

    A triage is done when the issue no longer carries needs-agent-triage: `triaged` relabeled it, or
    closed it after splitting it. One that ends with the label unchanged is a failed attempt, and
    two park the issue. The attempts are counted apart from those at building.
    """
    issue_id = str(issue.get("id"))
    attempts = attempts_so_far(issue, TRIAGE_ATTEMPTS_KEY)
    if issue.get("status") == "closed" or NEEDS_AGENT_TRIAGE not in labels_of(issue):
        report.lines.append(f"{seat_key}: finished {issue_id}. Its triage is logged.")
        record(
            "issue_settled",
            f"{issue_id}: the {seat_key} seat's triage attempt {attempts} succeeded.",
            seat=seat_key,
            session=session,
            issue_id=issue_id,
            attempt=attempts,
            outcome="succeeded",
        )
        return
    if api_trouble:
        give_back_unfinished_issue(seat_key, session, issue, TRIAGE_ATTEMPTS_KEY, api_trouble, report)
        return

    failure = "its agent session was stopped after six hours" if session_was_stopped else "it ended without triaging it"
    record(
        "issue_settled",
        f"{issue_id}: the {seat_key} seat's triage attempt {attempts} failed: {failure}.",
        seat=seat_key,
        session=session,
        issue_id=issue_id,
        attempt=attempts,
        outcome="failed",
        reason=failure,
    )
    if attempts >= ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED:
        park(seat_key, issue_id, failure, label_to_remove=NEEDS_AGENT_TRIAGE, attempts_key=TRIAGE_ATTEMPTS_KEY)
        report.lines.append(
            f"{seat_key}: triage attempt {attempts} at {issue_id} failed ({failure}). The issue is parked "
            f"for the owner: it is labeled {PARKED} and {NEEDS_HUMAN_INPUT}, and a comment on it says why."
        )
        return
    if issue.get("status") == "in_progress":
        seat.bd_or_problem(["update", issue_id, "--status", "open"])
    report.lines.append(
        f"{seat_key}: triage attempt {attempts} at {issue_id} failed ({failure}). It will be tried once more."
    )


def attempts_so_far(issue: dict[str, object], key: str = "factory_attempts") -> int:
    try:
        return int(metadata_of(issue).get(key, "0"))
    except ValueError:
        return 0


def worktree_number_of(issue: dict[str, object]) -> int:
    """The number in the folder and branch name of the issue's latest attempt (`WORKTREE_NUMBER_KEY`).

    An issue taken before that key existed was given the number of its attempt count, so that is the
    fallback.
    """
    if WORKTREE_NUMBER_KEY in metadata_of(issue):
        return attempts_so_far(issue, WORKTREE_NUMBER_KEY)
    return attempts_so_far(issue)


def park(
    seat_key: str,
    issue_id: str,
    last_failure: str,
    label_to_remove: str = READY_FOR_AGENT,
    attempts_key: str = "factory_attempts",
) -> None:
    """Take an issue out of its seat's queue and leave it for the owner (ADR 0035)."""
    seat.bd_or_problem(
        [
            "update",
            issue_id,
            "--remove-label",
            label_to_remove,
            "--add-label",
            NEEDS_HUMAN_INPUT,
            "--add-label",
            PARKED,
        ]
    )
    add_comment(
        issue_id,
        f"The factory parked this issue: two agent sessions in the {seat_key} seat tried it and neither "
        f"finished. The last time, {last_failure}. It stays assigned to {seat_key} and is in no queue.\n\n"
        f"To put it back in the queue once you have looked: `bd update {issue_id} --remove-label {PARKED} "
        f"--remove-label {NEEDS_HUMAN_INPUT} --add-label {label_to_remove} --unset-metadata {attempts_key}`.\n",
    )
    record(
        "issue_parked",
        f"{issue_id} was parked for the owner after two failed attempts by the {seat_key} seat.",
        seat=seat_key,
        issue_id=issue_id,
        reason=last_failure,
    )


# --- What a session is told ----------------------------------------------------


def next_command(seat_key: str, session: str) -> str:
    return f"{COMMAND} next --seat {seat_key} --session {session}"


def handing_off(seat_key: str, session: str) -> str:
    """How to hand off, as every message that says to hand off puts it."""
    return (
        "Write a handoff note that someone with no memory of this work could continue from. Say where "
        "each issue you took in this session stands. The next holder is shown only the latest note, so "
        "carry forward whatever in the note you were given still holds. Then run "
        f"`python3 tools/seat.py handoff {seat_key} --session {session} --note-file <file>`, and stop. "
        "If it answers that work is not committed or not pushed, the seat is still yours: finish that work, "
        "or say in your note what you are leaving and why, and run it again with `--loose-ends-noted`."
    )


def model_for(seat_key: str) -> str:
    """The model a seat's agent session runs on: its own in `SEAT_MODELS`, else the default."""
    return factory_settings.SEAT_MODELS.get(seat_key, factory_settings.SEAT_MODEL_DEFAULT)


def restart_part(seat_key: str, dead_session: str, taken: list[str], restart_reason: str = "") -> str:
    """What a session started in place of one that left no handoff note is told about that one."""
    sessions_folder = factory_folder() / "sessions"
    session_worktree = worktrees_folder() / f"factory-session-{seat_key}-{dead_session[:8]}"
    output_file = sessions_folder / f"{dead_session}.output.jsonl"
    lines = [
        f"The agent session before this one in the {seat_key} seat, {dead_session}, ended with no handoff "
        "note, so the factory started this one in its place. The latest handoff note you were given is "
        f"older than that session. Its output is in {output_file}; the last lines show what it was doing "
        "when it ended. Before you take anything new, look in each folder it was given for work it did not "
        "commit or push (`git status`, `git log --oneline @{upstream}..` or `git log origin/main..`), and "
        "carry it on or say in your handoff note why you left it.",
        "",
        f"- The folder it started in: {session_worktree}",
    ]
    for issue_id in taken:
        worktree, _branch = worktree_and_branch_names(issue_id, worktree_number_of(show_issue(issue_id)))
        lines.append(f"- {issue_id}, which it took: {worktree}")
    lines.append("")
    if restart_reason == API_ERROR_REASON:
        lines.append(
            "That session was cut off by an API error, so the attempt it used is not counted, and `take` gives "
            "you the same worktree back. If this session also ends on an API error, the attempt counts as "
            "usual and the seat is skipped until the owner looks, so hand off before you stop."
        )
    else:
        lines.append(
            "Each issue it took and did not finish counts as a failed attempt, and an issue that fails twice is "
            "parked for the owner. If this session also ends with no handoff note, the seat is skipped until "
            "the owner looks, so hand off before you stop."
        )
    return "\n".join(lines)


def session_task(
    seat_key: str,
    session: str,
    restart_after: str = "",
    restart_taken: list[str] | None = None,
    restart_reason: str = "",
) -> str:
    """What the agent session is told. This is its whole first prompt.

    `restart_after` is the session that ended with no handoff note, when this one is started in its place.
    """
    take_command = f"{COMMAND} take <issue id> --seat {seat_key} --session {session}"
    parts: list[str] = []
    parts.append(
        "The factory started this agent session (ADRs 0035 and 0036). No person is watching it, and nobody "
        f"will answer a question.\n\nYou hold the {seat_key} seat. This agent session's id is {session}."
    )
    if restart_after:
        parts.append(restart_part(seat_key, restart_after, restart_taken or [], restart_reason))
    parts.append("Work your seat's queue. How much of it you do in this session, and how you do it, is your judgment.")
    parts.append(
        f"1. Ask what is next: `{next_command(seat_key, session)}`. It shows your queue, most urgent first, "
        "or says to hand off. Run it before you take anything, and again after each issue: it is the only "
        "way the owner and the factory can reach you. Run the factory's commands from the folder this "
        "session started in: an issue's worktree may be cut from a branch that does not have them yet.\n"
        f"2. Take an issue: `{take_command}`. That makes the issue yours, makes a worktree and a branch for "
        "it (none for a triage), and prints the steps for that kind of issue. A hook refuses an edit or a "
        "commit in a worktree of this repository that is not the folder you started in or one `take` made "
        "for you, so do each issue's work in its own worktree. Take from the top of the queue "
        "unless you have a reason to do otherwise, and give the reason in your handoff note. A review request "
        "and an issue "
        "sent back with feedback are at the top because another seat or the owner is waiting on them; "
        "an issue marked triage is at the bottom, and you work it out with subagents before anyone builds it.\n"
        "3. Decide whether to do the issue yourself or give it to a subagent. Do it yourself when it needs "
        "what you know as this seat or what you learned earlier in this session, or when it is small. Give "
        "it to a subagent when it stands by itself and doing it would fill your context with detail you "
        "will not need again. A review is often like that, and is worth most from an agent with no history "
        "in the work (ADR 0032). A subagent holds no seat and its work counts as yours: tell it the "
        "issue, its worktree and what done looks like; read what it changed before it leaves this Mac; and "
        "run `take`, `verdict` and the handoff yourself. Its commits end with your seat's trailer. "
        "Subagents may work at the same time only in different worktrees. Tell each subagent to run every "
        "command in the foreground and to report only when its work is committed, or pushed when you asked "
        "for that: a command a subagent leaves running in the background when it reports is killed when "
        "this session ends. If a subagent reports that it is still waiting on something, its work is not "
        "done: finish it yourself in its worktree.\n"
        "4. Decide when to hand off. When `next` says to hand off, do it then. Otherwise hand off when you "
        "judge that whoever holds the seat next would do the rest better than you would now: your context "
        "is deep, your queue is empty, or the work has reached a good place to stop. One issue and a "
        "handoff is a fine session, and so is five. Ask nobody whether to hand off. The factory asks every "
        "session to hand off at three hours, asks once more at six, and stops a session that does not "
        "answer that.\n"
        f"5. To hand off: {handing_off(seat_key, session)}"
    )
    parts.append(
        "You have a partner: a subagent of type `partner`, which runs on the fable model "
        "(`.claude/agents/partner.md`). Start it once, with the Agent tool, the first time you want a "
        "second mind: to think a design through, to check your work, or to review. After that, talk to "
        "the same one with SendMessage, using the name or id the Agent tool gave you, rather than "
        "starting a fresh one for each question, so it keeps what it has learned about this seat's work. "
        "Whether to use it, and when, is your judgment. It holds no seat and its work counts as yours "
        "(ADR 0032): the rules for a subagent above apply to it, and it is told nothing you have not "
        "told it. If SendMessage cannot reach it, start another."
    )
    parts.append(
        "This session ends the moment you end a turn, and whatever is running then is killed. Never end a "
        "turn while a subagent or command of your own is still running (goodall-nh94 lost a subagent's "
        "work that way). Start each subagent with `run_in_background: false` so its report comes back "
        "before your turn goes on, and wait for any other command in the foreground, with a Bash `until` "
        "loop on its output file. When the session ends, whatever is not committed and pushed is left for "
        "whoever comes next to find."
    )
    parts.append(
        "Take work only with `take`, and only from your queue. Something you notice on the way that is not "
        "the issue in hand, even a small thing, is a new issue: file it with `bd create` and leave it for "
        "the router."
    )
    parts.append(
        'Keep your open pull requests mergeable (AGENTS.md, "Git"). When one conflicts with its base, give '
        "the fix to a subagent at once, ahead of new work, even while it waits for review: a conflict left "
        "waiting holds up everything stacked on it. Yours are linked on your issues in progress "
        f"(`bd list --assignee {seat_key} --status in_progress`); `gh pr view <number> --json mergeable` says "
        "whether one conflicts."
    )
    parts.append('Do not merge anything. Merging a pull request waits for the owner (AGENTS.md, "Git").')
    return "\n\n".join(parts) + "\n"


def session_or_problem(seat_key: str, session: str) -> InFlight:
    """The factory's session in flight for a seat, when it is the one asking."""
    in_flight = in_flight_for(seat_metadata(seat_key))
    if in_flight is None or in_flight.session != session:
        raise RunnerProblem(
            f"The factory has no agent session {session} running in the {seat_key} seat. `next` and `take` are "
            "for a session the factory started. In a session a person opened, see the seat's queue with "
            f"`python3 tools/seat.py wake`, and take an issue with `bd update <issue id> -a {seat_key} -s in_progress`."
        )
    return in_flight


def kind_of(issue: dict[str, object]) -> str:
    """What kind of work a queued issue is, in a few words, or "" when it is ordinary building."""
    if REVIEW in labels_of(issue):
        return " (a review request)"
    if is_triage(issue):
        return " (triage: work out whether it is ready)"
    if metadata_of(issue).get(SEND_BACK_BRANCH_KEY):
        return " (sent back with feedback on its pull request)"
    return ""


def what_is_next(seat_key: str, session: str) -> str:
    """What a session is told when it asks for work: to hand off, or what its queue holds."""
    in_flight = session_or_problem(seat_key, session)
    if in_flight.handoff_asked:
        why = WHY_HAND_OFF.get(in_flight.handoff_asked, "The factory asked this seat to hand off.")
        return (
            f"Hand off now. {why}\n\n"
            "Take no new issue. If a subagent is still working, let it finish or bring its work to a stop you "
            f"can describe, and push what is yours to push. {handing_off(seat_key, session)}"
        )

    queue = queue_of(seat_key)
    if not queue:
        return f"Your queue is empty. Hand off. {handing_off(seat_key, session)}"

    lines = [f"The {seat_key} seat's queue, most urgent first:", ""]
    for issue in queue:
        lines.append(f"- {issue.get('id')}{kind_of(issue)}: {issue.get('title')} (priority {issue.get('priority')})")
    top = queue[0].get("id")
    lines += [
        "",
        f"To take the one at the top: `{COMMAND} take {top} --seat {seat_key} --session {session}`.",
        "Whether to take one or to hand off is your judgment, and so is whether to do an issue yourself or "
        "give it to a subagent.",
    ]
    if in_flight.taken:
        lines.append("In this session you have taken: " + ", ".join(in_flight.taken) + ".")
    return "\n".join(lines)


def take(seat_key: str, session: str, issue_id: str) -> str:
    """Make one issue from the seat's queue the session's own. Returns the steps for it."""
    in_flight = session_or_problem(seat_key, session)
    if in_flight.handoff_asked:
        raise RunnerProblem(
            f"{issue_id} was not taken: this agent session has been asked to hand off. Hand off instead; "
            f"`{next_command(seat_key, session)}` says why and how."
        )
    queued_ids = [str(issue.get("id")) for issue in queue_of(seat_key)]
    if issue_id not in queued_ids:
        raise RunnerProblem(
            f"{issue_id} was not taken: it is not in the {seat_key} seat's queue. A seat's queue is its ready "
            f"issues that are assigned to it and labeled {READY_FOR_AGENT} or {NEEDS_AGENT_TRIAGE}; "
            f"an issue you filed yourself waits "
            f"for the router. See the queue with `{next_command(seat_key, session)}`."
        )

    issue = show_issue(issue_id)
    if is_triage(issue):
        return take_for_triage(seat_key, session, issue, in_flight)
    branch_to_change = metadata_of(issue).get(SEND_BACK_BRANCH_KEY, "")
    retrying_after_api_error = API_RETRY_KEY in metadata_of(issue)
    fixing_a_conflict = CONFLICT_SEND_BACK_KEY in metadata_of(issue)
    attempt = attempts_so_far(issue) + 1
    # The count that parks an issue (`ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED`) leaves out a conflict fix.
    counted_attempts = attempts_so_far(issue) if fixing_a_conflict else attempt
    if retrying_after_api_error:
        # The attempt that ended on the API error was not counted, so its folder is reused under its number.
        worktree_number = worktree_number_of(issue) if WORKTREE_NUMBER_KEY in metadata_of(issue) else attempt
    else:
        worktree_number = first_free_number(issue_id, attempt)
    # Claim first, then make the worktree (goodall-4dsz). A fresh worktree is clean and its commit is
    # already on origin's main, so the only thing that stops `factory_prune` removing it is that the issue
    # is in progress and recorded as taken; a prune that ran between making it and claiming removed it.
    stamps = [
        "--set-metadata",
        f"factory_attempts={counted_attempts}",
        "--set-metadata",
        f"{WORKTREE_NUMBER_KEY}={worktree_number}",
        "--set-metadata",
        f"{TAKEN_FOR_KEY}={BUILD}",
    ]
    if retrying_after_api_error:
        stamps += ["--unset-metadata", API_RETRY_KEY]
    if fixing_a_conflict:
        stamps += ["--unset-metadata", CONFLICT_SEND_BACK_KEY]
    if "factory_feedback_seen_at" not in metadata_of(issue):
        # Feedback on the pull request this session opens is looked for from now on (`factory_feedback.py`).
        stamps += ["--set-metadata", f"factory_feedback_seen_at={seat.now_in_utc()}"]
    earlier_status = str(issue.get("status") or "open")
    seat.bd_or_problem(["update", issue_id, "--assignee", seat_key, "--status", "in_progress", *stamps])
    set_seat_metadata(seat_key, {"factory_taken": ",".join([*in_flight.taken, issue_id])})
    try:
        worktree, branch = make_worktree(issue_id, worktree_number, branch_to_change, retrying_after_api_error)
    except RunnerProblem as problem:
        give_back_the_claim(seat_key, in_flight, issue, earlier_status)
        raise RunnerProblem(
            f"{issue_id} was not taken: {problem}. Take another issue, or hand off and say so in your note."
        ) from problem
    model = remember_model(seat_key, session)
    record(
        "issue_taken",
        f"The {seat_key} seat's agent session took {issue_id}, attempt {attempt}, on branch {branch}.",
        seat=seat_key,
        session=session,
        issue_id=issue_id,
        attempt=attempt,
        worktree=str(worktree),
        branch=branch,
        model=model,
    )
    return steps_for(seat_key, issue, session, worktree, branch, attempt, branch_to_change)


def give_back_the_claim(seat_key: str, in_flight: InFlight, issue: dict[str, object], earlier_status: str) -> None:
    """Undo the claim `take` made when its worktree could not be made, so nothing is left half-taken.

    `issue` is the issue as `take` read it, before the claim: each key the claim set goes back to the
    value it had then, or is removed when it had none.
    """
    issue_id = str(issue.get("id"))
    earlier_metadata = metadata_of(issue)
    undo = ["update", issue_id, "--status", earlier_status, "--unset-metadata", TAKEN_FOR_KEY]
    for key in ["factory_attempts", WORKTREE_NUMBER_KEY, API_RETRY_KEY, CONFLICT_SEND_BACK_KEY]:
        if key in earlier_metadata:
            undo += ["--set-metadata", f"{key}={earlier_metadata[key]}"]
        elif key not in [API_RETRY_KEY, CONFLICT_SEND_BACK_KEY]:
            undo += ["--unset-metadata", key]
    seat.bd_or_problem(undo)
    set_seat_metadata(seat_key, {"factory_taken": ",".join(in_flight.taken)})


def take_for_triage(seat_key: str, session: str, issue: dict[str, object], in_flight: InFlight) -> str:
    """Make a needs-agent-triage issue the session's own. No worktree or branch: building comes later."""
    issue_id = str(issue.get("id"))
    attempt = attempts_so_far(issue, TRIAGE_ATTEMPTS_KEY) + 1
    seat.bd_or_problem(
        [
            "update",
            issue_id,
            "--assignee",
            seat_key,
            "--status",
            "in_progress",
            "--set-metadata",
            f"{TRIAGE_ATTEMPTS_KEY}={attempt}",
            "--set-metadata",
            f"{TAKEN_FOR_KEY}={TRIAGE}",
        ]
    )
    set_seat_metadata(seat_key, {"factory_taken": ",".join([*in_flight.taken, issue_id])})
    record(
        "issue_taken",
        f"The {seat_key} seat's agent session took {issue_id} for triage, attempt {attempt}.",
        seat=seat_key,
        session=session,
        issue_id=issue_id,
        attempt=attempt,
        taken_for=TRIAGE,
    )
    return triage_steps(seat_key, issue, session, attempt)


def triage_steps(seat_key: str, issue: dict[str, object], session: str, attempt: int) -> str:
    """What a session is told about an issue it has taken for triage (ADR 0037)."""
    issue_id = str(issue.get("id"))
    parts = [f"{issue_id} is yours, for triage: {issue.get('title')}"]
    parts.append(
        "It is not ready for an agent to build yet, or the router doubted it. You have no worktree or branch "
        "for it: you make one by taking the issue again once you have triaged it to ready-for-agent."
    )
    if attempt > 1:
        parts.append(
            "An earlier agent session took this issue for triage and left its label unchanged. Read the "
            "issue's comments before you start."
        )
    parts.append(
        f"1. Read it in full with `bd show {issue_id}` and `bd comments {issue_id}`.\n"
        "2. Convene subagents, each with a different job. A subagent holds no seat (ADR 0032), and its work "
        "counts as yours:\n"
        "   - one reads the code the issue touches;\n"
        "   - one reads the ADRs, your charter and the glossary that bear on it;\n"
        "   - one is charged to find the reason it is not ready, as a reviewer is charged to find the "
        "reason to say no.\n"
        "3. Decide what comes out, one of: `ready-for-agent`, with a fuller description and what done looks "
        "like; `needs-human-input`, with exactly what is to be decided, the options, and the one you would "
        "choose; `needs-human-hands`, with the steps for the owner to run; or `split`, into smaller issues "
        "you file with `bd create`, each labeled, which wait for the router like any issue you file.\n"
        "   When the issue needs a choice that is not on AGENTS.md's owner-only list, take the choice you "
        "recommend and triage to `ready-for-agent`, saying the choice in `default` (step 4); it is listed "
        "for the owner until they mark it seen. Take no default, and use `needs-human-input`, for what a "
        "person sees or feels directly: words shown on a screen or in a notification, what stops or starts "
        "recording, and notifications themselves.\n"
        "4. Write a JSON file with `outcome`, `confidence` (0 to 1: how sure you are of the outcome), "
        "`reasoning`, `description_addition` (what you add to the description; you leave what the filer "
        "wrote), `model` if it is not your seat's usual one, `default` if you took one, and for `split` "
        "the ids in `children`. Then "
        f"run `{COMMAND} triaged {issue_id} --seat {seat_key} --file <file>`. That changes the label, adds to "
        "the description, and logs your decision for the owner to mark, as the router's are.\n"
        "5. You may build an issue you triaged to ready-for-agent: it is back in your queue, and you take "
        "it like any other. When you are done, ask what is next: "
        f"`{next_command(seat_key, session)}`."
    )
    parts.append(
        f"If you cannot finish, say why in a comment on the issue (`bd comments add {issue_id} -f <file>`) "
        "and go on to step 5. A triage that ends with the label unchanged is a failed attempt, and two "
        "park the issue for the owner."
    )
    return "\n\n".join(parts) + "\n"


def steps_for(
    seat_key: str,
    issue: dict[str, object],
    session: str,
    worktree: Path,
    branch: str,
    attempt: int,
    branch_to_change: str,
) -> str:
    """What a session is told about the issue it has just taken."""
    issue_id = str(issue.get("id"))
    is_a_review = REVIEW in labels_of(issue)
    parts: list[str] = []
    parts.append(f"{issue_id} is yours: {issue.get('title')}")
    if not is_a_review:
        start_point = f"the tip of `{branch_to_change}`" if branch_to_change else "origin/main"
        parts.append(
            f"Its worktree is {worktree}, on the branch `{branch}`, cut from {start_point}. Do the work "
            "there, or give that folder to the subagent that does it. Change nothing in the folder this "
            "session started in, and run the factory's commands from it."
        )
    if attempt > 1 and not branch_to_change:
        parts.append(
            "An earlier agent session tried this issue and did not finish. Read the issue's comments and the "
            "seat's latest handoff note before you start, and look for the earlier attempt's branch on origin."
        )
    and_then = f"When it is done, ask what is next: `{next_command(seat_key, session)}`."
    parts.append(comment_marker_note(seat_key))
    # While the owner has paused the peer reviews, a seat gives no verdict and asks for no review, so
    # each list of steps is one step shorter.
    last_step = 4 if factory_settings.PEER_REVIEWS_PAUSED else 5
    cannot_finish = (
        f"If you cannot finish, say why in a comment on the issue (`bd comments add {issue_id} -f <file>`), "
        f"push what you have, and go on to step {last_step}. A decision that is the owner's is not yours to make: "
        "write it on the issue as a numbered question with the answer you recommend."
    )

    if is_a_review:
        parts.append(
            f"1. Read it in full with `bd show {issue_id}`.\n"
            "2. It is a review request under the merge rule. Do what its description says, and nothing more. "
            "Open no pull request and change no code.\n"
            "3. Give your verdict with the command the issue names. That closes the issue. The verdict is "
            "your seat's, whoever read the diff.\n"
            f"4. {and_then}"
        )
        return "\n\n".join(parts) + "\n"

    if branch_to_change:
        parts.append(send_back_steps(seat_key, issue, branch_to_change, and_then))
        parts.append(cannot_finish)
        return "\n\n".join(parts) + "\n"

    steps = (
        f"1. Read it in full with `bd show {issue_id}` and `bd comments {issue_id}`.\n"
        "2. Do the work as AGENTS.md says: test first, the four quality gates, small commits that end with "
        "your seat's trailer.\n"
        "3. Push the branch and open the pull request, as a draft if a gate fails. Link it: "
        f"`bd update {issue_id} --external-ref <the pull request's address>`.\n"
    )
    if factory_settings.PEER_REVIEWS_PAUSED:
        parts.append(steps + f"4. {and_then}")
        parts.append(cannot_finish)
        return "\n\n".join(parts) + "\n"
    parts.append(
        steps + "4. Give your own verdict on the pull request, as its author's seat: does it move the project "
        "forward, and what assumptions does it rest on, each with your confidence? "
        f"`{COMMAND} verdict --help` gives the shape of the file to write. Then run "
        f"`{COMMAND} verdict <the pull request's number> --seat {seat_key} --file <file>`. That "
        "posts it on the pull request and asks two other seats to review it.\n"
        f"5. {and_then}"
    )
    parts.append(cannot_finish)
    return "\n\n".join(parts) + "\n"


def comment_marker_note(seat_key: str) -> str:
    """What every session is told about any comment it posts on a pull request (goodall-cgly)."""
    return (
        "Every comment on a pull request has the owner's login, so the factory reads a comment as the owner's "
        "unless it is marked as an agent's. Any comment you post there, a review summary or a note included, "
        f"begins with the line `**Reply from the {seat_key} seat:**` or ends with the line "
        f"`Seat: <your name> ({seat_key})` on its own. One without either sends the pull request back to its "
        "author."
    )


def send_back_steps(seat_key: str, issue: dict[str, object], branch_to_change: str, and_then: str) -> str:
    """The steps for an issue sent back for feedback on its pull request (`tools/factory/factory_feedback.py`)."""
    issue_id = str(issue.get("id"))
    pull_request_url = str(issue.get("external_ref"))
    number = pull_request_url.rstrip("/").split("/")[-1]
    feedback = "The feedback is in the latest comment on the issue."
    for text in reversed(seat_comments_on(issue_id)):
        if text.startswith(SEND_BACK_COMMENT_START):
            feedback = "The feedback, which the factory quoted on the issue:\n\n" + text
            break
    steps = (
        f"This issue was sent back: its pull request {pull_request_url} got feedback after it was opened. "
        f"{feedback}\n\n"
        f"1. Read `bd show {issue_id}` and `bd comments {issue_id}`, and read each linked comment on the "
        "pull request.\n"
        "2. Change the same branch. Open no new pull request. Make the changes test first, pass the four "
        "quality gates, commit with your seat's trailer, then push with "
        f"`git push origin HEAD:{branch_to_change}`.\n"
        "3. Reply to each piece of feedback on the pull request: under an inline review comment, in its "
        "thread (`gh api repos/{owner}/{repo}/pulls/"
        f"{number}/comments/<the comment's number>/replies -F body=@<file>`); to any other, with `gh pr comment "
        f"{number} --body-file <file>`, naming the address of the comment it answers. Begin every reply with "
        f"the line `**Reply from the {seat_key} seat:**`: "
        "every comment has the owner's login, and the factory tells the owner's comments from a seat's "
        "replies by that line. A reply without it is taken for the owner's feedback and sends the work back "
        "again.\n"
    )
    hold_note = (
        "\nIf the feedback only asks that the pull request be left alone for now (a hold note: do not review it, "
        "do not list it for merge, until the owner says otherwise), do not follow the steps above; do only "
        f"this one: `{COMMAND} hold {issue_id} --reason <the owner's words>`. Reply to the comment with the "
        f"`**Reply from the {seat_key} seat:**` line saying the pull request is on hold. The factory then stops "
        "sending it back, asking for reviews of it and listing it.\n"
    )
    if factory_settings.PEER_REVIEWS_PAUSED:
        return steps + f"4. {and_then}" + hold_note
    return (
        steps + f"4. Ask the seats for a fresh review: `{COMMAND} review {number}`. Then give your own verdict on "
        f"the changed pull request: `{COMMAND} verdict {number} --seat {seat_key} --file <file>`.\n"
        f"5. {and_then}" + hold_note
    )


def seat_comments_on(issue_id: str) -> list[str]:
    comments = json.loads(seat.bd_or_problem(["comments", issue_id, "--json"]))
    return [str(comment.get("text") or "") for comment in comments]


# --- Worktrees -----------------------------------------------------------------


def worktree_and_branch_names(issue_id: str, attempt: int) -> tuple[Path, str]:
    """The folder and the local branch one attempt at an issue is given: the first has no number."""
    suffix = "" if attempt <= 1 else f"-{attempt}"
    return worktrees_folder() / f"factory-{issue_id}{suffix}", f"factory/{issue_id}{suffix}"


def first_free_number(issue_id: str, number: int) -> int:
    """The number to name an attempt's folder and branch by: `number`, or the first after it that is free.

    The count of attempts can be lower than the attempts this Mac has seen: unparking an issue or
    sending it back clears it, and an issue first taken by hand never had one. Then the next attempt's
    name is an earlier attempt's, whose worktree may still hold work nobody pushed (goodall-r0ts).
    The number found is kept in `WORKTREE_NUMBER_KEY`, not in the count, so a leftover folder does
    not bring the issue closer to being parked; every place that works the folder out reads that key.
    """
    checkout = main_checkout()
    while True:
        worktree, branch = worktree_and_branch_names(issue_id, number)
        branch_exists, _output, _complaint = run_program(
            ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], folder=checkout
        )
        if not worktree.exists() and not branch_exists:
            return number
        number += 1


def make_worktree(
    issue_id: str, worktree_number: int, branch_to_change: str = "", reuse_existing: bool = False
) -> tuple[Path, str]:
    """Make a worktree and a branch for one attempt at an issue. Returns (folder, branch).

    The branch is cut from origin's main, or, for an issue sent back for feedback, from the tip of the
    pull request's own branch (`branch_to_change`). The new local branch is named for the attempt, and
    `take` numbers the folder and branch past any name already in use (`first_free_number`), so it never collides
    with an earlier attempt's worktree, which may still have the pull request's branch checked out; the
    session pushes it back to the pull request's branch.

    `reuse_existing` is for an attempt that ended on an API error and was not counted: it is made again
    under the same number, so its worktree is there already, with whatever the first try left in it.
    """
    checkout = main_checkout()
    worktree, branch = worktree_and_branch_names(issue_id, worktree_number)
    start_point = f"origin/{branch_to_change}" if branch_to_change else "origin/main"

    if reuse_existing and worktree.is_dir():
        return worktree, branch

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
            f"the worktree {worktree} could not be made ({complaint or 'no reason given'}). Leave any "
            "earlier attempt's worktree as it is: it may hold work that was never pushed"
        )
    return worktree, branch


def make_session_worktree(seat_key: str, session: str) -> Path:
    """Make the worktree a session starts in: on no branch, at origin's main.

    It is somewhere inside the repository for the session to stand, so that the repository's hooks run
    and wake the seat. The work on each issue is done in that issue's own worktree (`make_worktree`).
    """
    checkout = main_checkout()
    worktree = worktrees_folder() / f"factory-session-{seat_key}-{session[:8]}"
    fetched, _output, complaint = run_program(["git", "fetch", "origin", "main"], folder=checkout)
    if not fetched:
        raise RunnerProblem(f"`git fetch origin main` failed ({complaint or 'no reason given'})")
    made, _output, complaint = run_program(
        ["git", "worktree", "add", "--detach", str(worktree), "origin/main"], folder=checkout
    )
    if not made:
        raise RunnerProblem(f"the worktree {worktree} could not be made ({complaint or 'no reason given'})")
    return worktree


# --- Starting a seat on its queue ----------------------------------------------


def start_session(seat_key: str, queue: list[dict[str, object]], report: PassReport) -> None:
    """Start one agent session, as the seat, to work its queue."""
    session = str(uuid.uuid4())
    try:
        worktree = make_session_worktree(seat_key, session)
    except RunnerProblem as problem:
        report.lines.append(f"{seat_key}: not started: {problem}.")
        return

    sessions_folder = factory_folder() / "sessions"
    task_file = sessions_folder / f"{session}.task.md"
    output_file = sessions_folder / f"{session}.output.jsonl"
    metadata = seat_metadata(seat_key)
    restart_after = metadata.get("factory_restart_after", "")
    restart_taken = [issue_id for issue_id in metadata.get("factory_restart_taken", "").split(",") if issue_id]
    restart_reason = metadata.get("factory_restart_reason", "")
    task_file.write_text(session_task(seat_key, session, restart_after, restart_taken, restart_reason))

    shell_command = (
        f"env GOODALL_SEAT={seat_key} claude -p --model {model_for(seat_key)} "
        f"--session-id {session} --permission-mode {factory_settings.PERMISSION_MODE} "
        f"--add-dir {shlex.quote(str(worktrees_folder()))} "
        f"--output-format stream-json --verbose < {shlex.quote(str(task_file))} 2>&1 "
        f"| tee {shlex.quote(str(output_file))}"
    )
    # The session's record is written BEFORE tmux starts it. The session's own SessionStart hook wakes the
    # seat within seconds, and a Beads write that fails afterward (the database lock, goodall-30q) would
    # leave a running session the factory does not know: `next` and `take` refuse it, and `status` shows
    # the seat held by a session the factory did not start.
    in_flight_values = {
        "factory_session": session,
        "factory_started_at": seat.now_in_utc(),
        "factory_comments_before": str(len(seat.read_comments(seat_key))),
    }
    if restart_after:
        in_flight_values["factory_restart_of"] = restart_after
        if metadata.get("factory_restart_reason"):
            in_flight_values["factory_restart_reason"] = metadata["factory_restart_reason"]
    try:
        set_seat_metadata(seat_key, in_flight_values)
    except seat.SeatProblem as problem:
        report.lines.append(f"{seat_key}: not started: Beads would not take the session's record ({problem}).")
        return

    name = tmux_session_name(seat_key)
    started, _output, complaint = run_program(
        ["tmux", "new-session", "-d", "-s", name, "-c", str(worktree), shell_command]
    )
    if not started:
        forget_arguments = ["update", seat.issue_id_for(seat_key)]
        for key in IN_FLIGHT_KEYS:
            forget_arguments += ["--unset-metadata", key]
        try:
            seat.bd_or_problem(forget_arguments)
        except seat.SeatProblem:
            pass  # The next pass settles a record whose tmux session is not there.
        report.lines.append(
            f"{seat_key}: not started: tmux could not start a session ({complaint or 'no reason given'})."
        )
        return

    if restart_after:
        arguments = ["update", seat.issue_id_for(seat_key)]
        for key in RESTART_KEYS:
            arguments += ["--unset-metadata", key]
        seat.bd_or_problem(arguments)
    report.changed_beads = True
    record(
        "session_started",
        f"An agent session started for the {seat_key} seat on the {model_for(seat_key)} model, "
        f"with {len(queue)} issue(s) in its queue.",
        seat=seat_key,
        session=session,
        model=model_for(seat_key),
        worktree=str(worktree),
        queue_size=len(queue),
        restart_of=restart_after,
    )
    how_many = "1 issue" if len(queue) == 1 else f"{len(queue)} issues"
    in_place_of = f", in place of {restart_after}, which left no handoff note" if restart_after else ""
    report.lines.append(
        f"{seat_key}: started{in_place_of}, with {how_many} in its queue, the most urgent {name_of(queue[0])}. "
        f"Watch with `tmux attach -t {name}`."
    )


# --- One pass ------------------------------------------------------------------


def current_usage() -> dict[str, object]:
    """The weekly usage reading and whether starts are paused, in the shape `status --json` prints (goodall-y44a)."""
    return factory_usage.as_status(factory_usage.newest_reading(factory_folder() / "sessions"))


def one_pass() -> PassReport:
    """Settle every agent session that has ended, then start each free seat whose queue is not empty."""
    report = PassReport()
    usage = current_usage()
    usage_is_paused = bool(usage["paused"])
    pause_sentence = factory_usage.pause_sentence(usage) if usage_is_paused else ""
    for seat_key in seat.SEAT_KEYS:
        metadata = seat_metadata(seat_key)
        in_flight = in_flight_for(metadata)
        if in_flight is not None:
            if settle(seat_key, in_flight, report):
                continue
            # Settling may have written down that the session took nothing.
            metadata = seat_metadata(seat_key)

        queue = queue_of(seat_key)
        if not queue:
            continue
        if nothing_changed_since_its_session_took_nothing(metadata, queue):
            continue
        if seat.read_seat(seat_key).is_held:
            report.lines.append(f"{seat_key}: has work, but the seat is held by an agent session. Nothing started.")
            continue
        if waits_for_the_owner_to_look(seat_key, metadata):
            if in_flight is None:
                # When a session was settled in this pass, its own line has already said this.
                report.lines.append(
                    f"{seat_key}: has work, but its last agent session left no handoff note, so it is skipped "
                    f"until you have looked. Then run `{COMMAND} looked {seat_key}`."
                )
            continue
        if usage_is_paused:
            report.lines.append(f"{seat_key}: has work, but {pause_sentence}")
            continue
        if metadata.get("factory_declined_queue"):
            forget_the_declined_queue(seat_key)
        start_session(seat_key, queue, report)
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
    # Imported here, not at the top: factory_settings_view imports this module (see its docstring).
    import factory_settings_view

    record(
        "run_started",
        "A run of the factory started.",
        version=factory_log.RUN_STARTED_ENTRY_VERSION,
        settings=factory_settings_view.settings_now(),
    )
    return (
        f"The factory is on. This run started at {started_at}.\n"
        "Once a minute it routes ready issues to seats and starts each free seat whose queue is not empty. "
        "A seat's agent session works its queue until it judges it should hand off, or is asked to.\n"
        f"Watch it with `tmux attach -t {LOOP_TMUX_SESSION}`, see what each seat is doing with `{COMMAND} status`, "
        f"and turn it off with `{COMMAND} stop`."
    )


def stop() -> str:
    """Ask the loop to end, and ask each agent session still running to hand off."""
    if not tmux_session_exists(LOOP_TMUX_SESSION):
        run_file().unlink(missing_ok=True)
        return "The factory is not running. Nothing to stop."
    stop_file().write_text(seat.now_in_utc() + "\n")
    record("run_stop_asked", "The owner asked the run to stop.")

    lines = ["The factory is stopping: its loop ends within a few seconds, and no new agent session will start."]
    still_running: list[str] = []
    for seat_key in seat.SEAT_KEYS:
        if not tmux_session_exists(tmux_session_name(seat_key)):
            continue
        still_running.append(tmux_session_name(seat_key))
        # The stop file is gone as soon as the loop ends, so the request is written where `next` reads it.
        in_flight = in_flight_for(seat_metadata(seat_key))
        if in_flight is not None and not in_flight.handoff_asked:
            set_seat_metadata(seat_key, {"factory_handoff_asked": ASKED_BECAUSE_THE_FACTORY_STOPPED})
    if still_running:
        lines.append(
            "These agent sessions are still running and have been asked to hand off. Each finishes the issue "
            "it has in hand, takes no other, and hands off, and the next run settles it: "
            + ", ".join(still_running)
            + "."
        )
        lines.append("To end one now, run `tmux kill-session -t <name>`.")
    return "\n".join(lines)


def looked(seat_key: str) -> str:
    """Record that the owner has looked at a seat the factory is not starting.

    That is a seat whose last agent session left no handoff note, or one whose last session took nothing
    from its queue.
    """
    seat.read_seat(seat_key)
    set_seat_metadata(seat_key, {"factory_looked_at": seat.now_in_utc(), "factory_loose_work": ""})
    forget_the_declined_queue(seat_key)
    record(
        "owner_looked", f"The owner looked at the {seat_key} seat, which the factory was not starting.", seat=seat_key
    )
    return f"Noted. The factory will start the {seat_key} seat again when it has work."


# --- Status --------------------------------------------------------------------


def status(snapshot: factory_snapshot.Snapshot | None = None) -> dict[str, object]:
    """What the factory is doing, in the shape `status --json` prints.

    It reads Beads once, in a snapshot, whatever the number of seats and issues (goodall-g6t.1). A view that
    has a snapshot already passes it in, so the screen draws from one moment.
    """
    if snapshot is None:
        snapshot = factory_snapshot.take()
    seats: list[dict[str, object]] = []
    for seat_key in seat.SEAT_KEYS:
        metadata = metadata_of(snapshot.seat_issue(seat_key) or {})
        queue_of_seat = queue_from(snapshot.ready, seat_key)
        seat_record = seat.seat_from_issue(seat_key, snapshot.seat_issue(seat_key))
        in_flight = in_flight_for(metadata)
        name = tmux_session_name(seat_key)

        state = FREE
        issues: list[dict[str, str]] = []
        handoff_asked = ""
        tmux_session = ""
        started_at = ""
        attempts = 0
        model = ""
        session = ""
        if in_flight is not None:
            started_at = in_flight.started_at
            session = in_flight.session
            model = model_of_session(metadata, in_flight.session)
            for issue_id in in_flight.taken:
                taken_issue = snapshot.issue(issue_id) or {}
                issues.append({"issue_id": issue_id, "issue_title": str(taken_issue.get("title") or "")})
                # The attempts on the issue taken last: the one the session is most likely still on.
                attempts = attempts_so_far(taken_issue)
            handoff_asked = in_flight.handoff_asked
            if tmux_session_exists(name):
                state = WORKING
                tmux_session = name
            else:
                state = TO_SETTLE
        elif seat_record.is_held:
            state = HELD
        elif waits_for_the_owner_to_look(seat_key, metadata, snapshot.comments_on_seat(seat_key)):
            state = SKIPPED
        elif nothing_changed_since_its_session_took_nothing(metadata, queue_of_seat):
            state = WAITING

        queue: list[dict[str, str]] = []
        for queued_issue in queue_of_seat:
            queue.append({"issue_id": str(queued_issue.get("id")), "issue_title": str(queued_issue.get("title") or "")})

        seats.append(
            {
                "seat": seat_key,
                "state": state,
                # The issue the session took last, which is the one it most likely has in hand. These two
                # keys are older than `issues` and are kept: the shape is a contract (AGENTS.md).
                "issue_id": issues[-1]["issue_id"] if issues else "",
                "issue_title": issues[-1]["issue_title"] if issues else "",
                "issues": issues,
                "handoff_asked": handoff_asked,
                "tmux_session": tmux_session,
                "queue_length": len(queue),
                # Open issues the seat's labeled work waits on, when none of it is ready (goodall-6u9u).
                "blocked_by": blockers_of_the_queue(seat_key, snapshot.issues, queue_of_seat),
                "queue": queue,
                "held_since": seat_record.held_since,
                "held_worktree": seat_record.held_worktree,
                "held_session": seat_record.held_session,
                "started_by_factory": in_flight is not None,
                "started_at": started_at,
                "attempts": attempts,
                # Whether the session running is a second try, started because the last one ended on an API
                # error and was not counted (goodall-1dw5).
                "retried_after_api_error": bool(in_flight and in_flight.restart_reason == API_ERROR_REASON)
                or metadata.get("factory_restart_reason") == API_ERROR_REASON,
                # What the session reports it runs. "" is not known: nothing reported yet, or the factory did
                # not start the session.
                "model": model,
                # The factory's session id, which names the file its output goes to (goodall-g6t.5).
                "session": session,
                # Worktrees where the last ended session left work not committed or not pushed (goodall-wl80).
                "loose_work": [path for path in metadata.get("factory_loose_work", "").split(",") if path],
            }
        )
    running = tmux_session_exists(LOOP_TMUX_SESSION)
    return {
        "running": running,
        "run_started_at": run_started_at() if running else "",
        "seats": seats,
        "usage": current_usage(),
    }


def how_long_since(utc_time: str) -> str:
    """ "3 hours 5 minutes" since a time in the seat command's format, or "" when it cannot be read."""
    try:
        then = calendar.timegm(time.strptime(utc_time, "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return ""
    minutes = max(0, int((time.time() - then) // 60))
    hours, minutes = divmod(minutes, 60)
    if hours == 0:
        return f"{minutes} minutes"
    return f"{hours} hours {minutes} minutes"


def issues_in_words(issues: list[dict[str, str]]) -> str:
    """The issues a session took, each by its id and title, or "no issue yet"."""
    names: list[str] = []
    for issue in issues:
        names.append(f"{issue['issue_id']} ({json.dumps(issue['issue_title'])})")
    if not names:
        return "no issue yet"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def status_in_words(current: dict[str, object]) -> str:
    lines: list[str] = []
    if current["running"]:
        lines.append(f"The factory is running. This run started at {current['run_started_at']}.")
    else:
        lines.append(f"The factory is not running. Turn it on with `{COMMAND} start`.")

    usage = current["usage"]
    assert isinstance(usage, dict)
    if usage["paused"]:
        lines.append(f"Starts are paused for usage. {factory_usage.pause_sentence(usage)}")
    elif usage["utilization"] is None:
        lines.append("There is no recent usage reading, so sessions start as usual.")
    else:
        lines.append(
            f"Weekly usage is at {factory_usage.percent(float(usage['utilization']))}, under the "
            f"{factory_usage.percent(float(usage['stop_at']))} stop."
        )

    seats = current["seats"]
    assert isinstance(seats, list)
    for one_seat in seats:
        key = one_seat["seat"]
        queue = f"{one_seat['queue_length']} in its queue"
        if one_seat["blocked_by"]:
            queue += f", all blocked by {', '.join(one_seat['blocked_by'])}"
        taken = issues_in_words(one_seat["issues"])
        if one_seat["state"] == WORKING:
            detail = f"working, and has taken {taken}. "
            if one_seat["handoff_asked"]:
                detail += "It has been asked to hand off. "
            detail += f"Model {one_seat['model'] or 'not known'}. "
            detail += f"Watch with `tmux attach -t {one_seat['tmux_session']}`"
        elif one_seat["state"] == TO_SETTLE:
            detail = f"its agent session has ended, having taken {taken}, and the next pass will settle it"
        elif one_seat["state"] == HELD:
            detail = "held by an agent session the factory did not start"
            if one_seat["held_since"]:
                detail += f", since {one_seat['held_since']}"
                elapsed = how_long_since(str(one_seat["held_since"]))
                if elapsed:
                    detail += f" (held for {elapsed})"
            detail += ", model not known"
        elif one_seat["state"] == SKIPPED:
            detail = (
                "skipped, because its last agent session left no handoff note. When you have looked, run "
                f"`{COMMAND} looked {key}`"
            )
        elif one_seat["state"] == WAITING:
            detail = (
                "waiting: its last agent session took nothing from this queue, and neither the queue nor "
                f"main has changed since. Its handoff note says why. To start it anyway, run `{COMMAND} looked {key}`"
            )
        else:
            detail = "free"
        if one_seat["retried_after_api_error"]:
            detail += (
                ". Its last agent session ended on an API error, so it is being tried again without counting an attempt"
            )
        loose_work = one_seat["loose_work"]
        assert isinstance(loose_work, list)
        if loose_work:
            detail += f". Its last session left work not committed or not pushed in {', '.join(loose_work)}"
        lines.append(f"- {key}: {detail}. {queue}.")
    return "\n".join(lines)
