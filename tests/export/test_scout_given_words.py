"""Unit tests for goodall.export.scout_given_words: which lines of a copied transcript get the note, and how.

These need no Inspect package. Each transcript is a few made-up Claude Code
lines written into a pretend `<log directory>/transcripts`; a real
transcript holds a person's private prompts and is never copied into a test.
"""

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from goodall.export.scout_given_words import NOTE_PATTERN, note_for, noted_transcripts
from goodall.export.sessions_given import SessionGiven

SESSION = "11111111-2222-4333-8444-555555555555"
OTHER_SESSION = "22222222-3333-4444-8555-666666666666"
FIRST_AT = datetime(2026, 12, 14, 9, 0, 0, tzinfo=UTC)
NOTE_ON_DECEMBER_14 = "[Left out: these words were given to an agent on December 14, 2026 at the person's request.]"
NOTE_ON_DECEMBER_15 = "[Left out: these words were given to an agent on December 15, 2026 at the person's request.]"


def at(seconds: int) -> str:
    return (FIRST_AT + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def user(uuid: str, seconds: int, content: object, session_id: str = SESSION, **more: object) -> dict[str, Any]:
    line: dict[str, Any] = {
        "type": "user",
        "uuid": uuid,
        "sessionId": session_id,
        "timestamp": at(seconds),
        "origin": {"kind": "human"},
        "message": {"role": "user", "content": content},
    }
    line.update(more)
    return line


def assistant(
    uuid: str, seconds: int, content: list[dict[str, Any]], session_id: str = SESSION, **more: object
) -> dict[str, Any]:
    line: dict[str, Any] = {
        "type": "assistant",
        "uuid": uuid,
        "sessionId": session_id,
        "timestamp": at(seconds),
        "message": {"role": "assistant", "model": "example-model", "content": content},
    }
    line.update(more)
    return line


def tool_result(uuid: str, seconds: int, text: str) -> dict[str, Any]:
    line = user(uuid, seconds, [{"type": "tool_result", "tool_use_id": "toolu_1", "content": text}])
    del line["origin"]
    return line


def write_transcript(transcripts_folder: Path, lines: list[dict[str, Any]], name: str = SESSION) -> Path:
    transcript = transcripts_folder / "-work-example" / f"{name}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    text = ""
    for line in lines:
        text += json.dumps(line) + "\n"
    transcript.write_text(text, encoding="utf-8")
    return transcript


def a_working_session() -> list[dict[str, Any]]:
    """A prompt, a reply with reasoning and a tool call, the tool's result, and a later reply."""
    return [
        user("u-1", 0, "<system-reminder>Made-up harness text.</system-reminder>\nA made-up prompt."),
        assistant(
            "a-2",
            5,
            [
                {"type": "thinking", "thinking": "Made-up reasoning.", "signature": "x"},
                {"type": "text", "text": "A made-up reply."},
                {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "make example"}},
            ],
        ),
        tool_result("u-3", 9, "Made-up tool output."),
        assistant("a-4", 3600, [{"type": "text", "text": "A made-up later reply."}]),
    ]


def given(session_id: str, *moments: datetime) -> list[SessionGiven]:
    sessions = []
    for moment in moments:
        sessions.append(SessionGiven("claude", session_id, moment))
    return sessions


def line_record(noted_line: bytes) -> dict[str, Any]:
    record: dict[str, Any] = json.loads(noted_line)
    return record


def test_the_note_names_the_day_the_words_were_given_in_utc() -> None:
    # 01:00 on December 15 five hours east of UTC is still December 14 in UTC.
    east_of_utc = timezone(timedelta(hours=5))

    assert note_for(datetime(2026, 12, 15, 1, 0, tzinfo=east_of_utc)) == NOTE_ON_DECEMBER_14
    assert NOTE_PATTERN.fullmatch(NOTE_ON_DECEMBER_14) is not None
    assert NOTE_PATTERN.fullmatch("[Left out: these words were given to an agent on Someday at noon.]") is None


