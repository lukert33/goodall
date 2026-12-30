"""Unit tests for goodall.attribution.timeline_claude: which entries a copied Claude transcript gives.

The transcripts are the synthetic fixtures goodall's other rules are tested
with, placed where goodall.capture.claude_family copies a Claude session to.
"""

import hashlib
import json
from pathlib import Path, PurePosixPath

import pytest

from goodall.attribution import timeline_claude
from goodall.attribution.timeline_entries import IN_CLAUDE_PROJECTS, TimelineEntry

FIXTURES = Path(__file__).parent.parent / "fixtures" / "claude_code_transcripts"
PROJECT_FOLDER_NAME = "-Users-ada-work"
CLAUDE_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
# Made-up Claude sessions for the tests that write their own transcripts.
SESSION_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
PARENT_SESSION = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
FORK_SESSION = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"


@pytest.fixture
def log_directory(tmp_path: Path) -> Path:
    folder = tmp_path / "logs"
    (folder / "transcripts" / PROJECT_FOLDER_NAME).mkdir(parents=True)
    return folder


def copy_fixture(log_directory: Path, fixture_name: str, claude_session: str = CLAUDE_SESSION) -> Path:
    """Place one fixture transcript where a copied Claude session's transcript is; return its path there."""
    transcript = log_directory / "transcripts" / PROJECT_FOLDER_NAME / f"{claude_session}.jsonl"
    transcript.write_bytes((FIXTURES / fixture_name).read_bytes())
    return transcript


def in_brief(entries: list[TimelineEntry]) -> list[tuple[int | None, str | None, str, str | None, str | None]]:
    """Each entry as (line, actor, kind, tool, outcome), in line order."""
    brief = []
    for entry in sorted(entries, key=lambda entry: entry.position or 0):
        brief.append((entry.position, entry.actor, entry.kind, entry.tool, entry.outcome))
    return brief


def test_a_tool_result_that_carries_the_persons_decision_appears_as_that_decision(log_directory: Path) -> None:
    copy_fixture(log_directory, "permission_decisions.jsonl")

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    assert gathered.problems == []
    assert in_brief(gathered.entries)[:4] == [
        (1, "ai", "tool_call", "Bash", None),
        (2, "human", "tool_call_approval_once", "Bash", None),
        (3, "ai", "tool_call", "Edit", None),
        (4, "human", "tool_call_approval_always", "Edit", None),
    ]


def test_a_prompt_sent_through_the_sdk_has_no_actor_because_whether_it_is_the_person_is_undecided(
    log_directory: Path,
) -> None:
    copy_fixture(log_directory, "sdk_prompts.jsonl")

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    sdk_prompts = [entry for entry in gathered.entries if entry.kind == "sdk_prompt"]
    assert sdk_prompts != []
    for entry in sdk_prompts:
        assert entry.actor is None
        assert entry.category == "undecided"


def test_a_line_with_no_time_is_in_no_entry_and_is_counted(log_directory: Path) -> None:
    transcript = copy_fixture(log_directory, "titles_and_compaction.jsonl")
    timed_lines = 0
    for line in transcript.read_text().splitlines():
        if "timestamp" in json.loads(line):
            timed_lines += 1

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    assert gathered.without_a_time == 2
    assert len({entry.position for entry in gathered.entries}) == timed_lines == 6


def test_malformed_lines_and_unknown_types_never_stop_the_rest_and_keep_none_of_their_text(log_directory: Path) -> None:
    copy_fixture(log_directory, "unfamiliar_and_malformed.jsonl")

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    assert gathered.problems == []
    unfamiliar = [entry for entry in gathered.entries if entry.kind == "unfamiliar_entry"]
    for entry in unfamiliar:
        assert (entry.actor, entry.line_type, entry.label_rule) == (None, None, None)
    assert len(gathered.entries) + gathered.without_a_time >= 8


