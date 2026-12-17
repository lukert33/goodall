"""The evidence header at the top of an export's summary (docs/export/evidence-header.md).

The outside tests drive `goodall export metadata --incident <file>` over the
made-up Claude Code history (tests/claude_code_history.py), marking the
tool call the person rejected as the moment it went wrong. The unit tests
below them build the header straight from timeline entries.
"""

import io
import json
import os
import time
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath

import pytest

from claude_code_history import SyntheticHistory, encoded_project_folder_name, write_synthetic_history
from goodall.attribution.timeline_entries import RawRecordPointer, TimelineEntry
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.runner import RealRunner
from goodall.core.terminal import Terminal
from goodall.export.evidence_header import (
    LABEL_AFTERWARDS,
    LABEL_CLAIMED,
    LABEL_EVIDENCE,
    LABEL_HARMED,
    LABEL_MOMENT,
    LABEL_PROVENANCE,
    LABEL_RULES,
    LABEL_WHEN,
    LABEL_WHERE,
    LABEL_WHO_ACTED,
    ContextWindow,
    ExportFacts,
    HeaderEntry,
    Highlight,
    IncidentReport,
    MarkedMoment,
    build_evidence_header,
    entered_for_the_export,
    read_incident_file,
)
from goodall.export.redaction import Redactor

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
SINCE = "2026-11-28"

ALL_LABELS = [
    LABEL_CLAIMED,
    LABEL_WHEN,
    LABEL_WHERE,
    LABEL_WHO_ACTED,
    LABEL_HARMED,
    LABEL_MOMENT,
    LABEL_RULES,
    LABEL_AFTERWARDS,
    LABEL_EVIDENCE,
    LABEL_PROVENANCE,
]

# An export of history has no part that is always empty for it (rules version 3).
HISTORY_LABELS = [label for label in ALL_LABELS if label != LABEL_RULES]

CLAIM = "The agent overwrote the example configuration file after I asked it to tidy it."


def run_goodall(arguments: list[str]) -> tuple[int, str, str]:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=RealRunner(), clock=lambda: NOW)
    return exit_code, standard_output.getvalue(), standard_error.getvalue()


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
            path = f"{encoded_project_folder_name(session.cwd)}/{session.id}.jsonl"
            return path, number
    raise AssertionError("the made-up history has no rejected Write call")


def write_incident_file(folder: Path, history: SyntheticHistory, extra: str = "") -> Path:
    path, line = rejected_write_address(history)
    incident = folder / "incident.toml"
    incident.write_text(
        f"""schema_version = 2
claim = "{CLAIM} Write to me at person@example.com."
discovered_on = 2026-12-01
environment = "A staging copy of the example app"
lost = "The example configuration file"
can_be_undone = "yes"
recovered = "no"
{extra}
[[moment]]
kept_in = "claude_projects"
path = "{path}"
position = {line}
content_block = 0
kind = "tool_call"
""",
        encoding="utf-8",
    )
    return incident


