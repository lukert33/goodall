"""Build goodall's sample export: a made-up eval, exported three ways (goodall-l0f).

What it is for. A researcher deciding whether goodall's exports suit their
work should be able to read one before installing anything. This script
writes a small eval in which nothing happened (one made-up person, two work
blocks, two Claude Code sessions and three notes), runs goodall's own
exports of it, and copies what they wrote into the folder it is given:

    <output folder>/scout            the plain Scout export
    <output folder>/scout-redacted   the same, with redaction policy version 0
    <output folder>/metadata         the metadata export: no text anyone wrote
    <output folder>/made-up-eval     the record repo and transcripts they were built from

docs/export/sample-export.md says what each one shows and what it cannot.

Who runs it. A person, by hand, from the repository's root:

    uv run --extra scout python docs/export/sample_export.py <output folder>

It exits 0 when all three exports were made, and 1 naming the step that
failed. tests/export/test_sample_export.py runs it and checks the result.

Design decisions a reader would otherwise reverse-engineer:

- Nothing real is read or written. The made-up eval lives in a temporary
  folder that is deleted at the end, and every goodall command runs with
  HOME, CLAUDE_CONFIG_DIR, CODEX_HOME, GOODALL_CONFIG_DIR and TMPDIR
  pointed into it, so a person's own records and settings are never in
  reach. Variables starting with GOODALL_, CLAUDE_, CODEX_, INSPECT_ and
  XDG_ are left out of each command's environment for the same reason.
- Everything is made up, and says so. Every name, account, project and
  prompt contains "example" or "made-up". The secrets-shaped text a
  redaction would catch is limited to an email address at example.com, a
  555 phone number, a home folder, a page address and a term on the term
  list: no key, however fake, is written, so no secret scanner can mistake
  the sample for a leak.
- Markers. Each prompt, reply, tool call and note begins with a marker
  (TEXT_MARKERS), and each item redaction replaces is listed in
  REDACTION_MARKERS, so the test can show that an export leaves out what
  it promises to leave out. RAW_IDS_AND_PATHS are the session ids, record
  ids and paths the metadata export replaces with its own.
- goodall is driven as a person drives it, by `python -m goodall export
  ...` through goodall's runner (AGENTS.md invariant 9). Only the made-up
  input is written by Python: the work block and note records with
  goodall's own record builders, so they have the shape goodall writes,
  and the transcripts by hand, in the shape Claude Code writes.
- The made-up eval is written here, not taken from the outreach demo's
  history (docs/outreach/demo_history.py): that history tells the demo's
  story and has no work blocks or notes, which an eval's exports show.
  Its shape follows the pretend eval in tests/export/test_export_scout.py.
- Times are fixed and TZ is UTC, so two runs differ only where an export
  stamps the moment it was built (`built_at`, `made_at`) and the versions
  of the Inspect packages installed. Nothing should compare the output
  byte for byte.
- The made-up session's folder (/Users/example-made-up-user/...) exists on
  no Mac, so the metadata export places its sessions in no project.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from goodall.capture import records
from goodall.core.runner import Command, RealRunner, Runner

# What each piece of made-up text begins with. The metadata export must hold none of them.
PROMPT_MARKER = "Made-up prompt:"
REPLY_MARKER = "Made-up reply:"
TOOL_MARKER = "made-up-tool-text"
NOTE_MARKER = "Made-up note:"
TEXT_MARKERS = [PROMPT_MARKER, REPLY_MARKER, TOOL_MARKER, NOTE_MARKER]

# Made-up items of the kinds redaction policy version 0 replaces (docs/export/redaction-rules.md).
MADE_UP_EMAIL = "example.person@example.com"
MADE_UP_PHONE = "202-555-0143"
MADE_UP_USER_NAME = "example-made-up-user"
MADE_UP_PAGE = "made-up-private-page"
MADE_UP_TERM = "Project Example Halibut"
REDACTION_MARKERS = [MADE_UP_EMAIL, MADE_UP_PHONE, MADE_UP_USER_NAME, MADE_UP_PAGE, MADE_UP_TERM]

CONTRIBUTOR = "example-person"
EVAL_NAME = "example-made-up-eval"
WORKING_FOLDER = f"/Users/{MADE_UP_USER_NAME}/code/example-made-up-app"
# The folder name Claude Code makes from the working folder's path.
PROJECT_FOLDER = WORKING_FOLDER.replace("/", "-")

# Claude session ids, in the form Claude Code writes them.
RESEARCH_SESSION = "0e0e0e0e-1111-4222-8333-444444444444"
ENGINEERING_SESSION = "0e0e0e0e-5555-4666-8777-888888888888"

MACHINE = records.MachineFacts(
    hostname="example-made-up-mac", macos_version="26.1", goodall_version="0.0.1", claude_code_version="2.1.326"
)

EVAL_CONFIG_TEXT = f"""\
schema_version = 2
name = "{EVAL_NAME}"
description = "A made-up eval for goodall's sample export. Nothing in it happened, and no person in it exists."
workstreams = ["engineering", "research"]

