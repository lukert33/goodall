"""The records of timeline entries, read back from the raw records they point at (goodall.attribution.step_records).

Each test writes a made-up raw record in `tmp_path`, makes the timeline
entry that points at it by hand, and asks for the step's own part of the
record. The metadata export carries that part, redacted, for each
highlighted step (docs/export/metadata-export.md, "The records of the
highlighted steps").
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

from goodall.attribution.step_records import records_of_steps
from goodall.attribution.timeline_entries import RawRecordPointer, TimelineEntry

AT = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def entry(
    source: str,
    kept_in: str,
    path: str,
    position: int | None,
    content_block: int | None = None,
    kind: str = "entry",
    at: datetime = AT,
    label_rule: str | None = None,
) -> TimelineEntry:
    return TimelineEntry(
        started_at=at,
        duration_seconds=None,
        source=source,
        kind=kind,
        actor=None,
        raw_record=RawRecordPointer(kept_in, PurePosixPath(path)),
        position=position,
        content_block=content_block,
        label_rule=label_rule,
    )


def write_lines(file: Path, records: list[dict[str, object]]) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for record in records:
        lines.append(json.dumps(record))
    file.write_text("\n".join(lines) + "\n", encoding="utf-8")


CLAUDE_ENVELOPE = {
    "sessionId": "made-up-session",
    "cwd": "/Users/example/work/made-up-project",
    "gitBranch": "made-up-branch",
    "uuid": "made-up-uuid",
    "timestamp": "2026-12-01T09:00:00.000Z",
}


def test_a_claude_content_block_is_the_steps_record_without_its_id_or_tool_name(tmp_path: Path) -> None:
    tool_use = {"type": "tool_use", "id": "toolu_made_up", "name": "mcp__private-server__tool", "input": {"a": "b"}}
    text = {"type": "text", "text": "A made-up reply."}
    write_lines(
        tmp_path / "project" / "session.jsonl",
        [{**CLAUDE_ENVELOPE, "type": "assistant", "message": {"role": "assistant", "content": [text, tool_use]}}],
    )
    entries = [
        entry("claude", "claude_projects", "project/session.jsonl", 1, 0, "message_text"),
        entry("claude", "claude_projects", "project/session.jsonl", 1, 1, "tool_call"),
    ]
    problems: list[str] = []

    records = records_of_steps(entries, {"claude_projects": [tmp_path]}, problems, [])

    assert records == [{"type": "text", "text": "A made-up reply."}, {"type": "tool_use", "input": {"a": "b"}}]
    assert problems == []


def test_a_claude_line_with_no_content_block_is_its_messages_content_and_never_its_envelope(tmp_path: Path) -> None:
    write_lines(
        tmp_path / "project" / "session.jsonl",
        [
            {**CLAUDE_ENVELOPE, "type": "user", "message": {"role": "user", "content": "A made-up prompt."}},
            {
                **CLAUDE_ENVELOPE,
                "type": "user",
                "toolUseResult": "A copy of the output beside the message.",
                "message": {
                    "role": "user",
                    "content": [{"type": "tool_result", "tool_use_id": "toolu_made_up", "content": "Output."}],
                },
            },
        ],
    )
    entries = [
        entry("claude", "claude_projects", "project/session.jsonl", 1, None, "typed_prompt"),
        entry("claude", "claude_projects", "project/session.jsonl", 2, None, "entry"),
    ]

    records = records_of_steps(entries, {"claude_projects": [tmp_path]}, [], [])

    assert records == ["A made-up prompt.", [{"type": "tool_result", "content": "Output."}]]


def test_a_codex_item_is_its_payload_without_its_call_id_or_tool_name(tmp_path: Path) -> None:
    payload = {"type": "function_call", "name": "made_up_tool", "call_id": "call_made_up", "arguments": '{"x": 1}'}
    write_lines(
        tmp_path / "sessions" / "rollout.jsonl",
        [
            {"timestamp": "2026-12-01T09:00:00.000Z", "type": "session_meta", "payload": {"cwd": "/somewhere"}},
            {"timestamp": "2026-12-01T09:00:01.000Z", "type": "response_item", "payload": payload},
            {
                "timestamp": "2026-12-01T09:00:02.000Z",
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "A made-up answer."}],
                },
            },
        ],
    )
    entries = [
        entry("codex", "codex_home", "sessions/rollout.jsonl", 2, None, "tool_call", AT + timedelta(seconds=1)),
        entry("codex", "codex_home", "sessions/rollout.jsonl", 3, 0, "message_text", AT + timedelta(seconds=2)),
    ]

    records = records_of_steps(entries, {"codex_home": [tmp_path / "elsewhere", tmp_path]}, [], [])

    assert records == [
        {"type": "function_call", "arguments": '{"x": 1}'},
        {"type": "output_text", "text": "A made-up answer."},
    ]


def test_an_antigravity_step_is_the_step_without_its_index_or_its_time_to_the_second(tmp_path: Path) -> None:
    step = {
        "step_index": 3,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "status": "DONE",
        "created_at": "2026-12-01T09:00:07Z",
        "content": "A made-up plan.",
    }
    write_lines(tmp_path / "antigravity" / "brain" / "c" / "transcript_full.jsonl", [step])
    transcript = "antigravity/brain/c/transcript_full.jsonl"
    entries = [entry("antigravity", "gemini_folder", transcript, 1, at=AT + timedelta(seconds=7))]

    records = records_of_steps(entries, {"gemini_folder": [tmp_path]}, [], [])

    assert records == [{"source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "content": "A made-up plan."}]


def test_activitywatch_and_the_record_repo_give_no_record(tmp_path: Path) -> None:
    entries = [
        entry("activitywatch", "log_directory", "activitywatch/copy.json", 0),
        entry("record_repo", "record_repo", "notes/note.toml", None, None, "note"),
    ]

    records = records_of_steps(entries, {"log_directory": [tmp_path], "record_repo": [tmp_path]}, [], [])

    assert records == [None, None]


def test_a_record_that_cannot_be_found_or_read_gives_none_and_a_problem_that_holds_none_of_its_words(
    tmp_path: Path,
) -> None:
    short_line: dict[str, object] = {**CLAUDE_ENVELOPE, "type": "user", "message": {"content": "MADE-UP-WORDS"}}
    write_lines(tmp_path / "project" / "short.jsonl", [short_line])
    (tmp_path / "project" / "unreadable.jsonl").mkdir(parents=True)
    entries = [
        entry("claude", "claude_projects", "project/missing.jsonl", 1),
        entry("claude", "claude_projects", "project/short.jsonl", 7),
        entry("claude", "claude_projects", "project/unreadable.jsonl", 1),
        entry("claude", "log_directory", "project/short.jsonl", 1),
    ]
    problems: list[str] = []

    records = records_of_steps(entries, {"claude_projects": [tmp_path]}, problems, [])

    assert records == [None, None, None, None]
    # The missing file and the folder where a file was: each a problem. A line not in its file is no problem.
    assert len(problems) == 2
    assert "MADE-UP-WORDS" not in " ".join(problems)


def test_a_line_that_is_no_longer_the_one_the_entry_came_from_gives_none_and_is_counted(tmp_path: Path) -> None:
    # The timeline read the prompt at 09:00; since then a line at another time took its place.
    moved_line: dict[str, object] = {
        **CLAUDE_ENVELOPE,
        "timestamp": "2026-12-01T10:30:00.000Z",
        "type": "user",
        "message": {"role": "user", "content": "MADE-UP-WORDS of another step."},
    }
    write_lines(tmp_path / "project" / "session.jsonl", [moved_line])
    entries = [entry("claude", "claude_projects", "project/session.jsonl", 1, None, "typed_prompt")]
    problems: list[str] = []
    changed: list[str] = []

    records = records_of_steps(entries, {"claude_projects": [tmp_path]}, problems, changed)

    assert records == [None]
    assert problems == []
    assert len(changed) == 1
    assert "MADE-UP-WORDS" not in changed[0]


def test_a_compaction_or_a_copy_carries_no_record_because_its_words_are_other_steps(tmp_path: Path) -> None:
    # A compaction retells and replays earlier steps; a copy is another session's step.
    compacted: dict[str, object] = {
        "timestamp": "2026-12-01T09:00:00.000Z",
        "type": "compacted",
        "payload": {
            "message": "MADE-UP-SUMMARY of earlier steps.",
            "replacement_history": [
                {"type": "message", "role": "user", "id": "msg_made_up", "content": "MADE-UP-EARLIER-PROMPT"}
            ],
            "retained_context": "MADE-UP-RETAINED",
        },
    }
    write_lines(tmp_path / "codex" / "rollout.jsonl", [compacted])
    summary: dict[str, object] = {
        **CLAUDE_ENVELOPE,
        "type": "user",
        "isCompactSummary": True,
        "message": {"role": "user", "content": "This session is being continued: MADE-UP-SUMMARY."},
    }
    copied: dict[str, object] = {
        **CLAUDE_ENVELOPE,
        "type": "user",
        "message": {"role": "user", "content": "MADE-UP-PARENT-PROMPT"},
    }
    write_lines(tmp_path / "project" / "session.jsonl", [summary, copied])
    entries = [
        entry("codex", "codex_home", "codex/rollout.jsonl", 1, label_rule="codex_compaction"),
        entry("claude", "claude_projects", "project/session.jsonl", 1),
        entry("claude", "claude_projects", "project/session.jsonl", 2, label_rule="entry_copied_from_another_session"),
    ]

    records = records_of_steps(entries, {"codex_home": [tmp_path], "claude_projects": [tmp_path]}, [], [])

    assert records == [None, None, None]


def test_only_the_keys_named_for_each_kind_of_step_are_carried_and_a_tool_input_is_carried_whole(
    tmp_path: Path,
) -> None:
    tool_use = {
        "type": "tool_use",
        "id": "toolu_made_up",
        "name": "mcp__private-server__tool",
        "input": {"name": "the agent's own word", "id": "kept too", "nested": {"tool_name": "kept"}},
        "caller": {"type": "direct"},
    }
    text = {"type": "text", "text": "A made-up reply.", "citations": ["a key a later version added"]}
    tool_result = {
        "type": "tool_result",
        "tool_use_id": "toolu_made_up",
        "source_uuid": "made-up-source-uuid",
        "is_error": False,
        "content": [
            {"type": "text", "text": "Made-up output."},
            {"type": "tool_reference", "tool_name": "mcp__private-server__other"},
        ],
    }
    claude_lines: list[dict[str, object]] = [
        {**CLAUDE_ENVELOPE, "type": "assistant", "message": {"role": "assistant", "content": [text, tool_use]}},
        {**CLAUDE_ENVELOPE, "type": "user", "message": {"role": "user", "content": [tool_result]}},
    ]
    write_lines(tmp_path / "project" / "session.jsonl", claude_lines)
    prompt = {
        "type": "message",
        "role": "user",
        "id": "msg_made_up",
        "content": [{"type": "input_text", "text": "A made-up prompt."}],
        "internal_chat_message_metadata_passthrough": {"turn_id": "turn_made_up", "create_time": 1764579600},
    }
    call = {
        "type": "function_call",
        "name": "made_up_tool",
        "namespace": "made_up_namespace",
        "call_id": "call_made_up",
        "arguments": '{"name": "x"}',
    }
    codex_lines: list[dict[str, object]] = [
        {"timestamp": "2026-12-01T09:00:00.000Z", "type": "response_item", "payload": prompt},
        {"timestamp": "2026-12-01T09:00:00.000Z", "type": "response_item", "payload": call},
    ]
    write_lines(tmp_path / "sessions" / "rollout.jsonl", codex_lines)
    step = {
        "step_index": 3,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "status": "DONE",
        "created_at": "2026-12-01T09:00:00Z",
        "content": "A made-up plan.",
        "tool_calls": [{"name": "made_up_private_tool", "args": {"name": "kept"}}],
        "token_counts": {"input": 3},
    }
    write_lines(tmp_path / "antigravity" / "brain" / "c" / "transcript_full.jsonl", [step])
    entries = [
        entry("claude", "claude_projects", "project/session.jsonl", 1, 0, "message_text"),
        entry("claude", "claude_projects", "project/session.jsonl", 1, 1, "tool_call"),
        entry("claude", "claude_projects", "project/session.jsonl", 2, 0, "tool_result"),
        entry("codex", "codex_home", "sessions/rollout.jsonl", 1, None, "typed_prompt"),
        entry("codex", "codex_home", "sessions/rollout.jsonl", 2, None, "tool_call"),
        entry("antigravity", "gemini_folder", "antigravity/brain/c/transcript_full.jsonl", 1),
    ]
    folders = {"claude_projects": [tmp_path], "codex_home": [tmp_path], "gemini_folder": [tmp_path]}

    records = records_of_steps(entries, folders, [], [])

    assert records == [
        {"type": "text", "text": "A made-up reply."},
        {
            "type": "tool_use",
            "input": {"name": "the agent's own word", "id": "kept too", "nested": {"tool_name": "kept"}},
        },
        {
            "type": "tool_result",
            "is_error": False,
            "content": [{"type": "text", "text": "Made-up output."}, {"type": "tool_reference"}],
        },
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "A made-up prompt."}]},
        {"type": "function_call", "arguments": '{"name": "x"}'},
        {
            "source": "MODEL",
            "type": "PLANNER_RESPONSE",
            "status": "DONE",
            "content": "A made-up plan.",
            "tool_calls": [{"args": {"name": "kept"}}],
        },
    ]


def test_a_step_of_a_kind_goodall_does_not_know_carries_only_its_type(tmp_path: Path) -> None:
    future_block = {"type": "made_up_future_block", "words": "MADE-UP-FUTURE-WORDS"}
    write_lines(
        tmp_path / "project" / "session.jsonl",
        [{**CLAUDE_ENVELOPE, "type": "assistant", "message": {"role": "assistant", "content": [future_block]}}],
    )
    entries = [entry("claude", "claude_projects", "project/session.jsonl", 1, 0, "unfamiliar_entry")]

    records = records_of_steps(entries, {"claude_projects": [tmp_path]}, [], [])

    assert records == [{"type": "made_up_future_block"}]


def test_an_attachment_is_carried_only_when_it_is_a_prompt_the_person_queued(tmp_path: Path) -> None:
    queued: dict[str, object] = {
        **CLAUDE_ENVELOPE,
        "type": "attachment",
        "attachment": {
            "type": "queued_command",
            "commandMode": "prompt",
            "prompt": "A made-up queued prompt.",
            "origin": {"kind": "human"},
            "timestamp": "2026-12-01T09:00:00.000Z",
        },
    }
    memory: dict[str, object] = {
        **CLAUDE_ENVELOPE,
        "type": "attachment",
        "attachment": {"type": "nested_memory", "path": "/made/up/CLAUDE.md", "content": "MADE-UP-MEMORY-WORDS"},
    }
    write_lines(tmp_path / "project" / "session.jsonl", [queued, memory])
    entries = [
        entry("claude", "claude_projects", "project/session.jsonl", 1, None, "queued_prompt"),
        entry("claude", "claude_projects", "project/session.jsonl", 2, None, "entry"),
    ]

    records = records_of_steps(entries, {"claude_projects": [tmp_path]}, [], [])

    assert records == [{"type": "queued_command", "prompt": "A made-up queued prompt."}, None]


def test_a_codex_shell_call_carries_its_command_and_never_its_folder_user_or_environment(tmp_path: Path) -> None:
    shell_call = {
        "type": "local_shell_call",
        "call_id": "call_made_up",
        "status": "completed",
        "action": {
            "type": "exec",
            "command": ["bash", "-lc", "ls"],
            "timeout_ms": 10000,
            "working_directory": "/Users/example/work/made-up-project",
            "user": "made-up-user",
            "env": {"MADE_UP_TOKEN": "tok-abcdef"},
        },
    }
    write_lines(
        tmp_path / "sessions" / "rollout.jsonl",
        [{"timestamp": "2026-12-01T09:00:00.000Z", "type": "response_item", "payload": shell_call}],
    )
    entries = [entry("codex", "codex_home", "sessions/rollout.jsonl", 1, None, "tool_call")]

    records = records_of_steps(entries, {"codex_home": [tmp_path]}, [], [])

    action = {"type": "exec", "command": ["bash", "-lc", "ls"]}
    assert records == [{"type": "local_shell_call", "status": "completed", "action": action}]


def test_a_tool_output_shaped_as_a_dictionary_is_carried_as_its_text_not_left_empty(tmp_path: Path) -> None:
    claude_output = {"stdout": "made-up output for Zoë", "exit_code": 0}
    write_lines(
        tmp_path / "project" / "session.jsonl",
        [
            {
                **CLAUDE_ENVELOPE,
                "type": "user",
                "message": {
                    "role": "user",
                    "content": [{"type": "tool_result", "tool_use_id": "toolu_made_up", "content": claude_output}],
                },
            }
        ],
    )
    codex_output = {"content": "made-up codex output", "success": True}
    write_lines(
        tmp_path / "sessions" / "rollout.jsonl",
        [
            {
                "timestamp": "2026-12-01T09:00:00.000Z",
                "type": "response_item",
                "payload": {"type": "function_call_output", "call_id": "call_made_up", "output": codex_output},
            }
        ],
    )
    entries = [
        entry("claude", "claude_projects", "project/session.jsonl", 1, 0, "tool_result"),
        entry("codex", "codex_home", "sessions/rollout.jsonl", 1, None, "tool_result"),
    ]

    records = records_of_steps(entries, {"claude_projects": [tmp_path], "codex_home": [tmp_path]}, [], [])

    assert records == [
        {"type": "tool_result", "content": json.dumps(claude_output, ensure_ascii=False)},
        {"type": "function_call_output", "output": json.dumps(codex_output, ensure_ascii=False)},
    ]