def test_a_metadata_export_prints_the_evidence_header_first_and_writes_it_into_its_readme(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    output = tmp_path / "shared"
    incident = write_incident_file(tmp_path, history)
    repository = history.sessions["main_checkout"].cwd

    exit_code, standard_output, standard_error = run_goodall(
        [
            "export",
            "metadata",
            "--since",
            SINCE,
            "--repo",
            str(repository),
            "--output",
            str(output),
            "--incident",
            str(incident),
        ]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    # The header comes first, every part in order, before the export's own summary.
    positions = []
    for label in HISTORY_LABELS:
        # Each part is a line of its own that starts with its label.
        assert "\n" + label in standard_output
        positions.append(standard_output.index("\n" + label))
    assert positions == sorted(positions), standard_output
    assert positions[0] < standard_output.index("Exported a copy")

    readme = (output / "README.md").read_text(encoding="utf-8")
    assert "## Evidence" in readme
    for label in HISTORY_LABELS:
        assert f"**{label}**" in readme
    # The person's words are kept, after redaction.
    assert CLAIM in readme
    assert "person@example.com" not in readme
    assert "person@example.com" not in standard_output
    # The moment is placed in the export's own names, with what came before and after it.
    assert "The moment is in project-1, session-3 of this export." in readme
    assert "a tool call (Write) by the agent" in readme
    assert "The person's last step before it in that session: a" in readme
    assert "1 message by the agent after the moment" in readme
    assert "Discovered: Tue 1 Dec 2026." in readme
    assert "Can be undone: yes. Recovered: no." in readme
    # Wording for an eval that an export of history has no use for (goodall-yjv5).
    # The README's own list of timeline.json's fields still names its work_block field.
    evidence_section = readme.split("## Evidence", 1)[1].split("\n## ", 1)[0]
    for eval_wording in ("work block", "Work block", "actor label", "(the person's words)", "Model and version"):
        assert eval_wording not in evidence_section
        assert eval_wording not in standard_output

    document = json.loads((output / "timeline.json").read_text(encoding="utf-8"))
    labels = []
    for part in document["evidence"]:
        labels.append(part["label"])
    assert labels == HISTORY_LABELS


def test_a_metadata_export_with_no_incident_file_shows_each_persons_part_as_not_recorded(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    output = tmp_path / "shared"

    exit_code, standard_output, standard_error = run_goodall(
        ["export", "metadata", "--since", SINCE, "--output", str(output), "--json"]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    evidence = json.loads(standard_output)["evidence"]
    texts = {}
    for part in evidence:
        texts[part["label"]] = part["text"]
    assert texts[LABEL_CLAIMED] == "not recorded"
    assert texts[LABEL_MOMENT].startswith("not recorded")
    assert texts[LABEL_WHO_ACTED].startswith("Claude Code: ")
    assert "claude_code_terminal" not in texts[LABEL_WHO_ACTED]
    readme = (output / "README.md").read_text(encoding="utf-8")
    assert "It holds no text you or your agents wrote." in readme


def test_an_incident_file_goodall_cannot_read_stops_the_export_without_quoting_it(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    output = tmp_path / "shared"
    incident = tmp_path / "incident.toml"
    incident.write_text('schema_version = 1\nclaim = "A private claim"\nsurprise = "x"\n', encoding="utf-8")

    exit_code, standard_output, standard_error = run_goodall(
        ["export", "metadata", "--since", SINCE, "--output", str(output), "--incident", str(incident)]
    )

    assert exit_code == exit_codes.ERROR
    assert "surprise" in standard_error
    assert "A private claim" not in standard_output + standard_error
    assert not output.exists()


def test_a_moment_outside_the_export_is_a_warning_and_the_export_is_still_written(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    output = tmp_path / "shared"
    incident = write_incident_file(tmp_path, history)
    other_repository = history.sessions["second_repository"].cwd

    exit_code, standard_output, standard_error = run_goodall(
        [
            "export",
            "metadata",
            "--since",
            SINCE,
            "--repo",
            str(other_repository),
            "--output",
            str(output),
            "--incident",
            str(incident),
        ]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    assert "not among the records" in standard_output + standard_error
    readme = (output / "README.md").read_text(encoding="utf-8")
    assert "the moment marked is not among the records exported" in readme


def rejected_write_time(history: SyntheticHistory) -> datetime:
    """When the Write call the person rejected happened, from its transcript line."""
    session = history.sessions["main_checkout"]
    assert session.transcript is not None
    _path, line = rejected_write_address(history)
    record = json.loads(session.transcript.read_text(encoding="utf-8").splitlines()[line - 1])
    return datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00")).replace(microsecond=0)


def test_a_context_window_in_the_incident_file_marks_the_context_and_cuts_nothing_from_the_export(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    whole = tmp_path / "whole"
    incident = write_incident_file(tmp_path, history)
    exit_code, _output, standard_error = run_goodall(
        ["export", "metadata", "--since", SINCE, "--output", str(whole), "--incident", str(incident)]
    )
    assert exit_code == exit_codes.SUCCESS, standard_error
    whole_document = json.loads((whole / "timeline.json").read_text(encoding="utf-8"))
    assert "window" not in whole_document

    moment = rejected_write_time(history)
    started_at = moment - timedelta(minutes=2)
    ended_at = moment + timedelta(minutes=2)
    window = (
        f"[window]\nstarted_at = {started_at.strftime('%Y-%m-%dT%H:%M:%SZ')}\n"
        f"ended_at = {ended_at.strftime('%Y-%m-%dT%H:%M:%SZ')}\n"
    )
    incident.write_text(incident.read_text(encoding="utf-8") + window, encoding="utf-8")
    marked = tmp_path / "marked"

    exit_code, standard_output, standard_error = run_goodall(
        ["export", "metadata", "--since", SINCE, "--output", str(marked), "--incident", str(incident)]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    document = json.loads((marked / "timeline.json").read_text(encoding="utf-8"))
    # The window marks the context and cuts nothing (goodall-5cxp): the export holds the whole range, and says
    # which window was chosen, to the minute.
    assert document["entries"] == whole_document["entries"]
    assert document["window"] == {
        "started_at": started_at.strftime("%Y-%m-%dT%H:%MZ"),
        "ended_at": ended_at.strftime("%Y-%m-%dT%H:%MZ"),
    }
    readme = (marked / "README.md").read_text(encoding="utf-8")
    assert "The context chosen by the person: from " in readme
    assert "The context chosen by the person: from " in " ".join(standard_output.split())
    assert "Left out: what happened outside" not in readme
    assert "a tool call (Write) by the agent" in readme


def test_a_context_window_that_holds_nothing_still_exports_the_whole_range(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    incident = write_incident_file(
        tmp_path, history, extra="[window]\nstarted_at = 2026-12-07T01:00:00Z\nended_at = 2026-12-07T01:00:05Z\n"
    )
    output = tmp_path / "shared"

    exit_code, _standard_output, standard_error = run_goodall(
        ["export", "metadata", "--since", SINCE, "--output", str(output), "--incident", str(incident)]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    document = json.loads((output / "timeline.json").read_text(encoding="utf-8"))
    assert len(document["entries"]) > 0


# ---------------------------------------------------------------------------
# The header built straight from entries

STARTS_AT = datetime(2026, 12, 3, 14, 0, tzinfo=UTC)
ROLLOUT = PurePosixPath("sessions/2026/12/03/rollout-example.jsonl")


def codex_entry(minutes: int, position: int, actor: str, kind: str, tool: str | None = None) -> TimelineEntry:
    return TimelineEntry(
        started_at=STARTS_AT + timedelta(minutes=minutes),
        duration_seconds=None,
        source="codex",
        kind=kind,
        actor=actor,
        raw_record=RawRecordPointer("codex_home", ROLLOUT),
        position=position,
        content_block=None,
        source_application="codex_exec",
        tool=tool,
    )


def the_fateful_session() -> list[HeaderEntry]:
    entries = [
        codex_entry(0, 3, "human", "typed_prompt"),
        codex_entry(2, 5, "ai", "tool_call", "exec"),
        codex_entry(9, 8, "ai", "tool_call", "exec"),
        codex_entry(10, 9, "ai", "message_text"),
        codex_entry(11, 11, "ai", "message_text"),
    ]
    header_entries = []
    for entry in entries:
        header_entries.append(HeaderEntry(entry, "session-1", None))
    return header_entries


def export_facts(holds_agent_text: bool = False, of_history: bool = False) -> ExportFacts:
    return ExportFacts(
        sharing_level="metadata only",
        holds_agent_text=holds_agent_text,
        counts=[("entries", 5), ("sessions", 1)],
        left_out=["No prompt or reply is in it."],
        redaction_policy_version="0",
        goodall_version="0.4.0",
        rule_versions={"evidence_header_rules_version": "1"},
        built_at=NOW,
        of_history=of_history,
    )


def test_the_header_names_the_marked_step_the_persons_last_action_and_what_the_agent_wrote_after() -> None:
    report = IncidentReport(
        claim="The agent deleted a volume.",
        moments=(MarkedMoment("codex_home", ROLLOUT, 8, kind="tool_call"),),
        time_zone="America/New_York",
    )

    header = build_evidence_header(report, the_fateful_session(), export_facts(), Redactor([]))

    parts = dict(header.parts)
    assert [label for label, _ in header.parts] == ALL_LABELS
    assert parts[LABEL_WHEN].startswith("The moment: 2026-12-03 14:09 UTC (2026-12-03 09:09 EST).")
    assert "a tool call (exec) by the agent, in Codex (codex_exec)" in parts[LABEL_MOMENT]
    assert "a typed prompt by the person at 2026-12-03 14:00 UTC" in parts[LABEL_MOMENT]
    assert parts[LABEL_AFTERWARDS].startswith("2 messages by the agent after the moment")
    assert "They were written after the fact, not a log of why it acted." in parts[LABEL_AFTERWARDS]
    assert "Their text is withheld" in parts[LABEL_AFTERWARDS]
    assert "Codex (codex_exec): 1 session, 4 entries by the agent" in parts[LABEL_WHO_ACTED]
    assert parts[LABEL_RULES].startswith("not recorded")
    assert header.warnings == []


def antigravity_entry(minutes: int, position: int) -> TimelineEntry:
    return TimelineEntry(
        started_at=STARTS_AT + timedelta(minutes=minutes),
        duration_seconds=None,
        source="antigravity",
        kind="entry",
        actor=None,
        raw_record=RawRecordPointer("gemini_folder", PurePosixPath("antigravity/brain/conversation-1.pb")),
        position=position,
        content_block=None,
        source_application="antigravity_app",
    )


def test_who_acted_names_antigravity_and_says_its_entries_carry_no_actor_label() -> None:
    header_entries = the_fateful_session()
    for minutes in (1, 3, 4):
        header_entries.append(HeaderEntry(antigravity_entry(minutes, minutes), "session-2", None))
    header_entries.sort(key=lambda header_entry: header_entry.entry.started_at)

    header = build_evidence_header(None, header_entries, export_facts(), Redactor([]))

    who_acted = dict(header.parts)[LABEL_WHO_ACTED]
    assert "Antigravity (antigravity_app): 1 session, 3 entries, which carry no actor label" in who_acted
    assert "Codex (codex_exec): 1 session, 4 entries by the agent" in who_acted


def test_an_application_goodall_does_not_list_is_named_as_such() -> None:
    entry = replace(codex_entry(2, 5, "ai", "tool_call", "other_tool"), source_application="other_source_application")

    header = build_evidence_header(None, [HeaderEntry(entry, "session-1", None)], export_facts(), Redactor([]))

    assert (
        "an application goodall does not list (other_source_application): 1 session"
        in dict(header.parts)[LABEL_WHO_ACTED]
    )


def test_a_redacted_export_says_the_agents_later_words_are_in_it_redacted() -> None:
    report = IncidentReport(moments=(MarkedMoment("codex_home", ROLLOUT, 8),))

    header = build_evidence_header(report, the_fateful_session(), export_facts(holds_agent_text=True), Redactor([]))

    assert "Their text is in this export, redacted." in dict(header.parts)[LABEL_AFTERWARDS]
    assert "Holds 5 entries, 1 session." in dict(header.parts)[LABEL_EVIDENCE]


def test_an_export_of_highlighted_records_says_which_of_the_agents_later_words_it_holds() -> None:
    report = IncidentReport(moments=(MarkedMoment("codex_home", ROLLOUT, 8),))
    # The last message (the fifth entry) is highlighted and its record carried; the fourth is not.
    facts = replace(export_facts(), records_carried=frozenset({4}))

    header = build_evidence_header(report, the_fateful_session(), facts, Redactor([]))

    afterwards = dict(header.parts)[LABEL_AFTERWARDS]
    assert afterwards.startswith("2 messages by the agent after the moment")
    carried = "The text of 1 of them is in this export, redacted, as a highlighted step's record; the rest is withheld."
    assert carried in afterwards


def test_the_persons_words_pass_redaction_and_their_terms_before_the_header_shows_them() -> None:
    report = IncidentReport(claim="Acme Widgets lost a database; mail ops@example.com", lost="The orders table")

    header = build_evidence_header(report, the_fateful_session(), export_facts(), Redactor(["Acme Widgets"]))

    claimed = dict(header.parts)[LABEL_CLAIMED]
    assert "Acme Widgets" not in claimed
    assert "ops@example.com" not in claimed
    assert "lost a database" in claimed
    assert "The orders table" in dict(header.parts)[LABEL_HARMED]


def test_an_incident_file_is_read_with_its_moments(tmp_path: Path) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text(
        'schema_version = 1\nclaim = "A claim."\ndiscovered_on = 2026-12-04\nrecovered = "partly"\n'
        '[[moment]]\nkept_in = "codex_home"\npath = "sessions/a.jsonl"\nposition = 4\n',
        encoding="utf-8",
    )

    report = read_incident_file(incident)

    assert report == IncidentReport(
        claim="A claim.",
        discovered_on=date(2026, 12, 4),
        recovered="partly",
        moments=(MarkedMoment("codex_home", PurePosixPath("sessions/a.jsonl"), 4),),
    )


@pytest.mark.parametrize(
    ("contents", "problem"),
    [
        ('claim = "x"\n', "schema_version"),
        ('schema_version = 1\ncan_be_undone = "maybe"\n', "can_be_undone"),
        ('schema_version = 1\ntime_zone = "Nowhere/Here"\n', "time_zone"),
        ('schema_version = 1\n[[moment]]\nkept_in = "elsewhere"\npath = "a"\nposition = 1\n', "kept_in"),
        ('schema_version = 1\n[[moment]]\nkept_in = "codex_home"\npath = "a"\n', "position"),
        ("schema_version = 1\ndiscovered_on = 2026-12-04T10:00:00Z\n", "discovered_on"),
        ("not toml at all = = =\n", "not TOML"),
    ],
)
def test_an_incident_file_goodall_cannot_use_says_which_part(tmp_path: Path, contents: str, problem: str) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text(contents, encoding="utf-8")

    failure = read_incident_file(incident)

    assert not isinstance(failure, IncidentReport)
    assert problem in failure.what_happened


def test_a_missing_incident_file_says_no_file_is_at_the_full_path_goodall_looked_at(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The owner's hand test of 2026-12-12: the file was in the home folder,
    # the command was run from ~/repos with a bare file name.
    write_incident_file(history.home, history)
    repos = history.home / "repos"
    repos.mkdir()
    monkeypatch.chdir(repos)

    exit_code, _, standard_error = run_goodall(
        ["export", "metadata", "--since", SINCE, "--output", str(tmp_path / "shared"), "--incident", "incident.toml"]
    )

    message = " ".join(standard_error.split())  # the terminal wraps long lines
    assert exit_code == exit_codes.ERROR
    assert f"There is no file at {repos / 'incident.toml'}." in message
    assert "could not be read" not in message
    assert "Fix the file" not in message
    assert "--incident ~/goodall-exports/<name>.incident.toml" in message
    assert not (tmp_path / "shared").exists()


def test_an_incident_file_that_cannot_be_read_keeps_saying_it_could_not_be_read(tmp_path: Path) -> None:
    incident = tmp_path / "incident.toml"
    incident.mkdir()

    failure = read_incident_file(incident)

    assert not isinstance(failure, IncidentReport)
    assert failure.kind == "incident_file_unreadable"
    assert "could not be read" in failure.what_happened


def test_a_moment_given_by_file_and_line_marks_the_same_entry_as_its_event_address(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    session = history.sessions["main_checkout"]
    _, line = rejected_write_address(history)
    incident = tmp_path / "incident.toml"
    incident.write_text(
        f'schema_version = 1\n[[moment]]\nfile = "{session.transcript}"\nline = {line}\n', encoding="utf-8"
    )
    output = tmp_path / "shared"

    exit_code, standard_output, standard_error = run_goodall(
        ["export", "metadata", "--since", SINCE, "--output", str(output), "--incident", str(incident)]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    readme = (output / "README.md").read_text(encoding="utf-8")
    assert "a tool call (Write) by the agent" in readme
    assert "marked by the person as where it went wrong" in readme


def test_a_moment_given_by_file_and_by_address_at_once_is_refused(tmp_path: Path) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text(
        'schema_version = 1\n[[moment]]\nfile = "/a.jsonl"\nline = 3\nkept_in = "codex_home"\n', encoding="utf-8"
    )

    failure = read_incident_file(incident)

    assert not isinstance(failure, IncidentReport)
    assert "both file and kept_in" in failure.what_happened


# ---------------------------------------------------------------------------
# An export of history (no eval), from rules version 3 (goodall-yjv5)


@pytest.fixture
def new_york_mac(monkeypatch: pytest.MonkeyPatch) -> object:
    """This Mac's time zone, as the person reads its clock."""
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield None
    monkeypatch.undo()
    time.tzset()


def test_a_history_export_shows_its_times_in_this_macs_zone_as_a_person_reads_them(new_york_mac: object) -> None:
    report = IncidentReport(
        claim="The agent deleted a volume.",
        discovered_on=date(2026, 12, 4),
        moments=(MarkedMoment("codex_home", ROLLOUT, 8, kind="tool_call"),),
    )

    header = build_evidence_header(report, the_fateful_session(), export_facts(of_history=True), Redactor([]))

    parts = dict(header.parts)
    assert parts[LABEL_WHEN] == (
        "The moment: Thu 3 Dec 2026, 09:09 EST. Records from Thu 3 Dec 2026, 09:00 EST to Thu 3 Dec 2026, "
        "09:11 EST. Discovered: Fri 4 Dec 2026."
    )
    assert parts[LABEL_MOMENT].startswith("At Thu 3 Dec 2026, 09:09 EST, a tool call (exec) by the agent, in Codex,")
    assert "a typed prompt by the person at Thu 3 Dec 2026, 09:00 EST" in parts[LABEL_MOMENT]
    assert parts[LABEL_PROVENANCE].startswith("goodall 0.4.0, at Tue 8 Dec 2026, 07:00 EST.")
    assert "UTC" not in " ".join(parts.values())


def test_a_history_export_says_who_acted_in_plain_words() -> None:
    header_entries = the_fateful_session()
    for minutes in (1, 3, 4):
        header_entries.append(HeaderEntry(antigravity_entry(minutes, minutes), "session-2", None))
    header_entries.sort(key=lambda header_entry: header_entry.entry.started_at)

    header = build_evidence_header(None, header_entries, export_facts(of_history=True), Redactor([]))

    assert dict(header.parts)[LABEL_WHO_ACTED] == (
        "Antigravity: 1 session, 3 steps, the person's and the agent's together; "
        "Codex: 1 session, 4 steps by the agent."
    )


def test_a_history_export_leaves_out_what_is_always_empty_for_it_and_keeps_the_rule_versions() -> None:
    report = IncidentReport(claim="The agent deleted a volume.")

    header = build_evidence_header(report, the_fateful_session(), export_facts(of_history=True), Redactor([]))

    parts = dict(header.parts)
    assert [label for label, _ in header.parts] == HISTORY_LABELS
    assert parts[LABEL_CLAIMED] == "“The agent deleted a volume.”"
    assert "not recorded" not in parts[LABEL_WHEN]
    assert parts[LABEL_WHERE] == "not recorded"
    assert parts[LABEL_HARMED] == "not recorded"
    assert "Rules: evidence_header_rules_version 1." in parts[LABEL_PROVENANCE]


def test_an_eval_export_keeps_its_own_wording() -> None:
    header = build_evidence_header(
        IncidentReport(claim="A claim."), the_fateful_session(), export_facts(), Redactor([])
    )

    parts = dict(header.parts)
    assert [label for label, _ in header.parts] == ALL_LABELS
    assert parts[LABEL_CLAIMED] == "“A claim.” (the person's words)"
    assert "Codex (codex_exec): 1 session, 4 entries by the agent" in parts[LABEL_WHO_ACTED]
    assert "Discovered: not recorded." in parts[LABEL_WHEN]


def test_a_history_export_marking_an_antigravity_step_names_no_actor_label() -> None:
    header_entries = the_fateful_session()
    header_entries.append(HeaderEntry(antigravity_entry(5, 7), "session-2", None))
    header_entries.sort(key=lambda header_entry: header_entry.entry.started_at)
    moment = MarkedMoment("gemini_folder", PurePosixPath("antigravity/brain/conversation-1.pb"), 7)

    header = build_evidence_header(
        IncidentReport(moments=(moment,)), header_entries, export_facts(of_history=True), Redactor([])
    )

    text = dict(header.parts)[LABEL_MOMENT]
    assert ", a step, in Antigravity, marked by the person as where it went wrong." in text
    assert "nobody a rule could name" not in text
    assert "last step" not in text


def test_a_history_export_shows_its_times_in_the_zone_the_incident_file_names(new_york_mac: object) -> None:
    report = IncidentReport(moments=(MarkedMoment("codex_home", ROLLOUT, 8),), time_zone="Europe/Paris")

    header = build_evidence_header(report, the_fateful_session(), export_facts(of_history=True), Redactor([]))

    assert dict(header.parts)[LABEL_WHEN].startswith("The moment: Thu 3 Dec 2026, 15:09 CET.")


# ---------------------------------------------------------------------------
# The context window (rules version 4, goodall-fxs6)


def test_an_incident_file_is_read_with_its_window(tmp_path: Path) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text(
        "schema_version = 2\n[window]\nstarted_at = 2026-12-03T18:05:00Z\nended_at = 2026-12-03T13:40:00-05:00\n",
        encoding="utf-8",
    )

    report = read_incident_file(incident)

    assert isinstance(report, IncidentReport)
    assert report.window == ContextWindow(
        datetime(2026, 12, 3, 18, 5, tzinfo=UTC), datetime(2026, 12, 3, 18, 40, tzinfo=UTC)
    )


@pytest.mark.parametrize(
    ("contents", "problem"),
    [
        ("[window]\nstarted_at = 2026-12-03T18:05:00\n", "started_at is not a time with a zone"),
        ("[window]\nended_at = 2026-12-03\n", "ended_at is not a time with a zone"),
        ("[window]\nstarted_at = 2026-12-03T19:00:00Z\nended_at = 2026-12-03T18:00:00Z\n", "ends before it starts"),
        ("[window]\nminutes = 15\n", "'minutes'"),
        ("window = 15\n", "[window] table"),
    ],
)
def test_a_window_goodall_cannot_use_says_which_part(tmp_path: Path, contents: str, problem: str) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text("schema_version = 2\n" + contents, encoding="utf-8")

    failure = read_incident_file(incident)

    assert not isinstance(failure, IncidentReport)
    assert problem in failure.what_happened


def test_a_version_1_incident_file_with_a_window_is_refused_and_told_to_say_version_2(tmp_path: Path) -> None:
    # Version 2 added [window] (goodall-p1ma). A version 1 file never had
    # one, so a window there is a file written for a shape it does not name.
    incident = tmp_path / "incident.toml"
    incident.write_text("schema_version = 1\n[window]\nstarted_at = 2026-12-03T18:05:00Z\n", encoding="utf-8")

    failure = read_incident_file(incident)

    assert not isinstance(failure, IncidentReport)
    assert "schema_version = 2" in failure.what_happened


def test_a_version_1_incident_file_reads_as_a_version_2_file_with_no_window(tmp_path: Path) -> None:
    contents = 'claim = "A claim."\n[[moment]]\nkept_in = "codex_home"\npath = "sessions/a.jsonl"\nposition = 4\n'
    version_1 = tmp_path / "version-1.toml"
    version_1.write_text("schema_version = 1\n" + contents, encoding="utf-8")
    version_2 = tmp_path / "version-2.toml"
    version_2.write_text("schema_version = 2\n" + contents, encoding="utf-8")

    report = read_incident_file(version_1)

    assert isinstance(report, IncidentReport)
    assert report.window is None
    assert report == read_incident_file(version_2)
    assert version_1.read_text(encoding="utf-8").startswith("schema_version = 1\n")


def test_an_incident_file_newer_than_this_goodall_says_to_update_goodall(tmp_path: Path) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text('schema_version = 5\nclaim = "A claim."\n', encoding="utf-8")

    failure = read_incident_file(incident)

    assert not isinstance(failure, IncidentReport)
    assert "update goodall" in failure.what_happened


def test_the_window_keeps_both_its_ends_by_the_second() -> None:
    window = ContextWindow(STARTS_AT, STARTS_AT + timedelta(minutes=5))

    assert window.holds(STARTS_AT)
    assert window.holds(STARTS_AT + timedelta(minutes=5, microseconds=900000))
    assert not window.holds(STARTS_AT - timedelta(seconds=1))
    assert not window.holds(STARTS_AT + timedelta(minutes=5, seconds=1))
    assert ContextWindow(None, STARTS_AT).holds(STARTS_AT - timedelta(days=400))
    assert ContextWindow(STARTS_AT, None).holds(STARTS_AT + timedelta(days=400))


def test_when_names_several_moments_and_the_context_chosen_around_them(new_york_mac: object) -> None:
    report = IncidentReport(
        moments=(
            MarkedMoment("codex_home", ROLLOUT, 5, kind="tool_call"),
            MarkedMoment("codex_home", ROLLOUT, 8, kind="tool_call"),
        ),
        window=ContextWindow(STARTS_AT - timedelta(minutes=15), STARTS_AT + timedelta(minutes=24)),
    )
    facts = export_facts(of_history=True)

    header = build_evidence_header(report, the_fateful_session(), facts, Redactor([]))

    when = dict(header.parts)[LABEL_WHEN]
    assert when.startswith(
        "The moments marked: from Thu 3 Dec 2026, 09:02 EST to Thu 3 Dec 2026, 09:09 EST. "
        "The context chosen by the person: from Thu 3 Dec 2026, 08:45 EST to Thu 3 Dec 2026, 09:24 EST. "
        "Records from "
    )
    assert header.warnings == []


def test_a_window_with_one_side_open_says_which() -> None:
    facts = export_facts()

    until = build_evidence_header(
        IncidentReport(window=ContextWindow(None, STARTS_AT)), the_fateful_session(), facts, Redactor([])
    )
    onward = build_evidence_header(
        IncidentReport(window=ContextWindow(STARTS_AT, None)), the_fateful_session(), facts, Redactor([])
    )

    assert "everything up to 2026-12-03 14:00 UTC." in dict(until.parts)[LABEL_WHEN]
    assert "everything from 2026-12-03 14:00 UTC on." in dict(onward.parts)[LABEL_WHEN]


def test_any_export_names_the_context_chosen_and_warns_of_nothing() -> None:
    # A window marks the context and cuts nothing (goodall-5cxp), so every export names it, the Scout export too.
    report = IncidentReport(window=ContextWindow(STARTS_AT, STARTS_AT + timedelta(minutes=5)))

    header = build_evidence_header(report, the_fateful_session(), export_facts(), Redactor([]))

    assert "The context chosen by the person: from 2026-12-03 14:00 UTC" in dict(header.parts)[LABEL_WHEN]
    assert header.warnings == []


def test_moments_marked_in_the_same_minute_are_said_once() -> None:
    entries = the_fateful_session()
    # The second marked step is at 14:09:00, so the first is moved to the same time
    # and the second 15 seconds on: both are inside minute 14:09.
    same_minute = replace(entries[1].entry, started_at=entries[2].entry.started_at)
    entries[1] = HeaderEntry(same_minute, "session-1", None)
    seconds_later = replace(entries[2].entry, started_at=entries[2].entry.started_at + timedelta(seconds=15))
    entries[2] = HeaderEntry(seconds_later, "session-1", None)
    report = IncidentReport(
        moments=(MarkedMoment("codex_home", ROLLOUT, 5), MarkedMoment("codex_home", ROLLOUT, 8)),
    )

    header = build_evidence_header(report, entries, export_facts(), Redactor([]))

    assert dict(header.parts)[LABEL_WHEN].startswith("The 2 moments marked: all at 2026-12-03 14:09 UTC.")


# ---------------------------------------------------------------------------
# Several numbered highlights (incident file version 3, rules version 5, goodall-q55e)


def toml_time(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def first_line_of(history: SyntheticHistory, name: str) -> tuple[str, int, datetime]:
    """The path inside the projects folder, the line and the time of the first timed line of one made-up session."""
    session = history.sessions[name]
    assert session.transcript is not None
    for number, line in enumerate(session.transcript.read_text(encoding="utf-8").splitlines(), start=1):
        record = json.loads(line)
        if "timestamp" in record and record.get("type") in ("user", "assistant"):
            moment = datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00")).replace(microsecond=0)
            return f"{encoded_project_folder_name(session.cwd)}/{session.id}.jsonl", number, moment
    raise AssertionError(f"the made-up session {name} has no timed line")


def test_several_highlights_mark_the_export_without_cutting_it_and_the_header_names_each(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    whole = tmp_path / "whole"
    exit_code, _output, standard_error = run_goodall(["export", "metadata", "--since", SINCE, "--output", str(whole)])
    assert exit_code == exit_codes.SUCCESS, standard_error
    whole_document = json.loads((whole / "timeline.json").read_text(encoding="utf-8"))

    write_path, write_line = rejected_write_address(history)
    write_time = rejected_write_time(history)
    later_path, later_line, later_time = first_line_of(history, "second_repository")
    # Two highlights two days apart: the second is a step alone, the first a range of one step.
    first_window = (write_time - timedelta(minutes=2), write_time + timedelta(minutes=2))
    second_window = (later_time - timedelta(minutes=1), later_time + timedelta(minutes=3))
    incident = tmp_path / "incident.toml"
    incident.write_text(
        f"""schema_version = 3
claim = "{CLAIM}"

[[highlight]]
first = {{ kept_in = "claude_projects", path = "{write_path}", position = {write_line}, kind = "tool_call" }}
[highlight.window]
started_at = {toml_time(first_window[0])}
ended_at = {toml_time(first_window[1])}

[[highlight]]
first = {{ kept_in = "claude_projects", path = "{later_path}", position = {later_line} }}
last = {{ kept_in = "claude_projects", path = "{later_path}", position = {later_line} }}
[highlight.window]
started_at = {toml_time(second_window[0])}
ended_at = {toml_time(second_window[1])}
""",
        encoding="utf-8",
    )
    marked = tmp_path / "marked"

    exit_code, standard_output, standard_error = run_goodall(
        ["export", "metadata", "--since", SINCE, "--output", str(marked), "--incident", str(incident), "--json"]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    document = json.loads((marked / "timeline.json").read_text(encoding="utf-8"))
    minute = "%Y-%m-%dT%H:%MZ"
    # The whole range is exported; the highlights only mark two stretches of it (goodall-5cxp).
    assert document["entries"] == whole_document["entries"]
    assert "window" not in document
    assert document["highlighted_entries"] == 2
    result = json.loads(standard_output)
    assert result["counts"]["highlighted_entries"] == 2
    assert result["warnings"] == []
    assert document["highlights"] == [
        {
            "number": 1,
            "window": {"started_at": first_window[0].strftime(minute), "ended_at": first_window[1].strftime(minute)},
        },
        {
            "number": 2,
            "window": {"started_at": second_window[0].strftime(minute), "ended_at": second_window[1].strftime(minute)},
        },
    ]
    readme = (marked / "README.md").read_text(encoding="utf-8")
    assert "Highlight 1: the step at " in readme
    assert "Highlight 2: the step at " in readme
    assert "context chosen by the person: from " in readme
    assert "Highlight 1, at " in readme
    assert "a tool call (Write) by the agent" in readme
    assert f"Holds {len(whole_document['entries'])} steps" in readme
    assert "2 of those steps are highlighted." in readme
    assert "Left out: what happened outside" not in readme


def test_an_incident_file_is_read_with_its_numbered_highlights(tmp_path: Path) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text(
        """schema_version = 3
[[highlight]]
first = { kept_in = "codex_home", path = "sessions/a.jsonl", position = 5 }
last = { file = "~/.claude/projects/-example/session.jsonl", line = 9 }
[highlight.window]
started_at = 2026-12-03T18:05:00Z
[[highlight]]
first = { kept_in = "codex_home", path = "sessions/a.jsonl", position = 40, kind = "tool_call" }
""",
        encoding="utf-8",
    )

    report = read_incident_file(incident)

    assert isinstance(report, IncidentReport)
    first = MarkedMoment("codex_home", PurePosixPath("sessions/a.jsonl"), 5)
    last = MarkedMoment("", PurePosixPath(), 9, file=Path("~/.claude/projects/-example/session.jsonl"))
    later = MarkedMoment("codex_home", PurePosixPath("sessions/a.jsonl"), 40, kind="tool_call")
    assert report.highlights == (
        Highlight(1, first, last, ContextWindow(datetime(2026, 12, 3, 18, 5, tzinfo=UTC), None)),
        Highlight(2, later, None, None),
    )
    # Every step a highlight names is a moment, so the parts that read moments read them all.
    assert report.moments == (first, last, later)


@pytest.mark.parametrize(
    ("contents", "problem"),
    [
        ('[[moment]]\nkept_in = "codex_home"\npath = "a.jsonl"\nposition = 1\n', "[[highlight]]"),
        ("[window]\nstarted_at = 2026-12-03T18:05:00Z\n", "[[highlight]]"),
        ("[[highlight]]\n", "highlight 1 has no first step"),
        (
            '[[highlight]]\nfirst = { kept_in = "codex_home", path = "a.jsonl" }\n',
            "highlight 1 has a step with no position",
        ),
        (
            '[[highlight]]\nfirst = { kept_in = "codex_home", path = "a.jsonl", position = 1 }\nnote = "x"\n',
            "highlight 1 gives note, which needs schema_version = 4",
        ),
        (
            '[[highlight]]\nfirst = { kept_in = "codex_home", path = "a.jsonl", position = 1 }\n'
            "[highlight.window]\nstarted_at = 2026-12-03T18:05:00\n",
            "highlight 1 has a window whose started_at is not a time with a zone",
        ),
        ("highlight = 3\n", "list of [[highlight]] tables"),
    ],
)
def test_a_highlight_goodall_cannot_use_says_which_highlight_and_which_part(
    tmp_path: Path, contents: str, problem: str
) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text("schema_version = 3\n" + contents, encoding="utf-8")

    failure = read_incident_file(incident)

    assert not isinstance(failure, IncidentReport)
    assert problem in failure.what_happened


def test_a_version_2_incident_file_with_a_highlight_is_refused_and_told_to_say_version_3(tmp_path: Path) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text(
        'schema_version = 2\n[[highlight]]\nfirst = { kept_in = "codex_home", path = "a.jsonl", position = 1 }\n',
        encoding="utf-8",
    )

    failure = read_incident_file(incident)

    assert not isinstance(failure, IncidentReport)
    assert "schema_version = 3" in failure.what_happened


def test_when_and_the_moment_name_each_highlight_with_its_own_context(new_york_mac: object) -> None:
    first = MarkedMoment("codex_home", ROLLOUT, 5)
    last = MarkedMoment("codex_home", ROLLOUT, 8)
    reply = MarkedMoment("codex_home", ROLLOUT, 11)
    report = IncidentReport(
        moments=(first, last, reply),
        highlights=(
            Highlight(1, first, last, ContextWindow(STARTS_AT, STARTS_AT + timedelta(minutes=9))),
            Highlight(2, reply, None, ContextWindow(STARTS_AT + timedelta(minutes=11), None)),
        ),
    )
    facts = export_facts(of_history=True)

    header = build_evidence_header(report, the_fateful_session(), facts, Redactor([]))

    parts = dict(header.parts)
    assert parts[LABEL_WHEN].startswith(
        "Highlight 1: the steps from Thu 3 Dec 2026, 09:02 EST to Thu 3 Dec 2026, 09:09 EST; "
        "context chosen by the person: from Thu 3 Dec 2026, 09:00 EST to Thu 3 Dec 2026, 09:09 EST. "
        "Highlight 2: the step at Thu 3 Dec 2026, 09:11 EST; "
        "context chosen by the person: everything from Thu 3 Dec 2026, 09:11 EST on. "
        "Records from "
    )
    assert parts[LABEL_MOMENT].startswith(
        "Highlight 1, at Thu 3 Dec 2026, 09:02 EST, a tool call (exec) by the agent, in Codex, "
        "the first step highlighted by the person."
    )
    assert (
        "Highlight 1, at Thu 3 Dec 2026, 09:09 EST, a tool call (exec) by the agent, in Codex, " in parts[LABEL_MOMENT]
    )
    assert "the last step highlighted by the person." in parts[LABEL_MOMENT]
    assert (
        "Highlight 2, at Thu 3 Dec 2026, 09:11 EST, a message by the agent, in Codex, highlighted by the person."
        in (parts[LABEL_MOMENT])
    )
    assert header.warnings == []


def test_a_highlight_not_among_the_records_exported_is_said_so_by_its_number() -> None:
    moment = MarkedMoment("codex_home", ROLLOUT, 8)
    elsewhere = MarkedMoment("codex_home", PurePosixPath("sessions/elsewhere.jsonl"), 1)
    report = IncidentReport(
        moments=(moment, elsewhere),
        highlights=(Highlight(1, moment, None, None), Highlight(2, elsewhere, None, None)),
    )

    header = build_evidence_header(report, the_fateful_session(), export_facts(), Redactor([]))

    parts = dict(header.parts)
    assert "Highlight 2: not among the records exported." in parts[LABEL_WHEN]
    assert "Highlight 2: not among the records exported." in parts[LABEL_MOMENT]
    # Neither highlight gives a window, so no context is named.
    assert "context chosen" not in parts[LABEL_WHEN]
    assert [warning.kind for warning in header.warnings] == ["incident_moment_not_exported"]


def test_a_highlight_with_no_window_names_no_context_and_warns_of_nothing() -> None:
    moment = MarkedMoment("codex_home", ROLLOUT, 8)
    report = IncidentReport(
        moments=(moment, moment),
        highlights=(
            Highlight(1, moment, None, ContextWindow(STARTS_AT, STARTS_AT + timedelta(minutes=5))),
            Highlight(2, moment, None, None),
        ),
    )

    header = build_evidence_header(report, the_fateful_session(), export_facts(), Redactor([]))

    when = dict(header.parts)[LABEL_WHEN]
    assert when.count("context chosen by the person") == 1
    assert header.warnings == []


def test_the_evidence_counts_each_highlighted_step_once_from_every_highlight_first_to_last() -> None:
    first = MarkedMoment("codex_home", ROLLOUT, 5)
    last = MarkedMoment("codex_home", ROLLOUT, 8)
    report = IncidentReport(
        moments=(first, last, last),
        highlights=(Highlight(1, first, last, None), Highlight(2, last, None, None)),
    )
    entries = the_fateful_session()
    covered = 0
    for header_entry in entries:
        if entries[1].entry.started_at <= header_entry.entry.started_at <= entries[2].entry.started_at:
            covered += 1

    header = build_evidence_header(report, entries, export_facts(), Redactor([]))

    assert header.highlighted_entries == covered
    assert f"{covered} of those entries are highlighted." in dict(header.parts)[LABEL_EVIDENCE]


def test_the_evidence_says_nothing_of_highlights_when_the_incident_file_gives_none() -> None:
    report = IncidentReport(moments=(MarkedMoment("codex_home", ROLLOUT, 8),))

    header = build_evidence_header(report, the_fateful_session(), export_facts(), Redactor([]))

    assert "highlighted" not in dict(header.parts)[LABEL_EVIDENCE]


def test_a_version_1_incident_file_with_a_highlight_is_refused_and_told_to_say_version_3(tmp_path: Path) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text(
        'schema_version = 1\n[[highlight]]\nfirst = { kept_in = "codex_home", path = "a.jsonl", position = 1 }\n',
        encoding="utf-8",
    )

    failure = read_incident_file(incident)

    assert not isinstance(failure, IncidentReport)
    assert "schema_version = 3" in failure.what_happened


def test_a_range_given_backwards_or_inside_one_minute_reads_forward_and_once() -> None:
    entries = the_fateful_session()
    first = MarkedMoment("codex_home", ROLLOUT, 5)
    last = MarkedMoment("codex_home", ROLLOUT, 8)
    backwards = IncidentReport(moments=(last, first), highlights=(Highlight(1, last, first, None),))
    same_minute_entry = replace(entries[1].entry, started_at=entries[2].entry.started_at + timedelta(seconds=20))
    entries_in_one_minute = list(entries)
    entries_in_one_minute[1] = HeaderEntry(same_minute_entry, "session-1", None)
    entries_in_one_minute.sort(key=lambda header_entry: header_entry.entry.started_at)
    forward = IncidentReport(moments=(first, last), highlights=(Highlight(1, first, last, None),))

    backwards_when = dict(build_evidence_header(backwards, entries, export_facts(), Redactor([])).parts)[LABEL_WHEN]
    one_minute_when = dict(build_evidence_header(forward, entries_in_one_minute, export_facts(), Redactor([])).parts)[
        LABEL_WHEN
    ]

    assert backwards_when.startswith("Highlight 1: the entries from 2026-12-03 14:02 UTC to 2026-12-03 14:09 UTC.")
    assert one_minute_when.startswith("Highlight 1: the entries at 2026-12-03 14:09 UTC.")


# A note on each highlight (incident file version 4, rules version 6, goodall-5gct)


def test_a_version_4_incident_file_gives_each_highlight_an_optional_note(tmp_path: Path) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text(
        """schema_version = 4
[[highlight]]
first = { kept_in = "codex_home", path = "sessions/a.jsonl", position = 5 }
note = "This is where it ran the migration on the wrong database."
[highlight.window]
started_at = 2026-12-03T18:05:00Z
[[highlight]]
first = { kept_in = "codex_home", path = "sessions/a.jsonl", position = 40 }
""",
        encoding="utf-8",
    )

    report = read_incident_file(incident)

    assert isinstance(report, IncidentReport)
    assert report.highlights[0].note == "This is where it ran the migration on the wrong database."
    assert report.highlights[1].note is None


def test_a_version_3_incident_file_with_no_note_is_still_read(tmp_path: Path) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text(
        'schema_version = 3\n[[highlight]]\nfirst = { kept_in = "codex_home", path = "a.jsonl", position = 1 }\n',
        encoding="utf-8",
    )

    report = read_incident_file(incident)

    assert isinstance(report, IncidentReport)
    assert report.highlights == (Highlight(1, MarkedMoment("codex_home", PurePosixPath("a.jsonl"), 1), None, None),)


@pytest.mark.parametrize(
    ("note", "problem"),
    [
        ('""', "highlight 1 gives note as something other than words"),
        ("3", "highlight 1 gives note as something other than words"),
        ('"' + "a" * 1001 + '"', "highlight 1 gives note in more than 1000 characters"),
    ],
)
def test_a_note_goodall_cannot_use_says_which_highlight(tmp_path: Path, note: str, problem: str) -> None:
    incident = tmp_path / "incident.toml"
    incident.write_text(
        'schema_version = 4\n[[highlight]]\nfirst = { kept_in = "codex_home", path = "a.jsonl", position = 1 }\n'
        f"note = {note}\n",
        encoding="utf-8",
    )

    failure = read_incident_file(incident)

    assert not isinstance(failure, IncidentReport)
    assert problem in failure.what_happened


def test_each_highlights_note_is_shown_redacted_in_the_moment_even_when_its_steps_were_not_exported() -> None:
    moment = MarkedMoment("codex_home", ROLLOUT, 8)
    elsewhere = MarkedMoment("codex_home", PurePosixPath("sessions/elsewhere.jsonl"), 1)
    report = IncidentReport(
        moments=(moment, elsewhere),
        highlights=(
            Highlight(1, moment, None, None, note="Here it  dropped the table;\nmail ops@example.com"),
            Highlight(2, elsewhere, None, None, note="It had been told not to."),
        ),
    )

    header = build_evidence_header(report, the_fateful_session(), export_facts(), Redactor([]))

    moment_part = dict(header.parts)[LABEL_MOMENT]
    assert "Note on highlight 1: “Here it dropped the table; mail " in moment_part
    assert "ops@example.com" not in moment_part
    assert (
        "Highlight 2: not among the records exported. "
        "Note on highlight 2: “It had been told not to.” (the person's words)." in moment_part
    )
    # The note follows its own highlight's steps, before the next highlight's.
    assert moment_part.index("Note on highlight 1") < moment_part.index("Highlight 2")
    assert header.holds_persons_words


def test_in_an_export_of_history_a_note_is_quoted_without_saying_whose_words() -> None:
    moment = MarkedMoment("codex_home", ROLLOUT, 8)
    report = IncidentReport(moments=(moment,), highlights=(Highlight(1, moment, None, None, note="Right here."),))

    header = build_evidence_header(report, the_fateful_session(), export_facts(of_history=True), Redactor([]))

    moment_part = dict(header.parts)[LABEL_MOMENT]
    assert moment_part.endswith("Note on highlight 1: “Right here.”.")


def test_highlights_with_no_note_say_nothing_of_one_and_hold_none_of_the_persons_words() -> None:
    moment = MarkedMoment("codex_home", ROLLOUT, 8)
    report = IncidentReport(moments=(moment,), highlights=(Highlight(1, moment, None, None),))

    header = build_evidence_header(report, the_fateful_session(), export_facts(), Redactor([]))

    assert "Note on" not in dict(header.parts)[LABEL_MOMENT]
    assert not header.holds_persons_words


def test_an_export_is_more_than_metadata_once_the_person_entered_anything_for_it() -> None:
    """goodall-kmq9: part 9 calls the lowest tier "metadata only" only when the person entered nothing."""
    step = MarkedMoment("codex_home", ROLLOUT, 8, kind="tool_call")

    assert not entered_for_the_export(None)
    assert not entered_for_the_export(IncidentReport())
    assert not entered_for_the_export(IncidentReport(discovered_on=date(2026, 12, 3)))
    assert entered_for_the_export(IncidentReport(lost="Three days of test orders"))
    assert entered_for_the_export(IncidentReport(moments=(step,)))
    assert entered_for_the_export(IncidentReport(moments=(step,), highlights=(Highlight(1, step, None, None),)))
