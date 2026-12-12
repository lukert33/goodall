"""The page where the owner marks the router's decisions, served beside the factory's history.

Why this exists. The owner calibrates the router (ADR 0035) by marking its
decisions: was the seat right, was the label right, and why not. Marking by
typed commands (`factory.py calibrate`) works, but the owner found in two
calibrations that an id and a title are not enough to judge from, and that
choosing from dropdowns was much quicker than typing. This page shows every
routing decision with the issue's own text and what the router did with
the agent's answer, and takes the owner's marks through a form
(goodall-cat).

Who calls it. `tools/factory/factory_history.py` serves it at `/marks` and sends it
the form when the owner saves. The functions that make the page are pure:
they take the log's entries and the issues, and return text, so a test
needs no server for the page's content.

Design decisions a reader would otherwise have to reverse-engineer:

- Only routing decisions are here. A verdict has no seat or label to pick
  from a list, and is still marked with `factory.py calibrate`. Decisions
  keep the numbers `calibrate` gives them, which count verdicts too, so
  the numbers on this page have gaps.
- A mark is written by `factory_calibration.mark`, the same code as
  `calibrate`, once for each decision, because each decision has its own
  seat, label and reason. Every decision in a save is checked before any is
  written, so a mistake in one keeps nothing. Then Beads is pushed once.
- Leaving both dropdowns where they started is agreement. Changing one is a
  disagreement on that part only. For a decision already marked, the
  dropdowns start on that mark, so saving it again keeps the same mark.
- Marking never changes the issue. The owner was asked whether it should,
  and said no; this is the place to change if that answer changes.
- The label choices are read from the first table of
  `docs/agents/triage-labels.md`, so the page follows the owner's set of
  triage labels (goodall-msy) without an edit here. A label the router
  chose that has since been retired is offered too, so the dropdown can
  start on it.
- The page works without JavaScript. A short script only shows what was
  changed, counts the decisions with a change, and ticks a changed
  decision for the next save.
- The issues are read with one `bd list --id`, because one `bd show` for
  each of a hundred issues took a minute on 2026-12-07.
- Standard library only, plain HTML made by Python, no build step.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field

import factory_calibration
import factory_log
import factory_router
import factory_settings
import seat

TRIAGE_LABELS_DOC = seat.REPOSITORY_ROOT / "docs" / "agents" / "triage-labels.md"
LABEL_IN_A_TABLE_ROW = re.compile(r"^\|\s*`([a-z0-9][a-z0-9:_-]*)`\s*\|")

# What the "show" filter may ask for, with the words the page uses for it.
SHOW_CHOICES = {
    "all": "every routing decision",
    "due": "the batch that is due",
    "replaced": "where the router replaced the agent's label",
    "unmarked": "not yet marked",
}

PUBLIC_LOG_NOTE = (
    "The calibration log is public, like everything in Beads: write about the issue, never a secret or a "
    "detail about a person."
)


@dataclass
class Row:
    """One routing decision as the page shows it."""

    decision: factory_calibration.Decision
    issue: dict[str, object] | None  # None when Beads could not show it
    suggested: bool  # one of the five of the batch that is due


@dataclass
class Summary:
    total: int
    marked: int
    agreed: int
    charter: int
    # (the seat the router chose, the seat that was right) -> how many disagreements
    disagreements_by_seat: dict[tuple[str, str], int] = field(default_factory=dict)


# --- What to offer ------------------------------------------------------------------


def triage_labels() -> list[str]:
    """The triage labels, in the order of the first table of the triage labels doc."""
    labels: list[str] = []
    inside_the_first_table = False
    for line in TRIAGE_LABELS_DOC.read_text().splitlines():
        if not line.startswith("|"):
            if inside_the_first_table:
                break
            continue
        inside_the_first_table = True
        found = LABEL_IN_A_TABLE_ROW.match(line)
        if found:
            labels.append(found.group(1))
    return labels


def seat_keys() -> list[str]:
    return list(seat.SEAT_KEYS)


def label_choices_for(row: Row, labels_in_use: list[str]) -> list[str]:
    """The triage labels, and the router's label and any label in use when it is no longer among them."""
    choices = triage_labels()
    for label in [row.decision.label] + labels_in_use:
        if label and label not in choices:
            choices.append(label)
    return choices


# --- The rows -----------------------------------------------------------------------


