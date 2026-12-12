"""The factory's calibration log: every judgment it made, kept in Beads.

Why this exists. The factory (ADR 0035) applies triage labels and gives
verdicts on pull requests without the owner. The owner can only trust that
by checking a sample, so every such decision is written down in one place,
with how sure the factory was.

Who calls it. `tools/factory/factory_runner.py` adds an event entry for each thing
that happens to a run or a session, `tools/factory/factory_router.py` adds an entry
for each issue it routes, `tools/factory/factory_review.py` adds each seat's verdict on a pull request
and what the verdicts come to, and `tools/factory/factory_calibration.py` reads them
all and adds the owner's marks.

Design decisions a reader would otherwise have to reverse-engineer:

- The log is the comments of one Beads issue, `goodall-factory`, kept the
  way a seat's handoff notes are (`tools/seat.py`). Beads is used because
  its database is shared by every worktree and backed up by `bd dolt push`.
  It is public, like everything in Beads: an entry holds an issue's id and
  the factory's reasoning, never a secret or a personal detail.
- The issue's status is `deferred` for good, which keeps it out of
  `bd ready`, so the router never tries to route its own log.
- An entry's first line is `[factory] ` and then one JSON object, written
  for this module to read back. The line under it says the same thing in
  words, for a person reading the issue in Beads.
- An entry carries a version. A comment is never rewritten: if the shape
  changes, the version rises and a reader upgrades older entries in memory
  (ADR 0028).
- Beads is reached through the seat command's own helpers, so there is one
  place that runs `bd` for the repository's tooling.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import seat

LOG_ISSUE_ID = "goodall-factory"
ENTRY_PREFIX = "[factory] "
ENTRY_VERSION = 1  # an entry kind whose shape changed names its own newer version
# Version 2 of routing ("triage") and verdict entries added `model`: the model that made the decision, or ""
# when it is not known. Version 1 entries are never rewritten; `upgrade_entry` reads them as version 2.
MODEL_ENTRY_VERSION = 2
KINDS_THAT_NAME_A_MODEL = ["triage", "verdict"]
# Version 3 of routing entries added `labels_before`, the labels the issue had when the router read it, and
# `confidence_needed`, the router's threshold for ready-for-agent at the time. An older entry is read with
# `labels_before` None, which means not recorded and is not the same as no labels, and with `confidence_needed`
# 0.8, the only threshold the router had before version 3 (it never changed from the router's first commit).
TRIAGE_ENTRY_VERSION = 3
THRESHOLD_BEFORE_VERSION_3 = 0.8
# Version 2 of the run_started event added `settings`: the factory's settings when the run started, keyed by
# constant name (`tools/factory/factory_settings_view.py`). A version 1 run_started is read with `settings` None:
# not recorded.
RUN_STARTED_ENTRY_VERSION = 2
# Version 3 of verdict entries added `asks_for_changes` (whether a no asks the author to change something)
# and `owner_decision` (what the owner has to decide, or ""). Before it, every no was sent back, so an older
# no is read as asking for changes.
VERDICT_ENTRY_VERSION = 3


def make_sure_the_log_exists() -> None:
    """Create the log's issue the first time anything is written to it."""
    succeeded, _output, complaint = seat.run_bd(["show", LOG_ISSUE_ID, "--json"])
    if succeeded:
        return
    if "not found" not in complaint:
        # Anything but "no such issue" is Beads itself failing.
        seat.bd_or_problem(["show", LOG_ISSUE_ID, "--json"])
    description = (
        "The factory's calibration log (ADR 0035). Each comment is one decision the factory made without the "
        "owner: a triage label the router applied, or a verdict a seat gave on a pull request, with how sure "
        "it was. The owner's agree and disagree marks are comments here too. It is never closed."
    )
    seat.bd_or_problem(
        [
            "create",
            "The factory's calibration log",
            "--id",
            LOG_ISSUE_ID,
            "-t",
            "chore",
            "-s",
            "deferred",
            "-l",
            "factory",
            "-d",
            description,
            "--silent",
        ]
    )


