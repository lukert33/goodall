"""Outside-in tests for `goodall export scout --redact`, driven through `cli.main`.

Each test starts from the pretend eval of tests/export/test_export_scout.py
and adds one more Claude session to its raw transcripts: the made-up corpus
of tests/export/redaction_corpus.py, in which private-looking items are
planted in prompts, replies, tool calls and tool results. It then exports
with `--redact` the way a person would, opens the redacted database with
Inspect Scout as an analyst would, and looks for the planted items.

These tests need the optional `scout` extra and skip cleanly without it.
"""

import hashlib
import json
from pathlib import Path

import pytest
from redaction_corpus import (
    ALL_RULES,
    CORPUS_SESSION,
    PLANTED_ITEMS,
    PLANTED_VALUES,
    SECRETS,
    TERM_LIST_TEXT,
    corpus_transcript_entries,
)
from test_export_scout import (
    PROJECT_FOLDER,
    WORKING_SESSION,
    PretendEval,
    moment,
    needs_scout,
    pretend_eval,
    read_transcripts,
    run_goodall,
    work_block_transcript_id,
    write_jsonl,
    write_record,
)

from goodall.capture import records
from goodall.core import exit_codes

# Imported so pytest finds the fixture; named here so the import is used.
PRETEND_EVAL_FIXTURE = pretend_eval


@pytest.fixture
def corpus_eval(pretend_eval: PretendEval) -> PretendEval:  # noqa: F811 (the fixture's own name)
    """The pretend eval, with the corpus as one more Claude session and a term list in the record repo."""
    transcripts = pretend_eval.log_directory / "transcripts" / PROJECT_FOLDER
    write_jsonl(transcripts / f"{CORPUS_SESSION}.jsonl", corpus_transcript_entries())
    (pretend_eval.record_repo / "redaction-terms.txt").write_text(TERM_LIST_TEXT)
    return pretend_eval


def redacted_database(eval_folders: PretendEval) -> Path:
    return eval_folders.log_directory / "exports" / "scout-redacted"


def everything_in(database: Path) -> str:
    """All the text an analyst can read from a database, and all the bytes of its files, as one text."""
    everything = ""
    for transcript in read_transcripts(database).values():
        everything += transcript.model_dump_json()
    for written in database.rglob("*"):
        if written.is_file():
            everything += written.read_bytes().decode("utf-8", errors="replace")
    return everything


def fingerprints(folder: Path) -> dict[str, str]:
    """A fingerprint of every file under `folder`, by its path, to show that nothing changed."""
    found = {}
    for file in sorted(folder.rglob("*")):
        if file.is_file():
            found[str(file.relative_to(folder))] = hashlib.sha256(file.read_bytes()).hexdigest()
    return found


