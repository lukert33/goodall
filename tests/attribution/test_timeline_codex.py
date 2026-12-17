"""Unit tests for goodall.attribution.timeline_codex: which entries copied Codex rollout files give.

The rollout files are synthetic fixtures with the shape of what codex-cli
0.171.0-alpha.13.2 wrote (tests/fixtures/codex_rollouts), placed where
goodall.capture.codex_family copies a thread to.
"""

import gzip
import json
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import pytest

from goodall.attribution import timeline_codex
from goodall.attribution.timeline import describe_event_address
from goodall.attribution.timeline_command import describe_pointer
from goodall.attribution.timeline_entries import TimelineEntry, entry_problems, event_address
from goodall.capture import codex_family

FIXTURES = Path(__file__).parent.parent / "fixtures" / "codex_rollouts"
THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"
ROLLOUT_NAME = f"rollout-2026-11-16T09-35-00-{THREAD}.jsonl"
DAY_FOLDER = Path("codex") / "sessions" / "2026" / "11" / "16"
ARCHIVE_FOLDER = Path("codex") / "archived_sessions"


@pytest.fixture
def log_directory(tmp_path: Path) -> Path:
    folder = tmp_path / "logs"
    folder.mkdir()
    return folder


def place(log_directory: Path, fixture_name: str, folder: Path = DAY_FOLDER, name: str = ROLLOUT_NAME) -> Path:
    """Copy one fixture into the log directory as a copied rollout file; return its path there."""
    rollout = log_directory / folder / name
    rollout.parent.mkdir(parents=True, exist_ok=True)
    rollout.write_bytes((FIXTURES / fixture_name).read_bytes())
    return rollout


def in_brief(entries: list[TimelineEntry]) -> list[tuple[int | None, str | None, str, str | None, int | None]]:
    """Each entry as (line, actor, kind, tool, content block), in line order."""
    brief = []
    for entry in sorted(entries, key=lambda entry: (entry.position or 0, entry.content_block or 0)):
        brief.append((entry.position, entry.actor, entry.kind, entry.tool, entry.content_block))
    return brief


def test_a_scripted_thread_gives_one_entry_for_each_response_item_and_none_for_its_duplicates(
    log_directory: Path,
) -> None:
    place(log_directory, "exec_thread.jsonl")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert gathered.problems == []
    assert in_brief(gathered.entries) == [
        (4, "harness", "entry", None, None),
        (5, "harness", "entry", None, None),
        (6, "harness", "entry", None, None),
        (7, None, "sdk_prompt", None, None),
        (9, "ai", "thinking", None, None),
        (10, "ai", "message_text", None, 0),
        (11, "ai", "tool_call", "exec", None),
        (13, "harness", "tool_result", "exec", None),
        (14, None, "unfamiliar_entry", None, None),
        (15, "ai", "message_text", None, 0),
        (15, "ai", "message_text", None, 1),
    ]


def test_a_prompt_in_an_interactive_thread_is_the_persons(log_directory: Path) -> None:
    place(log_directory, "tui_thread.jsonl")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    prompts = [entry for entry in gathered.entries if entry.position == 7]
    assert [(entry.actor, entry.kind, entry.category) for entry in prompts] == [
        ("human", "typed_prompt", "directed_the_agent")
    ]
    assert prompts[0].source_application == "codex_tui"
    assert prompts[0].label_rule == "codex_typed_prompt"


def test_injected_context_is_the_harness_and_not_the_person_in_an_interactive_thread(log_directory: Path) -> None:
    place(log_directory, "tui_thread.jsonl")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    context = [entry for entry in gathered.entries if entry.position == 6]
    assert [(entry.actor, entry.kind, entry.label_rule) for entry in context] == [
        ("harness", "entry", "codex_injected_context")
    ]


def test_a_prompt_in_a_thread_that_is_not_known_to_be_interactive_has_no_actor(log_directory: Path) -> None:
    rollout = place(log_directory, "tui_thread.jsonl")
    rollout.write_text(rollout.read_text().replace('"codex-tui"', '"some-new-app"'))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    prompt = [entry for entry in gathered.entries if entry.position == 7][0]
    assert (prompt.actor, prompt.kind, prompt.source_application) == (None, "sdk_prompt", "other_source_application")