def add_entry(entry: dict[str, object], sentence: str) -> None:
    """Write one decision to the log. `sentence` says it in words, for a person."""
    make_sure_the_log_exists()
    versioned_entry: dict[str, object] = {"version": ENTRY_VERSION}
    versioned_entry.update(entry)  # an entry that carries its own `version` keeps it
    text = ENTRY_PREFIX + json.dumps(versioned_entry) + "\n" + sentence + "\n"
    # The comment is added from a file, so no quoting can change the text.
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as comment_file:
        comment_file.write(text)
    try:
        seat.bd_or_problem(["comments", "add", LOG_ISSUE_ID, "-f", comment_file.name])
    finally:
        Path(comment_file.name).unlink(missing_ok=True)


def add_event(event: str, sentence: str, run: str, **details: object) -> None:
    """Write one thing that happened to a run or a session. It is not a decision.

    An event entry has `kind` "event", so `tools/factory/factory_calibration.py` never counts it and a decision's
    number cannot move. `run` is the time the run started, or "" for a pass made by hand with `tick`.
    Details are ids, times and reasons only: the log is public.
    """
    entry: dict[str, object] = {"kind": "event", "event": event, "run": run, "at": seat.now_in_utc()}
    entry.update(details)
    add_entry(entry, sentence)


def read_entries() -> list[dict[str, object]]:
    """Every entry in the log, oldest first. A comment that is not an entry is skipped."""
    exists, _output, complaint = seat.run_bd(["show", LOG_ISSUE_ID, "--json"])
    if not exists and "not found" in complaint:
        return []  # nothing has been written to the log yet
    output = seat.bd_or_problem(["comments", LOG_ISSUE_ID, "--json"])
    texts: list[str] = []
    for comment in json.loads(output):
        texts.append(str(comment.get("text") or ""))
    return entries_from(texts)


def entries_from(comment_texts: list[str]) -> list[dict[str, object]]:
    """The entries in the log's comments, oldest first. A comment that is not an entry is skipped.

    Split from `read_entries` so a view that has read the log's comments with other issues' (see
    `factory_snapshot`) does not read them again.
    """
    entries: list[dict[str, object]] = []
    for text in comment_texts:
        first_line = text.splitlines()[0] if text else ""
        if not first_line.startswith(ENTRY_PREFIX):
            continue
        try:
            entry = json.loads(first_line[len(ENTRY_PREFIX) :])
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict):
            entries.append(upgrade_entry(entry))
    return entries


def upgrade_entry(entry: dict[str, object]) -> dict[str, object]:
    """An entry in the current shape. An older one is upgraded in memory only (ADR 0028)."""
    upgraded = dict(entry)
    if upgraded.get("version") == 1 and upgraded.get("kind") in KINDS_THAT_NAME_A_MODEL:
        upgraded["model"] = ""
        upgraded["version"] = MODEL_ENTRY_VERSION
    if upgraded.get("version") == MODEL_ENTRY_VERSION and upgraded.get("kind") == "triage":
        upgraded["labels_before"] = None
        upgraded["confidence_needed"] = THRESHOLD_BEFORE_VERSION_3
        upgraded["version"] = TRIAGE_ENTRY_VERSION
    if upgraded.get("version") == 1 and upgraded.get("kind") == "event" and upgraded.get("event") == "run_started":
        upgraded["settings"] = None
        upgraded["version"] = RUN_STARTED_ENTRY_VERSION
    if upgraded.get("version") == MODEL_ENTRY_VERSION and upgraded.get("kind") == "verdict":
        upgraded["asks_for_changes"] = upgraded.get("verdict") == "no"
        upgraded["owner_decision"] = ""
        upgraded["version"] = VERDICT_ENTRY_VERSION
    return upgraded


def push_beads() -> str:
    """Back up the Beads database after something was written to it. Returns a warning, or "" when it worked."""
    pushed, _output, complaint = seat.run_bd(["dolt", "push"])
    if pushed:
        return ""
    reason = complaint or "no reason given"
    return (
        f"Warning: what was asked is done, but the Beads database could not be pushed ({reason}). "
        "It is not backed up yet: run `bd dolt push`."
    )
