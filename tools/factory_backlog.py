"""Why the factory's queues hold what they hold: the ready issues, counted (goodall-l28).

Why this exists. On 2026-12-07, with the factory on, the owner asked why the
Beads backlog was full and the queues nearly empty. Answering took three
queries by hand: most ready issues were assigned to a seat but carried a
label other than ready-for-agent, and the router had held back many of its
own ready-for-agent choices for low confidence. This module makes that
answer from what Beads and the calibration log already hold.

Who calls it. `tools/factory_history.py` puts `section_in_html` on the
history page, and `tools/factory_watch.py` puts `one_line` on the terminal
view. Everything here but `ready_issues` and `current_triage_labels` is pure:
it takes a list of issues in the shape `bd ready --json` gives and the log's
entries, so a test needs no Beads.

Design decisions a reader would otherwise have to reverse-engineer:

- An issue's seat is its assignee, not its `seat:<key>` label. The factory's
  queues read the assignee (`factory_runner.queue_of`), and the router
  assigns every issue it routes, so the assignee is what decides whether a
  seat is started on an issue. The label only says whose queue the owner
  means an issue for; an issue with the label and no assignee is counted as
  having no seat yet, which is the truth about where the factory has it.
- "In a queue" is `factory_runner.is_in_the_queue_of`, the runner's own
  definition, so the page cannot disagree with what the runner takes.
- The triage labels are read from the first table of
  `docs/agents/triage-labels.md` each time, not written here: the set is
  changing (goodall-msy). A label on a ready issue that is not in that set,
  a retired one for example, gets a column of its own, marked, so the page
  shows what the issues actually carry. `parked` and `seat:<key>` are labels
  of other kinds and get no column.
- A label waits on the owner when the document says the owner acts next on
  it ("The owner ..."), so a new owner's label needs no change here. A
  parked issue waits on the owner too.
- An issue with several triage labels is counted once, under the first in
  the document's order, so every table adds up to the number of ready
  issues.
- The router's choices are counted from its log entries. A choice is
  "replaced" when the router gave a different label than the agent chose,
  which it does only for a ready-for-agent under its confidence threshold;
  it is "kept" when a person's label was left in place, whatever the router
  would have given. The threshold shown is the one in `tools/factory_settings.py`.
- Decisions are numbered and marks are read by
  `factory_calibration.decisions_from`, the same function `calibrate` uses.
- Read only. Nothing here writes Beads or the log.
- Standard library only, under whichever `python3` is found (see
  `tools/seat.py`).
"""

from __future__ import annotations

import html
import json
from dataclasses import dataclass, field
from pathlib import Path

import factory_calibration
import factory_router
import factory_runner
import factory_settings
import seat

TRIAGE_LABELS_DOCUMENT = Path(__file__).resolve().parent.parent / "docs" / "agents" / "triage-labels.md"
OWNER_ACTS_NEXT = "The owner"  # how the document starts the "who acts next" of a label that waits on the owner
SEAT_LABEL_PREFIX = "seat:"

NO_SEAT = "No seat yet"
NO_TRIAGE_LABEL = "No triage label"

PARKED_REASON = "Parked by the factory after failed attempts"
EPIC_REASON = "Epics, which gather other issues and are in no queue"
NOT_ROUTED_REASON = "Not yet given to a seat"
NOT_A_SEAT_REASON = "Assigned to someone who is not a seat"
NO_TRIAGE_LABEL_REASON = "No triage label yet"
NOT_CURRENT = "not a current triage label"
IN_A_QUEUE = "in a seat's queue"

APPLIED = "applied"
REPLACED = "replaced"
KEPT = "kept"


@dataclass
class TriageLabel:
    name: str
    who_acts_next: str

    @property
    def waits_on_the_owner(self) -> bool:
        return self.who_acts_next.startswith(OWNER_ACTS_NEXT)


# --- Reading Beads and the document ----------------------------------------------------


