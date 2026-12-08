"""Tests for why the factory's queues hold what they hold (goodall-l28).

The owner asked, with the factory on, why the backlog was full and the
queues nearly empty, and answering took three queries by hand. These tests
hold the functions that answer it: each is pure, over a list of issues in
the shape `bd ready --json` gives and over the calibration log's entries, so
no test here needs Beads. The page and the terminal line that show the
answer are tested outside-in in `test_factory_history.py` and
`test_factory_watch.py`.
"""

from __future__ import annotations

import sys

from factory_workspace import FACTORY_COMMAND, REPOSITORY_ROOT

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_backlog  # noqa: E402
import factory_settings  # noqa: E402

LABELS = [
    factory_backlog.TriageLabel("ready-for-agent", "An agent builds it as written."),
    factory_backlog.TriageLabel("needs-agent-triage", "A seat's session works the issue out."),
    factory_backlog.TriageLabel("needs-human-hands", "The owner runs through something by hand."),
    factory_backlog.TriageLabel("needs-human-input", "The owner gives specific input."),
]


def issue(issue_id: str, assignee: str = "", labels: list[str] | None = None, **fields: object) -> dict[str, object]:
    """One ready issue, as `bd ready --json` gives it."""
    ready_issue: dict[str, object] = {
        "id": issue_id,
        "title": f"The title of {issue_id}",
        "status": "open",
        "issue_type": "task",
        "labels": labels or [],
    }
    if assignee:
        ready_issue["assignee"] = assignee
    ready_issue.update(fields)
    return ready_issue


def ids(issues: list[dict[str, object]]) -> list[str]:
    return [str(each.get("id")) for each in issues]


# --- The current triage labels -----------------------------------------------------


def test_the_current_labels_are_read_from_the_first_table_of_the_triage_labels_document() -> None:
    document = (
        "# Triage Labels\n\nIntro.\n\n"
        "| Label | Who acts next |\n| --- | --- |\n"
        "| `ready-for-agent` | An agent builds it as written. |\n"
        "| `needs-human-input` | The owner gives specific input. |\n\n"
        "| Role in mattpocock/skills | Label in our tracker |\n| --- | --- |\n"
        "| `needs-triage` | `needs-agent-triage` |\n"
    )

    labels = factory_backlog.triage_labels_in(document)

    assert [label.name for label in labels] == ["ready-for-agent", "needs-human-input"]
    assert labels[1].who_acts_next == "The owner gives specific input."
    assert labels[1].waits_on_the_owner
    assert not labels[0].waits_on_the_owner


def test_the_repositorys_own_document_names_the_label_the_queue_needs() -> None:
    document = (REPOSITORY_ROOT / "docs" / "agents" / "triage-labels.md").read_text()

    names = [label.name for label in factory_backlog.triage_labels_in(document)]

    assert "ready-for-agent" in names
    assert "needs-triage" not in names  # a retired label, named only in the second table


# --- The table of ready issues by seat and label ---------------------------------------


def test_each_ready_issue_is_counted_once_by_its_assignee_and_its_triage_label() -> None:
    issues = [
        issue("goodall-aaa", "capture", ["ready-for-agent", "seat:capture"]),
        issue("goodall-bbb", "capture", ["needs-human-input"]),
        issue("goodall-ccc", "analysis", ["needs-human-input"]),
        issue("goodall-ddd", "", []),
    ]

    table = factory_backlog.ready_table(issues, LABELS)

    assert ids(table.issues_in(seat_key="capture", label="ready-for-agent")) == ["goodall-aaa"]
    assert ids(table.issues_in(seat_key="capture")) == ["goodall-aaa", "goodall-bbb"]
    assert ids(table.issues_in(label="needs-human-input")) == ["goodall-bbb", "goodall-ccc"]
    assert ids(table.issues_in(seat_key=factory_backlog.NO_SEAT, label=factory_backlog.NO_TRIAGE_LABEL)) == [
        "goodall-ddd"
    ]
    assert len(table.issues_in()) == 4


def test_every_seat_and_every_current_label_has_its_row_and_column_even_when_empty() -> None:
    table = factory_backlog.ready_table([], LABELS)

    assert table.labels[: len(LABELS)] == [label.name for label in LABELS]
    assert "foundations" in table.seats
    assert table.issues_in(seat_key="foundations") == []