def test_a_given_sessions_prompt_and_reply_get_the_note_and_the_rest_of_their_lines_is_kept(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    transcript = write_transcript(transcripts_folder, a_working_session())
    raw_before = transcript.read_bytes()

    noted = noted_transcripts(transcripts_folder, given(SESSION, FIRST_AT + timedelta(seconds=30)))

    lines = noted[transcript]
    assert sorted(lines.lines) == [1, 2]
    assert line_record(lines.lines[1])["message"]["content"] == NOTE_ON_DECEMBER_14
    reply_blocks = line_record(lines.lines[2])["message"]["content"]
    assert reply_blocks[0]["thinking"] == "Made-up reasoning."
    assert reply_blocks[1]["text"] == NOTE_ON_DECEMBER_14
    assert reply_blocks[2]["input"] == {"command": "make example"}
    # The tool's result was never given, and the later reply came after the handover.
    assert lines.noted_blocks == 2
    assert lines.noted_prompts == {1: NOTE_ON_DECEMBER_14}
    assert transcript.read_bytes() == raw_before


def test_a_line_gets_the_date_of_the_first_time_it_was_given_after_it_was_written(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    transcript = write_transcript(transcripts_folder, a_working_session())
    first_time = FIRST_AT + timedelta(seconds=30)
    second_time = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)

    noted = noted_transcripts(transcripts_folder, given(SESSION, second_time, first_time))

    lines = noted[transcript]
    assert sorted(lines.lines) == [1, 2, 4]
    assert line_record(lines.lines[1])["message"]["content"] == NOTE_ON_DECEMBER_14
    assert line_record(lines.lines[4])["message"]["content"][0]["text"] == NOTE_ON_DECEMBER_15


def test_a_session_given_before_it_was_written_and_other_apps_sessions_note_nothing(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    write_transcript(transcripts_folder, a_working_session())
    sessions = [
        SessionGiven("claude", SESSION, FIRST_AT - timedelta(days=1)),
        SessionGiven("codex", SESSION, FIRST_AT + timedelta(days=1)),
        SessionGiven("claude", OTHER_SESSION, FIRST_AT + timedelta(days=1)),
    ]

    assert noted_transcripts(transcripts_folder, sessions) == {}


def test_a_parents_lines_copied_into_a_continued_session_are_noted_and_its_own_lines_kept(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    lines = [
        user("p-1", 0, "A made-up parent prompt.", session_id=OTHER_SESSION),
        assistant("p-2", 5, [{"type": "text", "text": "A made-up parent reply."}], session_id=OTHER_SESSION),
        user("c-3", 60, "A made-up prompt of the child's own."),
        assistant("c-4", 65, [{"type": "text", "text": "A made-up child reply."}]),
    ]
    transcript = write_transcript(transcripts_folder, lines)

    noted = noted_transcripts(transcripts_folder, given(OTHER_SESSION, FIRST_AT + timedelta(days=1)))

    assert sorted(noted[transcript].lines) == [1, 2]
    # A copied prompt is not one of this transcript's human actions.
    assert noted[transcript].noted_prompts == {}


def test_a_subagents_lines_and_files_are_never_noted(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    sidechain = assistant("s-5", 20, [{"type": "text", "text": "A made-up subagent reply."}], isSidechain=True)
    transcript = write_transcript(transcripts_folder, [*a_working_session(), sidechain])
    subagent = transcripts_folder / "-work-example" / SESSION / "subagents" / "agent-1.jsonl"
    subagent.parent.mkdir(parents=True)
    subagent.write_text(json.dumps(sidechain) + "\n", encoding="utf-8")

    noted = noted_transcripts(transcripts_folder, given(SESSION, FIRST_AT + timedelta(days=1)))

    assert sorted(noted) == [transcript]
    assert 5 not in noted[transcript].lines


def test_a_renamed_transcript_is_matched_by_its_file_name_too(tmp_path: Path) -> None:
    # No line names the session the file is named for, as session words
    # then reads the whole file under the file's name.
    transcripts_folder = tmp_path / "transcripts"
    transcript = write_transcript(
        transcripts_folder, [user("u-1", 0, "A made-up prompt.", session_id=OTHER_SESSION)], name="renamed-session"
    )

    noted = noted_transcripts(transcripts_folder, given("renamed-session", FIRST_AT + timedelta(days=1)))

    assert sorted(noted[transcript].lines) == [1]


def test_a_queued_prompt_and_a_slash_commands_arguments_get_the_note_and_the_commands_name_is_kept(
    tmp_path: Path,
) -> None:
    transcripts_folder = tmp_path / "transcripts"
    queued = {
        "type": "attachment",
        "uuid": "q-1",
        "sessionId": SESSION,
        "timestamp": at(0),
        "attachment": {
            "type": "queued_command",
            "commandMode": "prompt",
            "origin": {"kind": "human"},
            "prompt": "A made-up queued prompt.",
        },
    }
    review = (
        "<command-message>review is running…</command-message>\n"
        "<command-name>/review</command-name>\n"
        "<command-args>the made-up login page</command-args>"
    )
    transcript = write_transcript(transcripts_folder, [queued, user("u-2", 5, review)])

    noted = noted_transcripts(transcripts_folder, given(SESSION, FIRST_AT + timedelta(hours=1)))

    lines = noted[transcript]
    assert line_record(lines.lines[1])["attachment"]["prompt"] == NOTE_ON_DECEMBER_14
    command = line_record(lines.lines[2])["message"]["content"]
    assert "<command-name>/review</command-name>" in command
    assert f"<command-args>{NOTE_ON_DECEMBER_14}</command-args>" in command
    assert "login page" not in command
    assert lines.noted_blocks == 2
    assert lines.noted_prompts == {1: NOTE_ON_DECEMBER_14, 2: NOTE_ON_DECEMBER_14}


def test_a_prompt_in_blocks_has_each_block_with_words_noted_and_a_block_of_harness_text_kept(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    blocks = [
        {"type": "text", "text": "<ide_selection>Made-up file contents.</ide_selection>"},
        {"type": "text", "text": "A made-up prompt in a block."},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}},
    ]
    transcript = write_transcript(transcripts_folder, [user("u-1", 0, blocks)])

    noted = noted_transcripts(transcripts_folder, given(SESSION, FIRST_AT + timedelta(hours=1)))

    content = line_record(noted[transcript].lines[1])["message"]["content"]
    assert content[0] == blocks[0]
    assert content[1] == {"type": "text", "text": NOTE_ON_DECEMBER_14}
    assert content[2] == blocks[2]
    assert noted[transcript].noted_blocks == 1


def a_slash_command_and_its_expansion(arguments: str) -> list[dict[str, Any]]:
    """A slash command with arguments, the prompt Claude Code expanded it into, and a reply.

    Claude Code writes the expansion as a line of its own, marked `isMeta`,
    whose parent is the command's line, and repeats the arguments in it.
    """
    review = (
        "<command-message>review is running…</command-message>\n"
        "<command-name>/review</command-name>\n"
        f"<command-args>{arguments}</command-args>"
    )
    expansion_text = f"Made-up review instructions. Review {arguments} now.\n\nARGUMENTS: {arguments}"
    expansion = user("u-2", 1, [{"type": "text", "text": expansion_text}], parentUuid="u-1", isMeta=True)
    del expansion["origin"]
    return [
        user("u-1", 0, review, parentUuid=None),
        expansion,
        assistant("a-3", 5, [{"type": "text", "text": "A made-up review."}], parentUuid="u-2"),
    ]


def test_a_slash_commands_expansion_has_its_copy_of_the_arguments_noted_and_the_skills_own_text_kept(
    tmp_path: Path,
) -> None:
    transcripts_folder = tmp_path / "transcripts"
    transcript = write_transcript(transcripts_folder, a_slash_command_and_its_expansion("the made-up login page"))

    noted = noted_transcripts(transcripts_folder, given(SESSION, FIRST_AT + timedelta(hours=1)))

    lines = noted[transcript]
    assert sorted(lines.lines) == [1, 2, 3]
    expansion = line_record(lines.lines[2])["message"]["content"][0]["text"]
    assert expansion == (
        f"Made-up review instructions. Review {NOTE_ON_DECEMBER_14} now.\n\nARGUMENTS: {NOTE_ON_DECEMBER_14}"
    )
    # The arguments, two copies of them in the expansion, and the reply.
    assert lines.noted_blocks == 4
    # The expansion is Claude Code's, not a prompt of the person's.
    assert lines.noted_prompts == {1: NOTE_ON_DECEMBER_14}


def test_an_expansion_is_left_alone_when_its_command_was_not_given(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    transcript = write_transcript(transcripts_folder, a_slash_command_and_its_expansion("the made-up login page"))

    # Given before any of it was written, so none of it was given.
    noted = noted_transcripts(transcripts_folder, given(SESSION, FIRST_AT - timedelta(hours=1)))

    assert transcript not in noted


def test_a_noted_line_holding_a_lone_surrogate_is_written_as_the_same_json_value(tmp_path: Path) -> None:
    # A lone surrogate is legal in a JSON string, escaped, but has no UTF-8 form.
    transcripts_folder = tmp_path / "transcripts"
    lines = a_working_session()
    lines[1]["message"]["content"][2]["input"] = {"command": "echo \ud83d"}
    transcript = write_transcript(transcripts_folder, lines)

    noted = noted_transcripts(transcripts_folder, given(SESSION, FIRST_AT + timedelta(seconds=30)))

    noted_line = noted[transcript].lines[2]
    assert noted_line.isascii()
    reply_blocks = line_record(noted_line)["message"]["content"]
    assert reply_blocks[1]["text"] == NOTE_ON_DECEMBER_14
    assert reply_blocks[2]["input"] == {"command": "echo \ud83d"}