def triage_labels_in(document_text: str) -> list[TriageLabel]:
    """The labels in the first table of the triage labels document, in its order.

    The second table maps the skills' roles onto the labels and names retired ones, so reading stops at
    the end of the first.
    """
    labels: list[TriageLabel] = []
    inside_the_table = False
    for line in document_text.splitlines():
        if not line.startswith("|"):
            if inside_the_table:
                break
            continue
        inside_the_table = True
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        name = cells[0]
        if not (name.startswith("`") and name.endswith("`")):
            continue  # the header row and the row of dashes
        labels.append(TriageLabel(name=name.strip("`"), who_acts_next=cells[1]))
    return labels


def current_triage_labels() -> list[TriageLabel]:
    return triage_labels_in(TRIAGE_LABELS_DOCUMENT.read_text())


def ready_issues() -> list[dict[str, object]]:
    """Every ready issue, epics included, most urgent first."""
    output = seat.bd_or_problem(["ready", "--json", "--limit", "0"])
    issues: list[dict[str, object]] = json.loads(output)
    return issues


# --- One issue -----------------------------------------------------------------------------


def seat_of(issue: dict[str, object]) -> str:
    """The issue's assignee, which is what the queues read, or NO_SEAT."""
    return str(issue.get("assignee") or "") or NO_SEAT


def is_a_label_of_another_kind(label: str) -> bool:
    return label == factory_runner.PARKED or label.startswith(SEAT_LABEL_PREFIX)


def triage_label_of(issue: dict[str, object], triage_labels: list[TriageLabel]) -> str:
    """The issue's triage label: the first current one, else any other label it carries, else NO_TRIAGE_LABEL."""
    labels = factory_runner.labels_of(issue)
    for triage_label in triage_labels:
        if triage_label.name in labels:
            return triage_label.name
    for label in labels:
        if not is_a_label_of_another_kind(label):
            return label
    return NO_TRIAGE_LABEL


# --- The table of ready issues by seat and label ---------------------------------------------


@dataclass
class ReadyTable:
    seats: list[str]  # the rows: every seat, then other assignees, then NO_SEAT
    labels: list[str]  # the columns: the current labels, then the others found, then NO_TRIAGE_LABEL
    not_current: list[str]  # the columns whose label is not in the current set
    # Each issue with its row and column, in the order Beads gave them: most urgent first.
    placed: list[tuple[str, str, dict[str, object]]] = field(default_factory=list)

    def issues_in(self, seat_key: str = "", label: str = "") -> list[dict[str, object]]:
        """The issues in one cell, one row (no label), one column (no seat), or all of them."""
        found: list[dict[str, object]] = []
        for row, column, issue in self.placed:
            if seat_key and row != seat_key:
                continue
            if label and column != label:
                continue
            found.append(issue)
        return found


def ready_table(issues: list[dict[str, object]], triage_labels: list[TriageLabel]) -> ReadyTable:
    seats = list(seat.SEAT_KEYS)
    other_assignees: list[str] = []
    labels = [triage_label.name for triage_label in triage_labels]
    not_current: list[str] = []
    placed: list[tuple[str, str, dict[str, object]]] = []
    for issue in issues:
        seat_key = seat_of(issue)
        if seat_key not in seats and seat_key != NO_SEAT and seat_key not in other_assignees:
            other_assignees.append(seat_key)
        label = triage_label_of(issue, triage_labels)
        if label not in labels and label != NO_TRIAGE_LABEL and label not in not_current:
            not_current.append(label)
        placed.append((seat_key, label, issue))
    return ReadyTable(
        seats=seats + sorted(other_assignees) + [NO_SEAT],
        labels=labels + sorted(not_current) + [NO_TRIAGE_LABEL],
        not_current=sorted(not_current),
        placed=placed,
    )


# --- In a queue, waiting on the owner, or neither --------------------------------------------


