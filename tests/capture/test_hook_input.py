"""Unit tests for reading what Claude Code sends a hook on standard input (goodall.capture.hook)."""

import json

from deeply_nested_json import nested_too_deep

from goodall.capture.hook import HookInput, event_named_in_input, read_hook_fields, read_hook_input

CLAUDE_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"

NESTED_TOO_DEEP = nested_too_deep()


def test_hook_input_gives_the_claude_session_and_transcript() -> None:
    text = json.dumps(
        {
            "session_id": CLAUDE_SESSION,
            "transcript_path": f"/Users/ada/.claude/projects/-Users-ada-work/{CLAUDE_SESSION}.jsonl",
            "hook_event_name": "Stop",
            "stop_hook_active": False,
        }
    )

    hook_input = read_hook_input(text)

    assert isinstance(hook_input, HookInput)
    assert hook_input.claude_session == CLAUDE_SESSION
    assert str(hook_input.transcript_path) == f"/Users/ada/.claude/projects/-Users-ada-work/{CLAUDE_SESSION}.jsonl"
    assert hook_input.fields["stop_hook_active"] is False


def test_hook_input_without_a_transcript_path_still_reads() -> None:
    hook_input = read_hook_input(json.dumps({"session_id": CLAUDE_SESSION}))

    assert isinstance(hook_input, HookInput)
    assert hook_input.transcript_path is None


def test_unreadable_hook_input_gives_one_fixed_word_that_holds_none_of_it() -> None:
    assert read_hook_input(None) == "empty"
    assert read_hook_input("  \n") == "empty"
    assert read_hook_input("{not json") == "not_json"
    assert read_hook_input("[1, 2]") == "not_json"
    assert read_hook_input(NESTED_TOO_DEEP) == "not_json"
    assert read_hook_input('{"x": ' + NESTED_TOO_DEEP + "}") == "not_json"
    # Valid JSON, but Python refuses an integer this long with ValueError.
    assert read_hook_input('{"x": ' + "9" * 5000 + "}") == "not_json"
    # Without the session id goodall cannot tie the Claude session's
    # transcript to the work block, so the input is of no use to the gate.
    assert read_hook_input(json.dumps({"prompt": "hello"})) == "no_session_id"
    assert read_hook_input(json.dumps({"session_id": 42})) == "session_id_not_uuid"
    assert read_hook_input(json.dumps({"session_id": "not-a-session-id"})) == "session_id_not_uuid"


def test_hook_fields_are_a_json_object_or_the_word_for_why_not() -> None:
    assert read_hook_fields(json.dumps({"hook_event_name": "Stop"})) == {"hook_event_name": "Stop"}
    assert read_hook_fields(None) == "empty"
    assert read_hook_fields(NESTED_TOO_DEEP) == "not_json"


def test_the_event_is_read_from_the_parsed_fields() -> None:
    assert event_named_in_input({"hook_event_name": "Stop"}) == ("Stop", "")
    assert event_named_in_input({"hook_event_name": "Notification"}) == (None, "event_not_known")
    assert event_named_in_input({"prompt": "hello"}) == (None, "no_event_name")
    assert event_named_in_input("not_json") == (None, "no_event_name")
