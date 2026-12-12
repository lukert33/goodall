"""A pull request on hold: the factory leaves it alone until the hold is lifted (goodall-mew).

Why this exists. The factory treats any owner comment on an open pull
request as feedback and sends its issue back to its seat. When the owner
writes "do not ask me to review this until I say so", that would do the
opposite. A hold is the Beads label `on-hold` on the issue linked to the
pull request, or on any open issue that mentions the pull request's address
when none is linked. It is a label and not a comment phrase because a phrase
has to be parsed from prose and can be quoted or misread, and every other
factory state is a label.

Who calls it. `factory_feedback` (no send-back, no new issue), `factory_owner`
(`waiting` and `watch` leave a held pull request out), `factory_review` (no
review requests), and `factory.py hold` and `unhold`, which set and lift it.
The router never applies it.

The trap: a held pull request's feedback is not marked seen, so lifting the
hold sends back whatever arrived meanwhile.
"""

from __future__ import annotations

import json
import re

import factory_runner
import seat

HOLD_LABEL = "on-hold"
ADDRESS = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")


def held_pull_request_addresses(issues: list[dict[str, object]]) -> set[str]:
    """The pull requests that issues carrying the hold label are linked to or mention."""
    held: set[str] = set()
    for issue in issues:
        if issue.get("status") == "closed":
            continue
        if HOLD_LABEL not in factory_runner.labels_of(issue):
            continue
        reference = str(issue.get("external_ref") or "")
        if "/pull/" in reference:
            held.add(reference)
            continue
        for address in ADDRESS.findall(str(issue.get("description") or "")):
            held.add(address)
    return held


def held_pull_request_addresses_in_beads() -> set[str]:
    """The same, reading the held issues from Beads."""
    output = seat.bd_or_problem(["list", "--label", HOLD_LABEL, "--json", "--limit", "0"])
    return held_pull_request_addresses(json.loads(output))


def set_hold(issue_id: str, reason: str) -> str:
    """Put the issue's pull request on hold, saying why on the issue."""
    seat.bd_or_problem(["update", issue_id, "--add-label", HOLD_LABEL])
    factory_runner.add_comment(
        issue_id,
        f"On hold: {reason}\n\nThe factory does not send this pull request back, ask for reviews of it or list "
        f"it as waiting until `{factory_runner.COMMAND} unhold {issue_id}`.\n",
    )
    return (
        f"{issue_id} is on hold. The factory leaves its pull request alone until "
        f"`{factory_runner.COMMAND} unhold {issue_id}`."
    )


def lift_hold(issue_id: str, reason: str) -> str:
    """Take the hold off, saying why on the issue."""
    seat.bd_or_problem(["update", issue_id, "--remove-label", HOLD_LABEL])
    factory_runner.add_comment(issue_id, f"Hold lifted: {reason}\n")
    return f"{issue_id} is no longer on hold. The next pass sends back any feedback that came meanwhile."
