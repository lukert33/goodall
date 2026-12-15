"""A made-up account for the activity page: a week of work blocks with gaps, in either account mode (goodall-8wwm).

What it is for. `goodall activity` shows one summary of what an account
recorded. This module writes a small made-up record for it to read, laid out
as goodall itself leaves one behind: work block records, notes and a marked
mistake in a record repo; copies of Claude Code and Codex sessions and of
ActivityWatch's data in a log directory; and local settings naming both.
The tests of the page read it, and so do the screenshots in the page's pull
request, so nothing real is ever on screen.

Who calls it: tests/surfaces/test_activity_page.py and its neighbors, and a
person who wants to see the page without an eval of their own:

    uv run python docs/outreach/demo_activity.py /tmp/made-up-home mixed

which writes the account under that folder and prints the environment to
run `goodall activity` in.

Design decisions a reader would otherwise reverse-engineer:

- Everything is fiction: the person, the projects, the prompts, the window
  titles. Only the shapes follow what goodall's fixtures and
  docs/capture/source-applications.md describe.
- The record is sparse on purpose, like a real first week: five work blocks
  on three days (FIRST_DAY, two days later, and six days later), so the
  page is seen with empty days between busy ones.
- Times are UTC, between 12:00 and 20:00, so each day is the same day in
  any time zone from UTC-12 to UTC+4.
- In mixed account mode the same work blocks are there, and the account
  also holds agent sessions outside them (OUTSIDE_SESSION_COUNT Claude Code
  sessions, a Codex thread and an Antigravity conversation), in the
  applications' own folders under the home folder. Goodall records none of
  those; the page counts them as everything else.
- The sessions a work block recorded are also in Claude Code's and Codex's
  own folders under the home folder, as they are on a real Mac: goodall
  copied them from there. So the page must not count them twice.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from goodall.capture import records
from goodall.core.runner import Command, RealRunner, Runner

CONTRIBUTOR = "ada-lovelace"
EVAL_NAME = "garden-pilot"
WORKSTREAMS = ["planning", "writing"]
FIRST_DAY = date(2026, 12, 5)
SECOND_DAY = date(2026, 12, 7)
THIRD_DAY = date(2026, 12, 11)
DEVICE_ID = "8d3f2c1e-4b5a-4c6d-9e7f-0a1b2c3d4e5f"
HOSTNAME = "example-mac"
WINDOW_BUCKET_ID = f"aw-watcher-window_{HOSTNAME}"
AFK_BUCKET_ID = f"aw-watcher-afk_{HOSTNAME}"

PLANNER = "garden-planner"
CATALOG = "seed-catalog"
OUTSIDE_PROJECTS = ["household-budget", "recipe-site"]
OUTSIDE_SESSION_COUNT = 4

NOTE_TEXT = "Chose weekly watering because the beds are small."
SECOND_NOTE_TEXT = "The frost dates come from the county table, not from the agent."
MISTAKE_TEXT = "The agent moved the planting dates a month early without asking."

# What was asked in each work block, and the made-up window titles ActivityWatch saw during it.
PLANNING_PROMPTS = [
    "Add a watering schedule to the garden planner, one row for each bed.",
    "Make the schedule skip weeks with more than an inch of rain.",
    "Write a test for a bed with no plants in it.",
]
WRITING_PROMPTS = [
    "Draft the seed catalog's page on tomatoes from my notes.",
    "Shorten the paragraph on staking and keep the table.",
]
WINDOWS = [
    ("Claude", "Garden planner: watering schedule", 0.34),
    ("Terminal", "garden-planner: pytest", 0.18),
    ("Safari", "Last frost dates by county", 0.16),
    ("Notes", "Beds and what is in them", 0.1),
    ("Preview", "bed-layout.pdf", 0.06),
]


@dataclass
class MadeUpAccount:
    """Where the made-up account was written, and the environment goodall must run in to read it."""

    home: Path
    record_repo: Path
    log_directory: Path
    work_block_ids: list[str] = field(default_factory=list)
    recorded_session_ids: list[str] = field(default_factory=list)

    def environment(self) -> dict[str, str]:
        return {
            "HOME": str(self.home),
            "GOODALL_CONFIG_DIR": str(self.home / ".config" / "goodall"),
            "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
        }


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


def made_up_id(kind: int, number: int) -> str:
    """A UUID in the shape each application uses; `kind` keeps the applications' ids apart."""
    return f"{kind:08d}-0000-4000-8000-{number:012d}"


def stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def write_lines(path: Path, lines: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))


def git(runner: Runner, folder: Path, *arguments: str) -> None:
    # A fixed moment, because the work blocks page shows when a record was committed: with the real one, every
    # rebuild of the design library changed that screen.
    committed_at = f"{THIRD_DAY.isoformat()}T18:00:00+00:00"
    result = runner.run(
        Command(
            ["git", "-C", str(folder), *arguments],
            removed_environment_prefixes=["GIT_"],
            extra_environment={"GIT_AUTHOR_DATE": committed_at, "GIT_COMMITTER_DATE": committed_at},
        )
    )
    if not result.succeeded:
        raise SystemExit(f"git failed in the made-up account: {result.problem}")


def claude_session_lines(
    working_folder: Path, session_id: str, started_at: datetime, prompts: list[str]
) -> list[dict[str, object]]:
    """A Claude Code session: for each prompt, the prompt, two tool calls with their results, and a reply."""
    shared = {"sessionId": session_id, "entrypoint": "claude-desktop", "cwd": str(working_folder), "version": "2.1.274"}
    lines: list[dict[str, object]] = []
    moment = started_at

    def add(line: dict[str, object]) -> None:
        nonlocal moment
        lines.append({**shared, **line, "uuid": f"{session_id}-{len(lines) + 1:03d}", "timestamp": stamp(moment)})
        moment = moment + timedelta(seconds=50)

    def assistant(block: dict[str, object]) -> dict[str, object]:
        return {"type": "assistant", "message": {"role": "assistant", "model": "example-model", "content": [block]}}

    def result(tool_use_id: str) -> dict[str, object]:
        block = {"type": "tool_result", "tool_use_id": tool_use_id, "content": "ok"}
        return {"type": "user", "message": {"role": "user", "content": [block]}}

    for number, prompt in enumerate(prompts):
        add({"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": prompt}})
        for tool_number, tool in enumerate(["Read", "Bash"]):
            tool_use_id = f"toolu_{session_id[-4:]}_{number}_{tool_number}"
            add(assistant({"type": "tool_use", "id": tool_use_id, "name": tool, "input": {}}))
            add(result(tool_use_id))
        add(assistant({"type": "text", "text": f"Done. I changed {working_folder.name} as you asked."}))
    return lines


def codex_thread_lines(
    working_folder: Path, thread_id: str, started_at: datetime, prompt: str
) -> list[dict[str, object]]:
    """A short Codex thread: its bookkeeping lines, then a prompt, one command and a reply."""
    lines: list[dict[str, object]] = []
    moment = started_at

    def add(record_type: str, payload: dict[str, object]) -> None:
        nonlocal moment
        lines.append({"timestamp": stamp(moment), "type": record_type, "ordinal": len(lines), "payload": payload})
        moment = moment + timedelta(seconds=30)

    add(
        "session_meta",
        {
            "id": thread_id,
            "session_id": thread_id,
            "cwd": str(working_folder),
            "originator": "codex-tui",
            "source": "cli",
            "thread_source": "user",
            "cli_version": "0.0.0-example",
        },
    )
    add("turn_context", {"turn_id": "turn-1", "cwd": str(working_folder)})
    add("response_item", {"type": "message", "role": "user", "content": [{"type": "input_text", "text": prompt}]})
    arguments = json.dumps({"command": ["bash", "-lc", "ls"], "workdir": str(working_folder)})
    add("response_item", {"type": "function_call", "name": "exec", "arguments": arguments, "call_id": "call_1"})
    add("response_item", {"type": "function_call_output", "call_id": "call_1", "output": "ok"})
    add(
        "response_item",
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Checked. It is done."}]},
    )
    return lines