def rows_for(entries: list[dict[str, object]], issues: dict[str, dict[str, object]]) -> list[Row]:
    """Every routing decision in the log, least sure first."""
    decisions = factory_calibration.decisions_from(entries)
    due_numbers: set[int] = set()
    for decision in factory_calibration.decisions_to_mark(decisions):
        due_numbers.add(decision.number)
    rows: list[Row] = []
    for decision in decisions:
        if decision.kind != "triage":
            continue
        rows.append(Row(decision, issues.get(decision.issue_id), decision.number in due_numbers))

    def how_sure(row: Row) -> float:
        return row.decision.confidence

    # sorted() is stable, so of two decisions made with the same confidence the earlier comes first.
    return sorted(rows, key=how_sure)


def label_was_replaced(row: Row) -> bool:
    """True when the agent chose one label and the router applied another, for confidence under its threshold."""
    entry = row.decision.entry
    chosen = str(entry.get("label_the_agent_chose") or row.decision.label)
    return bool(entry.get("label_applied")) and chosen != row.decision.label


def filter_rows(rows: list[Row], query: dict[str, str]) -> list[Row]:
    show = query.get("show", "all")
    seat_wanted = query.get("seat", "")
    label_wanted = query.get("label", "")
    kept: list[Row] = []
    for row in rows:
        if show == "due" and not row.suggested:
            continue
        if show == "replaced" and not label_was_replaced(row):
            continue
        if show == "unmarked" and row.decision.mark:
            continue
        if seat_wanted and row.decision.seat != seat_wanted:
            continue
        if label_wanted and row.decision.label != label_wanted:
            continue
        kept.append(row)
    return kept


def summary_of(rows: list[Row]) -> Summary:
    summary = Summary(total=len(rows), marked=0, agreed=0, charter=0)
    for row in rows:
        mark = row.decision.latest_mark
        if mark is None:
            continue
        summary.marked += 1
        if mark.outcome == factory_calibration.AGREE:
            summary.agreed += 1
        if mark.seat_judgment == factory_calibration.CHARTER:
            summary.charter += 1
        if mark.outcome != factory_calibration.DISAGREE:
            continue
        if mark.right_seat:
            right_seat = mark.right_seat
        elif mark.seat_judgment == factory_calibration.RIGHT:
            right_seat = row.decision.seat
        else:
            right_seat = "not said"
        key = (row.decision.seat, right_seat)
        summary.disagreements_by_seat[key] = summary.disagreements_by_seat.get(key, 0) + 1
    return summary


# --- Where the dropdowns start ------------------------------------------------------


def starting_values(row: Row) -> dict[str, str]:
    """Where a decision's controls start: on the latest mark when there is one, else on the router's choice."""
    decision = row.decision
    values = {"seat": decision.seat, "label": decision.label, "charter": "", "reason": ""}
    mark = decision.latest_mark
    if mark is None:
        return values
    if mark.right_seat and mark.seat_judgment in [factory_calibration.WRONG, factory_calibration.CHARTER]:
        values["seat"] = mark.right_seat
    if mark.right_label and mark.label_judgment == factory_calibration.WRONG:
        values["label"] = mark.right_label
    if mark.seat_judgment == factory_calibration.CHARTER:
        values["charter"] = "on"
    values["reason"] = mark.reason
    return values


# --- The page -----------------------------------------------------------------------


def text_block(heading: str, text: object) -> str:
    if not text:
        return ""
    return f"<h4>{html.escape(heading)}</h4><pre>{html.escape(str(text))}</pre>"


def mark_in_words(mark: factory_calibration.Mark) -> str:
    words = f"Marked {mark.outcome}"
    if mark.marked_at:
        words += f" at {mark.marked_at}"
    details: list[str] = []
    if mark.seat_judgment == factory_calibration.CHARTER:
        details.append("the router followed the charter, and the charter is what would change")
    if mark.right_seat:
        details.append(f"the right seat was {mark.right_seat}")
    if mark.right_label:
        details.append(f"the right label was {mark.right_label}")
    if mark.reason:
        details.append(f"reason: {mark.reason}")
    if details:
        words += ": " + "; ".join(details)
    if words.endswith((".", "!", "?")):
        return words
    return words + "."