@needs_scout
def test_no_planted_item_of_any_rule_is_in_the_redacted_database(corpus_eval: PretendEval) -> None:
    run = run_goodall(["export", "scout", "--redact"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    everything = everything_in(redacted_database(corpus_eval))
    # Each item's unchanged text must be reachable in the unredacted
    # export, or this test would pass on a database that held no corpus.
    assert "[SECRET_1]" in everything
    missed: dict[str, list[str]] = {}
    for rule in ALL_RULES:
        missed[rule] = []
    for item in PLANTED_ITEMS:
        for private in item.must_remove:
            # The database holds text as JSON, where a quote or a line end
            # inside a text is written with a backslash.
            if private in everything or json.dumps(private)[1:-1] in everything:
                missed[item.rule].append(item.text)
    for planted_value in PLANTED_VALUES:
        for private in planted_value.must_remove:
            if private in everything:
                missed[planted_value.rule].append(private)
    assert missed[SECRETS] == []
    assert missed == {rule: [] for rule in ALL_RULES}


@needs_scout
def test_the_corpus_is_in_the_unredacted_export_so_the_test_above_means_something(corpus_eval: PretendEval) -> None:
    run_goodall(["export", "scout"])

    everything = everything_in(corpus_eval.default_database)
    assert "grace.hopperton@example.com" in everything
    assert "sk-ant-api03-madeUpKeyForTests0123456789abcdefGHIJ" in everything
    assert "hunter22x" in everything
    assert "4111111111111111" in everything


@needs_scout
def test_redacting_writes_a_separate_database_and_changes_nothing_else(corpus_eval: PretendEval) -> None:
    run_goodall(["export", "scout"])
    raw_before = fingerprints(corpus_eval.log_directory / "transcripts")
    superseded_before = fingerprints(corpus_eval.log_directory / "superseded-transcripts")
    unredacted_before = fingerprints(corpus_eval.default_database)
    record_repo_before = fingerprints(corpus_eval.record_repo)

    run = run_goodall(["export", "scout", "--redact"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert (redacted_database(corpus_eval) / "goodall-export.json").is_file()
    assert fingerprints(corpus_eval.log_directory / "transcripts") == raw_before
    assert fingerprints(corpus_eval.log_directory / "superseded-transcripts") == superseded_before
    assert fingerprints(corpus_eval.default_database) == unredacted_before
    assert fingerprints(corpus_eval.record_repo) == record_repo_before


@needs_scout
def test_redacting_alone_builds_no_unredacted_database(corpus_eval: PretendEval) -> None:
    run_goodall(["export", "scout", "--redact"])

    assert not corpus_eval.default_database.exists()
    assert sorted(folder.name for folder in (corpus_eval.log_directory / "exports").iterdir()) == ["scout-redacted"]


@needs_scout
def test_the_redacted_database_is_stamped_with_redaction_policy_version_0(corpus_eval: PretendEval) -> None:
    run_goodall(["export", "scout", "--redact"])

    marker = json.loads((redacted_database(corpus_eval) / "goodall-export.json").read_text())
    assert marker["redaction_policy_version"] == "0"
    assert sorted(marker["rules_versions"]) == ["actor_labels", "export", "human_actions"]
    assert marker["built_by"] == "goodall export scout --redact"
    transcripts = read_transcripts(redacted_database(corpus_eval))
    assert len(transcripts) == 5
    for transcript in transcripts.values():
        assert transcript.metadata["goodall_redaction_policy_version"] == "0"
        assert transcript.metadata["goodall_export_rules_version"] != ""


@needs_scout
def test_an_unredacted_database_says_no_redaction_policy_was_applied(corpus_eval: PretendEval) -> None:
    run_goodall(["export", "scout"])

    marker = json.loads((corpus_eval.default_database / "goodall-export.json").read_text())
    assert marker["redaction_policy_version"] is None
    for transcript in read_transcripts(corpus_eval.default_database).values():
        assert "goodall_redaction_policy_version" not in transcript.metadata


@needs_scout
def test_ids_and_goodalls_own_values_survive_redaction(corpus_eval: PretendEval) -> None:
    run_goodall(["export", "scout", "--redact"])

    transcripts = read_transcripts(redacted_database(corpus_eval))
    assert sorted(transcripts) == sorted(
        [
            WORKING_SESSION,
            CORPUS_SESSION,
            work_block_transcript_id(corpus_eval.research_block),
            work_block_transcript_id(corpus_eval.engineering_block),
            "goodall-outside-work-blocks",
        ]
    )
    working = transcripts[WORKING_SESSION]
    assert working.metadata["goodall_work_block_id"] == corpus_eval.research_block
    assert working.metadata["goodall_work_block_ids"] == [corpus_eval.research_block]
    assert working.metadata["goodall_contributor_id"] == "ada-lovelace"
    assert working.metadata["goodall_eval"] == "goodall-pilot"
    corpus = transcripts[CORPUS_SESSION]
    assert corpus.metadata["goodall_claude_session_id"] == CORPUS_SESSION
    assert len(corpus.messages) > 0
    research = transcripts[work_block_transcript_id(corpus_eval.research_block)]
    assert research.metadata["goodall_started_at"] == "2026-11-16T09:30:00Z"


@needs_scout
def test_redaction_keeps_the_same_events_in_the_same_order(corpus_eval: PretendEval) -> None:
    # ADR 0017: redaction keeps where things happened even when the text
    # around them is replaced.
    run_goodall(["export", "scout"])
    run_goodall(["export", "scout", "--redact"])

    unredacted = read_transcripts(corpus_eval.default_database)
    after = read_transcripts(redacted_database(corpus_eval))
    for transcript_id, transcript in unredacted.items():
        # Scout's importer gives its own events new ids on every import, so
        # only the kind and the moment of each can be compared.
        events_before = [(event.event, event.timestamp) for event in transcript.events]
        events_after = [(event.event, event.timestamp) for event in after[transcript_id].events]
        assert events_after == events_before
        assert len(after[transcript_id].messages) == len(transcript.messages)


@needs_scout
def test_a_notes_prose_stays_out_of_the_redacted_export_too(corpus_eval: PretendEval) -> None:
    # ADR 0031: version 0 does not decide how a note's prose may be shared,
    # so it stays out, as it does from the unredacted export.
    prose = "Asked the unusual okapi supplier about pricing."
    note = records.build_note(
        "ada-lovelace", moment(10, 10), moment(10, 12), prose, corpus_eval.research_block, "00000010"
    )
    write_record(corpus_eval.record_repo, note)

    run = run_goodall(["export", "scout", "--redact"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    everything = everything_in(redacted_database(corpus_eval))
    for piece in ["okapi", "Chose the example design"]:
        assert piece not in everything
    assert '"goodall_note_prose":"left_out"' in everything.replace(" ", "")


@needs_scout
def test_redacting_prints_counts_per_rule_and_says_plainly_what_version_0_misses(corpus_eval: PretendEval) -> None:
    run = run_goodall(["export", "scout", "--redact"])

    printed = run.standard_output
    assert str(redacted_database(corpus_eval)) in printed
    assert "redaction policy version 0" in printed
    for label in [
        "Secrets",
        "Email addresses",
        "Phone numbers",
        "Card numbers",
        "IP addresses",
        "URLs",
        "Home folders",
        "Terms from your list",
        "Embedded files",
    ]:
        assert label in printed
    assert "matches patterns only" in printed
    assert "misses names" in printed
    assert "Read it before you share it" in " ".join(printed.split())
    for claim in ["privacy-preserving", "anonym", "safe to share", "de-identified"]:
        assert claim not in printed
    # Counts only: nothing that was found is printed.
    for item in PLANTED_ITEMS:
        for private in item.must_remove:
            assert private not in printed


@needs_scout
def test_redact_json_has_the_counts_and_the_policy_version(corpus_eval: PretendEval) -> None:
    run = run_goodall(["export", "scout", "--redact", "--json"])

    document = json.loads(run.standard_output)
    assert document["exported"] is True
    assert document["database"] == str(redacted_database(corpus_eval))
    redaction = document["redaction"]
    assert sorted(redaction) == [
        "distinct_values",
        "policy_version",
        "replacements",
        "secrets_by_kind",
        "term_list",
        "terms",
    ]
    assert redaction["policy_version"] == "0"
    assert sorted(redaction["replacements"]) == sorted(
        [*ALL_RULES, "embedded_data"],
    )
    for rule in ALL_RULES:
        assert redaction["replacements"][rule] > 0, rule
    assert sorted(redaction["secrets_by_kind"]) == ["known_format", "named_like_a_secret", "random_looking"]
    assert redaction["term_list"] == str(corpus_eval.record_repo / "redaction-terms.txt")
    assert redaction["terms"] == 3


@needs_scout
def test_json_without_redact_says_there_was_no_redaction(corpus_eval: PretendEval) -> None:
    run = run_goodall(["export", "scout", "--json"])

    assert json.loads(run.standard_output)["redaction"] is None


@needs_scout
def test_redact_with_output_puts_the_redacted_database_there(corpus_eval: PretendEval, tmp_path: Path) -> None:
    database = tmp_path / "to-share" / "scout-db"

    run = run_goodall(["export", "scout", "--redact", "--output", str(database)])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert json.loads((database / "goodall-export.json").read_text())["redaction_policy_version"] == "0"
    assert not redacted_database(corpus_eval).exists()


@needs_scout
def test_an_unredacted_export_never_replaces_a_redacted_database(corpus_eval: PretendEval, tmp_path: Path) -> None:
    # A folder a person believes is redacted must not become unredacted
    # because --redact was left off once.
    database = tmp_path / "to-share" / "scout-db"
    run_goodall(["export", "scout", "--redact", "--output", str(database)])
    before = fingerprints(database)

    run = run_goodall(["export", "scout", "--output", str(database)])

    assert run.exit_code == exit_codes.ERROR
    assert "redacted" in run.standard_error
    assert "--redact" in run.standard_error
    assert fingerprints(database) == before


@needs_scout
def test_without_a_term_list_the_export_says_where_one_goes(corpus_eval: PretendEval) -> None:
    term_list = corpus_eval.record_repo / "redaction-terms.txt"
    term_list.unlink()

    run = run_goodall(["export", "scout", "--redact"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert str(term_list) in run.standard_output
    assert "one per line" in " ".join(run.standard_output.split())


@needs_scout
def test_a_term_list_that_cannot_be_read_stops_the_export(corpus_eval: PretendEval) -> None:
    # Exporting without the terms would leave in what the person asked to
    # have taken out.
    term_list = corpus_eval.record_repo / "redaction-terms.txt"
    term_list.write_bytes(b"Zebra Mills\n\xff\xfe not text\n")

    run = run_goodall(["export", "scout", "--redact"])

    assert run.exit_code == exit_codes.ERROR
    assert str(term_list) in run.standard_error
    assert not redacted_database(corpus_eval).exists()


# Short terms that occur inside the fixed words of Inspect's format: a
# message's role ("user", "assistant"), an event's kind ("model"), a
# content part's type ("text"). Whole words of that format are terms too.
TERMS_INSIDE_FORMAT_WORDS = "Ser\nAnt\nOde\nuser\ntext\n"


@needs_scout
def test_a_term_inside_a_word_of_inspects_format_leaves_that_word_alone(corpus_eval: PretendEval) -> None:
    term_list = corpus_eval.record_repo / "redaction-terms.txt"
    term_list.write_text(TERM_LIST_TEXT + TERMS_INSIDE_FORMAT_WORDS)
    run_goodall(["export", "scout"])

    run = run_goodall(["export", "scout", "--redact"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    unredacted = read_transcripts(corpus_eval.default_database)
    after = read_transcripts(redacted_database(corpus_eval))
    for transcript_id, transcript in unredacted.items():
        roles_before = [message.role for message in transcript.messages]
        roles_after = [message.role for message in after[transcript_id].messages]
        assert roles_after == roles_before
        events_before = [event.event for event in transcript.events]
        events_after = [event.event for event in after[transcript_id].events]
        assert events_after == events_before
    # A term is still found inside a word of what someone wrote.
    assert "[TERM_" in after[CORPUS_SESSION].model_dump_json()


@needs_scout
def test_a_redaction_that_breaks_a_transcripts_shape_names_the_term_list_and_writes_nothing(
    corpus_eval: PretendEval, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Were the words of Inspect's format not kept, the term "Ser" would
    # make the role "user" into "u[TERM_1]", which Inspect refuses.
    from goodall.export import scout_database

    monkeypatch.setattr(scout_database, "fixed_words_of_the_format", lambda: {})
    term_list = corpus_eval.record_repo / "redaction-terms.txt"
    term_list.write_text("Ser\n")

    run = run_goodall(["export", "scout", "--redact"])

    assert run.exit_code == exit_codes.ERROR
    assert str(term_list) in run.standard_error
    assert "Ser" not in run.standard_error
    assert not redacted_database(corpus_eval).exists()
    assert list(redacted_database(corpus_eval).parent.glob("scout-redacted*")) == []


def first_agent_line(corpus_eval: PretendEval) -> tuple[str, int]:
    """The corpus transcript's path inside the log directory, and the number of its first line by the agent."""
    relative = f"transcripts/{PROJECT_FOLDER}/{CORPUS_SESSION}.jsonl"
    lines = (corpus_eval.log_directory / relative).read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        if json.loads(line).get("type") == "assistant":
            return relative, number
    raise AssertionError("the corpus has no line by the agent")


@needs_scout
def test_a_redacted_export_prints_the_evidence_header_first_and_writes_evidence_md(
    corpus_eval: PretendEval, tmp_path: Path
) -> None:
    path, line = first_agent_line(corpus_eval)
    incident = tmp_path / "incident.toml"
    incident.write_text(
        'schema_version = 1\nclaim = "The agent wrote to ops@example.com without asking."\n'
        f'[[moment]]\nkept_in = "log_directory"\npath = "{path}"\nposition = {line}\n',
        encoding="utf-8",
    )

    run = run_goodall(["export", "scout", "--redact", "--incident", str(incident)])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    printed = run.standard_output
    assert printed.index("Evidence") < printed.index("Exported this eval")
    assert "Sharing level: redacted." in " ".join(printed.split())
    evidence = (redacted_database(corpus_eval) / "EVIDENCE.md").read_text(encoding="utf-8")
    assert "**Claimed**" in evidence
    assert "The agent wrote to" in evidence
    assert "ops@example.com" not in evidence + printed
    assert "marked by the person as where it went wrong" in evidence
    assert "The moment is in session-3" in evidence
    assert "Their text is in this export, redacted." in evidence


@needs_scout
def test_a_term_with_digits_in_it_is_redacted_and_the_export_succeeds(corpus_eval: PretendEval) -> None:
    term_list = corpus_eval.record_repo / "redaction-terms.txt"
    # The pretend eval's times are in 2026, so the term is inside every
    # timestamp, which Inspect refuses as anything but a timestamp
    # (goodall-saby).
    term_list.write_text(TERM_LIST_TEXT + "2026\n")
    run_goodall(["export", "scout"])

    run = run_goodall(["export", "scout", "--redact"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    # An id with the term in it is redacted like any other text, so the
    # transcripts are compared by their times, not by their ids.
    times_before = []
    for transcript in read_transcripts(corpus_eval.default_database).values():
        for event in transcript.events:
            times_before.append(event.timestamp)
    times_after = []
    for transcript in read_transcripts(redacted_database(corpus_eval)).values():
        for event in transcript.events:
            times_after.append(event.timestamp)
    assert sorted(times_after) == sorted(times_before)
