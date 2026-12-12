"""Seat-led triage: what a seat's session records when it has worked an issue out (ADR 0037).

Why this exists. The router's triage is one question to an agent with no
tools, so an issue it doubts waits for the owner. Such an issue is labeled
needs-agent-triage and sits in its seat's queue, below building and
reviews. The seat's session takes it with `factory.py take`, which prints
the steps for triage (`tools/factory/factory_runner.py`), convenes subagents, and
then runs `factory.py triaged` with a small JSON file. This module checks
that file and does what it says.

Who calls it. `tools/factory.py`, for `triaged`.

Design decisions a reader would otherwise have to reverse-engineer:

- There are four outcomes: ready-for-agent, needs-human-input,
  needs-human-hands, or `split` into issues the session has already filed.
  Each way out removes needs-agent-triage, which is how the runner knows
  the triage is done (`settle_triage` in `tools/factory/factory_runner.py`).
- The seat adds to the description and never replaces it: the filer's
  words stay first, and the addition is headed with the seat and the date.
- A split closes the original, even when the children were filed under it
  with `bd create --parent`. The children were filed by the session, so
  they have no assignee and wait for the router like any issue a session
  files (ADR 0036's runaway stops stand).
- The decision is logged as its own kind, `seat_triage`, so the owner marks
  it as the router's decisions are marked and a seat's judgment of its own
  issue is checked by calibration, not by a second session.
- A triage to ready-for-agent may carry a `default`: the choice the seat took
  on the owner's behalf, which `factory_defaults` comments on the issue and
  lists for the owner until seen (goodall-0oup). A triage that sends the
  issue to the owner carries none, so the default and the question cannot
  both be on one issue.
- An issue triaged to ready-for-agent is left open and assigned, so it is
  back in the seat's queue. The session may take it and build it.
- Standard library only, under whichever `python3` is found.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import factory_defaults
import factory_log
import factory_runner
import seat

READY_FOR_AGENT = factory_runner.READY_FOR_AGENT
NEEDS_HUMAN_INPUT = factory_runner.NEEDS_HUMAN_INPUT
NEEDS_HUMAN_HANDS = "needs-human-hands"
SPLIT = "split"
OUTCOMES = [READY_FOR_AGENT, NEEDS_HUMAN_INPUT, NEEDS_HUMAN_HANDS, SPLIT]

SHAPE = (
    'It must be JSON in this shape: {"outcome": "ready-for-agent" or "needs-human-input" or '
    '"needs-human-hands" or "split", "confidence": <0 to 1>, "reasoning": "<text>", '
    '"description_addition": "<text>", "children": ["<issue id>"], "model": "<optional>", '
    '"default": "<optional>"}. "description_addition" is required except for a split, "children" only '
    'for a split, and "default" only for ready-for-agent. '
    "Correct the file and run this again."
)


def is_a_confidence(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1


def read_triage_file(triage_file: Path) -> dict[str, object]:
    """Read and check a seat's triage. Every field is checked before anything changes."""
    try:
        found = json.loads(triage_file.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise factory_runner.RunnerProblem(
            f"The triage in {triage_file} could not be read ({error}).\n{SHAPE}"
        ) from error
    if not isinstance(found, dict):
        raise factory_runner.RunnerProblem(f"The triage in {triage_file} is not a JSON object.\n{SHAPE}")

    problem = ""
    if found.get("outcome") not in OUTCOMES:
        problem = f'its "outcome" is {found.get("outcome")!r}, not one of {", ".join(OUTCOMES)}'
    elif not is_a_confidence(found.get("confidence")):
        problem = f'its "confidence" is {found.get("confidence")!r}, not a number from 0 to 1'
    elif not isinstance(found.get("reasoning"), str) or not found["reasoning"].strip():
        problem = 'it has no "reasoning"'
    elif found["outcome"] == SPLIT:
        children = found.get("children")
        if not isinstance(children, list) or not children or not all(isinstance(child, str) for child in children):
            problem = 'a split needs "children", a list of the ids of the issues you filed'
    elif not isinstance(found.get("description_addition"), str) or not found["description_addition"].strip():
        problem = 'it has no "description_addition"'
    if (
        not problem
        and found.get("default") is not None
        and (
            found["outcome"] != READY_FOR_AGENT or not isinstance(found["default"], str) or not found["default"].strip()
        )
    ):
        problem = (
            f'"default" is allowed only as a sentence, with the outcome {READY_FOR_AGENT}: an issue that goes to '
            f"the owner takes no default"
        )
    if problem:
        raise factory_runner.RunnerProblem(f"The triage in {triage_file} is not complete: {problem}.\n{SHAPE}")
    return found


def write_to_a_file(text: str) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as description_file:
        description_file.write(text)
    return description_file.name


def triaged(issue_id: str, seat_key: str, triage_file: Path) -> str:
    """Do what a seat's triage says: relabel or split, add to the description, log the decision."""
    issue = factory_runner.show_issue(issue_id)
    metadata = factory_runner.metadata_of(issue)
    labels = factory_runner.labels_of(issue)
    if (
        issue.get("assignee") != seat_key
        or metadata.get(factory_runner.TAKEN_FOR_KEY) != factory_runner.TRIAGE
        or factory_runner.NEEDS_AGENT_TRIAGE not in labels
    ):
        raise factory_runner.RunnerProblem(
            f"{issue_id} was not triaged: it is not an issue the {seat_key} seat has taken for triage, or it "
            f"has been triaged already. Take it first with "
            f"`{factory_runner.COMMAND} take {issue_id} --seat {seat_key} --session <your session>`."
        )
    triage = read_triage_file(triage_file)
    outcome = str(triage["outcome"])
    children = [str(child) for child in triage.get("children") or []] if outcome == SPLIT else []  # type: ignore[attr-defined]
    for child in children:
        found, _output, _complaint = seat.run_bd(["show", child, "--json"])
        if not found:
            raise factory_runner.RunnerProblem(
                f'{issue_id} was not triaged: {child}, named in "children", is not an issue. File each smaller '
                "issue with `bd create` first, then name it here."
            )

    addition = str(triage.get("description_addition") or "").strip()
    arguments = ["update", issue_id, "--remove-label", factory_runner.NEEDS_AGENT_TRIAGE]
    if addition:
        today = seat.now_in_utc()[:10]
        heading = f"## Triage by the {seat_key} seat, {today}"
        old_description = str(issue.get("description") or "").rstrip()
        description_path = write_to_a_file(f"{old_description}\n\n{heading}\n\n{addition}\n")
        arguments += ["--body-file", description_path]
    if outcome != SPLIT:
        arguments += ["--add-label", outcome]
    arguments += ["--status", "open"]
    try:
        seat.bd_or_problem(arguments)
    finally:
        if addition:
            Path(description_path).unlink(missing_ok=True)
    if outcome == SPLIT:
        # As the seat: the session took the issue, so the seat is its assignee, and Beads closes an
        # issue only for its assignee (goodall-brl).
        reason = "Split into smaller issues: " + ", ".join(children) + "."
        # --force: children filed with `bd create --parent` are open children of the original, and
        # Beads refuses to close a parent over them (goodall-2vac, goodall-h5y1). They are the
        # expected case, so close anyway.
        seat.bd_or_problem(["close", issue_id, "--reason", reason, "--actor", seat_key, "--force"])

    model = triage.get("model")
    entry: dict[str, object] = {
        "kind": "seat_triage",
        "issue_id": issue_id,
        "seat": seat_key,
        "label_before": factory_runner.NEEDS_AGENT_TRIAGE,
        "label_after": outcome,
        "confidence": float(str(triage["confidence"])),
        "reasoning": str(triage["reasoning"]),
        "model": str(model) if isinstance(model, str) and model else factory_runner.model_for(seat_key),
        "decided_at": seat.now_in_utc(),
    }
    if children:
        entry["children"] = children
    factory_log.add_entry(
        entry,
        f"{issue_id}: the {seat_key} seat triaged it from {factory_runner.NEEDS_AGENT_TRIAGE} to {outcome} "
        f"(confidence {entry['confidence']}). {entry['reasoning']}",
    )
    default = triage.get("default")
    if isinstance(default, str) and default.strip():
        factory_defaults.record(issue_id, seat_key, default)
    if outcome == READY_FOR_AGENT:
        follow = " It is back in your queue; you may take it and build it."
    elif outcome == SPLIT:
        follow = " The smaller issues wait for the router."
    else:
        follow = " It waits for the owner, assigned to you and in no queue."
    return f"{issue_id} is triaged: {outcome}. The decision is in the calibration log.{follow}"
