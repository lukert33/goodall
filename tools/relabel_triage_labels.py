#!/usr/bin/env python3
"""One-time move of open issues from the retired triage labels to the new set (goodall-1f3).

Why this exists. On 2026-12-07 the owner replaced goodall's triage labels
(`docs/agents/triage-labels.md`). Issues already carry the old ones, and
Beads labels need no setup, so each open issue has to be moved by hand or by
a script. This is that script, kept in the pull request that changed the
labels and run once, by the owner, after it merged.

Who calls it. The owner, from the repository root:

    python3 tools/relabel_triage_labels.py            # prints every change, changes nothing
    python3 tools/relabel_triage_labels.py --apply    # makes them

The mapping, and the one trap in it:

- `needs-triage` becomes `needs-agent-triage`, `needs-info` becomes
  `needs-human-input`, and `human-only` becomes `needs-human-hands`.
- `ready-for-human` becomes `needs-agent-triage`, for the issue's seat to
  sort into the new labels. The trap: an issue the factory parked carries
  `ready-for-human` and `parked`, and the owner is the one who must look at
  it, so it becomes `needs-human-input` instead, as parking does now.
- An issue with several old labels gets each new label once.
- Closed issues are left alone, and so is the factory's calibration log,
  which names the old labels and is never rewritten (ADR 0028).

Run it again after an interruption: an issue already moved has no old label
left and is skipped. Standard library only, like the rest of `tools/`.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass

import seat

PLAIN_RENAMES = {
    "needs-triage": "needs-agent-triage",
    "needs-info": "needs-human-input",
    "human-only": "needs-human-hands",
}
READY_FOR_HUMAN = "ready-for-human"
PARKED = "parked"
RETIRED_LABELS = [*PLAIN_RENAMES, READY_FOR_HUMAN]


@dataclass
class Change:
    """One issue's move from its old labels to the new ones."""

    issue_id: str
    issue_title: str
    remove: list[str]
    add: list[str]


def change_for(issue: dict[str, object]) -> Change | None:
    """The change an open issue needs, or None when it carries no retired label."""
    raw_labels = issue.get("labels") or []
    assert isinstance(raw_labels, list)
    labels = [str(label) for label in raw_labels]

    remove: list[str] = []
    add: list[str] = []
    for label in labels:
        if label in PLAIN_RENAMES:
            remove.append(label)
            new_label = PLAIN_RENAMES[label]
        elif label == READY_FOR_HUMAN:
            remove.append(label)
            new_label = "needs-human-input" if PARKED in labels else "needs-agent-triage"
        else:
            continue
        if new_label not in labels and new_label not in add:
            add.append(new_label)
    if not remove:
        return None
    return Change(str(issue.get("id")), str(issue.get("title") or ""), remove, add)


def changes_needed() -> list[Change]:
    """Every change, in issue-id order, found by asking Beads for each retired label."""
    issues_by_id: dict[str, dict[str, object]] = {}
    for label in RETIRED_LABELS:
        output = seat.bd_or_problem(["list", "--label", label, "--json", "--limit", "0"])
        for issue in json.loads(output):
            if issue.get("status") == "closed":
                continue
            issues_by_id[str(issue.get("id"))] = issue

    changes: list[Change] = []
    for issue_id in sorted(issues_by_id):
        change = change_for(issues_by_id[issue_id])
        if change is not None:
            changes.append(change)
    return changes


def apply_change(change: Change) -> None:
    arguments = ["update", change.issue_id]
    for label in change.add:
        arguments += ["--add-label", label]
    for label in change.remove:
        arguments += ["--remove-label", label]
    seat.bd_or_problem(arguments)


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["--apply"]):
        print("Usage: python3 tools/relabel_triage_labels.py [--apply]", file=sys.stderr)
        return 2
    apply = arguments == ["--apply"]
    try:
        changes = changes_needed()
        for change in changes:
            added = ", ".join(change.add) or "nothing"
            print(f"{change.issue_id} ({change.issue_title}): remove {', '.join(change.remove)}; add {added}")
            if apply:
                apply_change(change)
    except seat.SeatProblem as problem:
        print(problem, file=sys.stderr)
        return 1
    if not changes:
        print("No open issue carries a retired triage label.")
    elif apply:
        print(f"Moved {len(changes)} issues. Run `bd dolt push` to back them up.")
    else:
        print(f"{len(changes)} issues would change. Run again with --apply to make the changes.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