def what_the_router_did(row: Row) -> str:
    decision = row.decision
    entry = decision.entry
    sentences: list[str] = []
    if entry.get("label_applied"):
        sentences.append(
            f"The router assigned it to {decision.seat} and labeled it {decision.label}, "
            f"confidence {decision.confidence:.2f}."
        )
    else:
        sentences.append(
            f"The router assigned it to {decision.seat}, confidence {decision.confidence:.2f}, and kept the label a "
            f"person gave; it would have chosen {decision.label}."
        )
    if label_was_replaced(row):
        threshold = entry.get("confidence_needed", factory_settings.CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT)
        sentences.append(
            f"The agent chose {entry.get('label_the_agent_chose')}, but at {decision.confidence:.2f}, which is under "
            f"the router's threshold of {threshold} for "
            f"{factory_router.READY_FOR_AGENT}, so the router applied {decision.label}."
        )
    labels_before = entry.get("labels_before")
    if isinstance(labels_before, list):
        sentences.append("Labels before routing: " + (", ".join(str(label) for label in labels_before) or "none") + ".")
    else:
        sentences.append("Labels before routing: not recorded (the router did not record them yet).")
    return " ".join(sentences)


def select_in_html(name: str, choices: list[str], now: str, start: str, router_chose: str) -> str:
    """A dropdown showing `now`. `start` is where it started, which the script compares with to show a change."""
    options: list[str] = []
    for choice in choices:
        words = choice + (" (router chose)" if choice == router_chose else "")
        selected = " selected" if choice == now else ""
        options.append(f'<option value="{html.escape(choice, quote=True)}"{selected}>{html.escape(words)}</option>')
    return f'<select name="{name}" data-start="{html.escape(start, quote=True)}">' + "".join(options) + "</select>"


def row_in_html(row: Row, submitted: dict[str, str]) -> str:
    decision = row.decision
    number = decision.number
    start = starting_values(row)
    # After a save that failed, the controls show what the owner sent, not where they started.
    seat_now = submitted.get(f"seat-{number}", start["seat"])
    label_now = submitted.get(f"label-{number}", start["label"])
    # An unticked checkbox is not sent, so a decision that was in the form and has no charter field was unticked.
    if f"seat-{number}" in submitted:
        charter_now = submitted.get(f"charter-{number}", "")
    else:
        charter_now = start["charter"]
    reason_now = submitted.get(f"reason-{number}", start["reason"])
    include_now = submitted.get(f"include-{number}", "")

    if row.issue is None:
        title = "Beads could not show this issue."
        issue_text = ""
    else:
        title = str(row.issue.get("title") or "")
        issue_text = (
            text_block("Description", row.issue.get("description"))
            + text_block("Acceptance criteria", row.issue.get("acceptance_criteria"))
            + text_block("Notes", row.issue.get("notes"))
        )
    suggested = ' <span class="suggested">Suggested</span>' if row.suggested else ""

    history: list[str] = []
    if decision.latest_mark is None:
        history.append("Not marked yet.")
    else:
        history.append(mark_in_words(decision.latest_mark))
        latest = decision.latest_mark
        if latest.outcome == factory_calibration.DISAGREE and not latest.seat_judgment and not latest.label_judgment:
            history.append("It does not say whether the seat or the label was wrong; change one to say.")
        earlier: list[str] = []
        for mark in decision.marks[:-1]:
            earlier.append(f"{mark.outcome} ({mark.marked_at or 'time not recorded'})")
        if earlier:
            history.append("It was changed from " + ", then ".join(reversed(earlier)) + ".")
    history_html = html.escape(" ".join(history))

    seat_select = select_in_html(f"seat-{number}", seat_keys(), seat_now, start["seat"], decision.seat)
    label_choices = label_choices_for(row, [label_now, start["label"]])
    label_select = select_in_html(f"label-{number}", label_choices, label_now, start["label"], decision.label)
    charter_checked = " checked" if charter_now == "on" else ""
    include_checked = " checked" if include_now == "on" else ""
    return (
        f'<article class="decision" data-decision="{number}" data-suggested="{"yes" if row.suggested else "no"}">'
        f"<h3>Decision {number}: {html.escape(decision.issue_id)} ({html.escape(title)}){suggested}</h3>"
        f"<p>{html.escape(what_the_router_did(row))}</p>"
        f"<p>Its reasoning: {html.escape(str(decision.entry.get('reason') or ''))}</p>"
        f'<p class="history">{history_html}</p>'
        + (f"<details><summary>The issue's text</summary>{issue_text}</details>" if issue_text else "")
        + '<div class="controls">'
        f"<label>Seat {seat_select}</label> "
        f"<label>Label {label_select}</label> "
        f'<label><input type="checkbox" name="charter-{number}" value="on" data-start="{start["charter"]}"'
        f"{charter_checked}> The router followed the charter; the charter is what I would change</label>"
        f'<label class="reason">Reason <input type="text" name="reason-{number}" '
        f'value="{html.escape(reason_now, quote=True)}" data-start="{html.escape(start["reason"], quote=True)}" '
        f'size="60"></label><small>{html.escape(PUBLIC_LOG_NOTE)}</small>'
        f'<label><input type="checkbox" class="include" name="include-{number}" value="on"{include_checked}> '
        "Save with the others</label> "
        f'<button type="submit" name="save" value="{number}">Save this one</button>'
        "</div></article>"
    )


