"""The tier of `goodall export metadata` that holds the records of the highlighted steps, redacted.

Asked for with `--highlighted-records` (docs/export/metadata-export.md,
"The tiers"). The tests drive goodall the way a person would, through
`cli.main`:

- over a preview of the made-up history in tests/claude_code_history.py,
  with one highlight on the tool call the person rejected, to show that
  the highlighted step's record is there and nothing from any other step;
- over a preview of the made-up corpus in tests/export/redaction_corpus.py,
  highlighted from its first line to its last, to show that every private
  item planted in it is gone from every file of the export, and that the
  raw records are byte for byte what they were;
- over an eval, to show the tier reads the log directory's copies too and
  holds the annotations recorded at the time, the tier below it.

Every word in every record is made up.
"""

import hashlib
import json
import os
from datetime import timedelta
from pathlib import Path

import pytest
from redaction_corpus import CORPUS_SESSION, PLANTED_ITEMS, TERM_LIST_TEXT, corpus_entry, corpus_transcript_entries
from test_export_metadata import (
    BLOCK_END,
    PROMPT_TEXT,
    REPLY_TEXT,
    SESSION_ID,
    TEXTS_IN_THE_HISTORY,
    EvalAccount,
    GoodallRun,
    eval_account,
    eval_with_a_note_and_a_mistake,
    everything_written_in,
    exported_timeline,
    fake_runner,
    run_goodall,
)

from claude_code_history import SyntheticHistory, encoded_project_folder_name, set_up_goodall, write_synthetic_history
from goodall.core import exit_codes
from goodall.core.runner import RealRunner
from goodall.export.metadata_export import redacted_record
from goodall.export.redaction import Redactor

# Imported so pytest finds the fixture; named here so the import is used.
EVAL_ACCOUNT_FIXTURE = eval_account

SINCE = "2026-11-28"

# The tool call the person rejected, as the made-up history writes it.
REJECTED_WRITE_INPUT = {"file_path": "config.yml", "content": "example: true\n"}