@dataclass
class WhereReadyIssuesAre:
    in_a_queue: list[dict[str, object]] = field(default_factory=list)
    waiting_on_the_owner: dict[str, list[dict[str, object]]] = field(default_factory=dict)  # by reason
    elsewhere: dict[str, list[dict[str, object]]] = field(default_factory=dict)  # by reason

    def count_waiting_on_the_owner(self) -> int:
        return sum(len(issues) for issues in self.waiting_on_the_owner.values())

    def count_elsewhere(self) -> int:
        return sum(len(issues) for issues in self.elsewhere.values())


def is_in_a_queue(issue: dict[str, object]) -> bool:
    for seat_key in seat.SEAT_KEYS:
        if factory_runner.is_in_the_queue_of(issue, seat_key):
            return True
    return False


def where_ready_issues_are(issues: list[dict[str, object]], triage_labels: list[TriageLabel]) -> WhereReadyIssuesAre:
    """Each ready issue in exactly one place: a queue, waiting on the owner, or elsewhere, with the reason.

    The reasons are checked in this order, and the first that fits is the issue's: in a queue; parked;
    an epic; a label on which the owner acts next; no seat; a seat that is not one; its triage label.
    """
    owners_labels: dict[str, TriageLabel] = {}
    labels_by_name: dict[str, TriageLabel] = {}
    for triage_label in triage_labels:
        labels_by_name[triage_label.name] = triage_label
        if triage_label.waits_on_the_owner:
            owners_labels[triage_label.name] = triage_label

    where = WhereReadyIssuesAre()
    for issue in issues:
        labels = factory_runner.labels_of(issue)
        label = triage_label_of(issue, triage_labels)
        owners_label = ""
        for name in owners_labels:
            if name in labels:
                owners_label = name
                break

        if is_in_a_queue(issue):
            where.in_a_queue.append(issue)
        elif factory_runner.PARKED in labels:
            where.waiting_on_the_owner.setdefault(PARKED_REASON, []).append(issue)
        elif issue.get("issue_type") == "epic":
            where.elsewhere.setdefault(EPIC_REASON, []).append(issue)
        elif owners_label:
            reason = f"{owners_label}: {owners_labels[owners_label].who_acts_next}"
            where.waiting_on_the_owner.setdefault(reason, []).append(issue)
        elif seat_of(issue) == NO_SEAT:
            where.elsewhere.setdefault(NOT_ROUTED_REASON, []).append(issue)
        elif seat_of(issue) not in seat.SEAT_KEYS:
            where.elsewhere.setdefault(NOT_A_SEAT_REASON, []).append(issue)
        elif label == NO_TRIAGE_LABEL:
            where.elsewhere.setdefault(NO_TRIAGE_LABEL_REASON, []).append(issue)
        elif label in labels_by_name:
            reason = f"{label}: {labels_by_name[label].who_acts_next}"
            where.elsewhere.setdefault(reason, []).append(issue)
        else:
            where.elsewhere.setdefault(f"{label}: {NOT_CURRENT}", []).append(issue)
    return where


# --- What the router chose, and what its threshold held back -----------------------------------


@dataclass
class RouterChoices:
    label_the_agent_chose: str
    chosen: int = 0
    applied: int = 0
    replaced: int = 0  # the router gave another label: a ready-for-agent under the confidence threshold
    kept_a_persons_label: int = 0


def what_the_router_did(label_applied: bool, label: str, label_the_agent_chose: str) -> str:
    """APPLIED, REPLACED or KEPT. A kept person's label wins: nothing the router chose was applied."""
    if not label_applied:
        return KEPT
    if label != label_the_agent_chose:
        return REPLACED
    return APPLIED


def router_choices(entries: list[dict[str, object]]) -> list[RouterChoices]:
    """For each label the router's agent chose, what became of it. The most chosen first."""
    by_label: dict[str, RouterChoices] = {}
    for entry in entries:
        if entry.get("kind") != "triage":
            continue
        label = str(entry.get("label") or "")
        chose = str(entry.get("label_the_agent_chose") or label)
        if chose not in by_label:
            by_label[chose] = RouterChoices(label_the_agent_chose=chose)
        choices = by_label[chose]
        choices.chosen += 1
        outcome = what_the_router_did(bool(entry.get("label_applied")), label, chose)
        if outcome == APPLIED:
            choices.applied += 1
        elif outcome == REPLACED:
            choices.replaced += 1
        else:
            choices.kept_a_persons_label += 1
    return sorted(by_label.values(), key=lambda choices: (-choices.chosen, choices.label_the_agent_chose))