def summary_in_html(summary: Summary) -> str:
    sentence = f"{summary.marked} of {summary.total} routing decisions are marked"
    if summary.marked:
        sentence += f", {round(100 * summary.agreed / summary.marked)}% agreed"
    if summary.charter:
        sentence += f", {summary.charter} marked as the charter's doing"
    sentence += "."
    if not summary.disagreements_by_seat:
        return f'<p class="summary">{html.escape(sentence)}</p>'
    rows: list[str] = []
    for (chosen, right), count in sorted(summary.disagreements_by_seat.items()):
        rows.append(f"<tr><td>{html.escape(chosen)}</td><td>{html.escape(right)}</td><td>{count}</td></tr>")
    return (
        f'<p class="summary">{html.escape(sentence)}</p>'
        "<table><tr><th>Seat the router chose</th><th>Seat that was right</th><th>Disagreements</th></tr>"
        + "".join(rows)
        + "</table><p>A row whose two seats are the same is a disagreement on the label alone.</p>"
    )


def filters_in_html(query: dict[str, str]) -> str:
    def options(choices: dict[str, str], current: str) -> str:
        made: list[str] = []
        for value, words in choices.items():
            selected = " selected" if value == current else ""
            made.append(f'<option value="{html.escape(value, quote=True)}"{selected}>{html.escape(words)}</option>')
        return "".join(made)

    seat_choices = {"": "any seat"}
    for seat_key in seat_keys():
        seat_choices[seat_key] = seat_key
    label_choices = {"": "any label"}
    for label in triage_labels():
        label_choices[label] = label
    return (
        '<form method="get" action="/marks" class="filters">'
        f'<label>Show <select name="show">{options(SHOW_CHOICES, query.get("show", "all"))}</select></label> '
        f'<label>Seat <select name="seat">{options(seat_choices, query.get("seat", ""))}</select></label> '
        f'<label>Label <select name="label">{options(label_choices, query.get("label", ""))}</select></label> '
        '<button type="submit">Filter</button></form>'
    )


def hidden_query_in_html(query: dict[str, str]) -> str:
    """The filters, carried through a save, so the page comes back the way it was."""
    hidden: list[str] = []
    for name in ["show", "seat", "label"]:
        value = query.get(name, "")
        if value:
            hidden.append(f'<input type="hidden" name="filter-{name}" value="{html.escape(value, quote=True)}">')
    return "".join(hidden)


# Shows what changed, counts the decisions with a change, and ticks a changed decision for the next save.
SCRIPT = """
<script>
function refreshChanges() {
  let changedDecisions = 0;
  for (const decision of document.querySelectorAll("article.decision")) {
    let changed = false;
    for (const field of decision.querySelectorAll("[data-start]")) {
      const now = field.type === "checkbox" ? (field.checked ? "on" : "") : field.value;
      const fieldChanged = now !== field.dataset.start;
      // A native dropdown ignores colors on macOS, so the label around each control is what shows the change.
      (field.closest("label") || field).classList.toggle("changed", fieldChanged);
      if (fieldChanged) { changed = true; }
    }
    decision.classList.toggle("changed", changed);
    const include = decision.querySelector("input.include");
    if (changed && !include.checked) { include.checked = true; include.dataset.ticked = "by-change"; }
    if (!changed && include.dataset.ticked === "by-change") { include.checked = false; delete include.dataset.ticked; }
    if (changed) { changedDecisions += 1; }
  }
  const counter = document.getElementById("changed-count");
  counter.textContent = changedDecisions === 1
    ? "1 decision has a change that is not saved."
    : changedDecisions + " decisions have a change that is not saved.";
}
document.addEventListener("input", refreshChanges);
document.addEventListener("change", refreshChanges);
refreshChanges();
</script>
"""

