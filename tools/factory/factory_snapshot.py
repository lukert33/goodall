"""One read of Beads for everything the factory's views draw (goodall-g6t.1).

Why this exists. Every `bd` call takes Beads' embedded database lock, and each used to be a
separate process that opened the database again. One redraw of `watch` made about 58 of them,
growing with the number of seats, queued issues and log entries, and the owner waited tens of
seconds for a screen that also slowed the factory's own loop and the seats.

Who calls it. `factory_runner.status`, `factory_watch.gather`, `factory_owner.gather` and
`factory_history.make_current_page` each take a snapshot when they are not handed one, and the
views hand theirs on, so one redraw or page asks Beads exactly three times:

1. `bd list --all`: every issue, with its labels, metadata, assignee and external reference.
2. `bd ready`: the issues that are ready, in the order Beads ranks them.
3. `bd show` of the log's issue and of the seats whose notes a view can read, with
   `--include-comments`: the log and those handoff notes, in one call.

Design decisions a reader would otherwise have to reverse-engineer:

- A snapshot is read-only and made once, so everything a view shows is from one moment, and the
  numbers of calls cannot grow with the data. It is never kept between redraws.
- `bd show` leaves out an id that does not exist and still succeeds (it fails with "not found" only
  when none exists, which is read as no seats and no log), so a seat whose issue has not
  been made yet is simply absent here: it reads as free, with no notes. Making the issue is the job
  of the commands that change things (`seat.read_seat`), not of a view.
- The queue of a seat is cut from the one list of ready issues. It must stay the same as what
  `bd ready --assignee <seat> --label <label>` gives, which is why `factory_runner.queue_from`
  is the only code that does it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import factory_log
import seat


@dataclass
class Snapshot:
    issues: dict[str, dict[str, object]] = field(default_factory=dict)
    ready: list[dict[str, object]] = field(default_factory=list)
    seat_comments: dict[str, list[str]] = field(default_factory=dict)
    log_entries: list[dict[str, object]] = field(default_factory=list)

    def issue(self, issue_id: str) -> dict[str, object] | None:
        return self.issues.get(issue_id)

    def seat_issue(self, seat_key: str) -> dict[str, object] | None:
        return self.issues.get(seat.issue_id_for(seat_key))

    def comments_on_seat(self, seat_key: str) -> list[str]:
        return self.seat_comments.get(seat_key, [])


def seat_notes_may_be_read(seat_issue: dict[str, object] | None) -> bool:
    """Whether a view can need a seat's comments: it has some, and no session is running or holding it.

    The views read a seat's comments only to see whether its last session ended with no handoff note
    (`factory_runner.waits_for_the_owner_to_look`), which they ask only of a seat with no session of the
    factory's in flight and none holding it. Keep this in step with `factory_runner.status`.
    """
    if seat_issue is None or not seat_issue.get("comment_count"):
        return False
    metadata = seat_issue.get("metadata") or {}
    assert isinstance(metadata, dict)
    return not metadata.get("factory_session") and not metadata.get("held_session")


def take() -> Snapshot:
    """Read everything the views need, in three calls to Beads. Raises a problem when Beads cannot answer."""
    snapshot = Snapshot()
    for issue in json.loads(seat.bd_or_problem(["list", "--all", "--json", "--limit", "0"])):
        snapshot.issues[str(issue.get("id"))] = issue
    snapshot.ready = json.loads(seat.bd_or_problem(["ready", "--json", "--limit", "0"]))

    # `bd show` costs about a third of a second for each id, and comments are what make a seat's issue
    # big, so ask only for the seats whose notes a view can read (see `seat_notes_may_be_read`).
    ids = [factory_log.LOG_ISSUE_ID]
    for seat_key in seat.SEAT_KEYS:
        if seat_notes_may_be_read(snapshot.seat_issue(seat_key)):
            ids.append(seat.issue_id_for(seat_key))
    succeeded, output, complaint = seat.run_bd(["show", *ids, "--include-comments", "--json"])
    if not succeeded and "not found" not in complaint:
        raise seat.SeatProblem(
            f"Beads could not answer (`bd show`): {complaint or 'no reason given'}\n"
            "Run `bd doctor` to see what is wrong with the Beads database, fix that, and run this again."
        )
    # When none of the ids exists `bd show` fails with "not found", which here means no seats and no log yet.
    shown = json.loads(output) if succeeded else []
    for issue in shown:
        comments = [str(comment.get("text") or "") for comment in issue.get("comments") or []]
        if issue.get("id") == factory_log.LOG_ISSUE_ID:
            snapshot.log_entries = factory_log.entries_from(comments)
            continue
        for seat_key in seat.SEAT_KEYS:
            if issue.get("id") == seat.issue_id_for(seat_key):
                snapshot.seat_comments[seat_key] = comments
    return snapshot