def test_a_subagents_transcript_is_read_and_marked_and_a_tools_saved_output_is_not_a_transcript(
    log_directory: Path,
) -> None:
    copy_fixture(log_directory, "session-u.jsonl")
    session_folder = log_directory / "transcripts" / PROJECT_FOLDER_NAME / CLAUDE_SESSION
    (session_folder / "subagents").mkdir(parents=True)
    subagent_fixture = FIXTURES / "session-u" / "subagents" / "agent-example.jsonl"
    (session_folder / "subagents" / "agent-example.jsonl").write_bytes(subagent_fixture.read_bytes())
    (session_folder / "tool-results").mkdir()
    saved_output = '{"type":"user","timestamp":"2026-03-04T09:00:00.000Z","message":{"content":"SYNTHETIC"}}\n'
    (session_folder / "tool-results" / "saved.jsonl").write_text(saved_output)

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    paths = {str(entry.raw_record.path) for entry in gathered.entries}
    assert paths == {
        f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl",
        f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}/subagents/agent-example.jsonl",
    }
    for entry in gathered.entries:
        assert entry.in_subagent == ("subagents" in entry.raw_record.path.parts)


def test_earlier_copies_kept_aside_are_not_read_so_nothing_counts_twice(log_directory: Path) -> None:
    copy_fixture(log_directory, "typed_prompts.jsonl")
    kept_aside = log_directory / "superseded-transcripts" / "20261117T101500.123456Z" / PROJECT_FOLDER_NAME
    kept_aside.mkdir(parents=True)
    (kept_aside / f"{CLAUDE_SESSION}.jsonl").write_bytes((FIXTURES / "typed_prompts.jsonl").read_bytes())

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    assert {entry.raw_record.path.parts[0] for entry in gathered.entries} == {"transcripts"}


def write_transcript(log_directory: Path, lines: list[dict[str, object]]) -> None:
    """Write a synthetic transcript, one JSON line per record, where a copied Claude session's transcript is."""
    transcript = log_directory / "transcripts" / PROJECT_FOLDER_NAME / f"{CLAUDE_SESSION}.jsonl"
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))


def test_a_line_with_several_content_blocks_gives_an_entry_for_each_numbered_as_claude_code_numbered_it(
    log_directory: Path,
) -> None:
    content = [
        # Not a block goodall reads, but Claude Code numbered it, so the blocks after it are 1, 2, 3 and 4.
        "SYNTHETIC",
        {"type": "thinking", "thinking": "SYNTHETIC", "signature": "synthetic"},
        {"type": "text", "text": "SYNTHETIC"},
        {"type": "tool_use", "id": "toolu_1", "name": "Read", "input": {"file_path": "/SYNTHETIC"}},
        {"type": "tool_use", "id": "toolu_2", "name": "SyntheticToolSomeoneNamed", "input": {}},
    ]
    line: dict[str, object] = {
        "type": "assistant",
        "uuid": "a-1",
        "timestamp": "2026-11-16T09:35:00.000Z",
        "message": {"role": "assistant", "model": "example-model", "content": content},
    }
    write_transcript(log_directory, [line])

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    assert [(entry.content_block, entry.kind, entry.tool, entry.actor) for entry in gathered.entries] == [
        (1, "thinking", None, "ai"),
        (2, "message_text", None, "ai"),
        (3, "tool_call", "Read", "ai"),
        (4, "tool_call", "other_tool", "ai"),
    ]
    assert {entry.position for entry in gathered.entries} == {1}


def test_a_human_action_a_whole_line_and_a_line_whose_content_is_text_are_not_content_blocks(
    log_directory: Path,
) -> None:
    shared = {"sessionId": CLAUDE_SESSION, "entrypoint": "cli", "origin": {"kind": "human"}}
    lines: list[dict[str, object]] = [
        # A prompt whose content is one string: a human action, and not a block.
        {
            **shared,
            "type": "user",
            "uuid": "u-1",
            "timestamp": "2026-11-16T09:35:00.000Z",
            "message": {"role": "user", "content": "SYNTHETIC prompt"},
        },
        # A prompt whose content is a list of blocks: still a human action, so still not a block.
        {
            **shared,
            "type": "user",
            "uuid": "u-2",
            "timestamp": "2026-11-16T09:35:01.000Z",
            "message": {"role": "user", "content": [{"type": "text", "text": "SYNTHETIC prompt"}]},
        },
        {
            "type": "assistant",
            "uuid": "a-3",
            "timestamp": "2026-11-16T09:35:02.000Z",
            "message": {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {}}],
            },
        },
        # A tool result is block 0 of its line.
        {
            "type": "user",
            "uuid": "u-4",
            "timestamp": "2026-11-16T09:35:03.000Z",
            "message": {
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "ok"}],
            },
        },
        # A line with no blocks goodall reads is one entry for the whole line.
        {"type": "system", "uuid": "s-5", "subtype": "turn_duration", "timestamp": "2026-11-16T09:35:04.000Z"},
    ]
    write_transcript(log_directory, lines)

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    assert [(entry.position, entry.content_block, entry.kind) for entry in gathered.entries] == [
        (1, None, "typed_prompt"),
        (2, None, "typed_prompt"),
        (3, 0, "tool_call"),
        (4, 0, "tool_result"),
        (5, None, "entry"),
    ]