def test_a_prompt_typed_in_the_chatgpt_apps_codex_is_the_persons_and_names_codex_desktop(log_directory: Path) -> None:
    rollout = place(log_directory, "tui_thread.jsonl")
    rollout.write_text(rollout.read_text().replace('"codex-tui"', '"Codex Desktop"'))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    prompt = [entry for entry in gathered.entries if entry.position == 7][0]
    assert (prompt.actor, prompt.kind, prompt.label_rule) == ("human", "typed_prompt", "codex_typed_prompt")
    assert {entry.source_application for entry in gathered.entries} == {"codex_desktop"}


def test_a_subagent_prompt_in_codex_desktop_has_no_actor(log_directory: Path) -> None:
    rollout = place(log_directory, "tui_thread.jsonl")
    text = rollout.read_text().replace('"codex-tui"', '"Codex Desktop"')
    rollout.write_text(text.replace('"thread_source": "user"', '"thread_source": "subagent"'))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    prompt = [entry for entry in gathered.entries if entry.position == 7][0]
    assert (prompt.actor, prompt.kind, prompt.source_application) == (None, "sdk_prompt", "codex_desktop")


def test_a_prompt_in_a_subagents_thread_has_no_actor(log_directory: Path) -> None:
    rollout = place(log_directory, "tui_thread.jsonl")
    rollout.write_text(rollout.read_text().replace('"thread_source": "user"', '"thread_source": "subagent"'))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    prompt = [entry for entry in gathered.entries if entry.position == 7][0]
    assert (prompt.actor, prompt.kind) == (None, "sdk_prompt")


def test_every_entry_of_a_subagents_rollout_is_in_a_subagent(log_directory: Path) -> None:
    place(log_directory, "subagent_thread.jsonl")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert len(gathered.entries) == 8
    assert {entry.in_subagent for entry in gathered.entries} == {True}


def test_no_user_message_after_the_parents_session_meta_in_a_subagents_rollout_is_the_persons(
    log_directory: Path,
) -> None:
    place(log_directory, "subagent_thread.jsonl")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    prompts = [entry for entry in gathered.entries if entry.position in (7, 13)]
    assert [(entry.position, entry.actor, entry.kind, entry.label_rule) for entry in prompts] == [
        (7, None, "sdk_prompt", "codex_scripted_prompt"),
        (13, None, "sdk_prompt", "codex_scripted_prompt"),
    ]
    assert "human" not in {entry.actor for entry in gathered.entries}


def test_history_replayed_into_a_subagents_rollout_is_the_harness_and_holds_no_prompt(log_directory: Path) -> None:
    place(log_directory, "subagent_thread_with_replayed_history.jsonl")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    replayed = [entry for entry in gathered.entries if entry.label_rule == "codex_replayed_from_parent"]
    assert in_brief(replayed) == [
        (4, "harness", "entry", None, None),
        (5, "harness", "entry", None, None),
        (6, "harness", "message_text", None, 0),
        (7, "harness", "tool_call", "spawn_agent", None),
        (9, "harness", "entry", None, None),
    ]
    # Everything from the hand-over on is labeled by the other rules, as before.
    own = [entry for entry in gathered.entries if entry.label_rule != "codex_replayed_from_parent"]
    assert in_brief(own) == [
        (12, "harness", "entry", None, None),
        (14, "ai", "entry", None, None),
        (15, "ai", "tool_call", "exec", None),
        (16, "harness", "tool_result", "exec", None),
        (17, "ai", "message_text", None, 0),
    ]
    assert {entry.in_subagent for entry in gathered.entries} == {True}
    assert {entry.category for entry in replayed} == {None}


def test_the_hand_over_is_found_by_each_records_ordinal_and_not_by_its_line(log_directory: Path) -> None:
    rollout = place(log_directory, "subagent_thread_with_replayed_history.jsonl")
    records = [json.loads(line) for line in rollout.read_text().splitlines()]
    # Ordinals that do not match line numbers: the hand-over moves to the
    # record whose ordinal is the start ordinal, wherever its line is.
    for record in records:
        record["ordinal"] += 100
    records[0]["payload"]["subagent_history_start_ordinal"] = 105
    rollout.write_text("".join(json.dumps(record) + "\n" for record in records))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    replayed_lines = []
    for entry in gathered.entries:
        if entry.label_rule == "codex_replayed_from_parent":
            replayed_lines.append(entry.position)
    assert replayed_lines == [4, 5]


