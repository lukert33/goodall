"""Holds the table in docs/capture/source-applications.md ("What is built for each app family") to the code.

The table is the one place that says which features exist for each app
family, across every seat (goodall-bn2). A test cannot know whether a cell is
true, so it checks what it can: the columns are the app families the code
has, each cell is one of the three allowed forms, the seat is real, the
files named exist, and a family's timeline module exists exactly when its
timeline row says built (the one row the code can answer by itself).
"""

import re
from pathlib import Path

from goodall.capture.agent_session_copies import APP_FAMILIES

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
DOCUMENT = REPOSITORY_ROOT / "docs" / "capture" / "source-applications.md"
SEAT_KEYS = {path.stem for path in (REPOSITORY_ROOT / "docs" / "seats").glob("*.md")}
CELL_FORM = re.compile(r"built|not built \(`[a-z0-9.-]+`\)|not applicable")


def read_table() -> tuple[list[str], list[list[str]]]:
    """Return the header cells and the rows of the table under "What is built for each app family"."""
    lines = DOCUMENT.read_text().splitlines()
    start = lines.index("## What is built for each app family")
    table_lines: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith("|"):
            table_lines.append(line)
        elif table_lines:
            break
    rows = []
    for line in table_lines:
        rows.append([cell.strip() for cell in line.strip().strip("|").split(" | ")])
    return rows[0], rows[2:]


def test_the_table_has_a_column_for_every_app_family_in_the_code() -> None:
    header, _rows = read_table()
    family_columns = header[2:-1]
    assert family_columns == [family.name for family in APP_FAMILIES]


def test_every_cell_says_built_not_built_with_an_issue_or_not_applicable() -> None:
    header, rows = read_table()
    for row in rows:
        assert len(row) == len(header), row[0]
        for cell in row[2:-1]:
            assert CELL_FORM.fullmatch(cell), f"{row[0]}: {cell!r}"


def test_every_row_names_a_real_seat_and_files_that_exist() -> None:
    _header, rows = read_table()
    for row in rows:
        assert row[1] in SEAT_KEYS, f"{row[0]}: no seat {row[1]!r}"
        paths = re.findall(r"`([^`]+)`", row[-1])
        assert paths, f"{row[0]}: names no file"
        for path in paths:
            assert (REPOSITORY_ROOT / path).is_file(), f"{row[0]}: {path} is missing"


def test_a_family_has_a_timeline_module_exactly_when_its_timeline_row_says_built() -> None:
    header, rows = read_table()
    timeline_row = next(row for row in rows if row[0] == "Entries in the timeline")
    for family, cell in zip(header[2:-1], timeline_row[2:-1], strict=True):
        module = REPOSITORY_ROOT / "src" / "goodall" / "attribution" / f"timeline_{family.lower()}.py"
        assert module.is_file() == (cell == "built"), family