def test_a_transcript_that_cannot_be_read_is_a_problem_naming_the_file_and_the_others_are_still_read(
    log_directory: Path,
) -> None:
    copy_fixture(log_directory, "typed_prompts.jsonl")
    unreadable = copy_fixture(log_directory, "rejections.jsonl", "5b8e2a71-9c04-4d3f-b6a2-17e0c9d4f8a3")
    unreadable.chmod(0o000)
    try:
        gathered = timeline_claude.entries_from_transcripts(log_directory)
    finally:
        unreadable.chmod(0o600)

    assert gathered.problems == [
        f"The copied transcript transcripts/{PROJECT_FOLDER_NAME}/5b8e2a71-9c04-4d3f-b6a2-17e0c9d4f8a3.jsonl: "
        "Permission denied."
    ]
    assert gathered.entries != []


def test_a_prompt_copied_into_a_forked_session_is_one_human_entry_in_the_timeline(log_directory: Path) -> None:
    parent_session = "1a2b3c4d-0000-4000-8000-000000000001"

    def prompt(entry_id: str, session_id: str, minute: int) -> dict[str, object]:
        return {
            "type": "user",
            "uuid": entry_id,
            "sessionId": session_id,
            "timestamp": f"2026-03-11T09:{minute:02d}:00.000Z",
            "origin": {"kind": "human"},
            "message": {"role": "user", "content": f"Example prompt {entry_id}."},
        }

    folder = log_directory / "transcripts" / PROJECT_FOLDER_NAME
    (folder / f"{parent_session}.jsonl").write_text(json.dumps(prompt("u-1", parent_session, 1)) + "\n")
    # The fork's file begins with the parent's prompt, copied, then its own.
    fork_lines = [prompt("u-1", parent_session, 1), prompt("u-2", CLAUDE_SESSION, 2)]
    (folder / f"{CLAUDE_SESSION}.jsonl").write_text("".join(json.dumps(line) + "\n" for line in fork_lines))

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    human_prompts = []
    for entry in gathered.entries:
        if entry.actor == "human":
            human_prompts.append(entry.kind)
    assert human_prompts == ["typed_prompt", "typed_prompt"]
    assert gathered.problems == []


def test_a_relayed_prompt_and_a_prompt_an_app_composed_are_the_persons_under_kinds_of_their_own(
    log_directory: Path,
) -> None:
    copy_fixture(log_directory, "relayed_and_side_sessions.jsonl")

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    human_kinds = []
    for entry in sorted(gathered.entries, key=lambda entry: entry.position or 0):
        if entry.actor == "human":
            human_kinds.append(entry.kind)
    assert human_kinds == [
        "typed_prompt",
        "relayed_prompt",
        "relayed_prompt",
        "wrapped_prompt",
        "wrapped_prompt",
        "wrapped_prompt",
        "typed_prompt",
    ]
    for entry in gathered.entries:
        if entry.kind in ("relayed_prompt", "wrapped_prompt"):
            assert entry.category == "directed_the_agent"