def codex_rollout_path(codex_folder: Path, thread_id: str, started_at: datetime) -> Path:
    name = f"rollout-{started_at.strftime('%Y-%m-%dT%H-%M-%S')}-{thread_id}.jsonl"
    return codex_folder / "sessions" / started_at.strftime("%Y/%m/%d") / name


def claude_project_folder(projects_folder: Path, working_folder: Path) -> Path:
    # Claude Code names a project folder after the working folder, with each "/" and "." made "-".
    return projects_folder / str(working_folder).replace("/", "-").replace(".", "-")


def activitywatch_events(started_at: datetime, minutes: int, number: int) -> dict[str, list[dict[str, object]]]:
    """What ActivityWatch saw in work block `number`: the WINDOWS in turn, and a quarter of an hour away in the middle.

    An event's id is its own in its bucket, as ActivityWatch numbers them, so each work block's ids start afresh
    from a hundred times its number.
    """
    first_id = number * 100
    seconds = minutes * 60
    window_events: list[dict[str, object]] = []
    moment = started_at
    for place, (application, title, share) in enumerate(WINDOWS):
        length = round(seconds * share)
        for half in range(2):
            window_events.append(
                {
                    "id": first_id + place * 2 + half,
                    "timestamp": moment.isoformat(),
                    "duration": length / 2,
                    "data": {"app": application, "title": title if half == 0 else f"{title} ({number})"},
                }
            )
            moment = moment + timedelta(seconds=length / 2)
    window_events.append(
        {
            "id": first_id + 99,
            "timestamp": moment.isoformat(),
            "duration": (started_at + timedelta(seconds=seconds) - moment).total_seconds(),
            "data": {"app": "Claude", "title": "Garden planner: review"},
        }
    )
    away_at = started_at + timedelta(seconds=seconds * 0.5)
    afk_events: list[dict[str, object]] = [
        {"id": first_id, "timestamp": started_at.isoformat(), "duration": seconds * 0.5, "data": {"status": "not-afk"}},
        {"id": first_id + 1, "timestamp": away_at.isoformat(), "duration": 900, "data": {"status": "afk"}},
    ]
    return {WINDOW_BUCKET_ID: window_events, AFK_BUCKET_ID: afk_events}


def write_activitywatch_copy(
    log_directory: Path, taken_at: datetime, events: dict[str, list[dict[str, object]]]
) -> None:
    """One copy of ActivityWatch's data, as goodall.capture.activitywatch_copies leaves it when a work block ends."""
    copy_folder = log_directory / "activitywatch" / taken_at.strftime("%Y%m%dT%H%M%SZ")
    (copy_folder / "events").mkdir(parents=True)
    (copy_folder / "info.json").write_text(json.dumps({"hostname": HOSTNAME, "device_id": DEVICE_ID}))
    buckets = {
        WINDOW_BUCKET_ID: {"id": WINDOW_BUCKET_ID, "type": "currentwindow", "hostname": HOSTNAME},
        AFK_BUCKET_ID: {"id": AFK_BUCKET_ID, "type": "afkstatus", "hostname": HOSTNAME},
    }
    (copy_folder / "buckets.json").write_text(json.dumps(buckets))
    for bucket_id, bucket_events in events.items():
        (copy_folder / "events" / f"{quote(bucket_id, safe='')}.json").write_text(json.dumps(bucket_events))