def test_a_label_not_in_the_current_set_gets_a_column_of_its_own_and_is_marked_as_such() -> None:
    issues = [
        issue("goodall-aaa", "capture", ["ready-for-human", "seat:capture"]),
        issue("goodall-bbb", "capture", ["parked", "needs-human-input"]),
    ]

    table = factory_backlog.ready_table(issues, LABELS)

    assert "ready-for-human" in table.labels
    assert table.not_current == ["ready-for-human"]
    assert "seat:capture" not in table.labels  # a label of another kind
    assert "parked" not in table.labels
    assert ids(table.issues_in(label="needs-human-input")) == ["goodall-bbb"]


def test_an_assignee_who_is_not_a_seat_gets_a_row_of_their_own() -> None:
    table = factory_backlog.ready_table([issue("goodall-aaa", "A Person", ["ready-for-agent"])], LABELS)

    assert "A Person" in table.seats
    assert ids(table.issues_in(seat_key="A Person")) == ["goodall-aaa"]


# --- In a queue, waiting on the owner, or neither ----------------------------------------


def test_only_what_the_runner_would_take_is_counted_as_in_a_queue() -> None:
    issues = [
        issue("goodall-aaa", "capture", ["ready-for-agent"]),
        issue("goodall-bbb", "capture", ["ready-for-agent"], issue_type="epic"),
        issue("goodall-ccc", "capture", ["ready-for-agent", "parked", "needs-human-input"]),
        issue("goodall-ddd", "A Person", ["ready-for-agent"]),
        issue("goodall-eee", "", ["ready-for-agent"]),
    ]

    where = factory_backlog.where_ready_issues_are(issues, LABELS)

    assert ids(where.in_a_queue) == ["goodall-aaa"]


def test_issues_waiting_on_the_owner_are_counted_by_reason() -> None:
    issues = [
        issue("goodall-aaa", "capture", ["needs-human-input"]),
        issue("goodall-bbb", "", ["needs-human-hands"]),
        issue("goodall-ccc", "capture", ["ready-for-agent", "parked", "needs-human-input"]),
        issue("goodall-ddd", "capture", ["needs-agent-triage"]),
    ]

    where = factory_backlog.where_ready_issues_are(issues, LABELS)

    assert ids(where.waiting_on_the_owner[factory_backlog.PARKED_REASON]) == ["goodall-ccc"]
    assert ids_for_the_reason_starting(where.waiting_on_the_owner, "needs-human-hands: The owner") == ["goodall-bbb"]
    assert where.count_waiting_on_the_owner() == 3


def ids_for_the_reason_starting(issues_by_reason: dict[str, list[dict[str, object]]], start: str) -> list[str]:
    for reason, reason_issues in issues_by_reason.items():
        if reason.startswith(start):
            return ids(reason_issues)
    return []


def test_every_ready_issue_is_in_a_queue_waiting_on_the_owner_or_elsewhere_with_a_reason() -> None:
    issues = [
        issue("goodall-aaa", "capture", ["ready-for-agent"]),
        issue("goodall-bbb", "capture", ["needs-agent-triage"]),
        issue("goodall-ccc", "", []),
        issue("goodall-ddd", "capture", ["ready-for-human"]),
        issue("goodall-eee", "capture", [], issue_type="epic"),
        issue("goodall-fff", "capture", []),
        issue("goodall-ggg", "A Person", ["ready-for-agent"]),
    ]

    where = factory_backlog.where_ready_issues_are(issues, LABELS)

    elsewhere = {reason: ids(reason_issues) for reason, reason_issues in where.elsewhere.items()}
    assert elsewhere[factory_backlog.EPIC_REASON] == ["goodall-eee"]
    assert elsewhere[factory_backlog.NOT_ROUTED_REASON] == ["goodall-ccc"]
    assert elsewhere[factory_backlog.NOT_A_SEAT_REASON] == ["goodall-ggg"]
    assert elsewhere[factory_backlog.NO_TRIAGE_LABEL_REASON] == ["goodall-fff"]
    assert ids(where.in_a_queue) == ["goodall-aaa", "goodall-bbb"]  # a seat takes its triage issues (ADR 0037)
    assert ids_for_the_reason_starting(where.elsewhere, "ready-for-human: not a current") == ["goodall-ddd"]
    assert len(where.in_a_queue) + where.count_waiting_on_the_owner() + where.count_elsewhere() == len(issues)