def test_a_projects_folder_read_in_place_is_pointed_at_as_claude_projects_and_only_chosen_sessions_are_read(
    tmp_path: Path,
) -> None:
    projects_folder = tmp_path / "home" / ".claude" / "projects"
    chosen = projects_folder / PROJECT_FOLDER_NAME / f"{CLAUDE_SESSION}.jsonl"
    chosen.parent.mkdir(parents=True)
    chosen.write_bytes((FIXTURES / "session-u.jsonl").read_bytes())
    subagent = chosen.with_suffix("") / "subagents" / "agent-example.jsonl"
    subagent.parent.mkdir(parents=True)
    subagent.write_bytes((FIXTURES / "session-u" / "subagents" / "agent-example.jsonl").read_bytes())
    other_session = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
    (projects_folder / PROJECT_FOLDER_NAME / f"{other_session}.jsonl").write_bytes(
        (FIXTURES / "typed_prompts.jsonl").read_bytes()
    )

    gathered = timeline_claude.entries_from_projects_folder(
        projects_folder, IN_CLAUDE_PROJECTS, PurePosixPath(), session_files=[chosen]
    )

    assert gathered.problems == []
    pointers = {(entry.raw_record.kept_in, str(entry.raw_record.path)) for entry in gathered.entries}
    assert pointers == {
        (IN_CLAUDE_PROJECTS, f"{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl"),
        (IN_CLAUDE_PROJECTS, f"{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}/subagents/agent-example.jsonl"),
    }


def write_transcript_lines(transcript: Path, lines: list[dict[str, object]]) -> None:
    """Write made-up entries as one transcript, making its folders."""
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))


def made_up_prompt(entry_id: str, session_id: str, minute: int) -> dict[str, object]:
    """A made-up prompt the person typed, in the shape Claude Code writes."""
    return {
        "type": "user",
        "uuid": entry_id,
        "sessionId": session_id,
        "timestamp": f"2026-03-11T09:{minute:02d}:00.000Z",
        "origin": {"kind": "human"},
        "message": {"role": "user", "content": f"Example prompt {entry_id}."},
    }


def test_a_session_kept_in_two_project_folders_gives_each_entry_once_from_the_first_by_path(tmp_path: Path) -> None:
    projects_folder = tmp_path / "projects"
    lines = [made_up_prompt("u-1", SESSION_A, 1), made_up_prompt("u-2", SESSION_A, 2)]
    # The second folder has only the first prompt, so its copy is not the
    # same file: each entry is kept from the first file that holds it.
    write_transcript_lines(projects_folder / "-work-b" / f"{SESSION_A}.jsonl", lines)
    write_transcript_lines(projects_folder / "-work-a" / f"{SESSION_A}.jsonl", lines[:1])

    gathered = timeline_claude.entries_from_projects_folder(projects_folder, IN_CLAUDE_PROJECTS, PurePosixPath())

    assert gathered.problems == []
    found = []
    for entry in gathered.entries:
        found.append((str(entry.raw_record.path), entry.position, entry.kind))
    assert sorted(found) == [
        (f"-work-a/{SESSION_A}.jsonl", 1, "typed_prompt"),
        (f"-work-b/{SESSION_A}.jsonl", 2, "typed_prompt"),
    ]


def test_a_fork_read_before_its_parent_still_leaves_the_parents_prompt_counted_in_the_parent(tmp_path: Path) -> None:
    # A forked session's copies of its parent's entries name the parent's
    # session, and are counted in the parent's file (human-action rule 0),
    # wherever the two files sort.
    projects_folder = tmp_path / "projects"
    write_transcript_lines(
        projects_folder / "-work-b" / f"{PARENT_SESSION}.jsonl", [made_up_prompt("u-1", PARENT_SESSION, 1)]
    )
    write_transcript_lines(
        projects_folder / "-work-a" / f"{FORK_SESSION}.jsonl",
        [made_up_prompt("u-1", PARENT_SESSION, 1), made_up_prompt("u-2", FORK_SESSION, 2)],
    )

    gathered = timeline_claude.entries_from_projects_folder(projects_folder, IN_CLAUDE_PROJECTS, PurePosixPath())

    typed_prompts = []
    for entry in gathered.entries:
        if entry.kind == "typed_prompt":
            typed_prompts.append((str(entry.raw_record.path), entry.position))
    assert sorted(typed_prompts) == [(f"-work-a/{FORK_SESSION}.jsonl", 2), (f"-work-b/{PARENT_SESSION}.jsonl", 1)]


# ---------------------------------------------------------------------------
# Rule 7: reads and changes of agent memory