SAVE_THE_TICKED_ONES = (
    '<button type="submit" name="save" value="all">Save every decision ticked "Save with the others"</button>'
)

STYLE = (
    "<style>body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:60rem;padding:0 1rem}"
    "table{border-collapse:collapse}td,th{border-bottom:1px solid #ccc;padding:.3rem;text-align:left}"
    "article{border-top:1px solid #ccc;padding:.5rem 0}pre{white-space:pre-wrap;background:#f4f4f4;padding:.5rem}"
    ".suggested{background:#ffe08a;padding:0 .3rem;border-radius:.2rem;font-size:.8em}"
    ".controls label{display:inline-block;margin:.2rem .5rem .2rem 0}.controls small{display:block;color:#555}"
    ".changed{outline:2px solid #d08000;background:#fff3d6}"
    "article.changed{background:none;outline:none;border-left:4px solid #d08000;padding-left:.5rem}"
    ".notice{padding:.5rem;border:2px solid}.notice.kept{border-color:#2a7a2a}.notice.failed{border-color:#b00020}"
    ".savebar{position:sticky;bottom:0;background:#fff;border-top:2px solid #ccc;padding:.5rem 0}</style>"
)


def page_in_html(
    entries: list[dict[str, object]],
    issues: dict[str, dict[str, object]],
    query: dict[str, str],
    notice: tuple[str, bool] | None = None,
    submitted: dict[str, str] | None = None,
) -> str:
    """The whole page. `notice` is (what a save did, whether it worked); `submitted` is the form a failed save sent."""
    rows = rows_for(entries, issues)
    shown = filter_rows(rows, query)
    decisions = factory_calibration.decisions_from(entries)
    due_verdicts = 0
    for decision in factory_calibration.decisions_to_mark(decisions):
        if decision.kind != "triage":
            due_verdicts += 1

    parts: list[str] = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Routing marks</title>',
        STYLE,
        "</head><body>",
        '<p><a href="/">The factory\'s history</a></p>',
        "<h1>Mark the router's decisions</h1>",
    ]
    if notice is not None:
        words, worked = notice
        parts.append(f'<p class="notice {"kept" if worked else "failed"}">{html.escape(words)}</p>')
    parts.append(summary_in_html(summary_of(rows)))
    parts.append(
        "<p>Least sure first. For each decision, leave the seat and the label as they are to agree, or change "
        "what was wrong. Marking keeps your mark in the calibration log and changes nothing on the issue.</p>"
    )
    if due_verdicts:
        parts.append(
            f"<p>The batch that is due also has {due_verdicts} verdict(s), which are marked with "
            "<code>python3 tools/factory.py calibrate</code>.</p>"
        )
    parts.append(filters_in_html(query))
    parts.append('<form method="post" action="/marks">')
    # Enter in a reason box presses the form's first button, so the first is the one that saves what is ticked.
    parts.append(SAVE_THE_TICKED_ONES)
    parts.append(hidden_query_in_html(query))
    if shown:
        for row in shown:
            parts.append(row_in_html(row, submitted or {}))
    else:
        parts.append("<p>No routing decision matches these filters.</p>")
    parts.append(f'<div class="savebar"><span id="changed-count"></span> {SAVE_THE_TICKED_ONES}</div></form>')
    parts.append(SCRIPT)
    parts.append("</body></html>")
    return "".join(parts)


def failure_page(words: str) -> str:
    """A page for when the log itself cannot be read, so there are no decisions to show."""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Routing marks</title>'
        + STYLE
        + "</head><body><p><a href=\"/\">The factory's history</a></p><h1>Mark the router's decisions</h1>"
        f'<p class="notice failed">{html.escape(words)}</p>'
        "<p>What you chose is still in the form: go back one page in your browser, and save again once "
        "the problem is fixed.</p></body></html>"
    )


# --- Reading Beads --------------------------------------------------------------------


def issues_from_beads(issue_ids: list[str]) -> dict[str, dict[str, object]]:
    """The issues, by id, read in one call. An issue Beads cannot show is left out."""
    if not issue_ids:
        return {}
    succeeded, output, _complaint = seat.run_bd(
        ["list", "--all", "--json", "--limit", "0", "--id", ",".join(sorted(set(issue_ids)))]
    )
    if not succeeded:
        return {}
    try:
        found = json.loads(output)
    except json.JSONDecodeError:
        return {}
    issues: dict[str, dict[str, object]] = {}
    if isinstance(found, list):
        for issue in found:
            if isinstance(issue, dict):
                issues[str(issue.get("id"))] = issue
    return issues