def test_a_rollout_without_a_start_ordinal_or_a_record_without_an_ordinal_is_not_marked_replayed(
    log_directory: Path,
) -> None:
    rollout = place(log_directory, "subagent_thread_with_replayed_history.jsonl")
    records = [json.loads(line) for line in rollout.read_text().splitlines()]
    # A record with no ordinal cannot be placed before the hand-over.
    del records[4]["ordinal"]
    # A start ordinal that is not a whole number is not one.
    records[0]["payload"]["subagent_history_start_ordinal"] = True
    rollout.write_text("".join(json.dumps(record) + "\n" for record in records))
    gathered = timeline_codex.entries_from_rollouts(log_directory)
    assert "codex_replayed_from_parent" not in {entry.label_rule for entry in gathered.entries}

    records[0]["payload"]["subagent_history_start_ordinal"] = 9
    rollout.write_text("".join(json.dumps(record) + "\n" for record in records))
    gathered = timeline_codex.entries_from_rollouts(log_directory)
    replayed_lines = []
    for entry in gathered.entries:
        if entry.label_rule == "codex_replayed_from_parent":
            replayed_lines.append(entry.position)
    assert replayed_lines == [4, 6, 7, 9]


def test_a_replayed_compaction_or_unfamiliar_item_is_the_harness_and_keeps_its_kind(log_directory: Path) -> None:
    rollout = place(log_directory, "subagent_thread_with_replayed_history.jsonl")
    records = [json.loads(line) for line in rollout.read_text().splitlines()]
    # Before the hand-over: a compaction in the parent, and an item no rule knows.
    records[5] = {
        "timestamp": records[5]["timestamp"],
        "type": "compacted",
        "ordinal": records[5]["ordinal"],
        "payload": {"message": "", "replacement_history": []},
    }
    records[6]["payload"] = {"type": "fixture_unknown_item", "id": "x_1"}
    rollout.write_text("".join(json.dumps(record) + "\n" for record in records))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    changed = [entry for entry in gathered.entries if entry.position in (6, 7)]
    assert [(entry.position, entry.actor, entry.kind, entry.label_rule) for entry in changed] == [
        (6, "harness", "entry", "codex_replayed_from_parent"),
        (7, "harness", "unfamiliar_entry", "codex_replayed_from_parent"),
    ]


def test_a_start_ordinal_that_is_not_a_whole_number_marks_nothing(log_directory: Path) -> None:
    rollout = place(log_directory, "subagent_thread_with_replayed_history.jsonl")
    records = [json.loads(line) for line in rollout.read_text().splitlines()]
    records[0]["payload"]["subagent_history_start_ordinal"] = 9.0
    rollout.write_text("".join(json.dumps(record) + "\n" for record in records))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert "codex_replayed_from_parent" not in {entry.label_rule for entry in gathered.entries}


def test_only_the_rollouts_own_session_meta_gives_the_start_ordinal(log_directory: Path) -> None:
    rollout = place(log_directory, "subagent_thread_with_replayed_history.jsonl")
    records = [json.loads(line) for line in rollout.read_text().splitlines()]
    # The parent's session_meta, second in the file, is not the rollout's own.
    records[1]["payload"]["subagent_history_start_ordinal"] = records[0]["payload"].pop(
        "subagent_history_start_ordinal"
    )
    rollout.write_text("".join(json.dumps(record) + "\n" for record in records))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert "codex_replayed_from_parent" not in {entry.label_rule for entry in gathered.entries}


def test_a_rollout_whose_own_source_names_a_subagent_is_in_a_subagent_without_a_thread_source(
    log_directory: Path,
) -> None:
    rollout = place(log_directory, "subagent_thread.jsonl")
    rollout.write_text(rollout.read_text().replace(', "thread_source": "subagent"', ""))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert {entry.in_subagent for entry in gathered.entries} == {True}
    assert "human" not in {entry.actor for entry in gathered.entries}


def test_a_rollout_whose_own_source_is_a_subagent_string_is_in_a_subagent(log_directory: Path) -> None:
    rollout = place(log_directory, "subagent_thread.jsonl")
    lines = rollout.read_text().splitlines()
    own_meta = json.loads(lines[0])
    own_meta["payload"]["source"] = "subagent_thread_spawn"
    del own_meta["payload"]["thread_source"]
    rollout.write_text("\n".join([json.dumps(own_meta), *lines[1:]]) + "\n")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert {entry.in_subagent for entry in gathered.entries} == {True}