@pytest.mark.parametrize(
    "path",
    [
        "/Users/ada/.claude/projects/-Users-ada-work/memory/SYNTHETIC-feedback.md",
        "/Users/ada/.claude/projects/-Users-ada-work/memory/MEMORY.md",
        "/Users/ada/.claude/projects/-Users-ada-work/memory/topics/SYNTHETIC.md",
        "/Users/ada/.claude/projects/-Users-ada-work/MEMORY.md",
        # Any config folder: CLAUDE_CONFIG_DIR, or another account's home.
        "/Volumes/elsewhere/claude-config/projects/-Users-ada-work/memory/SYNTHETIC.md",
        "/Users/grace/.claude/projects/-Users-grace-site/memory/SYNTHETIC.md",
        "~/.claude/projects/-Users-ada-work/memory/SYNTHETIC.md",
    ],
)
def test_a_file_under_projects_one_folder_memory_or_that_folders_memory_index_is_a_memory_path(path: str) -> None:
    assert timeline_claude.is_memory_path(path)


@pytest.mark.parametrize(
    "path",
    [
        # A memory folder that is not straight under projects/<one folder>/.
        "/Users/ada/notes/memory/SYNTHETIC.md",
        "/Users/ada/.claude/memory/SYNTHETIC.md",
        "/Users/ada/.claude/projects/a/b/memory/SYNTHETIC.md",
        # The memory folder itself, with no file in it.
        "/Users/ada/.claude/projects/-Users-ada-work/memory",
        # A memory index anywhere else.
        "/Users/ada/work/MEMORY.md",
        "/Users/ada/.claude/MEMORY.md",
        "/Users/ada/.claude/projects/a/b/MEMORY.md",
        "/Users/ada/.claude/projects/MEMORY.md",
        # Other files in a project folder.
        "/Users/ada/.claude/projects/-Users-ada-work/SYNTHETIC.jsonl",
        "/Users/ada/.claude/projects/-Users-ada-work/memory.md",
        "",
    ],
)
def test_a_lookalike_path_is_not_a_memory_path(path: str) -> None:
    assert not timeline_claude.is_memory_path(path)


def tool_call_line(entry_id: str, minute: int, tool_name: str, tool_input: object) -> dict[str, object]:
    """A made-up line on which the model asks for one tool, whose id is the line's own id."""
    return {
        "type": "assistant",
        "uuid": entry_id,
        "sessionId": CLAUDE_SESSION,
        "timestamp": f"2026-11-16T09:{minute:02d}:00.000Z",
        "message": {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": entry_id, "name": tool_name, "input": tool_input}],
        },
    }


def tool_result_line(entry_id: str, minute: int, tool_call_id: str) -> dict[str, object]:
    """A made-up line holding what came back from the tool call `tool_call_id`."""
    return {
        "type": "user",
        "uuid": entry_id,
        "sessionId": CLAUDE_SESSION,
        "timestamp": f"2026-11-16T09:{minute:02d}:30.000Z",
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": tool_call_id, "content": "SYNTHETIC"}],
        },
    }


MEMORY_FOLDER = f"/Users/ada/.claude/projects/{PROJECT_FOLDER_NAME}/memory"


def memory_accesses_of(log_directory: Path, calls: list[tuple[str, object]]) -> list[tuple[str, str | None]]:
    """Write one tool call and its result for each (tool, input), read the timeline's entries, and give each's mark."""
    lines = []
    for number, (tool_name, tool_input) in enumerate(calls, start=1):
        call_id = f"toolu_{number}"
        lines.append(tool_call_line(call_id, number, tool_name, tool_input))
        lines.append(tool_result_line(f"u-{number}", number, call_id))
    write_transcript(log_directory, lines)

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    assert gathered.problems == []
    marks = []
    for entry in sorted(gathered.entries, key=lambda entry: entry.position or 0):
        marks.append((entry.kind, entry.memory_access))
    return marks


def test_multiedit_and_notebookedit_of_a_memory_file_are_edits(log_directory: Path) -> None:
    marks = memory_accesses_of(
        log_directory,
        [
            ("MultiEdit", {"file_path": f"{MEMORY_FOLDER}/SYNTHETIC.md", "edits": []}),
            ("NotebookEdit", {"notebook_path": f"{MEMORY_FOLDER}/SYNTHETIC.ipynb", "new_source": "SYNTHETIC"}),
        ],
    )

    assert marks == [("tool_call", "edit"), ("tool_result", "edit"), ("tool_call", "edit"), ("tool_result", "edit")]


