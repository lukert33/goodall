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
- The shadow period's comparison is read, not stored: what the seats would
  have done is in the log, and what the owner did is the pull request's
  state on GitHub at the time of asking.
- Standard library only, under whichever `python3` is found (see
  `tools/seat.py`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import factory_log
import factory_review
import factory_runner
import seat

DECISIONS_IN_A_BATCH = 20
DECISIONS_SHOWN_FROM_A_BATCH = 5
DECISION_KINDS = ["triage", "verdict"]
AGREE = "agree"
DISAGREE = "disagree"


class CalibrationProblem(Exception):
    """Something the owner has to act on. Its text says what to do next."""


@dataclass
class Decision:
    """One decision in the calibration log."""

    number: int  # its place among the decisions, starting at 1
    kind: str
    confidence: float
    summary: str  # one line for the owner
    mark: str  # "agree", "disagree", or "" when the owner has not marked it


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


def read_decisions() -> list[Decision]:
    """Every decision in the log, numbered, with the owner's mark where there is one."""
    entries = factory_log.read_entries()
    marks: dict[int, str] = {}
    for entry in entries:
        if entry.get("kind") == "mark":
            marks[int(str(entry.get("decision")))] = str(entry.get("mark"))

    decisions: list[Decision] = []
    for entry in entries:
        if entry.get("kind") not in DECISION_KINDS:
            continue
        number = len(decisions) + 1
        decisions.append(
            Decision(
                number=number,
                kind=str(entry.get("kind")),
                confidence=confidence_of(entry),
                summary=summary_of(entry),
                mark=marks.get(number, ""),
            )
        )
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


def is_due() -> bool:
    return bool(decisions_to_mark(read_decisions()))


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
        if decisions[int(value) - 1].mark:
            raise CalibrationProblem(
                f"Decision {value} is already marked {decisions[int(value) - 1].mark}. A mark is kept as it was "
                "given.\nIf you have changed your mind, say so in a comment on the Beads issue "
                f"{factory_log.LOG_ISSUE_ID}."
            )
        numbers.append(int(value))
    return numbers


def mark(agree: list[str], disagree: list[str]) -> str:
    """Keep the owner's marks in the log."""
    decisions = read_decisions()
    agreed = numbers_from(agree, decisions)
    disagreed = numbers_from(disagree, decisions)
    both = sorted(set(agreed) & set(disagreed))
    if both or len(set(agreed)) != len(agreed) or len(set(disagreed)) != len(disagreed):
        raise CalibrationProblem("A decision was named more than once. Name each decision once, and run this again.")

    for numbers, mark_given in [(agreed, AGREE), (disagreed, DISAGREE)]:
        for number in numbers:
            entry: dict[str, object] = {
                "kind": "mark",
                "decision": number,
                "mark": mark_given,
                "marked_at": seat.now_in_utc(),
            }
            factory_log.add_entry(
                entry, f"The owner marked decision {number} {mark_given}: {decisions[number - 1].summary}"
            )
    return f"Kept: {len(agreed)} marked agree and {len(disagreed)} marked disagree."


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


def report() -> dict[str, object]:
    """Everything `calibrate` shows, in the shape `calibrate --json` prints."""
    decisions = read_decisions()
    to_mark: list[dict[str, object]] = []
    for decision in decisions_to_mark(decisions):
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
    }
    return {"decisions": len(decisions), "marked": marked, "to_mark": to_mark, "shadow_period": shadow_period()}


def report_in_words(current: dict[str, object]) -> str:
    lines: list[str] = []
    to_mark = current["to_mark"]
    marked = current["marked"]
    shadow = current["shadow_period"]
    assert isinstance(to_mark, list) and isinstance(marked, dict) and isinstance(shadow, dict)

    if to_mark:
        lines.append(
            f"A calibration is due. Of a batch of {DECISIONS_IN_A_BATCH} decisions, these are the ones the "
            "factory was least sure of. Mark each one agree or disagree:"
        )
        lines.append(f"    {factory_runner.COMMAND} calibrate --agree <numbers> --disagree <numbers>")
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
    lines.append(f"So far you have marked {marked[AGREE]} agree and {marked[DISAGREE]} disagree.")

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
