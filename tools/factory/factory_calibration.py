"""The factory's calibration: show the owner the decisions it was least sure of.

Why this exists. The factory (ADR 0035) applies triage labels and gives
verdicts on pull requests without the owner. Whether its confidence means
anything can only be learned by checking: every twenty decisions the owner
is shown five, chosen from the ones the factory was least sure of, and
marks each agree or disagree. The marks are kept beside the decisions, so
that the thresholds in the router and the merge review can be tuned from
what the owner actually thought.

Who calls it. `tools/factory.py`, for `calibrate`, and on every pass to say
when a calibration is due.

Design decisions a reader would otherwise have to reverse-engineer:

- A decision is a triage label or a verdict. Decisions are numbered in the
  order they were written to the calibration log, starting at 1. The log
  is only ever added to, so a decision's number never changes, and the
  owner marks a decision by its number.
- The decisions are taken twenty at a time. A batch is finished when five
  of its decisions are marked. The owner is shown the oldest unfinished
  batch that is complete, so a calibration never covers decisions that are
  still arriving.
- A verdict is only as sure as its least sure part: its confidence here is
  the lowest of its own and its assumptions'.
- A mark is one more entry in the log (`kind` "mark"), not a change to the
  decision it marks. Nothing in the log is ever rewritten.
- The owner may mark any decision by its number, inside the five shown or
  not; the five are where to look first. A later mark on the same decision
  replaces the earlier one for every count, and the earlier marks stay in
  the log and are listed beside it.
- A mark on a triage decision judges the seat and the label apart. Each is
  `right` or `wrong` (with what it should have been), and the seat may also
  be `charter`: the router followed the charters as written, and the
  charter is what the owner would change. That counts for the router, and
  is listed apart so the owner can see which charters to look at. `agree`
  is only what a mark is called when both were right.
- Marks are version 2 entries. A version 1 mark has only agree or
  disagree; it is upgraded in memory (agree: both right; disagree: not
  judged) and never rewritten (ADR 0028).
- The label a mark names is any label. The labels are changing
  (goodall-msy), and a mark may name one the router could not have applied,
  or one that is gone, so a label is checked only for its shape.
- The reason is the owner's words about an issue, and the log is public.
- The shadow period's comparison is read, not stored: what the seats would
  have done is in the log, and what the owner did is the pull request's
  state on GitHub at the time of asking.
- Standard library only, under whichever `python3` is found (see
  `tools/seat.py`).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import factory_log
import factory_review
import factory_runner
import seat

DECISIONS_IN_A_BATCH = 20
DECISIONS_SHOWN_FROM_A_BATCH = 5
DECISION_KINDS = ["triage", "verdict", "seat_triage"]
AGREE = "agree"
DISAGREE = "disagree"
MARK_VERSION = 2
CHARTER = "charter"  # the router followed the charters, and the charter is what would change
RIGHT = "right"
WRONG = "wrong"
LABEL_SHAPE = re.compile(r"^[a-z0-9][a-z0-9:_-]*$")


class CalibrationProblem(Exception):
    """Something the owner has to act on. Its text says what to do next."""


@dataclass
class Mark:
    """What the owner said about one decision, upgraded to the current shape."""

    outcome: str  # "agree", "disagree" or "charter"
    seat_judgment: str  # "right", "wrong", "charter", or "" when not judged
    label_judgment: str  # "right", "wrong", or "" when not judged
    right_seat: str = ""
    right_label: str = ""
    reason: str = ""
    charter_issue: str = ""
    marked_at: str = ""


@dataclass
class Decision:
    """One decision in the calibration log."""

    number: int  # its place among the decisions, starting at 1
    kind: str
    confidence: float
    summary: str  # one line for the owner
    mark: str  # "agree", "disagree", "charter", or "" when the owner has not marked it
    issue_id: str = ""  # a triage decision's issue
    seat: str = ""
    label: str = ""  # the label the router gave, which differs from the agent's choice when it was held back
    label_the_agent_chose: str = ""
    label_applied: bool = False  # False when a person's label was kept
    latest_mark: Mark | None = None
    earlier_marks: list[str] = field(default_factory=list)  # what earlier marks said, oldest first
    marks: list[Mark] = field(default_factory=list)  # every mark on it, oldest first
    entry: dict[str, object] = field(default_factory=dict)  # the decision as the log holds it


# --- Reading the log -------------------------------------------------------------


def confidence_of(entry: dict[str, object]) -> float:
    """How sure the factory was of a decision: for a verdict, as sure as its least sure assumption."""
    confidences = [float(str(entry.get("confidence") or 0))]
    assumptions = entry.get("assumptions") or []
    if isinstance(assumptions, list):
        for assumption in assumptions:
            confidences.append(float(str(assumption.get("confidence") or 0)))
    return min(confidences)


def summary_of(entry: dict[str, object]) -> str:
    """One line about a decision, for the owner to judge it by."""
    if entry.get("kind") == "seat_triage":
        return (
            f"{entry.get('issue_id')}: the {entry.get('seat')} seat triaged it from {entry.get('label_before')} "
            f"to {entry.get('label_after')} (confidence {float(str(entry.get('confidence') or 0)):.2f}). "
            f"{entry.get('reasoning')}"
        )
    if entry.get("kind") == "triage":
        if entry.get("label_applied"):
            label = f"labeled {entry.get('label')}"
        else:
            label = f"its label left as a person gave it (the router would have chosen {entry.get('label')})"
        return f"{entry.get('issue_id')}: assigned to {entry.get('seat')}, {label}. {entry.get('reason')}"

    summary = (
        f"{entry.get('pull_request')}: the {entry.get('seat')} seat said {entry.get('verdict')} "
        f"(confidence {float(str(entry.get('confidence') or 0)):.2f}). {entry.get('reason')}"
    )
    assumptions = entry.get("assumptions") or []
    if isinstance(assumptions, list):
        for assumption in assumptions:
            summary += (
                f" Assumption, {float(str(assumption.get('confidence') or 0)):.2f}: {assumption.get('assumption')}"
            )
    return summary


def upgrade_mark(entry: dict[str, object]) -> Mark:
    """Read a mark of either version as the current shape."""
    outcome = str(entry.get("mark"))
    if "seat_judgment" not in entry:  # version 1: only agree or disagree
        marked_at = str(entry.get("marked_at") or "")
        if outcome == AGREE:
            return Mark(outcome=AGREE, seat_judgment=RIGHT, label_judgment=RIGHT, marked_at=marked_at)
        return Mark(outcome=outcome, seat_judgment="", label_judgment="", marked_at=marked_at)
    return Mark(
        outcome=outcome,
        seat_judgment=str(entry.get("seat_judgment") or ""),
        label_judgment=str(entry.get("label_judgment") or ""),
        right_seat=str(entry.get("right_seat") or ""),
        right_label=str(entry.get("right_label") or ""),
        reason=str(entry.get("reason") or ""),
        charter_issue=str(entry.get("charter_issue") or ""),
        marked_at=str(entry.get("marked_at") or ""),
    )


def read_decisions(entries: list[dict[str, object]] | None = None) -> list[Decision]:
    """Every decision in the log, numbered, with the owner's latest mark where there is one.

    `entries` is the log a view has read already; with none given the log is read here.
    """
    if entries is None:
        entries = factory_log.read_entries()
    return decisions_from(entries)


def decisions_from(entries: list[dict[str, object]]) -> list[Decision]:
    """The decisions among the log's entries, numbered, with the owner's latest mark on each.

    Pure, so the history page (`tools/factory/factory_backlog.py`) numbers decisions and reads marks exactly as
    `calibrate` does.
    """
    marks: dict[int, list[Mark]] = {}
    for entry in entries:
        if entry.get("kind") == "mark":
            marks.setdefault(int(str(entry.get("decision"))), []).append(upgrade_mark(entry))

    decisions: list[Decision] = []
    for entry in entries:
        if entry.get("kind") not in DECISION_KINDS:
            continue
        number = len(decisions) + 1
        marks_on_it = marks.get(number, [])
        decision = Decision(
            number=number,
            kind=str(entry.get("kind")),
            confidence=confidence_of(entry),
            summary=summary_of(entry),
            mark="",
            entry=entry,
        )
        if entry.get("kind") == "triage":
            decision.issue_id = str(entry.get("issue_id"))
            decision.seat = str(entry.get("seat"))
            decision.label = str(entry.get("label"))
            decision.label_the_agent_chose = str(entry.get("label_the_agent_chose") or entry.get("label"))
            decision.label_applied = bool(entry.get("label_applied"))
        decision.marks = marks_on_it
        if marks_on_it:
            decision.latest_mark = marks_on_it[-1]
            decision.mark = marks_on_it[-1].outcome
            for earlier in marks_on_it[:-1]:
                decision.earlier_marks.append(earlier.outcome)
        decisions.append(decision)
    return decisions


# --- What is due ------------------------------------------------------------------


def decisions_to_mark(decisions: list[Decision]) -> list[Decision]:
    """The decisions the owner is asked to mark now, least sure first. Empty when no calibration is due."""
    complete_batches = len(decisions) // DECISIONS_IN_A_BATCH
    for batch_number in range(complete_batches):
        batch = decisions[batch_number * DECISIONS_IN_A_BATCH : (batch_number + 1) * DECISIONS_IN_A_BATCH]
        unmarked = [decision for decision in batch if not decision.mark]
        still_to_mark = DECISIONS_SHOWN_FROM_A_BATCH - (len(batch) - len(unmarked))
        if still_to_mark <= 0:
            continue

        def how_sure(decision: Decision) -> float:
            return decision.confidence

        # sorted() is stable, so of two decisions made with the same confidence the earlier comes first.
        return sorted(unmarked, key=how_sure)[:still_to_mark]
    return []


def is_due(entries: list[dict[str, object]] | None = None) -> bool:
    return bool(decisions_to_mark(read_decisions(entries)))


# --- The owner's marks --------------------------------------------------------------


def numbers_from(values: list[str], decisions: list[Decision]) -> list[int]:
    """Check the decision numbers the owner typed, and return them as numbers."""
    numbers: list[int] = []
    for value in values:
        if not value.isdigit() or not 1 <= int(value) <= len(decisions):
            raise CalibrationProblem(
                f"There is no decision {value}. The decisions are numbered 1 to {len(decisions)}.\n"
                f"Run `{factory_runner.COMMAND} calibrate` to see the ones to mark."
            )
        numbers.append(int(value))
    return numbers


def check_seat_and_label(right_seat: str, right_label: str) -> None:
    """A seat must have a charter. A label is checked only for its shape (see the module docstring)."""
    if right_seat and not (seat.CHARTERS_DIRECTORY / f"{right_seat}.md").is_file():
        raise CalibrationProblem(
            f"There is no seat called {right_seat}. Run `python3 tools/seat.py roster` for the seats' keys, "
            "and run this again."
        )
    if right_label and not LABEL_SHAPE.match(right_label):
        raise CalibrationProblem(
            f"{right_label!r} does not look like a label: use lowercase letters, digits and hyphens, "
            "for example needs-info."
        )


def sentence_about(number: int, mark: Mark, decision: Decision) -> str:
    sentence = f"The owner marked decision {number} {mark.outcome}"
    if mark.right_seat:
        sentence += f"; the right seat was {mark.right_seat}"
    if mark.right_label:
        sentence += f"; the right label was {mark.right_label}"
    if mark.reason:
        sentence += f"; reason: {mark.reason}"
    return f"{sentence}. {decision.summary}"


def mark(
    agree: list[str],
    disagree: list[str],
    charter: list[str] | None = None,
    right_seat: str = "",
    right_label: str = "",
    reason: str = "",
    charter_issue: str = "",
) -> str:
    """Keep the owner's marks in the log. A later mark on a decision replaces the earlier one."""
    charter = charter or []
    decisions = read_decisions()
    groups = {
        AGREE: numbers_from(agree, decisions),
        DISAGREE: numbers_from(disagree, decisions),
        CHARTER: numbers_from(charter, decisions),
    }
    every_number = groups[AGREE] + groups[DISAGREE] + groups[CHARTER]
    if len(set(every_number)) != len(every_number):
        raise CalibrationProblem("A decision was named more than once. Name each decision once, and run this again.")
    check_seat_and_label(right_seat, right_label)
    if (right_seat or right_label or charter_issue) and not every_number:
        raise CalibrationProblem("Say which decision the seat, label or issue is about, with --disagree or --charter.")
    for number in every_number:
        if (right_seat or right_label or groups[CHARTER]) and decisions[number - 1].kind != "triage":
            raise CalibrationProblem(
                f"Decision {number} is a verdict, which has no seat or label to judge. Mark it with --agree or "
                "--disagree and give the reason in --reason."
            )

    for outcome in [AGREE, DISAGREE, CHARTER]:
        for number in groups[outcome]:
            decision = decisions[number - 1]
            entry: dict[str, object] = {"version": MARK_VERSION, "kind": "mark", "decision": number, "mark": outcome}
            if decision.kind == "triage":
                if outcome == AGREE:
                    seat_judgment, label_judgment = RIGHT, RIGHT
                elif outcome == CHARTER:
                    seat_judgment = CHARTER
                    label_judgment = WRONG if right_label else RIGHT
                elif right_seat or right_label:
                    seat_judgment = WRONG if right_seat else RIGHT
                    label_judgment = WRONG if right_label else RIGHT
                else:
                    seat_judgment, label_judgment = "", ""  # a bare disagreement does not say which part
                if outcome == CHARTER and right_label:
                    entry["mark"] = DISAGREE  # a wrong label is a disagreement, whatever the seat's reason
                entry["seat_judgment"] = seat_judgment
                entry["label_judgment"] = label_judgment
            if right_seat and outcome != AGREE:
                entry["right_seat"] = right_seat
            if right_label and outcome != AGREE:
                entry["right_label"] = right_label
            if reason:
                entry["reason"] = reason
            if charter_issue and outcome == CHARTER:
                entry["charter_issue"] = charter_issue
            entry["marked_at"] = seat.now_in_utc()
            factory_log.add_entry(entry, sentence_about(number, upgrade_mark(entry), decision))
    return (
        f"Kept: {len(groups[AGREE])} marked agree, {len(groups[DISAGREE])} marked disagree "
        f"and {len(groups[CHARTER])} marked as the charter's doing."
    )