def test_a_main_threads_entries_are_not_in_a_subagent_even_after_a_later_subagent_session_meta(
    log_directory: Path,
) -> None:
    rollout = place(log_directory, "tui_thread.jsonl")
    lines = rollout.read_text().splitlines()
    later_meta = json.loads(lines[0])
    later_meta["payload"]["thread_source"] = "subagent"
    later_meta["payload"]["source"] = {"subagent": {"thread_spawn": {"depth": 1}}}
    rollout.write_text("\n".join([lines[0], json.dumps(later_meta), *lines[1:]]) + "\n")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert {entry.in_subagent for entry in gathered.entries} == {False}
    prompt = [entry for entry in gathered.entries if entry.position == 8][0]
    assert (prompt.actor, prompt.kind) == ("human", "typed_prompt")


def test_a_compaction_is_one_entry_by_the_model_and_the_history_it_replaced_is_not_read_again(
    log_directory: Path,
) -> None:
    place(log_directory, "compacted_thread.jsonl")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert gathered.problems == []
    assert in_brief(gathered.entries) == [
        (4, "harness", "entry", None, None),
        (5, None, "sdk_prompt", None, None),
        (6, "ai", "thinking", None, None),
        (7, "ai", "tool_call", "exec", None),
        (8, "harness", "tool_result", "exec", None),
        (10, "ai", "entry", None, None),
        (14, "ai", "message_text", None, 0),
    ]
    compaction = [entry for entry in gathered.entries if entry.position == 10][0]
    assert compaction.label_rule == "codex_compaction"


def test_a_message_from_another_agent_is_one_entry_by_an_agent_and_its_metadata_is_in_none(
    log_directory: Path,
) -> None:
    place(log_directory, "agent_message_thread.jsonl")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert gathered.problems == []
    assert in_brief(gathered.entries) == [
        (4, None, "sdk_prompt", None, None),
        (5, "ai", "tool_call", "spawn_agent", None),
        (6, "harness", "tool_result", "spawn_agent", None),
        (9, "ai", "entry", None, None),
        (10, "ai", "message_text", None, 0),
    ]
    message = [entry for entry in gathered.entries if entry.position == 9][0]
    assert message.label_rule == "codex_agent_message"


def test_a_function_call_whose_name_goodall_does_not_list_is_an_other_tool_call_by_the_model(
    log_directory: Path,
) -> None:
    rollout = place(log_directory, "agent_message_thread.jsonl")
    rollout.write_text(rollout.read_text().replace('"spawn_agent"', '"SYNTHETIC_private_tool"'))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    calls = [entry for entry in gathered.entries if entry.position in (5, 6)]
    assert [(entry.actor, entry.kind, entry.tool, entry.label_rule) for entry in calls] == [
        ("ai", "tool_call", "other_tool", "codex_model_output"),
        ("harness", "tool_result", "other_tool", "codex_tool_output"),
    ]
    shown = repr(gathered.entries)
    for private_text in ("SYNTHETIC_private_tool", "Fixture task", "Fixture spawn result", "collaboration"):
        assert private_text not in shown


def test_no_text_or_agent_path_from_a_compaction_or_an_agent_message_is_in_an_entry(log_directory: Path) -> None:
    place(log_directory, "compacted_thread.jsonl")
    place(log_directory, "agent_message_thread.jsonl", name=ROLLOUT_NAME.replace("5f60", "5f61"))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    shown = repr(gathered.entries) + repr(gathered.problems)
    for private_text in ("Fixture", "fixture_helper", "/root", "win_1", "fixture-model"):
        assert private_text not in shown


def test_every_entry_passes_the_column_rule_and_points_into_its_copy(log_directory: Path) -> None:
    place(log_directory, "exec_thread.jsonl")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    for entry in gathered.entries:
        assert entry_problems(entry) == []
        assert entry.source == "codex"
        assert entry.raw_record.kept_in == "log_directory"
        assert entry.raw_record.path.as_posix() == f"codex/sessions/2026/11/16/{ROLLOUT_NAME}"
    assert {entry.source_application for entry in gathered.entries} == {"codex_exec"}


