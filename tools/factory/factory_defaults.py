"""Defaults taken on the owner's behalf, listed until the owner has seen them (goodall-0oup).

Why this exists. On 2026-12-10 the owner asked "Did I sign off on a time
limit?" about choices a default had made the day before. The owner decided
that a seat triaging an issue that needs a choice not on AGENTS.md's
owner-only list writes its recommended default and labels the issue
ready-for-agent instead of needs-human-input, with two guards: every such
default is listed for the owner until they mark it seen, and no default is
taken for what a person sees or feels (words on a screen or in a
notification, what stops or starts recording, notifications themselves).

Who calls it. `tools/factory/factory_triage.py` records the default a triage
carries; `tools/factory.py default` records the coordinator's; `factory.py
defaults-seen` marks them seen; `tools/factory/factory_owner.py` lists the ones not
seen under "Defaults taken for you".

Design decisions a reader would otherwise have to reverse-engineer:

- A default is two things: a comment on the issue that begins with
  `COMMENT_START` (so a person reading the issue finds it), and an event in
  the calibration log (so the list needs no scan of every issue's comments).
  The log is already read in one call by every view.
- "Seen" is another event, not an edit: the log is never rewritten. A seen
  event names an issue, or `all`, and clears the defaults logged before it.
  A default logged after a seen event is listed again.
- Guard 2 cannot be checked by a program, because what a person sees or
  feels is a judgment. It is in the triage prompt and `docs/agents/triage-labels.md`.
  The one thing checked is that a triage which sends an issue to the owner
  carries no default.
- Standard library only.
"""

from __future__ import annotations

import factory_log
import factory_runner
import seat

COMMENT_START = "**Default taken for the owner"
DEFAULT_EVENT = "default_taken"
SEEN_EVENT = "defaults_seen"
ALL_ISSUES = "all"
SEEN_COMMAND = f"{factory_runner.COMMAND} defaults-seen"


def record(issue_id: str, by: str, default_text: str) -> str:
    """Comment a default on the issue and log it. `by` is a seat's key or "coordinator"."""
    default_text = default_text.strip()
    if not default_text:
        raise factory_runner.RunnerProblem("A default needs the text of the default. Say what was chosen.")
    found, _output, _complaint = seat.run_bd(["show", issue_id, "--json"])
    if not found:
        raise factory_runner.RunnerProblem(
            f"{issue_id} is not an issue, so no default was recorded. Check the id with `bd show {issue_id}`."
        )
    name = f"{by} seat" if by in seat.SEAT_KEYS else by
    factory_runner.add_comment(
        issue_id,
        f"{COMMENT_START} ({name}):** {default_text}\n\n"
        f"It is a choice the owner can reverse. It is listed in `{factory_runner.COMMAND} waiting` until "
        f"the owner runs `{SEEN_COMMAND} {issue_id}`.\n",
    )
    factory_log.add_event(
        DEFAULT_EVENT,
        f"{issue_id}: the {name} took a default for the owner: {default_text}",
        "",
        issue_id=issue_id,
        by=by,
        default=default_text,
    )
    return f"The default on {issue_id} is recorded. The owner sees it in `{factory_runner.COMMAND} waiting`."


def mark_seen(issue_ids: list[str], every_issue: bool) -> str:
    """Log that the owner has seen the defaults on these issues, or on all of them."""
    if not issue_ids and not every_issue:
        raise factory_runner.RunnerProblem(
            f"Say which defaults you have seen: `{SEEN_COMMAND} <issue id>`, or `{SEEN_COMMAND} --all`."
        )
    targets = [ALL_ISSUES] if every_issue else issue_ids
    for target in targets:
        sentence = (
            "The owner has seen every default."
            if target == ALL_ISSUES
            else f"The owner has seen the defaults on {target}."
        )
        factory_log.add_event(SEEN_EVENT, sentence, "", issue_id=target)
    if every_issue:
        return "Every default is marked seen."
    return "Marked seen: " + ", ".join(issue_ids) + "."


def not_seen(entries: list[dict[str, object]]) -> list[dict[str, object]]:
    """The default_taken events not cleared by a later seen event, oldest first."""
    pending: list[dict[str, object]] = []
    for entry in entries:
        if entry.get("kind") != "event":
            continue
        if entry.get("event") == DEFAULT_EVENT:
            pending.append(entry)
        elif entry.get("event") == SEEN_EVENT:
            seen_issue = entry.get("issue_id")
            kept: list[dict[str, object]] = []
            for default in pending:
                if seen_issue != ALL_ISSUES and default.get("issue_id") != seen_issue:
                    kept.append(default)
            pending = kept
    return pending
