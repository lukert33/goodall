"""Tests of goodall.attribution.session_words: one agent session's prompts and replies, read in place.

Every session is made up and written inside `tmp_path`: a Claude session
from tests/work_block_account.py's lines, a Codex thread from the
fixtures, and an Antigravity conversation from tests/antigravity_history.py.
Each test also checks that the agent app's folder is left exactly as it was
(invariant 2), and that what a tool was given or gave back never appears.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from antigravity_history import created_at_text, logs_folder, write_lines
from goodall.attribution import session_words
from goodall.attribution.transcript_lines import read_numbered_records
from work_block_account import PROJECT_FOLDER, PROMPT_TEXT, REPLY_TEXT, SESSION_ID, claude_timestamp, transcript_lines

FIRST_AT = datetime(2026, 12, 7, 9, 30, 0, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures"
CODEX_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"
CONVERSATION = "7d1c3b0e-5a2f-4c6d-9e8b-1f2a3b4c5d6e"


def fingerprint(folder: Path) -> dict[str, bytes]:
    """Every file under `folder` and its bytes, to show nothing was changed or added."""
    found = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            found[str(path.relative_to(folder))] = path.read_bytes()
    return found


def turns_of(words: session_words.SessionWords) -> list[tuple[str, str | None, str | None]]:
    found = []
    for turn in words.turns:
        found.append((turn.kind, turn.text, turn.tool))
    return found


def write_claude_session(projects_folder: Path, lines: list[dict[str, object]]) -> Path:
    transcript = projects_folder / PROJECT_FOLDER / f"{SESSION_ID}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    text = ""
    for line in lines:
        text += json.dumps(line) + "\n"
    transcript.write_text(text, encoding="utf-8")
    return transcript


def harness_reminder_line(moment: datetime) -> dict[str, object]:
    """A user line the harness wrote, not the person: an injected reminder."""
    return {
        "type": "user",
        "uuid": "u-9",
        "sessionId": SESSION_ID,
        "timestamp": claude_timestamp(moment),
        "message": {"role": "user", "content": "<system-reminder>Made-up harness reminder.</system-reminder>"},
    }


# Claude Code


def test_a_claude_sessions_prompts_and_replies_are_read_in_order_with_tool_calls_named_only(tmp_path: Path) -> None:
    projects_folder = tmp_path / "projects"
    lines = transcript_lines(FIRST_AT, SESSION_ID, PROMPT_TEXT, REPLY_TEXT)
    lines.append(harness_reminder_line(FIRST_AT + timedelta(minutes=5)))
    transcript = write_claude_session(projects_folder, lines)
    before = fingerprint(projects_folder)

    words = session_words.words_of_claude_session(transcript)

    assert words.problems == []
    assert words.app_family == "claude"
    assert words.session_id == SESSION_ID
    assert turns_of(words) == [
        ("prompt", PROMPT_TEXT, None),
        ("tool_call", None, "Read"),
        ("tool_call", None, "Bash"),
        ("reply", REPLY_TEXT, None),
    ]
    assert words.turns[0].at == FIRST_AT
    assert words.left_out["reasoning"] == 1
    assert fingerprint(projects_folder) == before


def test_what_a_claude_tool_was_given_or_gave_back_and_the_reasoning_are_never_read(tmp_path: Path) -> None:
    transcript = write_claude_session(
        tmp_path / "projects", transcript_lines(FIRST_AT, SESSION_ID, PROMPT_TEXT, REPLY_TEXT)
    )

    words = session_words.words_of_claude_session(transcript)

    everything = repr(words)
    for kept_out in ("/tmp/beds.txt", "pytest", "bed list", "1 failed", "Private reasoning about beds."):
        assert kept_out not in everything


def test_a_claude_session_that_cannot_be_read_gives_a_problem_and_no_turns(tmp_path: Path) -> None:
    transcript = tmp_path / "projects" / PROJECT_FOLDER / f"{SESSION_ID}.jsonl"

    words = session_words.words_of_claude_session(transcript)

    assert words.turns == []
    assert len(words.problems) == 1
    assert words.session_id == SESSION_ID


# Codex


def write_codex_thread(codex_folder: Path) -> Path:
    rollout = codex_folder / "sessions" / "2026" / "11" / "16" / f"rollout-2026-11-16T09-35-00-{CODEX_THREAD}.jsonl"
    rollout.parent.mkdir(parents=True)
    rollout.write_bytes((FIXTURES / "codex_rollouts" / "tui_thread.jsonl").read_bytes())
    return rollout


def test_a_codex_threads_rollout_is_found_and_its_prompts_and_replies_read_in_place(tmp_path: Path) -> None:
    codex_folder = tmp_path / "codex"
    write_codex_thread(codex_folder)
    before = fingerprint(codex_folder)

    words = session_words.words_of_codex_thread(codex_folder, CODEX_THREAD)

    assert words.problems == []
    assert words.app_family == "codex"
    assert words.session_id == CODEX_THREAD
    kinds_and_texts = []
    for turn in words.turns:
        if turn.kind != "tool_call":
            kinds_and_texts.append((turn.kind, turn.text))
    assert kinds_and_texts == [
        ("prompt", "Fixture prompt: say hello."),
        ("reply", "Fixture commentary."),
        ("reply", "Fixture answer, part one."),
        ("reply", "Fixture answer, part two."),
    ]
    tool_calls = []
    for turn in words.turns:
        if turn.kind == "tool_call":
            assert turn.text is None
            tool_calls.append(turn.tool)
    assert tool_calls == ["exec"]
    everything = repr(words)
    for kept_out in ("Fixture harness instructions.", "Fixture guidance.", "echo fixture", "Zml4dHVyZQ=="):
        assert kept_out not in everything
    assert fingerprint(codex_folder) == before


def test_a_codex_thread_with_no_rollout_file_gives_a_problem_and_no_turns(tmp_path: Path) -> None:
    write_codex_thread(tmp_path / "codex")

    words = session_words.words_of_codex_thread(tmp_path / "codex", "00000000-0000-0000-0000-000000000000")

    assert words.turns == []
    assert len(words.problems) == 1


# Antigravity


def antigravity_step(step_index: int, source: str, step_type: str, moment: datetime, **more: object) -> str:
    step: dict[str, object] = {
        "step_index": step_index,
        "source": source,
        "type": step_type,
        "status": "DONE",
        "created_at": created_at_text(moment),
    }
    step.update(more)
    return json.dumps(step)


def test_an_antigravity_conversations_prompts_and_replies_are_read_in_place_by_the_readers_rules(
    tmp_path: Path,
) -> None:
    lines = [
        antigravity_step(0, "USER_EXPLICIT", "USER_INPUT", FIRST_AT, content="A made-up prompt about beds."),
        antigravity_step(1, "SYSTEM", "SYSTEM_MESSAGE", FIRST_AT, content="A made-up system message."),
        antigravity_step(
            2,
            "MODEL",
            "PLANNER_RESPONSE",
            FIRST_AT + timedelta(seconds=5),
            content="A made-up reply about beds.",
            thinking="Made-up private reasoning.",
            tool_calls=[{"name": "run_command", "args": {"command": "ls /made/up"}}],
        ),
    ]
    write_lines(logs_folder(tmp_path, CONVERSATION) / "transcript_full.jsonl", lines, FIRST_AT)
    application_folder = tmp_path / ".gemini" / "antigravity"
    before = fingerprint(application_folder)

    words = session_words.words_of_antigravity_conversation(application_folder, CONVERSATION)

    assert words.problems == []
    assert words.app_family == "antigravity"
    assert words.session_id == CONVERSATION
    assert turns_of(words) == [
        ("prompt", "A made-up prompt about beds.", None),
        ("reply", "A made-up reply about beds.", None),
        ("tool_call", None, "run_command"),
    ]
    everything = repr(words)
    for kept_out in ("A made-up system message.", "Made-up private reasoning.", "ls /made/up"):
        assert kept_out not in everything
    assert words.left_out["reasoning"] == 1
    assert fingerprint(application_folder) == before


def test_an_antigravity_step_is_read_once_when_a_chunk_holds_it_again(tmp_path: Path) -> None:
    prompt = antigravity_step(0, "USER_EXPLICIT", "USER_INPUT", FIRST_AT, content="A made-up prompt.")
    write_lines(logs_folder(tmp_path, CONVERSATION) / "transcript_full.jsonl", [prompt], FIRST_AT)
    write_lines(logs_folder(tmp_path, CONVERSATION) / "chunks" / "transcript_full" / "0.jsonl", [prompt], FIRST_AT)

    words = session_words.words_of_antigravity_conversation(tmp_path / ".gemini" / "antigravity", CONVERSATION)

    assert turns_of(words) == [("prompt", "A made-up prompt.", None)]


def test_the_readers_rules_carry_a_version() -> None:
    assert isinstance(session_words.SESSION_WORDS_RULES_VERSION, int)
    assert session_words.SESSION_WORDS_RULES_VERSION >= 1


# What the harness wrote around or inside a Claude prompt (review of goodall-4ev6.11.5)


def user_line(number: int, content: object, **more: object) -> dict[str, object]:
    line: dict[str, object] = {
        "type": "user",
        "uuid": f"u-{number}",
        "sessionId": SESSION_ID,
        "timestamp": claude_timestamp(FIRST_AT + timedelta(seconds=number)),
        "message": {"role": "user", "content": content},
    }
    line.update(more)
    return line


def prompts_of_lines(tmp_path: Path, lines: list[dict[str, object]]) -> list[str | None]:
    words = session_words.words_of_claude_session(write_claude_session(tmp_path / "projects", lines))
    prompts = []
    for turn in words.turns:
        if turn.kind == "prompt":
            prompts.append(turn.text)
    return prompts


def test_a_reminder_before_or_after_a_prompt_in_one_string_is_never_given(tmp_path: Path) -> None:
    lines = [
        user_line(1, "<system-reminder>Made-up harness text.</system-reminder>\nA made-up first prompt."),
        user_line(2, "A made-up second prompt.\n<system-reminder>Made-up harness text.</system-reminder>"),
    ]

    assert prompts_of_lines(tmp_path, lines) == ["A made-up first prompt.", "A made-up second prompt."]


def test_a_prompt_in_one_block_behind_a_reminder_keeps_its_words(tmp_path: Path) -> None:
    block = {"type": "text", "text": "<system-reminder>Made-up harness text.</system-reminder>\nA made-up prompt."}

    assert prompts_of_lines(tmp_path, [user_line(1, [block])]) == ["A made-up prompt."]


def test_a_commands_output_or_an_ide_selection_beside_a_prompt_is_never_given(tmp_path: Path) -> None:
    output = {"type": "text", "text": "<local-command-stdout>Made-up command output.</local-command-stdout>"}
    selection = {"type": "text", "text": "<ide_selection>Made-up file contents.</ide_selection>"}
    lines = [
        user_line(1, [{"type": "text", "text": "A made-up first prompt."}, output]),
        user_line(2, [selection, {"type": "text", "text": "A made-up second prompt."}]),
    ]

    assert prompts_of_lines(tmp_path, lines) == ["A made-up first prompt.", "A made-up second prompt."]


def test_a_prompt_queued_while_the_agent_worked_keeps_its_words(tmp_path: Path) -> None:
    queued: dict[str, object] = {
        "type": "attachment",
        "uuid": "q-1",
        "sessionId": SESSION_ID,
        "timestamp": claude_timestamp(FIRST_AT),
        "attachment": {
            "type": "queued_command",
            "commandMode": "prompt",
            "origin": {"kind": "human"},
            "prompt": "A made-up queued prompt.",
        },
    }

    assert prompts_of_lines(tmp_path, [queued]) == ["A made-up queued prompt."]


def test_a_subagents_reply_kept_in_the_sessions_own_transcript_is_never_given(tmp_path: Path) -> None:
    sidechain = {
        "type": "assistant",
        "uuid": "a-1",
        "sessionId": SESSION_ID,
        "isSidechain": True,
        "timestamp": claude_timestamp(FIRST_AT),
        "message": {"role": "assistant", "model": "example-model", "content": [{"type": "text", "text": "Sub."}]},
    }

    words = session_words.words_of_claude_session(write_claude_session(tmp_path / "projects", [sidechain]))

    assert words.turns == []
    assert words.left_out[session_words.SUBAGENT_LINES] == 1


def test_harness_spans_are_taken_out_wherever_they_are_and_an_unclosed_one_to_the_end() -> None:
    text = "Keep <command-names>this</command-names> and <bash-stdout>not this</bash-stdout> but <turn_aborted>to end"

    assert session_words.without_harness_spans(text) == "Keep <command-names>this</command-names> and  but"


def test_antigravity_steps_in_the_same_second_are_ordered_by_their_step_index(tmp_path: Path) -> None:
    first = antigravity_step(0, "USER_EXPLICIT", "USER_INPUT", FIRST_AT, content="First.")
    second = antigravity_step(1, "MODEL", "PLANNER_RESPONSE", FIRST_AT, content="Second.")
    # The reply is only in a chunk, on its first line; the prompt is on the whole transcript's second.
    blank_step = antigravity_step(9, "SYSTEM", "SYSTEM_MESSAGE", FIRST_AT - timedelta(seconds=1))
    write_lines(logs_folder(tmp_path, CONVERSATION) / "transcript_full.jsonl", [blank_step, first], FIRST_AT)
    write_lines(logs_folder(tmp_path, CONVERSATION) / "chunks" / "transcript_full" / "0.jsonl", [second], FIRST_AT)

    words = session_words.words_of_antigravity_conversation(tmp_path / ".gemini" / "antigravity", CONVERSATION)

    assert turns_of(words) == [("prompt", "First.", None), ("reply", "Second.", None)]


# What a person types after a slash command (goodall-yz74)


def test_what_a_person_types_after_a_slash_command_is_given_and_its_expansion_and_output_are_not(
    tmp_path: Path,
) -> None:
    review = (
        "<command-message>review is running…</command-message>\n"
        "<command-name>/review</command-name>\n"
        "<command-args>the made-up login page</command-args>"
    )
    expansion = {"type": "text", "text": "Made-up skill text the app expands the command into."}
    model = (
        "<command-name>/model</command-name>\n"
        "<command-message>model</command-message>\n"
        "<command-args>example-model</command-args>"
    )
    output = "<local-command-stdout>Made-up command output.</local-command-stdout>"
    bare = (
        "<command-name>/clear</command-name>\n<command-message>clear</command-message>\n<command-args></command-args>"
    )
    lines = [
        user_line(1, review),
        user_line(2, [expansion], isMeta=True),
        user_line(3, model),
        user_line(4, output),
        user_line(5, bare),
    ]

    words = session_words.words_of_claude_session(write_claude_session(tmp_path / "projects", lines))

    assert turns_of(words) == [
        ("prompt", "/review the made-up login page", None),
        ("prompt", "/model example-model", None),
    ]
    assert "Made-up skill text" not in repr(words)
    assert "Made-up command output" not in repr(words)


# The one chooser of what is given, shared with the Scout export (goodall-4ev6.11.7)


def test_the_parts_given_of_each_line_are_the_ones_the_session_words_give(tmp_path: Path) -> None:
    lines = transcript_lines(FIRST_AT, SESSION_ID, PROMPT_TEXT, REPLY_TEXT)
    queued: dict[str, object] = {
        "type": "attachment",
        "uuid": "q-8",
        "sessionId": SESSION_ID,
        "timestamp": claude_timestamp(FIRST_AT + timedelta(minutes=2)),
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
    sidechain = {
        "type": "assistant",
        "uuid": "a-10",
        "sessionId": SESSION_ID,
        "isSidechain": True,
        "timestamp": claude_timestamp(FIRST_AT + timedelta(minutes=4)),
        "message": {"role": "assistant", "model": "example-model", "content": [{"type": "text", "text": "Sub."}]},
    }
    lines.extend([queued, user_line(300, review), sidechain])
    transcript = write_claude_session(tmp_path / "projects", lines)
    records = read_numbered_records(transcript)

    parts = session_words.given_parts_of_claude_transcript(transcript, records)

    found = []
    for part in parts:
        found.append((part.line_number, part.turn_kind, part.entry_kind, part.content_block))
    assert found == [
        (1, "prompt", "typed_prompt", None),
        (7, "reply", "message_text", 0),
        (8, "prompt", "queued_prompt", None),
        (9, "prompt", "slash_command", None),
    ]
    # The same choice the session words make: one prompt or reply for each part.
    words = session_words.words_of_claude_session(transcript)
    given_turns = [turn for turn in words.turns if turn.kind != "tool_call"]
    assert len(given_turns) == len(parts)


def test_a_line_another_session_wrote_is_given_when_read_as_that_sessions_own(tmp_path: Path) -> None:
    # A continued session's transcript begins with copies of its parent's
    # lines, each naming the parent. Read as the child's, they are copies and
    # not given; read alone as the parent's, they are its prompt and reply.
    parent = "parent-session"
    lines = transcript_lines(FIRST_AT, parent, PROMPT_TEXT, REPLY_TEXT)
    lines.append(user_line(100, "A made-up prompt of the child's own."))
    transcript = write_claude_session(tmp_path / "projects", lines)
    records = read_numbered_records(transcript)

    as_the_childs = session_words.given_parts_of_claude_transcript(transcript, records)
    parents_records = []
    for number, record in records:
        if isinstance(record, dict) and record.get("sessionId") == parent:
            parents_records.append((number, record))
    as_the_parents = session_words.given_parts_of_claude_transcript(
        transcript.parent / f"{parent}.jsonl", parents_records
    )

    assert [part.line_number for part in as_the_childs] == [8]
    assert [part.line_number for part in as_the_parents] == [1, 7]


FORKED_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f71"


def write_forked_codex_thread(codex_folder: Path) -> Path:
    """A made-up thread made with `codex fork` from CODEX_THREAD: its file holds only what came after the fork."""
    rollout = codex_folder / "sessions" / "2026" / "11" / "16" / f"rollout-2026-11-16T09-40-00-{FORKED_THREAD}.jsonl"
    rollout.parent.mkdir(parents=True, exist_ok=True)
    rollout.write_bytes((FIXTURES / "codex_rollouts" / "forked_thread.jsonl").read_bytes())
    return rollout


def test_a_codex_thread_forked_from_another_says_its_words_begin_at_the_fork(tmp_path: Path) -> None:
    codex_folder = tmp_path / "codex"
    # The thread it was forked from is in the same folder, but these words are one thread's only.
    write_codex_thread(codex_folder)
    write_forked_codex_thread(codex_folder)
    before = fingerprint(codex_folder)

    words = session_words.words_of_codex_thread(codex_folder, FORKED_THREAD)

    assert words.problems == []
    assert words.begins_at_fork is True
    assert words.rules_version == 3
    assert turns_of(words) == [
        ("prompt", "Fixture prompt after the fork: say goodbye.", None),
        ("reply", "Fixture answer after the fork.", None),
    ]
    assert fingerprint(codex_folder) == before


def test_a_codex_thread_that_is_not_a_fork_does_not_say_it_begins_at_one(tmp_path: Path) -> None:
    write_codex_thread(tmp_path / "codex")

    words = session_words.words_of_codex_thread(tmp_path / "codex", CODEX_THREAD)

    assert words.begins_at_fork is False