@pytest.mark.parametrize(
    "path",
    [
        "/Users/ada/notes/memory/SYNTHETIC.md",
        f"/Users/ada/.claude/projects/a/{PROJECT_FOLDER_NAME}/memory/SYNTHETIC.md",
        "/Users/ada/work/MEMORY.md",
    ],
)
def test_a_read_write_or_edit_of_a_lookalike_path_is_not_marked(log_directory: Path, path: str) -> None:
    marks = memory_accesses_of(
        log_directory,
        [
            ("Read", {"file_path": path}),
            ("Write", {"file_path": path, "content": "SYNTHETIC"}),
            ("Edit", {"file_path": path, "old_string": "SYNTHETIC", "new_string": "SYNTHETIC"}),
        ],
    )

    assert {memory_access for _, memory_access in marks} == {None}


def test_tools_that_are_not_a_read_write_or_edit_of_one_file_are_not_marked_even_on_the_memory_folder(
    log_directory: Path,
) -> None:
    # Known misses, in docs/attribution/timeline.md: a shell command or a
    # search over the memory folder is not read for paths.
    marks = memory_accesses_of(
        log_directory,
        [
            ("Bash", {"command": f"cat {MEMORY_FOLDER}/SYNTHETIC.md"}),
            ("Grep", {"pattern": "SYNTHETIC", "path": MEMORY_FOLDER}),
            ("Glob", {"pattern": "*.md", "path": MEMORY_FOLDER}),
            ("mcp__SYNTHETIC__read", {"file_path": f"{MEMORY_FOLDER}/SYNTHETIC.md"}),
            ("Read", {"file_path": 7}),
            ("Read", "SYNTHETIC input that is not an object"),
        ],
    )

    assert {memory_access for _, memory_access in marks} == {None}


# ---------------------------------------------------------------------------
# Reading each transcript once (goodall-z94t)


