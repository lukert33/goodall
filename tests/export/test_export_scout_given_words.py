"""Outside-in tests: a Scout export puts a note in place of words given to an agent (ADR 0048, goodall-4ev6.11.7).

Each test starts from the pretend eval of tests/export/test_export_scout.py,
records that a session's words were given to an agent the way the insights
command does (goodall.export.sessions_given), runs `goodall export scout`
the way a person would, and opens the database with Inspect Scout to look
for the session's words and the note. The raw copies must be left exactly
as they were (invariant 2).

These tests need the optional `scout` extra and skip cleanly without it.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from test_export_scout import (
    PROJECT_FOLDER,
    WORKING_SESSION,
    PretendEval,
    entry,
    events_of_type,
    needs_scout,
    pretend_eval,
    read_transcripts,
    run_goodall,
    write_jsonl,
)

from goodall.core import exit_codes
from goodall.export.scout_additions import EXPORT_RULES_VERSION
from goodall.export.sessions_given import record_sessions_given, sessions_given_file

# Imported so pytest finds the fixture; named here so the import is used.
PRETEND_EVAL_FIXTURE = pretend_eval

# The working session's words were given just after its first tool call
# finished (09:31:09) and before the agent's last reply (09:32:10).
GIVEN_AT = datetime(2026, 11, 16, 9, 31, 30, tzinfo=UTC)
NOTE = "[Left out: these words were given to an agent on November 16, 2026 at the person's request.]"

# A session that was continued: its transcript starts with copies of its
# parent's lines, each still naming the parent's session.
PARENT_SESSION = "44444444-5555-4666-8777-888888888888"
CONTINUED_SESSION = "55555555-6666-4777-8888-999999999999"


def everything_in_the_database(database: Path) -> str:
    """Every transcript in the database as Scout reads it, and every file Scout wrote, as one text."""
    everything = ""
    for transcript in read_transcripts(database).values():
        everything += transcript.model_dump_json()
    for written in database.rglob("*"):
        if written.is_file():
            everything += written.read_bytes().decode("utf-8", errors="replace")
    return everything


def raw_copies(log_directory: Path) -> dict[Path, bytes]:
    found = {}
    for path in sorted((log_directory / "transcripts").rglob("*")):
        if path.is_file():
            found[path] = path.read_bytes()
    return found


def human_action_texts(transcript: Any) -> list[str]:
    texts = []
    for info in events_of_type(transcript, "info"):
        if info.source == "goodall.human_action" and "text" in info.data:
            texts.append(info.data["text"])
    return texts


@needs_scout
def test_a_given_sessions_prompt_and_reply_are_replaced_by_the_note_and_what_came_after_is_kept(
    pretend_eval: PretendEval,
) -> None:
    record_sessions_given(pretend_eval.log_directory, [("claude", WORKING_SESSION)], GIVEN_AT)
    raw_before = raw_copies(pretend_eval.log_directory)

    run = run_goodall(["export", "scout", "--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    everything = everything_in_the_database(pretend_eval.default_database)
    # Given before the handover: the person's prompt and the agent's reply.
    assert "Build the example." not in everything
    assert "Running the example build." not in everything
    assert NOTE in everything
    # Never given: what a tool gave back, and the tool call itself.
    assert "Example build finished." in everything
    assert "make example" in everything
    # Written after the handover, so never given.
    assert "Stopped as asked." in everything
    working = read_transcripts(pretend_eval.default_database)[WORKING_SESSION]
    assert working.metadata["goodall_given_words_noted"] == 2
    assert working.metadata["goodall_export_rules_version"] == EXPORT_RULES_VERSION
    assert json.loads(run.standard_output)["rules_versions"]["export"] == EXPORT_RULES_VERSION
    # Invariant 2: the raw copies are left exactly as they were.
    assert raw_copies(pretend_eval.log_directory) == raw_before


@needs_scout
def test_the_human_action_event_of_a_given_prompt_holds_the_note_not_the_prompt(pretend_eval: PretendEval) -> None:
    record_sessions_given(pretend_eval.log_directory, [("claude", WORKING_SESSION)], GIVEN_AT)

    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    working = read_transcripts(pretend_eval.default_database)[WORKING_SESSION]
    assert human_action_texts(working) == [NOTE]


@needs_scout
def test_a_session_not_given_is_exported_as_before(pretend_eval: PretendEval) -> None:
    record_sessions_given(pretend_eval.log_directory, [("claude", PARENT_SESSION)], GIVEN_AT)

    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    working = read_transcripts(pretend_eval.default_database)[WORKING_SESSION]
    assert human_action_texts(working) == ["Build the example."]
    assert working.metadata["goodall_given_words_noted"] == 0
    assert NOTE not in everything_in_the_database(pretend_eval.default_database)


@needs_scout
def test_a_parents_lines_copied_into_a_continued_session_are_noted_and_its_own_are_kept(
    pretend_eval: PretendEval,
) -> None:
    continued_entries = [
        entry(
            PARENT_SESSION,
            type="user",
            uuid="p-1",
            parentUuid=None,
            timestamp="2026-11-16T09:00:00.000Z",
            message={"role": "user", "content": "Plan the made-up parent task."},
        ),
        entry(
            PARENT_SESSION,
            type="assistant",
            uuid="p-2",
            parentUuid="p-1",
            timestamp="2026-11-16T09:00:05.000Z",
            message={
                "id": "msg_p",
                "type": "message",
                "role": "assistant",
                "model": "example-model",
                "content": [{"type": "text", "text": "Made-up parent plan."}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        ),
        entry(
            CONTINUED_SESSION,
            type="user",
            uuid="c-3",
            parentUuid="p-2",
            timestamp="2026-11-16T09:40:00.000Z",
            origin={"kind": "human"},
            message={"role": "user", "content": "Carry on with the made-up task."},
        ),
        entry(
            CONTINUED_SESSION,
            type="assistant",
            uuid="c-4",
            parentUuid="c-3",
            timestamp="2026-11-16T09:40:05.000Z",
            message={
                "id": "msg_c",
                "type": "message",
                "role": "assistant",
                "model": "example-model",
                "content": [{"type": "text", "text": "Carrying on."}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        ),
    ]
    write_jsonl(
        pretend_eval.log_directory / "transcripts" / PROJECT_FOLDER / f"{CONTINUED_SESSION}.jsonl", continued_entries
    )
    # Only the parent was given, and its own transcript was never copied.
    record_sessions_given(pretend_eval.log_directory, [("claude", PARENT_SESSION)], GIVEN_AT)

    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    everything = everything_in_the_database(pretend_eval.default_database)
    assert "Plan the made-up parent task." not in everything
    assert "Made-up parent plan." not in everything
    assert NOTE in everything
    assert "Carry on with the made-up task." in everything
    assert "Carrying on." in everything


@needs_scout
@pytest.mark.parametrize(
    ("record_line", "what_to_do"),
    [
        (json.dumps({"version": 99, "app_family": "claude", "session_id": WORKING_SESSION}), "Update goodall"),
        ("not a line goodall wrote", "report it to whoever looks after goodall"),
    ],
)
@pytest.mark.parametrize("redact", [False, True])
def test_a_record_of_sessions_given_that_cannot_be_read_stops_the_export_and_writes_nothing(
    pretend_eval: PretendEval, record_line: str, what_to_do: str, redact: bool
) -> None:
    record_file = sessions_given_file(pretend_eval.log_directory)
    record_file.parent.mkdir(parents=True)
    record_file.write_text(record_line + "\n", encoding="utf-8")
    arguments = ["export", "scout"]
    if redact:
        arguments.append("--redact")

    run = run_goodall(arguments)

    assert run.exit_code == exit_codes.ERROR
    assert not (pretend_eval.log_directory / "exports").exists()
    message = " ".join((run.standard_output + run.standard_error).split())
    assert "Nothing was exported" in message
    assert f"Line 1 of {record_file}" in message
    assert what_to_do in message


@needs_scout
def test_a_redacted_export_carries_the_note_whole_even_when_a_term_is_one_of_its_words(
    pretend_eval: PretendEval,
) -> None:
    record_sessions_given(pretend_eval.log_directory, [("claude", WORKING_SESSION)], GIVEN_AT)
    (pretend_eval.record_repo / "redaction-terms.txt").write_text("agent\nNovember\n", encoding="utf-8")

    run = run_goodall(["export", "scout", "--redact"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    redacted = pretend_eval.log_directory / "exports" / "scout-redacted"
    everything = everything_in_the_database(redacted)
    assert "Build the example." not in everything
    assert NOTE in everything
    working = read_transcripts(redacted)[WORKING_SESSION]
    assert human_action_texts(working) == [NOTE]


# A session in which the person ran a slash command with arguments.
COMMAND_SESSION = "66666666-7777-4888-8999-aaaaaaaaaaaa"


def write_command_session(pretend_eval: PretendEval) -> None:
    """A slash command with arguments, the prompt Claude Code expanded it into, and a reply.

    Claude Code writes the expansion as a line of its own, marked `isMeta`,
    whose parent is the command's line, and repeats the arguments in it.
    Scout's importer passes over the command's line but imports the expansion.
    """
    command_text = (
        "<command-message>review is running…</command-message>\n"
        "<command-name>/review</command-name>\n"
        "<command-args>the made-up login page</command-args>"
    )
    expansion_text = "Made-up review instructions.\n\nARGUMENTS: the made-up login page"
    command_entries = [
        entry(
            COMMAND_SESSION,
            type="user",
            uuid="r-1",
            parentUuid=None,
            timestamp="2026-11-16T09:20:00.000Z",
            origin={"kind": "human"},
            message={"role": "user", "content": command_text},
        ),
        entry(
            COMMAND_SESSION,
            type="user",
            uuid="r-2",
            parentUuid="r-1",
            timestamp="2026-11-16T09:20:00.100Z",
            isMeta=True,
            message={"role": "user", "content": [{"type": "text", "text": expansion_text}]},
        ),
        entry(
            COMMAND_SESSION,
            type="assistant",
            uuid="r-3",
            parentUuid="r-2",
            timestamp="2026-11-16T09:20:05.000Z",
            message={
                "id": "msg_r",
                "type": "message",
                "role": "assistant",
                "model": "example-model",
                "content": [{"type": "text", "text": "A made-up review."}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        ),
    ]
    write_jsonl(
        pretend_eval.log_directory / "transcripts" / PROJECT_FOLDER / f"{COMMAND_SESSION}.jsonl", command_entries
    )


@needs_scout
@pytest.mark.parametrize("redact", [False, True])
def test_a_given_slash_commands_arguments_are_noted_in_the_prompt_claude_code_expanded_it_into(
    pretend_eval: PretendEval, redact: bool
) -> None:
    write_command_session(pretend_eval)
    record_sessions_given(pretend_eval.log_directory, [("claude", COMMAND_SESSION)], GIVEN_AT)
    arguments = ["export", "scout"]
    database = pretend_eval.default_database
    if redact:
        arguments.append("--redact")
        database = pretend_eval.log_directory / "exports" / "scout-redacted"

    run = run_goodall(arguments)

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    everything = everything_in_the_database(database)
    assert "made-up login page" not in everything
    assert "A made-up review." not in everything
    # The expansion's own text was never given.
    assert "Made-up review instructions." in everything
    assert f"ARGUMENTS: {NOTE}" in everything
    command = read_transcripts(database)[COMMAND_SESSION]
    # The arguments, their copy in the expansion, and the reply.
    assert command.metadata["goodall_given_words_noted"] == 3


@needs_scout
def test_a_copied_transcript_that_cannot_be_read_stops_the_export_and_says_what_to_do(
    pretend_eval: PretendEval,
) -> None:
    write_command_session(pretend_eval)
    record_sessions_given(pretend_eval.log_directory, [("claude", COMMAND_SESSION)], GIVEN_AT)
    unreadable = pretend_eval.log_directory / "transcripts" / PROJECT_FOLDER / f"{COMMAND_SESSION}.jsonl"
    unreadable.chmod(0)
    try:
        run = run_goodall(["export", "scout"])
    finally:
        unreadable.chmod(0o644)

    assert run.exit_code == exit_codes.ERROR
    assert not (pretend_eval.log_directory / "exports").exists()
    message = " ".join((run.standard_output + run.standard_error).split())
    assert "Nothing was exported" in message
    assert str(unreadable) in message
    assert "make sure this macOS user account can read it" in message


def every_file_exported(log_directory: Path) -> str:
    """Every file under the log directory's `exports/`, as one text, so words in any of them are found."""
    everything = ""
    for written in sorted((log_directory / "exports").rglob("*")):
        if written.is_file():
            everything += written.read_bytes().decode("utf-8", errors="replace")
    return everything