# --- The shadow period ---------------------------------------------------------------


def shadow_period() -> dict[str, object]:
    """What the seats would have done with each reviewed pull request, beside what the owner did."""
    pull_requests: list[dict[str, object]] = []
    for entry in factory_log.read_entries():
        if entry.get("kind") != "merge_outcome":
            continue
        if entry.get("outcome") not in [factory_review.WOULD_MERGE, factory_review.TO_OWNER]:
            continue  # one that always waits for the owner was never reviewed
        url = str(entry.get("pull_request"))
        state = ""
        succeeded, output, _complaint = factory_runner.run_program(["gh", "pr", "view", url, "--json", "state"])
        if succeeded:
            state = str(json.loads(output).get("state") or "").lower()
        pull_requests.append(
            {
                "pull_request": url,
                "outcome": str(entry.get("outcome")),
                "reasons": entry.get("reasons") or [],
                "state_on_github": state,
            }
        )
    return {
        "pull_requests_reviewed": len(pull_requests),
        "pull_requests_needed": factory_review.PULL_REQUESTS_IN_THE_SHADOW_PERIOD,
        "pull_requests": pull_requests,
    }


# --- The report -----------------------------------------------------------------------


def routing_report(decisions: list[Decision]) -> dict[str, object]:
    """How the router did on the triage decisions the owner marked, the seat and the label counted apart."""
    marked = 0
    agreed = 0
    seat_counts = {RIGHT: 0, WRONG: 0, CHARTER: 0}
    label_counts = {RIGHT: 0, WRONG: 0}
    disagreements: list[dict[str, object]] = []
    charter_questions: list[dict[str, object]] = []
    for decision in decisions:
        mark_given = decision.latest_mark
        if decision.kind != "triage" or mark_given is None:
            continue
        marked += 1
        if mark_given.outcome == AGREE:
            agreed += 1
        if mark_given.seat_judgment in seat_counts:
            seat_counts[mark_given.seat_judgment] += 1
        if mark_given.label_judgment in label_counts:
            label_counts[mark_given.label_judgment] += 1
        if mark_given.seat_judgment == CHARTER:
            charter_questions.append(
                {
                    "number": decision.number,
                    "issue_id": decision.issue_id,
                    "seat": decision.seat,
                    "seat_the_owner_would_choose": mark_given.right_seat,
                    "charter_issue": mark_given.charter_issue,
                }
            )
        if mark_given.outcome == DISAGREE:
            disagreements.append(
                {
                    "number": decision.number,
                    "issue_id": decision.issue_id,
                    "seat": decision.seat,
                    "label": decision.label,
                    "right_seat": mark_given.right_seat,
                    "right_label": mark_given.right_label,
                    "reason": mark_given.reason,
                    "earlier_marks": decision.earlier_marks,
                }
            )
    return {
        "marked": marked,
        "agreed": agreed,
        "seat": seat_counts,
        "label": label_counts,
        "disagreements": disagreements,
        "charter_questions": charter_questions,
    }


