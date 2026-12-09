"""The menu bar icon CI job lives in its own workflow and runs only when its paths change.

The job needs a macOS runner, which GitHub sometimes cannot supply; run on every
pull request it showed failed checks on changes that never touched the icon
(goodall-lt02). Main has no required checks, so a check that does not run
blocks nothing.
"""

from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOWS = REPOSITORY_ROOT / ".github" / "workflows"
GATES = WORKFLOWS / "quality-gates.yml"
MENU_BAR = WORKFLOWS / "menu-bar-icon.yml"

PATHS_THAT_MATTER = [
    "menu-bar-icon/**",
    "src/goodall/surfaces/**",
    "tests/surfaces/test_menu_bar_icon*.py",
    "tests/surfaces/test_setup_page_script.py",
    ".github/workflows/menu-bar-icon.yml",
]


def test_gates_workflow_no_longer_holds_the_menu_bar_icon_job() -> None:
    assert "macos-15" not in GATES.read_text()
    assert "  menu-bar-icon:" not in GATES.read_text()


def test_menu_bar_icon_workflow_runs_on_pull_requests_and_main_only_for_its_paths() -> None:
    text = MENU_BAR.read_text()
    assert "  menu-bar-icon:" in text
    assert "macos-15" in text
    # Both triggers carry the filter, so each path appears twice.
    for path in PATHS_THAT_MATTER:
        assert text.count(f'"{path}"') == 2, path