@pytest.fixture
def history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SyntheticHistory:
    written = write_synthetic_history(tmp_path / "home")
    monkeypatch.setenv("HOME", str(written.home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(written.claude_config_folder))
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    return written


def rejected_write_address(history: SyntheticHistory) -> tuple[str, int]:
    """The transcript path, inside the projects folder, and the line of the Write call the person rejected."""
    session = history.sessions["main_checkout"]
    assert session.transcript is not None
    lines = session.transcript.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        record = json.loads(line)
        content = record["message"]["content"]
        if record["type"] == "assistant" and isinstance(content, list) and content[0].get("id") == "toolu_example_12":
            return f"{encoded_project_folder_name(session.cwd)}/{session.id}.jsonl", number
    raise AssertionError("the made-up history has no rejected Write call")


def write_highlight_file(folder: Path, kept_in: str, path: str, first_line: int, last_line: int | None = None) -> Path:
    """An incident file of version 4 with one highlight: a step, or a range from one line to another."""
    last = ""
    if last_line is not None:
        last = f'last = {{ kept_in = "{kept_in}", path = "{path}", position = {last_line} }}\n'
    incident = folder / "incident.toml"
    incident.write_text(
        f"""schema_version = 4

[[highlight]]
first = {{ kept_in = "{kept_in}", path = "{path}", position = {first_line} }}
{last}""",
        encoding="utf-8",
    )
    return incident


def strings_in(value: object) -> list[str]:
    """Every text inside a JSON value, keys included, as a reader of the parsed file would see them."""
    found: list[str] = []
    if isinstance(value, str):
        found.append(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            found.append(str(key))
            found.extend(strings_in(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(strings_in(item))
    return found


def everything_readable_in(folder: Path) -> str:
    """Every file's bytes, and every text of timeline.json as parsed, so an escape in JSON hides nothing."""
    parsed = json.loads((folder / "timeline.json").read_text(encoding="utf-8"))
    return everything_written_in(folder) + "\n" + "\n".join(strings_in(parsed))


def fingerprints(folder: Path) -> dict[str, str]:
    """A fingerprint of every file under `folder`, by its path, to show that nothing changed."""
    found = {}
    for file in sorted(folder.rglob("*")):
        if file.is_file():
            found[str(file.relative_to(folder))] = hashlib.sha256(file.read_bytes()).hexdigest()
    return found


def entries_with_records(document: dict[str, object]) -> list[dict[str, object]]:
    entries = document["entries"]
    assert isinstance(entries, list)
    return [entry for entry in entries if "record" in entry]


# ---------------------------------------------------------------------------
# A preview of the made-up history, one step highlighted


def test_a_highlighted_step_carries_its_record_and_no_other_step_carries_any_words(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    path, line = rejected_write_address(history)
    incident = write_highlight_file(tmp_path, "claude_projects", path, line)
    output = tmp_path / "shared"

    run = run_goodall(
        [
            "export",
            "metadata",
            "--since",
            SINCE,
            "--incident",
            str(incident),
            "--highlighted-records",
            "--output",
            str(output),
            "--json",
        ],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = exported_timeline(output)
    carried = entries_with_records(document)
    assert len(carried) == 1
    assert carried[0]["kind"] == "tool_call"
    assert carried[0]["tool"] == "Write"
    # The step's own part of its record: the tool call, its input, and no id or name of its own.
    assert carried[0]["record"] == {"type": "tool_use", "input": REJECTED_WRITE_INPUT}
    counts = json.loads(run.standard_output)["counts"]
    assert counts["highlighted_entries"] == 1
    assert counts["highlighted_records"] == 1

    written = everything_readable_in(output) + run.standard_output
    for text in TEXTS_IN_THE_HISTORY:
        if text == "config.yml":
            continue
        assert text not in written
    for value in ["Tidy up the example configuration file.", "toolu_example_12", str(history.home)]:
        assert value not in written
    for session in history.sessions.values():
        assert session.id not in written
        assert encoded_project_folder_name(session.cwd) not in written


def test_the_readme_and_the_header_name_the_tier_by_the_records_it_holds(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    path, line = rejected_write_address(history)
    incident = write_highlight_file(tmp_path, "claude_projects", path, line)
    output = tmp_path / "shared"

    run = run_goodall(
        ["export", "metadata", "--since", SINCE, "--incident", str(incident), "--highlighted-records"]
        + ["--output", str(output)],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    readme = " ".join((output / "README.md").read_text(encoding="utf-8").split())
    assert (
        "Sharing level: metadata, with what the person entered for this export and the records of the "
        "highlighted steps." in readme
    )
    assert "1 highlighted step carries its record in timeline.json, under `record`, after redaction policy" in readme
    assert "Outside the highlighted steps: no prompt, reply, reasoning, tool input or tool output;" in readme
    assert (
        "Of the record, only those words are carried, with what says which they are (its type, a message's role, "
        "whether a result was an error): its own ids, the tool's own name, its times to the second and everything "
        "else in it are not." in readme
    )
    assert (
        "A highlighted step has `record` set to null when this export does not carry its words: a step of another "
        "session that a highlight's stretch of time covers, which stays metadata only; a compaction, whose words "
        "retell other steps; a copy of another session's step; an attachment Claude Code added to a session (a "
        "CLAUDE.md it read, a file's contents, a task's output), unless it is a prompt you queued while the agent "
        "was busy; a step from ActivityWatch, or one of your notes or marked mistakes, whose words never leave this "
        "way; and a step whose raw record could not be read, or has changed since goodall's timeline read it. No "
        "step outside the highlights has a `record`." in readme
    )
    assert "It holds only times" not in run.standard_output
    assert "redacted" in " ".join(run.standard_output.split())
    assert "Highlighted steps with their records" in run.standard_output


def test_without_the_flag_a_highlighted_step_carries_no_record(history: SyntheticHistory, tmp_path: Path) -> None:
    path, line = rejected_write_address(history)
    incident = write_highlight_file(tmp_path, "claude_projects", path, line)
    output = tmp_path / "shared"

    run = run_goodall(
        ["export", "metadata", "--since", SINCE, "--incident", str(incident), "--output", str(output), "--json"],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert entries_with_records(exported_timeline(output)) == []
    assert json.loads(run.standard_output)["counts"]["highlighted_records"] == 0
    assert "config.yml" not in everything_readable_in(output)


def test_a_range_carries_the_records_of_the_sessions_it_names_and_not_of_a_parallel_session(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    # The main checkout's first prompt to its reply. Another session, in another worktree, worked in the same minutes.
    session = history.sessions["main_checkout"]
    path = f"{encoded_project_folder_name(session.cwd)}/{session.id}.jsonl"
    incident = write_highlight_file(tmp_path, "claude_projects", path, 1, 4)
    output = tmp_path / "shared"

    run = run_goodall(
        ["export", "metadata", "--since", SINCE, "--incident", str(incident), "--highlighted-records"]
        + ["--output", str(output), "--json"],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = exported_timeline(output)
    highlighted = entries_with_records(document)
    with_a_record = [entry for entry in highlighted if entry["record"] is not None]
    sessions_carried = {entry["session"] for entry in with_a_record}
    assert len(sessions_carried) == 1
    other_sessions = [entry for entry in highlighted if entry["session"] not in sessions_carried]
    assert other_sessions
    assert all(entry["record"] is None for entry in other_sessions)
    written = everything_readable_in(output) + run.standard_output
    assert "Please add a greeting function to the example module." in written
    # The parallel session's prompt and reply stay on the Mac.
    assert "Please list the example files." not in written
    assert "There is one example file." not in written
    readme = " ".join((output / "README.md").read_text(encoding="utf-8").split())
    assert (
        f"{len(other_sessions)} highlighted steps from other sessions in the same stretch of time are metadata only: "
        "their `record` is null." in readme
    )


@pytest.mark.parametrize("with_incident", [False, True])
def test_asking_for_highlighted_records_with_no_highlight_exports_nothing_and_says_what_to_do(
    history: SyntheticHistory, tmp_path: Path, with_incident: bool
) -> None:
    output = tmp_path / "shared"
    arguments = ["export", "metadata", "--since", SINCE, "--highlighted-records", "--output", str(output), "--json"]
    if with_incident:
        incident = tmp_path / "incident.toml"
        incident.write_text('schema_version = 4\nclaim = "The agent did something."\n', encoding="utf-8")
        arguments += ["--incident", str(incident)]

    run = run_goodall(arguments, RealRunner())

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert not output.exists()
    result = json.loads(run.standard_output)
    assert result["exported"] is False
    failure = result["failures"][0]
    assert failure["kind"] == "metadata_export_no_highlight"
    assert "--incident" in failure["what_to_do_next"]
    assert "[[highlight]]" in failure["what_to_do_next"]


# ---------------------------------------------------------------------------
# A preview of the redaction corpus, highlighted from its first line to its last


@pytest.fixture
def corpus_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home folder whose Claude Code history is the corpus alone, with goodall set up and a term list."""
    home = (tmp_path / "home").resolve()
    transcript = home / ".claude" / "projects" / "-Users-adalovelace-repos-pilot" / f"{CORPUS_SESSION}.jsonl"
    transcript.parent.mkdir(parents=True)
    lines = []
    for entry in corpus_transcript_entries():
        lines.append(json.dumps(entry))
    transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")
    set_up_goodall(home)
    record_repo = home / "records"
    record_repo.mkdir()
    (record_repo / "redaction-terms.txt").write_text(TERM_LIST_TEXT, encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(home / "goodall-config"))
    return home


def export_the_whole_corpus_highlighted(corpus_home: Path, tmp_path: Path) -> tuple[Path, str]:
    """Export the corpus's days with one highlight from its first line to its last; the folder and the output."""
    path = f"-Users-adalovelace-repos-pilot/{CORPUS_SESSION}.jsonl"
    incident = write_highlight_file(tmp_path, "claude_projects", path, 1, len(PLANTED_ITEMS))
    output = tmp_path / "shared"
    run = run_goodall(
        ["export", "metadata", "--since", "2026-11-15", "--until", "2026-11-17", "--incident", str(incident)]
        + ["--highlighted-records", "--output", str(output), "--json"],
        RealRunner(),
    )
    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    return output, run.standard_output


def test_every_private_item_planted_inside_the_highlight_is_gone_from_every_file_of_the_export(
    corpus_home: Path, tmp_path: Path
) -> None:
    output, standard_output = export_the_whole_corpus_highlighted(corpus_home, tmp_path)

    written = everything_readable_in(output) + standard_output
    for item in PLANTED_ITEMS:
        for private_value in item.must_remove:
            assert private_value not in written, f"{item.rule}: {private_value!r} was exported"
    # The words are there, redacted: placeholders from the patterns and from the person's term list.
    document = exported_timeline(output)
    records_text = json.dumps([entry["record"] for entry in entries_with_records(document)])
    for placeholder in ("[EMAIL_1]", "[TERM_1]", "[SECRET_1]", "[USER]"):
        assert placeholder in records_text
    counts = json.loads(standard_output)["counts"]
    assert counts["highlighted_records"] >= len(PLANTED_ITEMS)
    assert counts["highlighted_records"] == counts["highlighted_entries"]
    # The line's envelope never leaves: its session, its own id, its branch and the copy of a tool's output beside it.
    for envelope_value in (CORPUS_SESSION, "corpus-0", "toolUseResult", "gitBranch"):
        assert envelope_value not in written


def test_the_raw_records_are_byte_for_byte_what_they_were_after_an_export_of_their_records(
    corpus_home: Path, tmp_path: Path
) -> None:
    before = fingerprints(corpus_home)

    export_the_whole_corpus_highlighted(corpus_home, tmp_path)

    assert fingerprints(corpus_home) == before


# ---------------------------------------------------------------------------
# An eval


def test_an_eval_export_of_highlighted_records_reads_the_log_directorys_copy_and_holds_the_annotations(
    eval_account: EvalAccount, tmp_path: Path
) -> None:
    eval_with_a_note_and_a_mistake(eval_account)
    copies = list((eval_account.log_directory).rglob(f"{SESSION_ID}.jsonl"))
    assert len(copies) == 1
    copy_path = copies[0].relative_to(eval_account.log_directory).as_posix()
    # The highlight is the reply alone: the session's fourth line.
    incident = write_highlight_file(tmp_path, "log_directory", copy_path, 4)
    before = fingerprints(eval_account.log_directory / "transcripts")

    run = run_goodall(
        ["export", "metadata", "--incident", str(incident), "--highlighted-records", "--json"],
        fake_runner(),
        BLOCK_END + timedelta(minutes=1),
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    export_folder = eval_account.log_directory / "exports" / "metadata"
    document = exported_timeline(export_folder)
    carried = entries_with_records(document)
    assert [entry["record"] for entry in carried] == [{"type": "text", "text": REPLY_TEXT}]
    # The tier holds the one below it: the annotations recorded at the time.
    assert len(document["notes_and_mistakes"]) == 2  # type: ignore[arg-type]
    assert PROMPT_TEXT not in everything_readable_in(export_folder)
    assert fingerprints(eval_account.log_directory / "transcripts") == before


def test_a_highlighted_line_replaced_since_the_timeline_read_it_carries_no_record_and_is_warned_of(
    eval_account: EvalAccount, tmp_path: Path
) -> None:
    eval_with_a_note_and_a_mistake(eval_account)
    copy = next((eval_account.log_directory).rglob(f"{SESSION_ID}.jsonl"))
    copy_path = copy.relative_to(eval_account.log_directory).as_posix()
    incident = write_highlight_file(tmp_path, "log_directory", copy_path, 4)
    arguments = ["export", "metadata", "--incident", str(incident), "--highlighted-records", "--json"]
    first = run_goodall(arguments, fake_runner(), BLOCK_END + timedelta(minutes=1))
    assert first.exit_code == exit_codes.SUCCESS, first.standard_error
    # The built timeline stays; the copy's fourth line is now a line from another moment.
    lines = copy.read_text(encoding="utf-8").splitlines()
    replaced = json.loads(lines[3])
    replaced["timestamp"] = "2026-01-01T00:00:00.000Z"
    replaced["message"]["content"] = [{"type": "text", "text": "MADE-UP-WORDS of another step."}]
    lines[3] = json.dumps(replaced)
    copy.write_text("\n".join(lines) + "\n", encoding="utf-8")

    run = run_goodall(arguments, fake_runner(), BLOCK_END + timedelta(minutes=2))

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    export_folder = eval_account.log_directory / "exports" / "metadata"
    assert [entry["record"] for entry in entries_with_records(exported_timeline(export_folder))] == [None]
    assert "MADE-UP-WORDS" not in everything_readable_in(export_folder)
    warning_kinds = [warning["kind"] for warning in json.loads(run.standard_output)["warnings"]]
    assert "metadata_export_highlighted_lines_changed" in warning_kinds


def test_two_keys_of_a_record_that_redact_to_the_same_text_both_keep_their_values() -> None:
    record = {"type": "tool_use", "input": {"Zebra-notes.txt": "first value", "zebra-notes.txt": "second value"}}

    redacted = redacted_record(record, Redactor(["Zebra"]))

    assert isinstance(redacted, dict)
    tool_input = redacted["input"]
    assert isinstance(tool_input, dict)
    assert sorted(tool_input.values()) == ["first value", "second value"]
    assert "Zebra" not in json.dumps(tool_input) and "zebra" not in json.dumps(tool_input)


# ---------------------------------------------------------------------------
# The term list


def test_a_term_list_that_cannot_be_read_stops_an_export_of_highlighted_records_and_says_what_to_do(
    corpus_home: Path, tmp_path: Path
) -> None:
    (corpus_home / "records" / "redaction-terms.txt").write_bytes(b"Zebra Mills\n\xff\xfe not text\n")
    path = f"-Users-adalovelace-repos-pilot/{CORPUS_SESSION}.jsonl"
    incident = write_highlight_file(tmp_path, "claude_projects", path, 1, len(PLANTED_ITEMS))
    output = tmp_path / "shared"

    run = run_goodall(
        ["export", "metadata", "--since", "2026-11-15", "--until", "2026-11-17", "--incident", str(incident)]
        + ["--highlighted-records", "--output", str(output), "--json"],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.ERROR
    assert not output.exists()
    failure = json.loads(run.standard_output)["failures"][0]
    assert failure["kind"] == "term_list_unreadable"
    assert "UTF-8" in failure["what_to_do_next"]


def test_a_term_list_that_cannot_be_read_stops_an_eval_export_that_carries_the_persons_words(
    eval_account: EvalAccount, tmp_path: Path
) -> None:
    eval_with_a_note_and_a_mistake(eval_account)
    (eval_account.record_repo / "redaction-terms.txt").write_bytes(b"\xff\xfe not text\n")
    incident = tmp_path / "incident.toml"
    incident.write_text('schema_version = 4\nclaim = "The agent did something."\n', encoding="utf-8")

    run = run_goodall(
        ["export", "metadata", "--incident", str(incident), "--json"], fake_runner(), BLOCK_END + timedelta(minutes=1)
    )

    assert run.exit_code == exit_codes.ERROR
    assert not (eval_account.log_directory / "exports" / "metadata").exists()
    assert json.loads(run.standard_output)["failures"][0]["kind"] == "term_list_unreadable"


def test_an_export_of_highlighted_records_with_no_term_list_says_where_one_goes(
    corpus_home: Path, tmp_path: Path
) -> None:
    term_list = corpus_home / "records" / "redaction-terms.txt"
    term_list.unlink()
    path = f"-Users-adalovelace-repos-pilot/{CORPUS_SESSION}.jsonl"
    incident = write_highlight_file(tmp_path, "claude_projects", path, 1)
    output = tmp_path / "shared"

    run = run_goodall(
        ["export", "metadata", "--since", "2026-11-15", "--until", "2026-11-17", "--incident", str(incident)]
        + ["--highlighted-records", "--output", str(output)],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    said = " ".join(run.standard_output.split())
    assert f"There is no term list at {term_list}, so no names were replaced." in said


def export_a_preview_with_a_claim(corpus_home: Path, tmp_path: Path, claim: str) -> tuple[Path, GoodallRun]:
    """Export the corpus's days with an incident file that holds only a claim: the person's words, and no records."""
    incident = tmp_path / "incident.toml"
    incident.write_text(f'schema_version = 4\nclaim = "{claim}"\n', encoding="utf-8")
    output = tmp_path / "shared"
    run = run_goodall(
        ["export", "metadata", "--since", "2026-11-15", "--until", "2026-11-17", "--incident", str(incident)]
        + ["--output", str(output), "--json"],
        RealRunner(),
    )
    return output, run


def test_a_term_list_that_cannot_be_read_stops_a_preview_that_carries_the_persons_words(
    corpus_home: Path, tmp_path: Path
) -> None:
    (corpus_home / "records" / "redaction-terms.txt").write_bytes(b"Zebra Mills\n\xff\xfe not text\n")

    output, run = export_a_preview_with_a_claim(corpus_home, tmp_path, "Zebra Mills lost a day of work.")

    assert run.exit_code == exit_codes.ERROR
    assert not output.exists()
    failure = json.loads(run.standard_output)["failures"][0]
    assert failure["kind"] == "term_list_unreadable"


def test_a_preview_passes_the_persons_words_through_the_term_list(corpus_home: Path, tmp_path: Path) -> None:
    output, run = export_a_preview_with_a_claim(corpus_home, tmp_path, "Zebra Mills lost a day of work.")

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert "Zebra Mills" not in everything_readable_in(output)
    assert "[TERM_1] lost a day of work." in everything_readable_in(output)


def test_damaged_local_settings_stop_a_preview_that_carries_words_and_say_what_to_fix(
    corpus_home: Path, tmp_path: Path
) -> None:
    settings_file = corpus_home / "goodall-config" / "local-settings.toml"
    settings_file.write_text("schema_version = 1\nrecord_repo = \n", encoding="utf-8")

    output, run = export_a_preview_with_a_claim(corpus_home, tmp_path, "Zebra Mills lost a day of work.")

    assert run.exit_code == exit_codes.ERROR
    assert not output.exists()
    failure = json.loads(run.standard_output)["failures"][0]
    assert failure["kind"] == "local_settings_not_toml"
    assert str(settings_file) in failure["what_to_do_next"] + failure["what_happened"]
    assert failure["what_to_do_next"]


def test_the_json_names_the_term_list_the_words_passed_or_null_when_none(corpus_home: Path, tmp_path: Path) -> None:
    term_list = corpus_home / "records" / "redaction-terms.txt"
    (tmp_path / "with").mkdir()
    (tmp_path / "without").mkdir()
    _, run = export_a_preview_with_a_claim(corpus_home, tmp_path / "with", "A made-up claim.")
    term_list.unlink()
    _, run_without = export_a_preview_with_a_claim(corpus_home, tmp_path / "without", "A made-up claim.")

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert json.loads(run.standard_output)["term_list"] == str(term_list)
    assert run_without.exit_code == exit_codes.SUCCESS, run_without.standard_error
    assert json.loads(run_without.standard_output)["term_list"] is None


# ---------------------------------------------------------------------------
# What `record: null` means


def test_the_readme_says_what_a_null_record_means_even_when_no_highlighted_step_has_a_record(
    corpus_home: Path, tmp_path: Path
) -> None:
    # An attachment Claude Code wrote for a CLAUDE.md it read: a step whose words never leave this way.
    transcript = corpus_home / ".claude" / "projects" / "-Users-adalovelace-repos-pilot" / f"{CORPUS_SESSION}.jsonl"
    memory = corpus_entry(
        type="attachment",
        uuid="corpus-memory",
        timestamp="2026-11-16T10:00:00.000Z",
        attachment={"type": "nested_memory", "path": "/made/up/CLAUDE.md", "content": "MADE-UP-MEMORY-WORDS"},
    )
    with transcript.open("a", encoding="utf-8") as file:
        file.write(json.dumps(memory) + "\n")
    path = f"-Users-adalovelace-repos-pilot/{CORPUS_SESSION}.jsonl"
    incident = write_highlight_file(tmp_path, "claude_projects", path, len(PLANTED_ITEMS) + 1)
    output = tmp_path / "shared"

    run = run_goodall(
        ["export", "metadata", "--since", "2026-11-15", "--until", "2026-11-17", "--incident", str(incident)]
        + ["--highlighted-records", "--output", str(output), "--json"],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert [entry["record"] for entry in entries_with_records(exported_timeline(output))] == [None]
    assert "MADE-UP-MEMORY-WORDS" not in everything_readable_in(output)
    readme = " ".join((output / "README.md").read_text(encoding="utf-8").split())
    assert "A highlighted step has `record` set to null when this export does not carry its words:" in readme
    assert (
        "an attachment Claude Code added to a session (a CLAUDE.md it read, a file's contents, a task's output), "
        "unless it is a prompt you queued while the agent was busy;" in readme
    )