@dataclass
class ReplacedMarks:
    """The owner's latest marks on decisions whose label the router replaced."""

    marked: int = 0
    would_have_let_through: int = 0  # the owner said the agent's ready-for-agent was right
    agreed_it_should_wait: int = 0  # the owner said the router's label was right
    another_label: int = 0  # the owner named a third label
    label_not_judged: int = 0  # an older mark that said only "disagree"


def owner_marks_on_replaced(entries: list[dict[str, object]]) -> ReplacedMarks:
    """How the owner judged the decisions the threshold held back. This is what the threshold is tuned by."""
    marks = ReplacedMarks()
    for decision in factory_calibration.decisions_from(entries):
        mark = decision.latest_mark
        if decision.kind != "triage" or mark is None:
            continue
        if what_the_router_did(decision.label_applied, decision.label, decision.label_the_agent_chose) != REPLACED:
            continue
        marks.marked += 1
        if mark.label_judgment == factory_calibration.RIGHT:
            marks.agreed_it_should_wait += 1
        elif mark.label_judgment == factory_calibration.WRONG and mark.right_label == decision.label_the_agent_chose:
            marks.would_have_let_through += 1
        elif mark.label_judgment == factory_calibration.WRONG:
            marks.another_label += 1
        else:
            marks.label_not_judged += 1
    return marks


# --- The page's section ----------------------------------------------------------------------


def count_in_html(issues: list[dict[str, object]], what: str = "") -> str:
    """A count that opens to the issues it counts, by id and title. `what` is said after the count."""
    summary = str(len(issues))
    if what:
        summary = f"<strong>{len(issues)}</strong> {html.escape(what, quote=False)}"
    if not issues:
        return summary
    items: list[str] = []
    for issue in issues:
        items.append(f"<li>{html.escape(str(issue.get('id')))} {html.escape(str(issue.get('title') or ''))}</li>")
    return f"<details><summary>{summary}</summary><ul>{''.join(items)}</ul></details>"


def table_in_html(table: ReadyTable) -> str:
    header = "<tr><th>Seat</th>"
    for label in table.labels:
        marker = " †" if label in table.not_current else ""
        header += f"<th>{html.escape(label)}{marker}</th>"
    header += "<th>Total</th></tr>"

    rows: list[str] = []
    for seat_key in table.seats:
        row = f"<tr><th>{html.escape(seat_key)}</th>"
        for label in table.labels:
            row += f"<td>{count_in_html(table.issues_in(seat_key=seat_key, label=label))}</td>"
        row += f'<td class="total">{count_in_html(table.issues_in(seat_key=seat_key))}</td></tr>'
        rows.append(row)

    totals = "<tr><th>Total</th>"
    for label in table.labels:
        totals += f'<td class="total">{count_in_html(table.issues_in(label=label))}</td>'
    totals += f'<td class="total">{count_in_html(table.issues_in())}</td></tr>'
    return '<table class="counts">' + header + "".join(rows) + totals + "</table>"


def reasons_in_html(issues_by_reason: dict[str, list[dict[str, object]]]) -> str:
    if not issues_by_reason:
        return ""
    items: list[str] = []
    for reason, issues in issues_by_reason.items():
        items.append(f"<li>{count_in_html(issues, reason)}</li>")
    return "<ul>" + "".join(items) + "</ul>"


def where_in_html(where: WhereReadyIssuesAre, ready_count: int) -> str:
    return (
        f"<p><strong>{ready_count} ready issues.</strong></p>"
        f"<p>{count_in_html(where.in_a_queue, IN_A_QUEUE)}</p>"
        f"<p><strong>{where.count_waiting_on_the_owner()}</strong> waiting on the owner:</p>"
        + reasons_in_html(where.waiting_on_the_owner)
        + f"<p><strong>{where.count_elsewhere()}</strong> neither, for now:</p>"
        + reasons_in_html(where.elsewhere)
    )