def test_a_thread_copied_before_and_after_it_was_archived_is_read_once_from_the_archive(log_directory: Path) -> None:
    place(log_directory, "exec_thread.jsonl")
    place(log_directory, "exec_thread.jsonl", ARCHIVE_FOLDER)

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert {entry.raw_record.path.parent.as_posix() for entry in gathered.entries} == {"codex/archived_sessions"}
    assert len(gathered.entries) == 11


# A compressed rollout (`.jsonl.zst`) is read with the standard library's
# compression.zstd, which Python has from 3.14 (rule 7). Both kinds of
# Python are played here on any Python, as tests/capture/test_codex_family.py
# plays them: `standard_library_zstd` is replaced, with nothing for one and
# with gzip standing in for zstd for the other.


@pytest.fixture
def without_zstd(monkeypatch: pytest.MonkeyPatch) -> None:
    """Goodall runs on a Python without compression.zstd, as on 3.12 and 3.13."""
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: None)


@pytest.fixture
def with_zstd_stand_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Goodall runs on a Python with compression.zstd, played here by gzip, which every Python has."""
    stand_in = SimpleNamespace(
        ZstdFile=lambda raw: gzip.GzipFile(fileobj=raw, mode="rb"),
        ZstdError=gzip.BadGzipFile,
    )
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: stand_in)


def place_compressed(log_directory: Path, compressed: bytes) -> Path:
    """Place a compressed rollout file, holding `compressed`, where a plain copy of the thread would be."""
    rollout = log_directory / DAY_FOLDER / (ROLLOUT_NAME + codex_family.COMPRESSED_SUFFIX)
    rollout.parent.mkdir(parents=True, exist_ok=True)
    rollout.write_bytes(compressed)
    return rollout


@pytest.mark.usefixtures("without_zstd")
def test_without_zstd_a_compressed_rollout_file_is_passed_over_and_said_so_without_its_name(
    log_directory: Path,
) -> None:
    place(log_directory, "exec_thread.jsonl", name=ROLLOUT_NAME + ".zst")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert gathered.entries == []
    assert len(gathered.problems) == 1
    assert "compressed" in gathered.problems[0]
    assert THREAD not in gathered.problems[0]


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_compressed_rollout_gives_the_entries_and_line_numbers_the_plain_file_gives(
    log_directory: Path, tmp_path: Path
) -> None:
    plain_folder = tmp_path / "plain"
    plain_folder.mkdir()
    place(plain_folder, "exec_thread.jsonl")
    plain = timeline_codex.entries_from_rollouts(plain_folder)
    contents = (FIXTURES / "exec_thread.jsonl").read_bytes()
    place_compressed(log_directory, gzip.compress(contents))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert gathered.problems == []
    assert gathered.without_a_time == plain.without_a_time
    assert in_brief(gathered.entries) == in_brief(plain.entries)
    assert {entry.raw_record.path.name for entry in gathered.entries} == {ROLLOUT_NAME + ".zst"}


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_damaged_compressed_rollout_is_a_problem_without_its_name_and_the_rest_are_read(
    log_directory: Path,
) -> None:
    place_compressed(log_directory, gzip.compress(b'{"timestamp": "x"}\n' * 50)[:40])
    place(log_directory, "exec_thread.jsonl", name=ROLLOUT_NAME.replace("09-35-00", "10-00-00"))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert len(gathered.entries) == 11
    assert len(gathered.problems) == 1
    assert "damaged" in gathered.problems[0]
    assert THREAD not in gathered.problems[0]


@pytest.mark.parametrize("zstd_fixture", ["with_zstd_stand_in", "without_zstd"])
def test_a_rollout_kept_both_plain_and_compressed_is_read_once_from_the_plain_file_on_every_python(
    log_directory: Path, zstd_fixture: str, request: pytest.FixtureRequest
) -> None:
    # Its event addresses then stay the same after Codex compresses it.
    request.getfixturevalue(zstd_fixture)
    place(log_directory, "exec_thread.jsonl")
    place_compressed(log_directory, gzip.compress((FIXTURES / "exec_thread.jsonl").read_bytes()))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert gathered.problems == []
    assert len(gathered.entries) == 11
    assert {entry.raw_record.path.name for entry in gathered.entries} == {ROLLOUT_NAME}


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_a_damaged_compressed_copy_does_not_hide_a_whole_plain_copy_of_the_same_rollout(log_directory: Path) -> None:
    place(log_directory, "exec_thread.jsonl")
    place_compressed(log_directory, gzip.compress((FIXTURES / "exec_thread.jsonl").read_bytes())[:40])

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert gathered.problems == []
    assert len(gathered.entries) == 11


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_a_rollout_compressed_in_the_archive_and_in_no_other_copy_is_read_from_the_archive(
    log_directory: Path,
) -> None:
    compressed = gzip.compress((FIXTURES / "exec_thread.jsonl").read_bytes())
    place_compressed(log_directory, compressed)
    archived = log_directory / ARCHIVE_FOLDER / (ROLLOUT_NAME + codex_family.COMPRESSED_SUFFIX)
    archived.parent.mkdir(parents=True)
    archived.write_bytes(compressed)

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert gathered.problems == []
    assert {entry.raw_record.path.as_posix() for entry in gathered.entries} == {
        (ARCHIVE_FOLDER / (ROLLOUT_NAME + ".zst")).as_posix()
    }
    assert len(gathered.entries) == 11


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_a_place_in_a_compressed_rollout_is_described_as_a_line(log_directory: Path) -> None:
    place_compressed(log_directory, gzip.compress((FIXTURES / "exec_thread.jsonl").read_bytes()))

    [first, *_] = sorted(
        timeline_codex.entries_from_rollouts(log_directory).entries, key=lambda entry: entry.position or 0
    )

    assert first.position is not None
    assert f", line {first.position}" in describe_pointer(first)
    assert f", line {first.position}" in describe_event_address(event_address(first))


@pytest.mark.skipif(codex_family.standard_library_zstd() is None, reason="this Python has no compression.zstd")
def test_a_rollout_compressed_with_real_zstd_is_read(log_directory: Path) -> None:
    zstd = codex_family.standard_library_zstd()
    assert zstd is not None
    contents = (FIXTURES / "exec_thread.jsonl").read_bytes()
    place_compressed(log_directory, zstd.compress(contents))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert gathered.problems == []
    assert len(gathered.entries) == 11


def test_a_line_with_no_time_or_no_json_is_counted_and_in_no_entry(log_directory: Path) -> None:
    rollout = place(log_directory, "exec_thread.jsonl")
    lines = rollout.read_text().splitlines()
    record = json.loads(lines[8])
    del record["timestamp"]
    lines[8] = json.dumps(record)
    lines[9] = "not json"
    rollout.write_text("\n".join(lines) + "\n")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert gathered.without_a_time == 2
    assert [entry for entry in gathered.entries if entry.position in (9, 10)] == []


def test_no_text_from_a_rollout_file_is_in_an_entry_or_a_problem(log_directory: Path) -> None:
    place(log_directory, "exec_thread.jsonl")

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    shown = repr(gathered.entries) + repr(gathered.problems)
    for private_text in ("Fixture", "echo", "/Users/ada"):
        assert private_text not in shown


def test_a_log_directory_with_no_codex_copies_gives_nothing(log_directory: Path) -> None:
    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert (gathered.entries, gathered.problems, gathered.without_a_time) == ([], [], 0)


def rollout_records(records: list[tuple[str, dict[str, object]]], session_meta: dict[str, object]) -> str:
    """A rollout file's text: its own session_meta, then each (type, payload) a second apart, numbered by ordinal."""
    lines = [{"timestamp": "2026-11-16T09:35:00.000Z", "type": "session_meta", "ordinal": 0, "payload": session_meta}]
    for ordinal, (record_type, payload) in enumerate(records, start=1):
        lines.append(
            {
                "timestamp": f"2026-11-16T09:35:{ordinal:02d}.000Z",
                "type": record_type,
                "ordinal": ordinal,
                "payload": payload,
            }
        )
    return "".join(json.dumps(line) + "\n" for line in lines)


