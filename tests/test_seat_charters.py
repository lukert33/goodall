"""Tests for the seat charters in `docs/seats/` (ADR 0032).

A charter is what the owner has written about one seat. The command that
wakes a seat reads these files, and so does every agent that takes one, so
their shape is checked here: which seats exist, the headings each charter
has, and that a module a charter names is real and named by one seat only.

A module that no charter names is allowed. Work that began before seats did
must not fail because of them, and a new module finds its seat when its
pull request is reviewed.
"""

import re
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
CHARTERS_DIRECTORY = REPOSITORY_ROOT / "docs" / "seats"
PACKAGE_DIRECTORY = REPOSITORY_ROOT / "src" / "goodall"

SEAT_KEYS = ["analysis", "capture", "foundations", "setup-and-surfaces"]

CHARTER_HEADINGS = [
    "## Area",
    "## Standing duties",
    "## Invariants it guards",
    "## Privacy duty",
    "## Leaves to others",
    "## Read first",
]

# A module as a charter writes it: `hook.py`, in backticks.
MODULE_NAME = re.compile(r"`([a-z_]+\.py)`")


def charter_text(seat_key: str) -> str:
    return (CHARTERS_DIRECTORY / f"{seat_key}.md").read_text()


def modules_named_in(seat_key: str) -> set[str]:
    return set(MODULE_NAME.findall(charter_text(seat_key)))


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
def test_every_module_a_charter_names_exists(seat_key: str) -> None:
    named_modules = modules_named_in(seat_key)
    assert named_modules, "a charter names the modules in its area"

    missing = sorted(module for module in named_modules if not (PACKAGE_DIRECTORY / module).is_file())
    assert missing == []


def test_no_module_is_named_by_two_seats() -> None:
    seats_by_module: dict[str, list[str]] = {}
    for seat_key in SEAT_KEYS:
        for module in modules_named_in(seat_key):
            seats_by_module.setdefault(module, []).append(seat_key)

    shared = {module: seats for module, seats in seats_by_module.items() if len(seats) > 1}
    assert shared == {}
