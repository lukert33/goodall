"""The factory's settings: the few values the owner decides.

Why this exists. A change to the permission mode, a model, the router's
confidence threshold or the labels the router may apply always waits for the
owner (AGENTS.md, "Git"). The list of files that wait is by path, so these
values live in one file of their own: a change to this file is a change of
setting, and a change to the runner, the router or the agent module is not.

Who reads it. `tools/factory/factory_runner.py`, `tools/factory/factory_router.py`,
`tools/factory/factory_agent.py` and `tools/factory/factory_review.py`, which import these
names. Tests change a setting by patching the name in the module that uses
it, or, for a test that runs the factory as its own process, through the
test workspace's `setting_changes`.

Design decisions a reader would otherwise have to reverse-engineer:

- Nothing here is computed and nothing is imported, so reading the file is
  reading the settings.
- The labels are written as plain strings, not as the constants the router
  and the runner define, so this file imports neither of them.
- Standard library only, under whichever `python3` is found (see
  `tools/seat.py`).
"""

from __future__ import annotations

# How an unattended agent session's permission prompts are answered.
PERMISSION_MODE = "auto"

# The model each seat's agent session runs on, as a Claude Code alias so it follows the newest model of
# that kind. A seat in SEAT_MODELS gets its own; every other seat gets the default. A session the owner
# opens by hand is not affected: it runs on the model the owner picked.
SEAT_MODEL_DEFAULT = "opus"
# 2026-12-08, the owner asked to stretch the night's usage, and the seats whose queues did not hold the
# backfill demo's work were put on sonnet. 2026-12-16, the owner: "If it would help, you can use opus
# implementation agents for factory seats where for the past week we have limited that to sonnet". So
# factory and setup-and-surfaces, which have code to build, are back on opus; foundations and outreach
# stay on sonnet while their queues are empty. Put a seat on the default by taking it out of the table.
# 2026-12-17, for one day, the owner: "You can go over 90% usage today as long as that is mostly delegation
# to sonnet for implementation." So every seat is on sonnet until the weekly window resets on 2026-12-18 at
# 02:00 UTC. Then put back: capture on opus, foundations and outreach on sonnet, the rest out of the table.
SEAT_MODELS: dict[str, str] = {
    "analysis": "sonnet",
    "attribution-and-export": "sonnet",
    "capture": "sonnet",
    "factory": "sonnet",
    "foundations": "sonnet",
    "outreach": "sonnet",
    "setup-and-surfaces": "sonnet",
}

# The model that makes the factory's judgments (the router's, the triage's). An alias, so that it follows
# Claude Code to the newest model of that name.
JUDGING_MODEL = "sonnet"

# Below this confidence the router does not put an issue in a seat's queue.
CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT = 0.8

# The labels the router may choose between, with what each one claims. It may not apply
# `needs-human-input` (only a seat writes the question and the options that label needs),
# `needs-human-factory-judgment` or `wontfix` (ADR 0035; docs/agents/triage-labels.md).
LABELS_THE_ROUTER_MAY_APPLY = {
    "ready-for-agent": "fully specified: an agent could build it from the issue alone, "
    "with no decision left to a person",
    "needs-human-hands": "a person must do it by hand, because an agent cannot do it with the right fidelity",
    "needs-agent-triage": "you cannot tell which of the others applies, or it needs elaborating first, "
    "or it waits on a decision that a seat should prepare",
}

# Whether the seats' peer reviews of the merge rule's shadow period (ADR 0035) are paused. The owner decided
# on 2026-12-08 that, for now, a pull request merges on green CI and a review by the owner's coordinating
# session, because the peer reviews were taking most of the seats' time. While this is True, an author's
# verdict is still posted and logged, but no seat is asked to review: `verdict` and `review` file no review
# request, and a seat is told to open its pull request, link it, and go on to its next issue. To turn the
# peer reviews back on, set it to False.
PEER_REVIEWS_PAUSED = True

# The factory starts no new seat session once the seven-day usage window is past this fraction (0.9 is 90%).
# Sessions already running finish their issue and hand off as usual, and starts resume when the window resets
# (goodall-y44a). Seats run on the owner's subscription with extra usage turned off, so this window is the
# real limit, not a dollar cost. Set it to 1.0 to never pause.
# 2026-12-17: 0.98 for one day, on the owner's word quoted at SEAT_MODELS, so that the last of the week's usage
# is used. The last 2% is left for running sessions to finish and hand off. Put it back to 0.9 after the reset.
USAGE_STOP_AT = 0.98

# How old a usage reading may be and still count, in seconds. The reading comes from the newest session
# output; with none newer than this the factory starts sessions as it always did and says so in `status`.
USAGE_READING_FRESH_FOR_SECONDS = 6 * 60 * 60
