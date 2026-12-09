"""The stub page for choosing which projects a backfill leaves out (goodall-1wj.7).

A stub for the 14 December backfill demo. It shows what a backfill found on
this Mac as tick boxes, one row for each repository, ticked, and one for
the sessions goodall could not place in a repository, unticked, because
`goodall backfill --dry-run` leaves those out unless asked
(goodall-1wj.3). Nothing is wired to the boxes, and the page says so first,
with the command that does the same thing today.

Who calls it: nothing in goodall yet. The demo opens the sample copy kept
at docs/surfaces/backfill-choice-page-sample.html, written from
SAMPLE_INVENTORY by `write_sample_copy`. A test fails when that copy and
this code disagree, so the copy always shows the page as it is.

Decisions a reader would otherwise reverse-engineer:

- The page is written from a list of InventoryGroup records, not from
  `goodall backfill --dry-run --json`, which has not merged yet. When it
  has, a command can build that list from its output.
- Folder names are escaped: a folder is named by the person, and its name
  must show as text, never as markup.
- The page has no script, form, button or link, and its
  Content-Security-Policy lets it load nothing, so it cannot do or send
  anything, as its warning says.
"""

import html
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from goodall.surfaces import pages

ROWS_PLACE = "<!--GOODALL_BACKFILL_ROWS-->"
UNPLACED_GROUP_NAME = "Sessions goodall could not place in a repository"
SAMPLE_COPY = Path(__file__).parents[3] / "docs" / "surfaces" / "backfill-choice-page-sample.html"


@dataclass
class InventoryGroup:
    """One row of the page: a repository, or (folder None) the sessions placed in none."""

    folder: str | None
    sessions: int
    first_day: date
    last_day: date


# Made-up values, as the docs' examples are: the sample copy is public.
SAMPLE_INVENTORY = [
    InventoryGroup(folder="/Users/example/code/garden-planner", sessions=12,
                   first_day=date(2026, 11, 23), last_day=date(2026, 12, 7)),
    InventoryGroup(folder="/Users/example/code/tide-tables", sessions=4,
                   first_day=date(2026, 12, 1), last_day=date(2026, 12, 4)),
    InventoryGroup(folder="/Users/example/notes/reading-list", sessions=1,
                   first_day=date(2026, 12, 6), last_day=date(2026, 12, 6)),
    InventoryGroup(folder=None, sessions=3, first_day=date(2026, 11, 30), last_day=date(2026, 12, 2)),
]  # fmt: skip


def day_for_people(day: date) -> str:
    """A day as "4 Dec 2026", written out by hand so it reads the same whatever the Mac's language."""
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{day.day} {month_names[day.month - 1]} {day.year}"


def what_was_found(group: InventoryGroup) -> str:
    """The count of sessions and the days they span, as "12 sessions, 23 Nov 2026 to 7 Dec 2026"."""
    if group.sessions == 1:
        sessions = "1 session"
    else:
        sessions = f"{group.sessions} sessions"
    if group.first_day == group.last_day:
        return f"{sessions}, {day_for_people(group.first_day)}"
    return f"{sessions}, {day_for_people(group.first_day)} to {day_for_people(group.last_day)}"


def row_for(group: InventoryGroup, row_number: int) -> str:
    """One tick box, named for a screen reader by its folder and what was found there."""
    if group.folder is None:
        name = f'<span class="group">{UNPLACED_GROUP_NAME}</span>'
        ticked = ""
    else:
        name = f'<span class="folder">{html.escape(group.folder)}</span>'
        ticked = " checked"
    box_id = f"group-{row_number}"
    return (
        f'      <li><label for="{box_id}"><input type="checkbox" id="{box_id}"{ticked}>'
        f"<span>{name} "
        f'<span class="found">{html.escape(what_was_found(group))}</span></span></label></li>'
    )


def page_for(inventory: list[InventoryGroup]) -> str:
    """The whole page for `inventory`, in its order."""
    rows = []
    for row_number, group in enumerate(inventory, start=1):
        rows.append(row_for(group, row_number))
    return pages.filled_page("backfill_choice_page.html", {ROWS_PLACE: "\n".join(rows)})


def write_sample_copy() -> Path:
    """Write the sample copy the demo opens, from SAMPLE_INVENTORY, and return where it is."""
    SAMPLE_COPY.write_text(page_for(SAMPLE_INVENTORY))
    return SAMPLE_COPY