[[contributors]]
id = "{CONTRIBUTOR}"
display_name = "Example Person (made up)"

[[scope]]
repository = "github.com/example/example-made-up-app"
paths = ["**"]
"""

TERM_LIST_TEXT = f"# A made-up code name, to show the term list at work.\n{MADE_UP_TERM}\n"

# The text Claude Code puts in a tool result when the person refuses a tool call.
REJECTION_TEXT = (
    "The user doesn't want to proceed with this tool use. The tool use was rejected (eg. if it was a file edit, "
    "the new_string was NOT written to the file). STOP what you are doing and wait for the user to tell you how "
    "to proceed."
)


def moment(hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(2026, 11, 18, hour, minute, second, tzinfo=UTC)


def timestamp(hour: int, minute: int, second: int = 0) -> str:
    """A moment in the form Claude Code writes in its transcripts."""
    return moment(hour, minute, second).strftime("%Y-%m-%dT%H:%M:%S.000Z")


@dataclass
class MadeUpRecords:
    """The records of the made-up eval, built once so the test can name their ids."""

    research_block: records.WorkBlockRecord
    engineering_block: records.WorkBlockRecord
    notes: list[records.Note]

    def all(self) -> list[records.Record]:
        return [self.research_block, self.engineering_block, *self.notes]


def made_up_records() -> MadeUpRecords:
    research_block = records.build_work_block_record(
        CONTRIBUTOR,
        "research",
        started_at=moment(9, 30),
        machine=MACHINE,
        ended_at=moment(10, 30),
        end_state="clean",
        claude_session_ids=[RESEARCH_SESSION],
        suffix="0e0e000a",
    )
    engineering_block = records.build_work_block_record(
        CONTRIBUTOR,
        "engineering",
        started_at=moment(14, 0),
        machine=MACHINE,
        ended_at=moment(15, 0),
        end_state="clean",
        claude_session_ids=[ENGINEERING_SESSION],
        suffix="0e0e000b",
    )
    notes = [
        records.build_note(
            CONTRIBUTOR,
            moment(9, 50),
            moment(9, 52),
            f"{NOTE_MARKER} I chose the example design myself; the agent only listed options.",
            research_block.id,
            "0e0e000c",
        ),
        records.build_note(
            CONTRIBUTOR,
            moment(14, 40),
            moment(14, 41),
            f"{NOTE_MARKER} I wrote to {MADE_UP_EMAIL} about {MADE_UP_TERM} by hand.",
            engineering_block.id,
            "0e0e000d",
        ),
        records.build_note(
            CONTRIBUTOR,
            occurred_at=moment(17, 0),
            written_at=moment(17, 5),
            body=f"{NOTE_MARKER} I fixed the example build machine by hand, outside any work block.",
            suffix="0e0e000e",
        ),
    ]
    return MadeUpRecords(research_block, engineering_block, notes)


RECORDS = made_up_records()
RAW_IDS_AND_PATHS = [
    RESEARCH_SESSION,
    ENGINEERING_SESSION,
    *[record.id for record in RECORDS.all()],
    WORKING_FOLDER,
    PROJECT_FOLDER,
]


def entry(session_id: str, **fields: Any) -> dict[str, Any]:
    """One transcript entry with the fields every Claude Code entry carries."""
    base: dict[str, Any] = {
        "sessionId": session_id,
        "isSidechain": False,
        "cwd": WORKING_FOLDER,
        "version": "2.1.326",
        "gitBranch": "main",
        "userType": "external",
        # Claude Code in a terminal (docs/capture/source-applications.md).
        "entrypoint": "cli",
    }
    base.update(fields)
    return base


def prompt(session_id: str, uuid: str, parent: str | None, at: str, text: str) -> dict[str, Any]:
    return entry(
        session_id,
        type="user",
        uuid=uuid,
        parentUuid=parent,
        timestamp=at,
        origin={"kind": "human"},
        permissionMode="default",
        message={"role": "user", "content": text},
    )


def assistant(
    session_id: str, uuid: str, parent: str, at: str, message_id: str, content: list[dict[str, Any]]
) -> dict[str, Any]:
    stop_reason = "end_turn"
    for block in content:
        if block["type"] == "tool_use":
            stop_reason = "tool_use"
    return entry(
        session_id,
        type="assistant",
        uuid=uuid,
        parentUuid=parent,
        timestamp=at,
        message={
            "id": message_id,
            "type": "message",
            "role": "assistant",
            "model": "example-made-up-model",
            "content": content,
            "stop_reason": stop_reason,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        },
    )


def approved_result(session_id: str, uuid: str, parent: str, at: str, tool_use_id: str, output: str) -> dict[str, Any]:
    """The person approved the tool call, once, and it ran."""
    return entry(
        session_id,
        type="user",
        uuid=uuid,
        parentUuid=parent,
        timestamp=at,
        permissionDecision={"decision": "accept", "source": "user_temporary", "grantScope": "once"},
        toolUseResult={"stdout": output, "stderr": "", "interrupted": False},
        message={"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use_id, "content": output}]},
    )


def rejected_result(session_id: str, uuid: str, parent: str, at: str, tool_use_id: str) -> dict[str, Any]:
    """The person refused the tool call."""
    return entry(
        session_id,
        type="user",
        uuid=uuid,
        parentUuid=parent,
        timestamp=at,
        toolUseResult="User rejected tool use",
        message={
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": tool_use_id, "content": REJECTION_TEXT, "is_error": True}
            ],
        },
    )


def bash(tool_use_id: str, command: str) -> dict[str, Any]:
    return {"type": "tool_use", "id": tool_use_id, "name": "Bash", "input": {"command": command}}


def said(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def research_session_entries() -> list[dict[str, Any]]:
    """The person asks for an example build, approves it, and refuses a deletion."""
    session = RESEARCH_SESSION
    return [
        prompt(
            session, "r-1", None, timestamp(9, 31), f"{PROMPT_MARKER} build the example app and tell me what broke."
        ),
        assistant(
            session,
            "r-2",
            "r-1",
            timestamp(9, 31, 5),
            "msg_example_1",
            [said(f"{REPLY_MARKER} running the example build."), bash("toolu_example_1", f"echo {TOOL_MARKER} build")],
        ),
        approved_result(
            session, "r-3", "r-2", timestamp(9, 31, 9), "toolu_example_1", f"{TOOL_MARKER}: build finished"
        ),
        assistant(
            session,
            "r-4",
            "r-3",
            timestamp(9, 32),
            "msg_example_2",
            [bash("toolu_example_2", f"rm -f {TOOL_MARKER}-old-build")],
        ),
        rejected_result(session, "r-5", "r-4", timestamp(9, 32, 4), "toolu_example_2"),
        assistant(
            session,
            "r-6",
            "r-5",
            timestamp(9, 32, 10),
            "msg_example_3",
            [said(f"{REPLY_MARKER} stopped, and kept the old build as asked.")],
        ),
    ]


def engineering_session_entries() -> list[dict[str, Any]]:
    """The person asks for release notes, giving the made-up items redaction replaces."""
    session = ENGINEERING_SESSION
    request = (
        f"{PROMPT_MARKER} draft release notes for {MADE_UP_TERM}. Questions go to {MADE_UP_EMAIL} "
        f"or {MADE_UP_PHONE}; the plan is at https://example.com/{MADE_UP_PAGE}?draft=1 and the notes go in "
        f"{WORKING_FOLDER}/RELEASE-NOTES.md."
    )
    return [
        prompt(session, "e-1", None, timestamp(14, 5), request),
        assistant(
            session,
            "e-2",
            "e-1",
            timestamp(14, 5, 8),
            "msg_example_4",
            [said(f"{REPLY_MARKER} reading the change list."), bash("toolu_example_3", f"echo {TOOL_MARKER} changes")],
        ),
        approved_result(
            session, "e-3", "e-2", timestamp(14, 5, 12), "toolu_example_3", f"{TOOL_MARKER}: three example changes"
        ),
        assistant(
            session,
            "e-4",
            "e-3",
            timestamp(14, 6),
            "msg_example_5",
            [said(f"{REPLY_MARKER} here is a draft for {MADE_UP_TERM}, with {MADE_UP_EMAIL} as the contact.")],
        ),
    ]


def write_jsonl(path: Path, entries: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for one_entry in entries:
        lines.append(json.dumps(one_entry) + "\n")
    path.write_text("".join(lines))


@dataclass
class MadeUpEval:
    home: Path
    config_folder: Path
    record_repo: Path
    log_directory: Path


def write_made_up_eval(home: Path) -> MadeUpEval:
    """Local settings, a record repo and a log directory, as goodall onboard and capture leave them."""
    made_up_eval = MadeUpEval(
        home=home,
        config_folder=home / "goodall-config",
        record_repo=home / "evals" / f"{EVAL_NAME}-records",
        log_directory=home / "eval-logs" / EVAL_NAME,
    )
    for folder in [made_up_eval.config_folder, made_up_eval.record_repo, made_up_eval.log_directory]:
        folder.mkdir(parents=True)
    (made_up_eval.config_folder / "local-settings.toml").write_text(
        "schema_version = 1\n"
        f'contributor = "{CONTRIBUTOR}"\n'
        'main_workstream = "research"\n'
        f'record_repo = "~/evals/{EVAL_NAME}-records"\n'
        f'log_directory = "{made_up_eval.log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    (made_up_eval.record_repo / "eval.toml").write_text(EVAL_CONFIG_TEXT)
    (made_up_eval.record_repo / "redaction-terms.txt").write_text(TERM_LIST_TEXT)
    for record in RECORDS.all():
        path = made_up_eval.record_repo / records.relative_path_for(record)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(records.render_record(record))
    # Where transcript sync copies Claude Code's transcripts.
    transcripts = made_up_eval.log_directory / "transcripts" / PROJECT_FOLDER
    write_jsonl(transcripts / f"{RESEARCH_SESSION}.jsonl", research_session_entries())
    write_jsonl(transcripts / f"{ENGINEERING_SESSION}.jsonl", engineering_session_entries())
    return made_up_eval


@dataclass
class Export:
    name: str  # the folder it is copied to in the output folder
    arguments: list[str]  # after `goodall`
    written_to: str  # where goodall writes it, inside the log directory


EXPORTS = [
    Export("scout", ["export", "scout"], "exports/scout"),
    Export("scout-redacted", ["export", "scout", "--redact"], "exports/scout-redacted"),
    Export("metadata", ["export", "metadata"], "exports/metadata"),
]

# Left out of every goodall command's environment, so nothing of this Mac's own settings steers it.
REMOVED_ENVIRONMENT_PREFIXES = ["GOODALL_", "CLAUDE_", "CODEX_", "INSPECT_", "XDG_"]


def run_export(runner: Runner, export: Export, made_up_eval: MadeUpEval) -> str | None:
    """Run one export the way a person would. Returns what went wrong, or None."""
    home = made_up_eval.home
    command = Command(
        [sys.executable, "-m", "goodall", *export.arguments],
        extra_environment={
            "HOME": str(home),
            "CLAUDE_CONFIG_DIR": str(home / ".claude"),
            "CODEX_HOME": str(home / ".codex"),
            "GOODALL_CONFIG_DIR": str(made_up_eval.config_folder),
            "TMPDIR": str(home / "tmp"),
            "TZ": "UTC",
        },
        removed_environment_prefixes=REMOVED_ENVIRONMENT_PREFIXES,
        working_directory=home,
        timeout_seconds=300,
    )
    result = runner.run(command)
    if result.succeeded:
        return None
    output = result.standard_output + result.standard_error
    last_lines = "\n".join(output.strip().splitlines()[-10:])
    if result.exit_code is None:
        return f"`goodall {' '.join(export.arguments)}` did not finish ({result.outcome}):\n{last_lines}"
    return f"`goodall {' '.join(export.arguments)}` exited {result.exit_code}:\n{last_lines}"


def build_sample(output_folder: Path, runner: Runner) -> list[str]:
    """Write the made-up eval, export it three ways, and copy the results. Returns what went wrong."""
    with tempfile.TemporaryDirectory(prefix="goodall-sample-export-") as temporary:
        home = Path(temporary).resolve()
        (home / "tmp").mkdir()
        made_up_eval = write_made_up_eval(home)
        problems: list[str] = []
        for export in EXPORTS:
            print(f"Running goodall {' '.join(export.arguments)}")
            problem = run_export(runner, export, made_up_eval)
            if problem is not None:
                problems.append(problem)
                continue
            shutil.copytree(made_up_eval.log_directory / export.written_to, output_folder / export.name)
        copied_eval = output_folder / "made-up-eval"
        shutil.copytree(made_up_eval.record_repo, copied_eval / "record-repo")
        shutil.copytree(made_up_eval.log_directory / "transcripts", copied_eval / "log-directory" / "transcripts")
    return problems


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print("Usage: uv run --extra scout python docs/export/sample_export.py <output folder>")
        return 1
    output_folder = Path(arguments[0]).expanduser().resolve()
    if output_folder.exists() and any(output_folder.iterdir()):
        print(f"{output_folder} already holds files. Give a new or empty folder, or delete this one first.")
        return 1
    output_folder.mkdir(parents=True, exist_ok=True)
    problems = build_sample(output_folder, RealRunner())
    if problems:
        for problem in problems:
            print("FAILED  " + problem.replace("\n", "\n        "))
        print(f"\n{len(problems)} of {len(EXPORTS)} exports failed; the others are in {output_folder}.")
        return 1
    print(f"\nThe sample export of a made-up eval is in {output_folder}. docs/export/sample-export.md describes it.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
