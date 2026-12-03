"""Tests for the seat charters in `docs/seats/` (ADR 0032).

A charter is what the owner has written about one seat. The command that
wakes a seat reads these files, and so does every agent that takes one, so
their shape is checked here: which seats exist, the headings each charter
has, and that a directory a charter claims is real and claimed by one seat
only.

A charter names directories, never single files, so that an area can deepen
without its charter changing. A directory no charter claims is allowed: it
is an invitation to pick a seat for it, which a person decides.
"""

import re
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
CHARTERS_DIRECTORY = REPOSITORY_ROOT / "docs" / "seats"

SEAT_KEYS = ["analysis", "capture", "foundations", "setup-and-surfaces"]

CHARTER_HEADINGS = [
    "## Area",
    "## Standing duties",
    "## Invariants it guards",
    "## Privacy duty",
    "## Leaves to others",
    "## Read first",
]

# The one bullet under "Area" that says which directories a seat owns. It may
# run over several lines, and ends at the next bullet.
DIRECTORIES_BULLET = re.compile(r"^- \*\*Directories\*\*:(.*?)(?=^- \*\*|\Z)", re.MULTILINE | re.DOTALL)
DIRECTORY_NAME = re.compile(r"`([^`]+/)`")


def charter_text(seat_key: str) -> str:
    return (CHARTERS_DIRECTORY / f"{seat_key}.md").read_text()


def directories_claimed_by(seat_key: str) -> set[str]:
    bullets = DIRECTORIES_BULLET.findall(charter_text(seat_key))
    assert len(bullets) == 1, "a charter has one Directories bullet, even when it says none yet"
    return set(DIRECTORY_NAME.findall(bullets[0]))


def test_there_is_one_charter_for_each_seat_and_nothing_else() -> None:
    charter_files = sorted(path.name for path in CHARTERS_DIRECTORY.iterdir())

    assert charter_files == [f"{seat_key}.md" for seat_key in SEAT_KEYS]


@pytest.mark.parametrize("seat_key", SEAT_KEYS)
def test_a_charter_has_the_six_headings_in_order(seat_key: str) -> None:
    headings = [line for line in charter_text(seat_key).splitlines() if line.startswith("## ")]

    assert headings == CHARTER_HEADINGS


@pytest.mark.parametrize("seat_key", SEAT_KEYS)
def test_a_charter_is_titled_with_its_seats_key(seat_key: str) -> None:
    """The key is fixed; the name a seat chooses for itself lives elsewhere."""
    first_line = charter_text(seat_key).splitlines()[0]

    assert first_line == f"# The {seat_key} seat"


@pytest.mark.parametrize("seat_key", SEAT_KEYS)
def test_every_directory_a_charter_claims_exists(seat_key: str) -> None:
    missing = sorted(
        directory for directory in directories_claimed_by(seat_key) if not (REPOSITORY_ROOT / directory).is_dir()
    )

    assert missing == []


def test_no_directory_is_claimed_by_two_seats() -> None:
    seats_by_directory: dict[str, list[str]] = {}
    for seat_key in SEAT_KEYS:
        for directory in directories_claimed_by(seat_key):
            seats_by_directory.setdefault(directory, []).append(seat_key)

    shared = {directory: seats for directory, seats in seats_by_directory.items() if len(seats) > 1}
    assert shared == {}


def test_a_charter_names_no_single_module() -> None:
    """Listing files is what the charters are meant to grow out of."""
    for seat_key in SEAT_KEYS:
        assert re.findall(r"`[a-z_]+\.py`", charter_text(seat_key)) == []