def report(every_unmarked_decision: bool = False) -> dict[str, object]:
    """Everything `calibrate` shows, in the shape `calibrate --json` prints."""
    decisions = read_decisions()
    if every_unmarked_decision:
        shown = sorted([decision for decision in decisions if not decision.mark], key=lambda d: d.confidence)
    else:
        shown = decisions_to_mark(decisions)
    to_mark: list[dict[str, object]] = []
    for decision in shown:
        to_mark.append(
            {
                "number": decision.number,
                "kind": decision.kind,
                "confidence": decision.confidence,
                "summary": decision.summary,
            }
        )
    marked = {
        AGREE: len([decision for decision in decisions if decision.mark == AGREE]),
        DISAGREE: len([decision for decision in decisions if decision.mark == DISAGREE]),
        CHARTER: len([decision for decision in decisions if decision.mark == CHARTER]),
    }
    return {
        "decisions": len(decisions),
        "marked": marked,
        "routing": routing_report(decisions),
        "to_mark": to_mark,
        "shadow_period": shadow_period(),
    }


def report_in_words(current: dict[str, object]) -> str:
    lines: list[str] = []
    to_mark = current["to_mark"]
    marked = current["marked"]
    shadow = current["shadow_period"]
    assert isinstance(to_mark, list) and isinstance(marked, dict) and isinstance(shadow, dict)

    if to_mark:
        lines.append(
            f"A calibration is due. Of a batch of {DECISIONS_IN_A_BATCH} decisions, these are the ones the "
            "factory was least sure of. You may mark any decision, and these are where to look first. "
            "Mark each one agree or disagree:"
        )
        lines.append(f"    {factory_runner.COMMAND} calibrate --agree <numbers>")
        lines.append(
            f"    {factory_runner.COMMAND} calibrate --disagree <number> [--seat <right seat>] "
            '[--label <right label>] [--reason "..."]'
        )
        lines.append(
            f"    {factory_runner.COMMAND} calibrate --charter <number> [--seat <seat you would choose>] "
            "[--charter-issue <issue id>]"
        )
        lines.append("A later mark on a decision replaces the earlier one. Reasons go in a public log.")
        lines.append("")
        for decision in to_mark:
            lines.append(
                f"Decision {decision['number']} ({decision['kind']}, confidence {decision['confidence']:.2f}): "
                f"{decision['summary']}"
            )
    else:
        lines.append(
            f"No calibration is due. The factory has made {current['decisions']} decisions, and a calibration "
            f"comes with every {DECISIONS_IN_A_BATCH}."
        )
    lines.append("")
    lines.append(
        f"So far you have marked {marked[AGREE]} agree, {marked[DISAGREE]} disagree and "
        f"{marked[CHARTER]} as the charter's doing."
    )
    routing = current["routing"]
    assert isinstance(routing, dict)
    if routing["marked"]:
        seat_counts = routing["seat"]
        label_counts = routing["label"]
        lines.append(
            f"Of {routing['marked']} routing decisions marked, the seat was right {seat_counts['right']} times, "
            f"wrong {seat_counts['wrong']} and the charter's doing {seat_counts['charter']}; the label was right "
            f"{label_counts['right']} times and wrong {label_counts['wrong']}."
        )
        for disagreement in routing["disagreements"]:
            lines.append(
                f"- Decision {disagreement['number']} ({disagreement['issue_id']}): right seat "
                f"{disagreement['right_seat'] or 'not given'}, right label "
                f"{disagreement['right_label'] or 'not given'}. {disagreement['reason']}"
            )
        for question in routing["charter_questions"]:
            lines.append(
                f"- Charter to look at, from decision {question['number']} ({question['issue_id']}): the router "
                f"chose {question['seat']}; you would choose "
                f"{question['seat_the_owner_would_choose'] or 'another seat'}. {question['charter_issue']}"
            )

    lines.append("")
    lines.append(
        f"Shadow period: {shadow['pull_requests_reviewed']} of {shadow['pull_requests_needed']} pull requests "
        "have all three verdicts."
    )
    pull_requests = shadow["pull_requests"]
    assert isinstance(pull_requests, list)
    for pull_request in pull_requests:
        if pull_request["outcome"] == factory_review.WOULD_MERGE:
            would = "the seats would have merged it."
        else:
            would = "the seats would have sent it to you. " + " ".join(pull_request["reasons"])
        on_github = f" On GitHub it is {pull_request['state_on_github']}." if pull_request["state_on_github"] else ""
        lines.append(f"- {pull_request['pull_request']}: {would}{on_github}")
    return "\n".join(lines)
