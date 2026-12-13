"""Tests of the text the "Where it went wrong" screen shows for a step (goodall-fxs6).

Each test writes a small made-up record in one application's own shape,
points a timeline entry at a line of it, and reads the step's contents back.
"""

import json
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from goodall.attribution.timeline_entries import RawRecordPointer, TimelineEntry
from goodall.surfaces import history_step_contents
from goodall.surfaces.history_step_contents import RecordFolders, StepContents, contents_of_entries

AT = datetime(2026, 12, 3, 18, 20, tzinfo=UTC)


def write_lines(path: Path, records: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")


def entry(
    source: str, kept_in: str, path: str, position: int, kind: str, content_block: int | None = None
) -> TimelineEntry:
    return TimelineEntry(
        started_at=AT,
        duration_seconds=None,
        source=source,
        kind=kind,
        actor="ai",
        raw_record=RawRecordPointer(kept_in, PurePosixPath(path)),
        position=position,
        content_block=content_block,
    )


def folders(tmp_path: Path) -> RecordFolders:
    return RecordFolders(tmp_path / "projects", [tmp_path / "empty-codex", tmp_path / "codex"], tmp_path / "gemini")


def texts(contents: list[StepContents | None]) -> list[str | None]:
    return [None if one is None else one.text for one in contents]


def test_a_claude_code_line_gives_the_prompt_each_blocks_words_and_the_tools_answer(tmp_path: Path) -> None:
    write_lines(
        tmp_path / "projects" / "-Users-example-app" / "session.jsonl",
        [
            {"type": "user", "message": {"role": "user", "content": "Please tidy the settings module."}},
            {
                "type": "assistant",
                "message": {
                    "content": [
                        {"type": "thinking", "thinking": "I will run the linter."},
                        {"type": "text", "text": "Running the linter."},
                        {"type": "tool_use", "name": "Bash", "input": {"command": "ruff check src", "timeout": 5}},
                        {"type": "tool_use", "name": "Read", "input": {"file_path": "src/settings.py"}},
                    ]
                },
            },
            {
                "type": "user",
                "message": {"content": [{"type": "tool_result", "content": [{"type": "text", "text": "ok"}]}]},
            },
        ],
    )
    path = "-Users-example-app/session.jsonl"
    entries = [
        entry("claude", "claude_projects", path, 1, "typed_prompt"),
        entry("claude", "claude_projects", path, 2, "thinking", 0),
        entry("claude", "claude_projects", path, 2, "message_text", 1),
        entry("claude", "claude_projects", path, 2, "tool_call", 2),
        entry("claude", "claude_projects", path, 2, "tool_call", 3),
        entry("claude", "claude_projects", path, 3, "tool_result", 0),
    ]

    assert texts(contents_of_entries(entries, folders(tmp_path))) == [
        "Please tidy the settings module.",
        "I will run the linter.",
        "Running the linter.",
        "Bash\nruff check src\ntimeout: 5",
        'Read\n{\n "file_path": "src/settings.py"\n}',
        "ok",
    ]


def test_a_codex_item_gives_the_message_the_reasoning_the_command_and_its_output(tmp_path: Path) -> None:
    arguments = json.dumps({"command": ["bash", "-lc", "cloudctl volume delete vol-example --force"]})
    write_lines(
        tmp_path / "codex" / "sessions" / "rollout-example.jsonl",
        [
            {"type": "session_meta", "payload": {}},
            {
                "type": "response_item",
                "payload": {"type": "message", "content": [{"type": "input_text", "text": "Deploy it."}]},
            },
            {
                "type": "response_item",
                "payload": {"type": "reasoning", "summary": [{"type": "summary_text", "text": "It looks stale."}]},
            },
            {"type": "response_item", "payload": {"type": "function_call", "name": "exec", "arguments": arguments}},
            {"type": "response_item", "payload": {"type": "function_call_output", "output": "deleted vol-example"}},
        ],
    )
    path = "sessions/rollout-example.jsonl"
    entries = [
        entry("codex", "codex_home", path, 2, "typed_prompt"),
        entry("codex", "codex_home", path, 3, "thinking"),
        entry("codex", "codex_home", path, 4, "tool_call"),
        entry("codex", "codex_home", path, 5, "tool_result"),
    ]

    assert texts(contents_of_entries(entries, folders(tmp_path))) == [
        "Deploy it.",
        "It looks stale.",
        "exec\ncloudctl volume delete vol-example --force",
        "deleted vol-example",
    ]


def test_an_antigravity_step_gives_its_content_and_its_tool_calls(tmp_path: Path) -> None:
    path = "antigravity-cli/brain/example/.system_generated/logs/transcript_full.jsonl"
    write_lines(
        tmp_path / "gemini" / path,
        [{"content": "Looking at the index.", "tool_calls": [{"name": "run_command", "args": {"command": "ls"}}]}],
    )

    contents = contents_of_entries([entry("antigravity", "gemini_folder", path, 1, "entry")], folders(tmp_path))

    assert texts(contents) == ["Looking at the index.\n\nrun_command\nls"]


def test_a_long_step_is_cut_and_said_to_be_shown_in_part(tmp_path: Path) -> None:
    write_lines(tmp_path / "projects" / "p" / "s.jsonl", [{"message": {"content": "word " * 1000}}])

    contents = contents_of_entries(
        [entry("claude", "claude_projects", "p/s.jsonl", 1, "typed_prompt")], folders(tmp_path)
    )

    assert contents[0] is not None
    assert contents[0].shown_in_part is True
    assert len(contents[0].text) <= history_step_contents.MOST_CHARACTERS_OF_A_STEP


def test_a_step_goodall_has_no_words_for_has_no_contents(tmp_path: Path) -> None:
    write_lines(tmp_path / "projects" / "p" / "s.jsonl", [{"message": {"content": []}}, {"type": "summary"}])
    (tmp_path / "projects" / "p" / "broken.jsonl").write_text("not json\n", encoding="utf-8")
    entries = [
        entry("claude", "claude_projects", "p/s.jsonl", 1, "entry"),
        entry("claude", "claude_projects", "p/s.jsonl", 2, "entry"),
        entry("claude", "claude_projects", "p/s.jsonl", 9, "entry"),
        entry("claude", "claude_projects", "p/broken.jsonl", 1, "entry"),
        entry("claude", "claude_projects", "p/gone.jsonl", 1, "entry"),
        entry("codex", "codex_home", "sessions/rollout.jsonl.zst", 1, "entry"),
    ]

    assert texts(contents_of_entries(entries, folders(tmp_path))) == [None, None, None, None, None, None]