INTERACTIVE_THREAD: dict[str, object] = {
    "id": THREAD,
    "originator": "codex-tui",
    "source": "cli",
    "thread_source": "user",
}


def assistant_says(text: str) -> tuple[str, dict[str, object]]:
    return (
        "response_item",
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]},
    )


def turn_context_naming(model: str) -> tuple[str, dict[str, object]]:
    return ("turn_context", {"turn_id": "turn", "model": model})


def models_by_line(entries: list[TimelineEntry]) -> list[tuple[int | None, str, str | None]]:
    """Each entry as (line, kind, model), in line order."""
    found = []
    for entry in sorted(entries, key=lambda entry: (entry.position or 0, entry.content_block or 0)):
        found.append((entry.position, entry.kind, entry.model))
    return found


def test_each_entry_the_model_wrote_takes_the_model_of_the_last_turn_context_before_it(log_directory: Path) -> None:
    rollout = place(log_directory, "tui_thread.jsonl")
    rollout.write_text(
        rollout_records(
            [
                # Line 2: before any turn_context, no model is known.
                assistant_says("SYNTHETIC"),
                turn_context_naming("gpt-6-luna"),
                (
                    "response_item",
                    {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Hi"}]},
                ),
                ("response_item", {"type": "reasoning", "summary": [], "encrypted_content": "Zml4dHVyZQ=="}),
                ("response_item", {"type": "custom_tool_call", "call_id": "call_1", "name": "exec", "input": "ls"}),
                ("response_item", {"type": "custom_tool_call_output", "call_id": "call_1", "output": "SYNTHETIC"}),
                # Line 8: an assistant message with no output_text is one entry.
                ("response_item", {"type": "message", "role": "assistant", "content": []}),
                ("response_item", {"type": "message", "role": "developer", "content": []}),
                turn_context_naming("SYNTHETIC-model-for-a-client"),
                assistant_says("SYNTHETIC"),
                # A turn_context that names no model leaves none known.
                ("turn_context", {"turn_id": "turn"}),
                assistant_says("SYNTHETIC"),
            ],
            INTERACTIVE_THREAD,
        )
    )

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert models_by_line(gathered.entries) == [
        (2, "message_text", None),
        (4, "typed_prompt", None),
        (5, "thinking", "gpt-6-luna"),
        (6, "tool_call", "gpt-6-luna"),
        (7, "tool_result", None),
        (8, "entry", "gpt-6-luna"),
        (9, "entry", None),
        (11, "message_text", "other_model"),
        (13, "message_text", None),
    ]
    assert "SYNTHETIC" not in repr(gathered.entries)


def test_a_compaction_takes_the_model_and_a_message_from_another_agent_does_not(log_directory: Path) -> None:
    place(log_directory, "compacted_thread.jsonl")
    place(log_directory, "agent_message_thread.jsonl", name=ROLLOUT_NAME.replace("5f60", "5f61"))

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    by_rule = {}
    for entry in gathered.entries:
        by_rule[entry.label_rule] = entry.model
    assert by_rule["codex_compaction"] == "gpt-6-luna"
    assert by_rule["codex_agent_message"] is None


def test_a_subagent_takes_its_model_only_from_its_own_turn_contexts_and_replayed_entries_have_none(
    log_directory: Path,
) -> None:
    rollout = place(log_directory, "subagent_thread_with_replayed_history.jsonl")
    subagent_thread = {
        "id": THREAD,
        "originator": "Codex Desktop",
        "source": {"subagent": {"thread_spawn": {"depth": 1}}},
        "thread_source": "subagent",
        # Ordinals 1 to 3 are the parent's history, replayed.
        "subagent_history_start_ordinal": 4,
    }
    rollout.write_text(
        rollout_records(
            [
                turn_context_naming("SYNTHETIC-parent-model"),
                assistant_says("SYNTHETIC"),
                ("compacted", {"message": ""}),
                # The subagent's own records: none of its turn_contexts has come yet.
                assistant_says("SYNTHETIC"),
                turn_context_naming("gpt-6-luna"),
                assistant_says("SYNTHETIC"),
            ],
            subagent_thread,
        )
    )

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert models_by_line(gathered.entries) == [
        (3, "message_text", None),
        (4, "entry", None),
        (5, "message_text", None),
        (7, "message_text", "gpt-6-luna"),
    ]


# Rule 13: a thread made with `codex fork` holds only what happened after
# the fork, and its own session_meta names the thread it carries on from
# (`history_base`). The made-up fork and the thread it was forked from:
FORKED_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f71"
FORKED_ROLLOUT_NAME = f"rollout-2026-11-16T09-40-00-{FORKED_THREAD}.jsonl"
FORK_KIND = "forked_from_thread_not_in_timeline"


def forks_in(entries: list[TimelineEntry]) -> list[TimelineEntry]:
    return [entry for entry in entries if entry.kind == FORK_KIND]


def test_a_fork_whose_parent_thread_is_not_copied_says_so_at_its_own_session_meta(log_directory: Path) -> None:
    place(log_directory, "forked_thread.jsonl", name=FORKED_ROLLOUT_NAME)

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    forks = forks_in(gathered.entries)
    assert [(entry.position, entry.actor, entry.label_rule, entry.content_block) for entry in forks] == [
        (1, "harness", None, None)
    ]
    fork = forks[0]
    assert fork.started_at.isoformat() == "2026-11-16T09:40:00.100000+00:00"
    assert (fork.source, fork.source_application, fork.in_subagent, fork.model) == (
        "codex",
        "codex_tui",
        False,
        None,
    )
    assert entry_problems(fork) == []
    # The rest of the fork is read as any thread is, its lines numbered from 1
    # though its ordinals begin at 18.
    assert in_brief(gathered.entries) == [
        (1, "harness", FORK_KIND, None, None),
        (4, "human", "typed_prompt", None, None),
        (6, "ai", "thinking", None, None),
        (7, "ai", "message_text", None, 0),
    ]
    assert "Fixture" not in repr(gathered.entries)


def test_a_fork_whose_parent_thread_is_copied_too_says_nothing(log_directory: Path) -> None:
    place(log_directory, "tui_thread.jsonl")
    place(log_directory, "forked_thread.jsonl", name=FORKED_ROLLOUT_NAME)

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert forks_in(gathered.entries) == []


def test_a_fork_whose_parent_thread_is_copied_only_to_the_archive_says_nothing(log_directory: Path) -> None:
    place(log_directory, "tui_thread.jsonl", ARCHIVE_FOLDER)
    place(log_directory, "forked_thread.jsonl", name=FORKED_ROLLOUT_NAME)

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert forks_in(gathered.entries) == []


def test_a_fork_whose_parent_thread_is_in_the_folder_but_not_chosen_says_so(log_directory: Path) -> None:
    # A preview reads only the threads the backfill chose: one left out is not in the timeline.
    codex_folder = log_directory / "codex"
    place(log_directory, "tui_thread.jsonl")
    place(log_directory, "forked_thread.jsonl", name=FORKED_ROLLOUT_NAME)

    only_the_fork = timeline_codex.entries_from_codex_folder(
        codex_folder, "codex_home", PurePosixPath(), [FORKED_THREAD]
    )
    both = timeline_codex.entries_from_codex_folder(
        codex_folder, "codex_home", PurePosixPath(), [FORKED_THREAD, THREAD]
    )

    assert [entry.position for entry in forks_in(only_the_fork.entries)] == [1]
    assert forks_in(both.entries) == []


def test_a_subagent_that_replays_its_parents_history_is_not_a_fork_without_its_start(log_directory: Path) -> None:
    # Both name the thread they came from in `forked_from_id`, but neither
    # carries on from that thread's file: each repeats its parent's history.
    place(log_directory, "subagent_thread.jsonl")
    place(log_directory, "subagent_thread_with_replayed_history.jsonl", name=FORKED_ROLLOUT_NAME)

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert forks_in(gathered.entries) == []


def test_a_fork_whose_history_base_names_no_thread_says_so_and_a_later_session_meta_is_not_read(
    log_directory: Path,
) -> None:
    unnamed = place(log_directory, "tui_thread.jsonl")
    unnamed.write_text(
        rollout_records([assistant_says("SYNTHETIC")], {**INTERACTIVE_THREAD, "history_base": {"end_byte_offset": 1}})
    )
    later = place(log_directory, "tui_thread.jsonl", name=FORKED_ROLLOUT_NAME)
    later.write_text(
        rollout_records(
            [("session_meta", {"id": "019ae5b2-0000-7000-8000-00000000fa7e", "history_base": {"thread_id": "x"}})],
            {**INTERACTIVE_THREAD, "id": FORKED_THREAD},
        )
    )

    gathered = timeline_codex.entries_from_rollouts(log_directory)

    assert [entry.raw_record.path.name for entry in forks_in(gathered.entries)] == [ROLLOUT_NAME]