def router_in_html(entries: list[dict[str, object]]) -> str:
    threshold = factory_settings.CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT
    lines = [
        "<h3>What the router chose</h3>",
        f"<p>When the router's agent chooses {html.escape(factory_router.READY_FOR_AGENT)} with a confidence "
        f"under {threshold}, the router replaces it with {html.escape(factory_router.NEEDS_AGENT_TRIAGE)}, "
        "and the issue stays out of the queue. It leaves a label a person gave in place. Older decisions may "
        "name labels that have since been retired.</p>",
    ]
    choices = router_choices(entries)
    if not choices:
        lines.append("<p>The router has not logged a decision yet.</p>")
        return "".join(lines)

    rows: list[str] = []
    for choice in choices:
        rows.append(
            f"<tr><th>{html.escape(choice.label_the_agent_chose)}</th><td>{choice.chosen}</td>"
            f"<td>{choice.applied}</td><td>{choice.replaced}</td><td>{choice.kept_a_persons_label}</td></tr>"
        )
    lines.append(
        '<table class="counts"><tr><th>The agent chose</th><th>Times</th><th>Applied</th>'
        f"<th>Replaced, confidence under {threshold}</th><th>A person's label kept</th></tr>"
        + "".join(rows)
        + "</table>"
    )

    marks = owner_marks_on_replaced(entries)
    if marks.marked == 0:
        lines.append("<p>The owner has not marked any decision whose label was replaced.</p>")
    else:
        lines.append(
            f"<p>Of the {marks.marked} replaced decisions the owner has marked, the owner would have let "
            f"{marks.would_have_let_through} through as the agent chose, agreed {marks.agreed_it_should_wait} "
            f"should wait, would have given {marks.another_label} another label, and did not judge the label "
            f"of {marks.label_not_judged}.</p>"
        )
    return "".join(lines)


def section_in_html(
    issues: list[dict[str, object]], entries: list[dict[str, object]], triage_labels: list[TriageLabel]
) -> str:
    """The history page's section on the ready issues and the queues."""
    table = ready_table(issues, triage_labels)
    where = where_ready_issues_are(issues, triage_labels)
    labels_note = ""
    if not triage_labels:
        labels_note = (
            f"<p>The current triage labels could not be read from {html.escape(str(TRIAGE_LABELS_DOCUMENT))}, "
            "so every label is shown as not current.</p>"
        )
    return (
        "<section><h2>Ready issues and the queues</h2>"
        "<p>Read from Beads when this page was made. A seat's queue holds the ready issues assigned to that "
        f"seat and labeled {html.escape(factory_runner.READY_FOR_AGENT)} or "
        f"{html.escape(factory_runner.NEEDS_AGENT_TRIAGE)}, except epics and parked issues; "
        "the factory starts a seat only on its queue. Each count opens to its issues.</p>"
        + labels_note
        + '<div class="side-by-side"><div class="wide"><h3>By seat and triage label</h3>'
        + table_in_html(table)
        + "<p>The seat is the issue's assignee, which is what the queues read. † marks a label that is not "
        "in the current set (docs/agents/triage-labels.md).</p></div>"
        + '<div class="narrow"><h3>Where they are</h3>'
        + where_in_html(where, len(issues))
        + "</div></div>"
        + router_in_html(entries)
        + "</section>"
    )


# --- The terminal's line ---------------------------------------------------------------------


def one_line(issues: list[dict[str, object]], triage_labels: list[TriageLabel]) -> str:
    """One line for the terminal view, which speaks to the owner."""
    where = where_ready_issues_are(issues, triage_labels)
    return (
        f"{len(issues)} ready issues: {len(where.in_a_queue)} in a queue, "
        f"{where.count_waiting_on_the_owner()} waiting on you."
    )