@needs_scout
def test_a_given_prompt_kept_in_last_prompt_and_queue_operation_lines_never_reaches_either_export(
    pretend_eval: PretendEval,
) -> None:
    # Claude Code also keeps a prompt's words in two lines the note does
    # not touch: `queue-operation` (a prompt as it is queued) and
    # `last-prompt` (the session's last prompt). Neither leaves the Mac
    # today, because Scout's importer reads only user, assistant and system
    # lines and the export folder holds only the database. This test fails
    # if either of those stops being true (goodall-egqs).
    record_sessions_given(pretend_eval.log_directory, [("claude", WORKING_SESSION)], GIVEN_AT)
    working_path = pretend_eval.log_directory / "transcripts" / PROJECT_FOLDER / f"{WORKING_SESSION}.jsonl"
    bookkeeping_lines = [
        {
            "type": "queue-operation",
            "operation": "enqueue",
            "timestamp": "2026-11-16T09:31:20.000Z",
            "sessionId": WORKING_SESSION,
            "content": "A made-up queued prompt about the example.",
        },
        {"type": "last-prompt", "lastPrompt": "A made-up last prompt about the example.", "sessionId": WORKING_SESSION},
    ]
    with working_path.open("a", encoding="utf-8") as transcript:
        for line in bookkeeping_lines:
            transcript.write(json.dumps(line) + "\n")
    raw_before = raw_copies(pretend_eval.log_directory)

    plain_run = run_goodall(["export", "scout"])
    redacted_run = run_goodall(["export", "scout", "--redact"])

    assert plain_run.exit_code == exit_codes.SUCCESS, plain_run.standard_error
    assert redacted_run.exit_code == exit_codes.SUCCESS, redacted_run.standard_error
    exports = pretend_eval.log_directory / "exports"
    everything = every_file_exported(pretend_eval.log_directory)
    everything += everything_in_the_database(exports / "scout")
    everything += everything_in_the_database(exports / "scout-redacted")
    assert "A made-up queued prompt about the example." not in everything
    assert "A made-up last prompt about the example." not in everything
    # The check can see words: what came after the handover is there.
    assert "Stopped as asked." in everything
    assert raw_copies(pretend_eval.log_directory) == raw_before