def write_made_up_account(
    runner: Runner, home: Path, account_mode: str = "dedicated", activitywatch: bool = True
) -> MadeUpAccount:
    """Write the account under `home` and return where it is. `account_mode` is `dedicated` or `mixed`."""
    record_repo = home / "evals" / "garden-pilot-records"
    log_directory = home / "evals" / "garden-pilot-logs"
    config_folder = home / ".config" / "goodall"
    projects_folder = home / ".claude" / "projects"
    for folder in [record_repo, log_directory, config_folder, projects_folder]:
        folder.mkdir(parents=True)
    repositories = {}
    for name in [PLANNER, CATALOG, *OUTSIDE_PROJECTS]:
        repositories[name] = home / "repos" / name
        repositories[name].mkdir(parents=True)
        git(runner, repositories[name], "init", "--quiet")

    workstream_list = ", ".join(f'"{name}"' for name in WORKSTREAMS)
    (record_repo / "eval.toml").write_text(
        "schema_version = 2\n"
        f'name = "{EVAL_NAME}"\n'
        'description = "A made-up eval."\n'
        f"workstreams = [{workstream_list}]\n"
        f"activitywatch = {'true' if activitywatch else 'false'}\n\n"
        "[[contributors]]\n"
        f'id = "{CONTRIBUTOR}"\n'
        'display_name = "Ada Lovelace"\n\n'
        "[[scope]]\n"
        'repository = "github.com/example-org/garden-planner"\n'
        'paths = ["**"]\n'
    )
    settings_text = (
        "schema_version = 1\n"
        f'contributor = "{CONTRIBUTOR}"\n'
        f'main_workstream = "{WORKSTREAMS[0]}"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    if account_mode == "mixed":
        settings_text += 'account_mode = "mixed"\n'
    elif activitywatch:
        settings_text += f'activitywatch_port = 5610\nactivitywatch_device_id = "{DEVICE_ID}"\n'
    (config_folder / "local-settings.toml").write_text(settings_text)

    account = MadeUpAccount(home, record_repo, log_directory)
    # Each work block: the day, when it started, how long, its workstream, its project, and what else it holds.
    plan = [
        (FIRST_DAY, 12, 10, 90, "planning", PLANNER, PLANNING_PROMPTS, "note", False),
        (FIRST_DAY, 15, 0, 80, "writing", CATALOG, WRITING_PROMPTS, None, True),
        (SECOND_DAY, 12, 30, 135, "planning", PLANNER, PLANNING_PROMPTS[1:], "mistake", False),
        (SECOND_DAY, 16, 0, 50, "planning", PLANNER, PLANNING_PROMPTS[:1], None, False),
        (THIRD_DAY, 13, 0, 150, "writing", CATALOG, WRITING_PROMPTS, "second note", True),
    ]
    machine = records.MachineFacts("example-mac", "26.1", "0.0.1", None)
    for number, (day, hour, minute, minutes, workstream, project, prompts, extra, with_codex) in enumerate(plan, 1):
        started_at = at(day, hour, minute)
        ended_at = started_at + timedelta(minutes=minutes)
        work_block = records.build_work_block_record(
            CONTRIBUTOR,
            workstream,
            started_at,
            machine,
            ended_at=ended_at,
            end_state="clean",
            suffix=f"{number:08x}",
            account_mode=account_mode,
        )
        write_record(record_repo, work_block)
        account.work_block_ids.append(work_block.id)

        session_id = made_up_id(1, number)
        account.recorded_session_ids.append(session_id)
        working_folder = repositories[project]
        lines = claude_session_lines(working_folder, session_id, started_at + timedelta(minutes=4), prompts)
        project_name = claude_project_folder(Path("transcripts"), working_folder).name
        write_lines(log_directory / "transcripts" / project_name / f"{session_id}.jsonl", lines)
        # The application's own copy, which is where goodall copied the session from.
        write_lines(projects_folder / project_name / f"{session_id}.jsonl", lines)
        if with_codex:
            thread_at = started_at + timedelta(minutes=40)
            thread_lines = codex_thread_lines(working_folder, made_up_id(3, number), thread_at, "List what changed.")
            write_lines(codex_rollout_path(log_directory / "codex", made_up_id(3, number), thread_at), thread_lines)
            write_lines(codex_rollout_path(home / ".codex", made_up_id(3, number), thread_at), thread_lines)
        if activitywatch:
            write_activitywatch_copy(log_directory, ended_at, activitywatch_events(started_at, minutes, number))
        if extra in ("note", "second note"):
            text = NOTE_TEXT if extra == "note" else SECOND_NOTE_TEXT
            noted_at = started_at + timedelta(minutes=20)
            write_record(
                record_repo,
                records.build_note(CONTRIBUTOR, noted_at, noted_at, text, work_block.id, suffix=f"{number:08x}"),
            )
        if extra == "mistake":
            marked_at = started_at + timedelta(minutes=35)
            mistake = records.build_mistake(CONTRIBUTOR, marked_at, MISTAKE_TEXT, work_block.id, suffix=f"{number:08x}")
            write_record(record_repo, mistake)
            noted_at = started_at + timedelta(minutes=50)
            write_record(
                record_repo,
                records.build_note(
                    CONTRIBUTOR, noted_at, noted_at, SECOND_NOTE_TEXT, work_block.id, suffix=f"{number + 16:08x}"
                ),
            )

    if account_mode == "mixed":
        write_sessions_outside_work_blocks(home, projects_folder, repositories)

    git(runner, record_repo, "init", "--quiet", "--initial-branch=main")
    git(runner, record_repo, "config", "user.name", "Ada Lovelace")
    git(runner, record_repo, "config", "user.email", "ada.lovelace@example.org")
    git(runner, record_repo, "add", "--all")
    git(runner, record_repo, "commit", "--quiet", "-m", "A made-up record")
    return account


def write_record(record_repo: Path, record: records.Record) -> None:
    record_file = record_repo / records.relative_path_for(record)
    record_file.parent.mkdir(exist_ok=True)
    record_file.write_text(records.render_record(record))


def write_sessions_outside_work_blocks(home: Path, projects_folder: Path, repositories: dict[str, Path]) -> None:
    """What the person did with agents outside any work block, which goodall does not record."""
    days = [FIRST_DAY + timedelta(days=1), SECOND_DAY + timedelta(days=1), SECOND_DAY + timedelta(days=2), THIRD_DAY]
    for number in range(OUTSIDE_SESSION_COUNT):
        working_folder = repositories[OUTSIDE_PROJECTS[number % len(OUTSIDE_PROJECTS)]]
        session_id = made_up_id(1, 50 + number)
        lines = claude_session_lines(working_folder, session_id, at(days[number], 18), ["Tidy this folder up."])
        write_lines(claude_project_folder(projects_folder, working_folder) / f"{session_id}.jsonl", lines)
    thread_at = at(days[1], 19)
    thread_lines = codex_thread_lines(repositories[OUTSIDE_PROJECTS[0]], made_up_id(3, 50), thread_at, "Sum the rows.")
    write_lines(codex_rollout_path(home / ".codex", made_up_id(3, 50), thread_at), thread_lines)
    steps: list[dict[str, object]] = []
    for index in range(6):
        steps.append(
            {
                "step_index": index,
                "source": "USER_EXPLICIT" if index == 0 else "MODEL",
                "type": "USER_INPUT" if index == 0 else "PLANNER_RESPONSE",
                "status": "DONE",
                "created_at": (at(days[2], 17) + timedelta(seconds=45 * index)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "content": "Find a recipe for four." if index == 0 else f"Step {index}.",
            }
        )
    logs = home / ".gemini" / "antigravity-cli" / "brain" / made_up_id(2, 1) / ".system_generated" / "logs"
    write_lines(logs / "transcript_full.jsonl", steps)


def main(arguments: list[str]) -> int:
    if len(arguments) != 2 or arguments[1] not in ("dedicated", "mixed"):
        sys.stderr.write("usage: demo_activity.py <new home folder> dedicated|mixed\n")
        return 2
    home = Path(arguments[0]).resolve()
    if home.exists():
        sys.stderr.write(f"{home} is already there; give a folder that does not exist yet.\n")
        return 1
    account = write_made_up_account(RealRunner(), home, arguments[1])
    sys.stdout.write("The made-up account is written. Run goodall in it with:\n")
    words = " ".join(f"{name}={value}" for name, value in account.environment().items())
    sys.stdout.write(f"  env {words} TZ=UTC goodall activity\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
