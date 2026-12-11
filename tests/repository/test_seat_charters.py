"""Tests for the seat charters in `docs/seats/` (ADR 0032).

A charter is what the owner has written about one seat. The command that
wakes a seat reads these files, and so does every agent that takes one, so
their shape is checked here: which seats exist, the headings each charter
has, and that a directory a charter claims is real and claimed by one seat
only.

A charter names directories, never single files, so that an area can deepen
without its charter changing. Under `src/goodall/`, `tests/` and `docs/`,
every directory is claimed by one seat or named here as shared (ADR 0033),
so a new one cannot arrive without a person deciding whose it is. Anywhere
else, a directory no charter claims is allowed.
"""

import re
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
CHARTERS_DIRECTORY = REPOSITORY_ROOT / "docs" / "seats"

SEAT_KEYS = [
    "analysis",
    "attribution-and-export",
    "capture",
    "factory",
    "foundations",
    "outreach",
    "setup-and-surfaces",
]

# The folders whose directories are divided among the seats (ADR 0033).
DIVIDED_FOLDERS = ["src/goodall", "tests", "docs"]

# Directories under those folders that no seat owns. Adding one here is a
# decision for the owner: the other choice is to give it to a seat.
SHARED_DIRECTORIES = {
    # Fixtures are used by the tests of more than one seat.
    "tests/fixtures/",
    # Any seat writes up research and open questions for its own area (ADR 0032).
    "docs/research/",
    "docs/open-questions/",
    # Only the owner edits the strategy briefs (AGENTS.md, "Where guidance lives").
    "docs/strategy-briefs/",
}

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


def test_every_directory_of_code_tests_and_docs_is_claimed_by_a_seat_or_named_as_shared() -> None:
    """A new directory is an invitation to pick a seat for it, and this is where the invitation is delivered."""
    claimed: set[str] = set()
    for seat_key in SEAT_KEYS:
        claimed.update(directories_claimed_by(seat_key))

    unowned = []
    for folder in DIVIDED_FOLDERS:
        for entry in sorted((REPOSITORY_ROOT / folder).iterdir()):
            directory = f"{folder}/{entry.name}/"
            if entry.is_dir() and entry.name != "__pycache__" and directory not in claimed | SHARED_DIRECTORIES:
                unowned.append(directory)

    assert unowned == []


def test_a_shared_directory_exists_and_is_claimed_by_no_seat() -> None:
    for directory in sorted(SHARED_DIRECTORIES):
        assert (REPOSITORY_ROOT / directory).is_dir(), f"{directory} is named as shared but is not there"
        for seat_key in SEAT_KEYS:
            assert directory not in directories_claimed_by(seat_key)