def test_each_transcript_line_is_parsed_once_for_its_labels_its_human_actions_and_its_entries(
    log_directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A busy Mac holds millions of transcript lines, and parsing each one
    # four times (twice for the human actions, once for the labels, once for
    # the entries) made the setup page's history path take minutes.
    transcript = copy_fixture(log_directory, "permission_decisions.jsonl")
    line_count = 0
    for line in transcript.read_text().splitlines():
        if line.strip() != "":
            line_count += 1
    parsed_lines: list[str] = []
    original_loads = json.loads

    def counting_loads(text: str | bytes, **keywords: object) -> object:
        parsed_lines.append(str(text))
        return original_loads(text, **keywords)  # type: ignore[arg-type]

    monkeypatch.setattr(json, "loads", counting_loads)

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    assert gathered.entries != []
    assert len(parsed_lines) == line_count


def test_reading_transcripts_reports_how_many_of_how_many_it_has_read(tmp_path: Path) -> None:
    """goodall-kei4: the setup page shows a progress bar while it reads, so the reader says how far it has got."""
    projects_folder = tmp_path / "projects"
    line = [made_up_prompt("u-1", SESSION_A, 1)]
    write_transcript_lines(projects_folder / "-work-a" / f"{SESSION_A}.jsonl", line)
    write_transcript_lines(projects_folder / "-work-b" / "bbbbbbbb-0000-4000-8000-000000000002.jsonl", line)
    reported: list[tuple[int, int]] = []

    timeline_claude.entries_from_projects_folder(
        projects_folder,
        IN_CLAUDE_PROJECTS,
        PurePosixPath(),
        on_progress=lambda done, total: reported.append((done, total)),
    )

    assert reported == [(0, 2), (1, 2), (2, 2)]


def assistant_line_naming(line_number: int, message_fields: dict[str, object]) -> dict[str, object]:
    """An assistant line at 09:35 plus `line_number` seconds whose message holds `message_fields`."""
    return {
        "type": "assistant",
        "uuid": f"a-{line_number}",
        "sessionId": CLAUDE_SESSION,
        "timestamp": f"2026-11-16T09:35:{line_number:02d}.000Z",
        "message": {"role": "assistant", **message_fields},
    }


def test_every_entry_of_an_assistant_line_takes_its_model_and_a_line_written_without_one_has_none(
    log_directory: Path,
) -> None:
    write_transcript(
        log_directory,
        [
            assistant_line_naming(
                1,
                {
                    "model": "claude-opus-5-5",
                    "content": [
                        {"type": "thinking", "thinking": "SYNTHETIC", "signature": "synthetic"},
                        {"type": "text", "text": "SYNTHETIC"},
                        {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {}},
                    ],
                },
            ),
            # No content blocks: the line is one entry, still written by the model.
            assistant_line_naming(2, {"model": "claude-fable-5-2", "content": []}),
            # Claude Code wrote these without calling a model, or the line does not say.
            assistant_line_naming(3, {"model": "<synthetic>", "content": [{"type": "text", "text": "SYNTHETIC"}]}),
            assistant_line_naming(4, {"model": "", "content": [{"type": "text", "text": "SYNTHETIC"}]}),
            assistant_line_naming(5, {"content": [{"type": "text", "text": "SYNTHETIC"}]}),
            assistant_line_naming(6, {"model": 7, "content": [{"type": "text", "text": "SYNTHETIC"}]}),
            assistant_line_naming(7, {"model": "SYNTHETIC-model", "content": [{"type": "text", "text": "SYNTHETIC"}]}),
            {
                "type": "user",
                "uuid": "u-8",
                "sessionId": CLAUDE_SESSION,
                "timestamp": "2026-11-16T09:35:08.000Z",
                # A model named on a user line is not who wrote it.
                "message": {
                    "role": "user",
                    "model": "claude-opus-5-5",
                    "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "SYNTHETIC"}],
                },
            },
        ],
    )

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    models = []
    for entry in sorted(gathered.entries, key=lambda entry: (entry.position or 0, entry.content_block or 0)):
        models.append((entry.position, entry.kind, entry.model))
    assert models == [
        (1, "thinking", "claude-opus-5-5"),
        (1, "message_text", "claude-opus-5-5"),
        (1, "tool_call", "claude-opus-5-5"),
        (2, "entry", "claude-fable-5-2"),
        (3, "message_text", None),
        (4, "message_text", None),
        (5, "message_text", None),
        (6, "message_text", None),
        (7, "message_text", "other_model"),
        (8, "tool_result", None),
    ]
    assert "SYNTHETIC" not in repr(gathered.entries)


def test_a_persons_prompt_has_no_model(log_directory: Path) -> None:
    copy_fixture(log_directory, "typed_prompts.jsonl")

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    prompts = [entry for entry in gathered.entries if entry.kind == "typed_prompt"]
    assert prompts != []
    assert {entry.model for entry in prompts} == {None}


# ---------------------------------------------------------------------------
# Rule 7: the backup that holds the memory just before a write or an edit

MEMORY_FILE = f"{MEMORY_FOLDER}/SYNTHETIC-feedback.md"
MEMORY_FILE_KEY = hashlib.sha256(MEMORY_FILE.encode("utf-8")).hexdigest()[:16]
CONFIG_COPY_FOLDER_NAME = "-Users-ada-.claude"


def snapshot_naming(version: int, minute: int) -> dict[str, object]:
    """A file-history snapshot line naming MEMORY_FILE's backup `version`, taken at `minute`."""
    return {
        "type": "file-history-snapshot",
        "messageId": f"prompt-{minute}",
        "snapshot": {
            "trackedFileBackups": {
                "SYNTHETIC-PATH/feedback.md": {
                    "backupFileName": f"{MEMORY_FILE_KEY}@v{version}",
                    "version": version,
                    "backupTime": f"2026-11-16T09:{minute:02d}:00.000Z",
                }
            }
        },
    }


def write_memory_backups(log_directory: Path, versions: list[int]) -> None:
    """Write MEMORY_FILE's backups, empty, where goodall copies Claude Code's."""
    backups = log_directory / "claude-config" / CONFIG_COPY_FOLDER_NAME / "file-history" / CLAUDE_SESSION
    backups.mkdir(parents=True)
    for version in versions:
        (backups / f"{MEMORY_FILE_KEY}@v{version}").write_text("")


def memory_before_by_line(entries: list[TimelineEntry]) -> dict[tuple[int | None, str], str | None]:
    """Each entry's backup pointer, as the backup's file name, by its (line, kind)."""
    found: dict[tuple[int | None, str], str | None] = {}
    for entry in entries:
        name = None
        if entry.memory_before is not None:
            assert entry.memory_before.kept_in == "log_directory"
            name = entry.memory_before.path.name
        found[(entry.position, entry.kind)] = name
    return found


def test_a_change_to_memory_points_at_the_latest_backup_taken_at_or_before_it(log_directory: Path) -> None:
    edit_input = {"file_path": MEMORY_FILE, "old_string": "SYNTHETIC", "new_string": "SYNTHETIC two"}
    write_transcript(
        log_directory,
        [
            tool_call_line("toolu_1", 1, "Edit", edit_input),
            tool_result_line("u-1", 1, "toolu_1"),
            snapshot_naming(2, 5),
            tool_call_line("toolu_2", 6, "Write", {"file_path": MEMORY_FILE, "content": "SYNTHETIC"}),
            tool_result_line("u-2", 6, "toolu_2"),
            tool_call_line("toolu_3", 7, "Read", {"file_path": MEMORY_FILE}),
            tool_result_line("u-3", 7, "toolu_3"),
        ],
    )
    write_memory_backups(log_directory, [1, 2])

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    assert gathered.problems == []
    assert memory_before_by_line(gathered.entries) == {
        (1, "tool_call"): f"{MEMORY_FILE_KEY}@v1",
        (2, "tool_result"): None,
        (4, "tool_call"): f"{MEMORY_FILE_KEY}@v2",
        (5, "tool_result"): None,
        (6, "tool_call"): None,
        (7, "tool_result"): None,
    }


def test_a_change_whose_backup_was_not_copied_or_never_existed_points_at_none(log_directory: Path) -> None:
    # A snapshot names version 2, but only version 1 was copied; the first
    # change has no version 1 either, as when the agent created the file.
    write_transcript(
        log_directory,
        [
            tool_call_line("toolu_1", 1, "Write", {"file_path": MEMORY_FILE, "content": "SYNTHETIC"}),
            snapshot_naming(2, 5),
            tool_call_line("toolu_2", 6, "Write", {"file_path": MEMORY_FILE, "content": "SYNTHETIC"}),
        ],
    )

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    assert memory_before_by_line(gathered.entries) == {(1, "tool_call"): None, (3, "tool_call"): None}


def test_a_subagents_change_to_memory_is_read_against_its_claude_sessions_snapshots(log_directory: Path) -> None:
    write_transcript(log_directory, [snapshot_naming(2, 5)])
    subagent = (
        log_directory / "transcripts" / PROJECT_FOLDER_NAME / CLAUDE_SESSION / "subagents" / "agent-example.jsonl"
    )
    subagent.parent.mkdir(parents=True)
    subagent.write_text(
        json.dumps(tool_call_line("toolu_1", 6, "Write", {"file_path": MEMORY_FILE, "content": "SYNTHETIC"})) + "\n"
    )
    write_memory_backups(log_directory, [1, 2])

    gathered = timeline_claude.entries_from_transcripts(log_directory)

    subagent_entries = [entry for entry in gathered.entries if entry.in_subagent]
    assert memory_before_by_line(subagent_entries) == {(1, "tool_call"): f"{MEMORY_FILE_KEY}@v2"}


def test_a_projects_folder_read_in_place_points_no_change_at_a_backup(tmp_path: Path) -> None:
    projects_folder = tmp_path / "projects"
    transcript = projects_folder / PROJECT_FOLDER_NAME / f"{CLAUDE_SESSION}.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text(
        json.dumps(tool_call_line("toolu_1", 1, "Write", {"file_path": MEMORY_FILE, "content": "SYNTHETIC"})) + "\n"
    )
    (tmp_path / "file-history" / CLAUDE_SESSION).mkdir(parents=True)
    (tmp_path / "file-history" / CLAUDE_SESSION / f"{MEMORY_FILE_KEY}@v1").write_text("")

    gathered = timeline_claude.entries_from_projects_folder(projects_folder, IN_CLAUDE_PROJECTS, PurePosixPath("."))

    assert [entry.memory_before for entry in gathered.entries] == [None]