# --- What the router chose, and what the threshold held back --------------------------------


def triage(chose: str, label: str, applied: bool, **fields: object) -> dict[str, object]:
    entry: dict[str, object] = {
        "version": 2,
        "kind": "triage",
        "issue_id": "goodall-x",
        "seat": "capture",
        "label": label,
        "label_the_agent_chose": chose,
        "label_applied": applied,
        "confidence": 0.5,
        "reason": "a reason",
    }
    entry.update(fields)
    return entry


def test_the_router_choices_count_applied_replaced_and_kept_for_each_label_the_agent_chose() -> None:
    entries = [
        triage("ready-for-agent", "ready-for-agent", True),
        triage("ready-for-agent", "needs-agent-triage", True),
        triage("ready-for-agent", "needs-triage", True),  # an older entry, naming a retired label
        triage("ready-for-agent", "ready-for-agent", False),
        triage("ready-for-agent", "needs-agent-triage", False),  # a person's label kept: not counted as replaced
        triage("needs-human-hands", "needs-human-hands", True),
        {"version": 1, "kind": "event", "event": "run_started"},
    ]

    choices = factory_backlog.router_choices(entries)

    first = choices[0]
    assert first.label_the_agent_chose == "ready-for-agent"
    assert (first.chosen, first.applied, first.replaced, first.kept_a_persons_label) == (5, 1, 2, 2)
    assert (choices[1].label_the_agent_chose, choices[1].chosen, choices[1].applied) == ("needs-human-hands", 1, 1)


def mark(decision: int, **fields: object) -> dict[str, object]:
    entry: dict[str, object] = {"version": 2, "kind": "mark", "decision": decision}
    entry.update(fields)
    return entry


def test_the_owners_marks_on_replaced_decisions_say_how_many_the_owner_would_have_let_through() -> None:
    entries = [
        triage("ready-for-agent", "needs-agent-triage", True),  # decision 1
        triage("ready-for-agent", "needs-agent-triage", True),  # decision 2
        triage("ready-for-agent", "needs-agent-triage", True),  # decision 3
        triage("ready-for-agent", "needs-agent-triage", True),  # decision 4, not marked
        triage("ready-for-agent", "ready-for-agent", True),  # decision 5, not replaced
        mark(1, mark="disagree", seat_judgment="right", label_judgment="wrong", right_label="ready-for-agent"),
        mark(2, mark="agree", seat_judgment="right", label_judgment="right"),
        mark(3, mark="disagree", seat_judgment="right", label_judgment="wrong", right_label="needs-human-input"),
        mark(5, mark="disagree", seat_judgment="right", label_judgment="wrong", right_label="needs-agent-triage"),
    ]

    marks = factory_backlog.owner_marks_on_replaced(entries)

    assert marks.marked == 3
    assert marks.would_have_let_through == 1
    assert marks.agreed_it_should_wait == 1
    assert marks.another_label == 1
    assert marks.label_not_judged == 0


# --- The page's section and the terminal's line ----------------------------------------------


def test_the_section_escapes_titles_and_lists_each_counts_issues_by_id_and_title() -> None:
    issues = [issue("goodall-aaa", "capture", ["ready-for-agent"], title="Fix <script>alert(1)</script>")]

    section = factory_backlog.section_in_html(issues, [], LABELS)

    assert "<script>" not in section
    assert "goodall-aaa Fix &lt;script&gt;alert(1)&lt;/script&gt;" in section
    assert "<details><summary>1</summary>" in section


def test_the_section_shows_the_routers_threshold_from_its_constant() -> None:
    section = factory_backlog.section_in_html([], [triage("ready-for-agent", "needs-agent-triage", True)], LABELS)

    assert str(factory_settings.CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT) in section


def test_the_terminal_line_counts_ready_in_a_queue_and_waiting_on_the_owner() -> None:
    issues = [
        issue("goodall-aaa", "capture", ["ready-for-agent"]),
        issue("goodall-bbb", "capture", ["needs-human-input"]),
        issue("goodall-ccc", "", []),
    ]

    assert factory_backlog.one_line(issues, LABELS) == "3 ready issues: 1 in a queue, 1 waiting on you."
