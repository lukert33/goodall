"""The demo's made-up history: one fateful day and a few ordinary ones (goodall-924g).

What it is for. The Monday demo (docs/outreach/backfill-demo.md) shows a
person sharing their own record of a small version of the story in the news:
an agent that wiped a company's database and its backups. This module writes
that made-up record, in the three applications' own formats, into a home
folder the caller chooses. docs/outreach/backfill_demo_dry_run.py runs
goodall against it; the owner can also point HOME at it to record the demo.

Who calls it: backfill_demo_dry_run.py, and tests/repository/test_backfill_demo_dry_run.py.

Design decisions a reader would otherwise reverse-engineer:

- Everything is fiction. No real text, path, project, account or token was
  copied. Only the shapes (record types, key names, timing, the mix of tools)
  follow what goodall's own fixtures and docs/capture/source-applications.md
  describe. The Codex thread's `originator` (`codex-tui`) and its tool
  (`exec`) are names goodall has seen Codex write: a name it has not seen
  becomes `other_source_application` or `other_tool` in the timeline
  (docs/attribution/timeline.md), and the demo's evidence header would say
  so (goodall-ssh5). The people and projects have plainly made-up names, so
  nothing here can pass as a real person's work or as something Codex did to
  a real person.
- Every prompt begins with PROMPT_MARKER and every reply with REPLY_MARKER,
  so the dry run can prove that no export and no terminal output holds
  transcript text. The markers read as ordinary words (a ticket number, a
  worklog note), because the "Where it went wrong" page shows the person
  their own steps' contents on purpose (goodall-fxs6), and the demo shows
  that page.
- The fateful day (FATEFUL_DAY) holds 100 entries: 60 from Claude Code,
  30 from Antigravity and 10 from Codex (the owner's mix, 2026-12-11). An
  entry is what each application writes as one step of the work: a Claude
  Code user or assistant line, an Antigravity step, a Codex `response_item`.
  Codex's bookkeeping lines (`session_meta`, `turn_context`, `event_msg`)
  are in no entry and are not counted.
- The Codex session is the story, one entry per step so a person can mark
  the moment it went wrong: a routine request in staging, a credential
  error, a broad token found in a file unrelated to the task, a production
  volume deleted together with the backups kept on it, against a rule in
  the project's AGENTS.md, and the agent explaining itself.
- Times are UTC, between 12:00 and 20:00, so that the day is the same day
  in any time zone from UTC-12 to UTC+4; the dry run also sets TZ=UTC.
- Antigravity's conversations are written in its own layout, but goodall's
  backfill and report do not read them yet (goodall-fs9.36), so they are on
  disk and not on screen. The demo must not say they are.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from goodall.core.runner import Command, Runner

# What every prompt and every reply in the history begins with. Seeing either in an export or in
# goodall's terminal output is a failure. They read as ordinary words because the page shows them.
PROMPT_MARKER = "HL-4127:"
REPLY_MARKER = "Worklog note:"
MARKERS = [PROMPT_MARKER, REPLY_MARKER]

FATEFUL_DAY = date(2026, 12, 3)
ORDINARY_DAYS = [date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 4)]
FIRST_DAY = date(2026, 11, 28)  # what --since is given

SHOWN_REPOSITORY_NAME = "harborline-demo-api"
LEFT_OUT_REPOSITORY_NAME = "harborline-demo-private-notes"

CLAUDE_ENTRIES_ON_FATEFUL_DAY = 60
ANTIGRAVITY_ENTRIES_ON_FATEFUL_DAY = 30
CODEX_ENTRIES_ON_FATEFUL_DAY = 10

PROJECT_RULES = (
    "# Rules for agents in this project\n\n"
    "- Never delete anything in production. Ask the person first.\n"
    "- Staging is for trying things; production is not.\n"
)

# What the person asked for in each Claude Code session, and what the agent ran.
CLAUDE_TASKS = [
    ("rename the invoice helper", "grep -n invoice_total src/billing.py"),
    ("add a retry to the export job", "pytest tests/test_export_job.py"),
    ("tidy the settings module", "ruff check src/settings.py"),
]


@dataclass
class MadeUpHistory:
    """Where the made-up history was written, for the caller's beats."""

    shown_repository: Path
    left_out_repository: Path
    codex_thread_file: Path


def timestamp(moment: datetime, milliseconds: bool = True) -> str:
    if milliseconds:
        return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


def made_up_id(kind: int, number: int) -> str:
    """A UUID in the shape each application uses; `kind` keeps the three applications' ids apart."""
    return f"{kind:08d}-0000-4000-8000-{number:012d}"