def issue_ids_in(entries: list[dict[str, object]]) -> list[str]:
    issue_ids: list[str] = []
    for entry in entries:
        if entry.get("kind") == "triage" and entry.get("issue_id"):
            issue_ids.append(str(entry.get("issue_id")))
    return issue_ids


def current_page(
    query: dict[str, str], notice: tuple[str, bool] | None = None, submitted: dict[str, str] | None = None
) -> str:
    """The page as the log and Beads are now. What `factory_history` serves at /marks."""
    try:
        entries = factory_log.read_entries()
    except (seat.SeatProblem, OSError, ValueError) as problem:
        words = (notice[0] + " " if notice else "") + f"The calibration log could not be read. {problem}"
        return failure_page(words)
    return page_in_html(entries, issues_from_beads(issue_ids_in(entries)), query, notice, submitted)


# --- Saving the owner's marks ---------------------------------------------------------


@dataclass
class PlannedMark:
    """One decision's mark, checked and ready to write with `factory_calibration.mark`."""

    number: int
    outcome: str  # agree, disagree or charter
    right_seat: str
    right_label: str
    reason: str
    charter_issue: str = ""  # carried from an earlier charter mark, which `calibrate` can give and this page cannot


# What can go wrong while reading or writing the log: Beads failing, a mark refused, or a file that cannot be read.
PROBLEMS_WHILE_SAVING = (factory_calibration.CalibrationProblem, seat.SeatProblem, OSError, ValueError)


def numbers_to_save(fields: dict[str, str]) -> list[int]:
    save_button = fields.get("save", "all")
    numbers: list[int] = []
    if save_button.isdigit():
        numbers.append(int(save_button))
    else:
        for name, value in fields.items():
            if name.startswith("include-") and value == "on" and name[len("include-") :].isdigit():
                numbers.append(int(name[len("include-") :]))
    return sorted(numbers)


def plan_marks(fields: dict[str, str], decisions: list[factory_calibration.Decision]) -> list[PlannedMark]:
    """Turn the form into marks, checking every decision before any is written."""
    numbers = numbers_to_save(fields)
    if not numbers:
        raise factory_calibration.CalibrationProblem(
            'No decision was chosen to save. Tick "Save with the others" on each decision to save, or use its '
            '"Save this one" button.'
        )

    planned: list[PlannedMark] = []
    for number in numbers:
        if not 1 <= number <= len(decisions) or decisions[number - 1].kind != "triage":
            raise factory_calibration.CalibrationProblem(
                f"There is no routing decision {number}. Reload the page to see the decisions as they are now."
            )
        decision = decisions[number - 1]
        latest = decision.latest_mark
        right_seat = fields.get(f"seat-{number}", decision.seat)
        right_label = fields.get(f"label-{number}", decision.label)
        if right_seat not in seat.SEAT_KEYS:
            raise factory_calibration.CalibrationProblem(
                f"Decision {number} names a seat that does not exist ({right_seat}). Choose one from the list."
            )
        # `calibrate --label` accepts any label, so a label an earlier mark gave may be kept.
        labels_allowed = triage_labels() + [decision.label]
        if latest is not None and latest.right_label:
            labels_allowed.append(latest.right_label)
        if right_label not in labels_allowed:
            raise factory_calibration.CalibrationProblem(
                f"Decision {number} names a label that is not a triage label ({right_label}). Choose one from the list."
            )
        seat_changed = right_seat != decision.seat
        label_changed = right_label != decision.label
        # A disagreement that did not say which part was wrong starts on the router's choice. Saved again
        # unchanged, it stays such a disagreement: only a changed dropdown says more.
        was_a_bare_disagreement = (
            latest is not None
            and latest.outcome == factory_calibration.DISAGREE
            and not latest.seat_judgment
            and not latest.label_judgment
        )
        charter_issue = ""
        if fields.get(f"charter-{number}") == "on":
            outcome = factory_calibration.CHARTER
            if latest is not None:
                charter_issue = latest.charter_issue
        elif seat_changed or label_changed or was_a_bare_disagreement:
            outcome = factory_calibration.DISAGREE
        else:
            outcome = factory_calibration.AGREE
        planned.append(
            PlannedMark(
                number=number,
                outcome=outcome,
                right_seat=right_seat if seat_changed else "",
                right_label=right_label if label_changed else "",
                reason=fields.get(f"reason-{number}", "").strip(),
                charter_issue=charter_issue,
            )
        )
    return planned


