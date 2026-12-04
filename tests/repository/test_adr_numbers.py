"""Test that no two ADRs in docs/adr/ share a number.

On 2026-12-04 two pull requests each added an ADR numbered 0034, and nothing
caught it. Each pull request passed on its own; only the second one to merge
has both files after merging main, so this test fails there.
"""

from pathlib import Path

ADR_DIRECTORY = Path(__file__).resolve().parent.parent.parent / "docs" / "adr"


def find_shared_numbers(adr_directory: Path) -> dict[str, list[str]]:
    """Map each ADR number used by more than one file to those files' names."""
    files_by_number: dict[str, list[str]] = {}
    for adr_file in sorted(adr_directory.glob("[0-9]*.md")):
        number = adr_file.name.split("-")[0]
        files_by_number.setdefault(number, []).append(adr_file.name)
    shared: dict[str, list[str]] = {}
    for number, names in files_by_number.items():
        if len(names) > 1:
            shared[number] = names
    return shared


def test_no_two_adrs_share_a_number() -> None:
    shared = find_shared_numbers(ADR_DIRECTORY)
    assert shared == {}, f"These ADR numbers are used twice; renumber the later one: {shared}"


def test_the_check_finds_a_shared_number(tmp_path: Path) -> None:
    (tmp_path / "0034-first.md").write_text("a")
    (tmp_path / "0034-second.md").write_text("b")
    (tmp_path / "0035-third.md").write_text("c")
    assert find_shared_numbers(tmp_path) == {"0034": ["0034-first.md", "0034-second.md"]}