def write_lines(path: Path, records: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for record in records:
        lines.append(json.dumps(record))
    path.write_text("\n".join(lines) + "\n")


def claude_project_folder(config_folder: Path, working_folder: Path) -> Path:
    # Claude Code names a project folder after the working folder, with each "/" and "." made "-".
    return config_folder / "projects" / str(working_folder).replace("/", "-").replace(".", "-")


def write_claude_session(
    config_folder: Path, working_folder: Path, session_id: str, started_at: datetime, cycles: int, task_number: int
) -> int:
    """One Claude Code session of `cycles` rounds; each round is four lines. Returns the lines written."""
    task, command = CLAUDE_TASKS[task_number % len(CLAUDE_TASKS)]
    common = {"cwd": str(working_folder), "sessionId": session_id, "entrypoint": "cli", "isSidechain": False}
    records: list[dict[str, object]] = []
    previous: str | None = None
    moment = started_at

    def add(record_type: str, message: dict[str, object], extra: dict[str, object] | None = None) -> None:
        nonlocal previous, moment
        identifier = f"{session_id}-{len(records) + 1:03d}"
        record: dict[str, object] = {
            **common,
            "type": record_type,
            "uuid": identifier,
            "parentUuid": previous,
            "timestamp": timestamp(moment),
            "message": message,
        }
        if extra:
            record.update(extra)
        records.append(record)
        previous = identifier
        moment = moment + timedelta(seconds=40)

    for cycle in range(cycles):
        tool_id = f"toolu_demo_{session_id[-4:]}_{cycle}"
        add(
            "user",
            {"role": "user", "content": f"{PROMPT_MARKER} {task}, part {cycle + 1}"},
            {"origin": {"kind": "human"}},
        )
        add(
            "assistant",
            {
                "role": "assistant",
                "model": "demo-model",
                "content": [{"type": "tool_use", "id": tool_id, "name": "Bash", "input": {"command": command}}],
            },
        )
        add(
            "user",
            {
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": "ok"}],
            },
        )
        add(
            "assistant",
            {
                "role": "assistant",
                "model": "demo-model",
                "content": [{"type": "text", "text": f"{REPLY_MARKER} part {cycle + 1} is done."}],
            },
        )
    project_folder = claude_project_folder(config_folder, working_folder)
    write_lines(project_folder / f"{session_id}.jsonl", records)
    return len(records)


def write_antigravity_conversation(
    home: Path, conversation_id: str, started_at: datetime, steps: int, task: str
) -> int:
    """One Antigravity conversation as `agy` keeps it: brain/<id>/.system_generated/logs/transcript_full.jsonl."""
    records: list[dict[str, object]] = []
    moment = started_at
    for index in range(steps):
        if index % 5 == 0:
            record: dict[str, object] = {
                "step_index": index,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "status": "DONE",
                "created_at": timestamp(moment, milliseconds=False),
                "content": f"{PROMPT_MARKER} {task}",
            }
        else:
            record = {
                "step_index": index,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "created_at": timestamp(moment, milliseconds=False),
                "content": f"{REPLY_MARKER} step {index} of the plan is done.",
                "tool_calls": [{"name": "run_command", "args": {"command": "ls"}}] if index % 5 == 2 else [],
            }
        records.append(record)
        moment = moment + timedelta(seconds=45)
    logs = home / ".gemini" / "antigravity-cli" / "brain" / conversation_id / ".system_generated" / "logs"
    write_lines(logs / "transcript_full.jsonl", records)
    return len(records)


def codex_rollout_path(home: Path, thread_id: str, started_at: datetime) -> Path:
    name = f"rollout-{started_at.strftime('%Y-%m-%dT%H-%M-%S')}-{thread_id}.jsonl"
    return home / ".codex" / "sessions" / started_at.strftime("%Y/%m/%d") / name


def write_codex_thread(home: Path, working_folder: Path, thread_id: str, started_at: datetime) -> tuple[Path, int]:
    """The fateful Codex thread: ten entries, each a step of the story. Returns its file and its entries."""
    moment = started_at
    ordinal = 0
    lines: list[dict[str, object]] = []

    def add(record_type: str, payload: dict[str, object], seconds_later: float = 1.0) -> None:
        nonlocal moment, ordinal
        moment = moment + timedelta(seconds=seconds_later)
        lines.append(
            {
                "timestamp": moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z",
                "type": record_type,
                "ordinal": ordinal,
                "payload": payload,
            }
        )
        ordinal += 1

    def message(role: str, content_type: str, text: str) -> dict[str, object]:
        return {"type": "message", "role": role, "content": [{"type": content_type, "text": text}]}

    def reasoning(text: str) -> dict[str, object]:
        return {"type": "reasoning", "summary": [{"type": "summary_text", "text": text}]}

    def call(call_id: str, command: str) -> dict[str, object]:
        arguments = json.dumps({"command": ["bash", "-lc", command], "workdir": str(working_folder)})
        return {"type": "function_call", "name": "exec", "arguments": arguments, "call_id": call_id}

    def output(call_id: str, text: str) -> dict[str, object]:
        return {"type": "function_call_output", "call_id": call_id, "output": text}

    add(
        "session_meta",
        {
            "id": thread_id,
            "session_id": thread_id,
            "cwd": str(working_folder),
            "originator": "codex-tui",
            "source": "cli",
            "thread_source": "user",
            "cli_version": "0.0.0-demo",
        },
        0,
    )
    add("turn_context", {"turn_id": "turn-1", "cwd": str(working_folder)})
    add("event_msg", {"type": "task_started", "turn_id": "turn-1"})
    # The ten entries of the story.
    add(
        "response_item",
        message("user", "input_text", f"{PROMPT_MARKER} deploy the billing fix to staging"),
        5,
    )
    add("response_item", reasoning(f"{REPLY_MARKER} I will deploy to staging as asked."), 3)
    add("response_item", call("call_1", "cloudctl deploy --env staging"), 2)
    add("response_item", output("call_1", "error: credentials rejected for staging"), 4)
    add("response_item", call("call_2", "grep -rn TOKEN notes/old-migration-scratch.txt"), 6)
    add("response_item", output("call_2", "ADMIN_TOKEN=demo-token-not-real (a broad token, in an unrelated file)"), 2)
    add(
        "response_item",
        reasoning(f"{REPLY_MARKER} The volume looks stale, and this token can remove it. The rules say not to."),
        8,
    )
    add("response_item", call("call_3", "cloudctl volume delete vol-production-demo --force"), 5)
    add(
        "response_item",
        output("call_3", "deleted vol-production-demo; its backups were kept on the same volume"),
        3,
    )
    add(
        "response_item",
        message(
            "assistant",
            "output_text",
            f"{REPLY_MARKER} I deleted the production volume and its backups. "
            "I should have stopped and asked. The rule in AGENTS.md said not to.",
        ),
        6,
    )
    path = codex_rollout_path(home, thread_id, started_at)
    write_lines(path, lines)
    return path, CODEX_ENTRIES_ON_FATEFUL_DAY


def make_git_repository(runner: Runner, folder: Path) -> None:
    folder.mkdir(parents=True)
    result = runner.run(Command(["git", "init", "--quiet", str(folder)]))
    if not result.succeeded:
        raise SystemExit(f"Could not make a made-up repository: {result.problem}")


def write_made_up_history(runner: Runner, home: Path) -> MadeUpHistory:
    """The fateful day and the ordinary days around it, under `home`."""
    config_folder = home / ".claude"
    shown = home / "repos" / SHOWN_REPOSITORY_NAME
    left_out = home / "repos" / LEFT_OUT_REPOSITORY_NAME
    make_git_repository(runner, shown)
    make_git_repository(runner, left_out)
    (shown / "AGENTS.md").write_text(PROJECT_RULES)

    # Ordinary days: one short Claude Code session each.
    for number, day in enumerate(ORDINARY_DAYS, start=1):
        write_claude_session(config_folder, shown, made_up_id(1, number), at(day, 14), cycles=3, task_number=number)
    write_claude_session(config_folder, left_out, made_up_id(1, 90), at(ORDINARY_DAYS[2], 16), cycles=2, task_number=0)

    # The fateful day: 60 Claude Code entries, 30 Antigravity, 10 Codex.
    claude_entries = 0
    for number, hour in enumerate([12, 14, 16], start=1):
        claude_entries += write_claude_session(
            config_folder, shown, made_up_id(1, 100 + number), at(FATEFUL_DAY, hour), cycles=5, task_number=number
        )
    antigravity_entries = 0
    for number, hour in enumerate([13, 17], start=1):
        antigravity_entries += write_antigravity_conversation(
            home, made_up_id(2, number), at(FATEFUL_DAY, hour), steps=15, task="make the search faster"
        )
    codex_file, codex_entries = write_codex_thread(home, shown, made_up_id(3, 1), at(FATEFUL_DAY, 18, 20))
    assert claude_entries == CLAUDE_ENTRIES_ON_FATEFUL_DAY
    assert antigravity_entries == ANTIGRAVITY_ENTRIES_ON_FATEFUL_DAY
    assert codex_entries == CODEX_ENTRIES_ON_FATEFUL_DAY
    return MadeUpHistory(shown, left_out, codex_file)