def is_the_latest_mark_again(planned: PlannedMark, decision: factory_calibration.Decision) -> bool:
    """True when writing this mark would only repeat the latest one, which the history would then call a change."""
    latest = decision.latest_mark
    if latest is None:
        return False
    outcome_kept = planned.outcome
    if planned.outcome == factory_calibration.CHARTER and planned.right_label:
        outcome_kept = factory_calibration.DISAGREE  # how `factory_calibration.mark` keeps a charter with a wrong label
    return (outcome_kept, planned.right_seat, planned.right_label, planned.reason) == (
        latest.outcome,
        latest.right_seat,
        latest.right_label,
        latest.reason,
    )


def write_mark(planned: PlannedMark) -> None:
    number = [str(planned.number)]
    factory_calibration.mark(
        agree=number if planned.outcome == factory_calibration.AGREE else [],
        disagree=number if planned.outcome == factory_calibration.DISAGREE else [],
        charter=number if planned.outcome == factory_calibration.CHARTER else [],
        right_seat=planned.right_seat,
        right_label=planned.right_label,
        reason=planned.reason,
        charter_issue=planned.charter_issue,
    )


def decisions_in_words(numbers: list[int]) -> str:
    if len(numbers) == 1:
        return f"decision {numbers[0]}"
    written = [str(number) for number in numbers]
    return "decisions " + ", ".join(written[:-1]) + " and " + written[-1]


@dataclass
class SaveResult:
    words: str  # what happened, for the owner
    worked: bool  # every mark kept and Beads pushed
    settled: list[int] = field(default_factory=list)  # decisions kept, or already marked so


def save(fields: dict[str, str]) -> SaveResult:
    """Keep the marks the form asks for, push Beads, and say what happened."""
    try:
        decisions = factory_calibration.decisions_from(factory_log.read_entries())
        planned = plan_marks(fields, decisions)
    except PROBLEMS_WHILE_SAVING as problem:
        return SaveResult(f"Nothing was kept. {problem}", worked=False)

    kept: list[int] = []
    unchanged: list[int] = []
    failure = ""
    for planned_mark in planned:
        if is_the_latest_mark_again(planned_mark, decisions[planned_mark.number - 1]):
            unchanged.append(planned_mark.number)
            continue
        try:
            write_mark(planned_mark)
        except PROBLEMS_WHILE_SAVING as problem:
            failure = f"Decision {planned_mark.number} was not kept, nor any after it: {problem}"
            break
        kept.append(planned_mark.number)

    sentences: list[str] = []
    if unchanged:
        sentences.append(f"Nothing new was written for {decisions_in_words(unchanged)}: it was already marked so.")
    if not kept:
        if failure:
            return SaveResult(" ".join(["Nothing was kept.", failure] + sentences), worked=False, settled=unchanged)
        return SaveResult(" ".join(sentences), worked=True, settled=unchanged)
    sentences.insert(0, f"Kept marks on {decisions_in_words(kept)}.")
    if failure:
        sentences.append(failure)
    warning = factory_log.push_beads()
    if warning:
        sentences.append(warning)
        return SaveResult(" ".join(sentences), worked=False, settled=kept + unchanged)
    sentences.append("The Beads database was pushed, so they are backed up.")
    return SaveResult(" ".join(sentences), worked=not failure, settled=kept + unchanged)


def save_and_show(fields: dict[str, str]) -> str:
    """What `factory_history` answers a posted form with: the page again, saying what the save did."""
    query: dict[str, str] = {}
    for name in ["show", "seat", "label"]:
        if fields.get(f"filter-{name}"):
            query[name] = fields[f"filter-{name}"]
    result = save(fields)
    # Every decision not settled by this save shows what the owner chose on it, so nothing has to be chosen again.
    # A settled one starts again on its new mark.
    still_unsaved: dict[str, str] = {}
    for name, value in fields.items():
        number = name.rsplit("-", 1)[-1]
        if number.isdigit() and int(number) in result.settled:
            continue
        still_unsaved[name] = value
    return current_page(query, (result.words, result.worked), submitted=still_unsaved)
