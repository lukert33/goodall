"""Tests for bringing the owner's edits in from the design canvas, and for what is sent back to it.

scripts/design_library/canvas_files.py compares a copy of the live canvas with the version it was published
from, and prepares the next version. These tests run it the way an agent session does, against a small made-up
repository, because what it protects is the owner's work: no edit of theirs may be overwritten unseen.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = Path(__file__).parents[2] / "scripts" / "design_library" / "canvas_files.py"
LIBRARY = Path("docs/surfaces/design-library")


def screen(words: str) -> str:
    return f"<x-dc><helmet></helmet>\n<div><h1>Start</h1><p>{words}</p></div>\n</x-dc>\n"


def board(x: int, y: int) -> dict[str, object]:
    return {"x": x, "y": y, "w": 1000, "h": 500, "title": "Start", "page": "wizard"}


def write_canvas(folder: Path, screens: dict[str, str], boards: dict[str, dict[str, object]]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in screens.items():
        (folder / name).write_text(text)
    index = {"v": 3, "title": "Goodall", "boards": boards, "order": list(boards), "notes": {}}
    (folder / "canvas.json").write_text(json.dumps(index))


def git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", "-c", "user.name=Ada", "-c", "user.email=ada@example.com", *arguments],
        cwd=repository,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def commit_everything(repository: Path) -> str:
    git(repository, "add", "-A")
    git(repository, "commit", "-q", "-m", "A version of the design library")
    return git(repository, "rev-parse", "HEAD")


def run_program(repository: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PROGRAM), *arguments, "--repository", str(repository)],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A repository whose library holds two screens, committed."""
    folder = tmp_path / "repository"
    folder.mkdir()
    git(folder, "init", "-q")
    write_canvas(
        folder / LIBRARY / "canvas",
        {"Main.dc.html": screen("Share history."), "note-form.dc.html": screen("Add a note.")},
        {"Main.dc.html": board(0, 0), "note-form.dc.html": board(1080, 0)},
    )
    commit_everything(folder)
    return folder


@pytest.fixture
def live(repository: Path, tmp_path: Path) -> Path:
    """The live canvas, as it is right after being published from the repository's first commit."""
    folder = tmp_path / "live"
    empty = tmp_path / "empty"
    write_canvas(empty, {}, {})
    prepared = run_program(
        repository, "prepare", "--live", str(empty), "--baseline", str(empty), "--output", str(folder),
        "--commit", "HEAD",
    )  # fmt: skip
    assert prepared.returncode == 0, prepared.stderr
    return folder


def published_index(folder: Path) -> dict[str, dict[str, dict[str, object]]]:
    index: dict[str, dict[str, dict[str, object]]] = json.loads((folder / "canvas.json").read_text())
    return index


def test_the_canvas_says_which_commit_it_was_published_from(repository: Path, live: Path) -> None:
    commit = git(repository, "rev-parse", "HEAD")

    notes = published_index(live)["notes"]

    assert any(commit[:12] in str(note["text"]) for note in notes.values())


def test_a_canvas_nobody_edited_compares_as_unchanged(repository: Path, live: Path) -> None:
    compared = run_program(repository, "compare", "--live", str(live))

    assert compared.returncode == 0, compared.stderr
    assert "No edits" in compared.stdout


def test_compare_shows_the_words_the_owner_changed_and_only_that_screen(repository: Path, live: Path) -> None:
    (live / "Main.dc.html").write_text(screen("Export your history."))

    compared = run_program(repository, "compare", "--live", str(live))

    assert "Main.dc.html" in compared.stdout
    assert "-<p>Share history." in compared.stdout
    assert "+<p>Export your history." in compared.stdout
    assert "note-form.dc.html" not in compared.stdout


def test_compare_is_with_the_version_published_not_the_latest_commit(repository: Path, live: Path) -> None:
    (repository / LIBRARY / "canvas" / "note-form.dc.html").write_text(screen("Write a note."))
    commit_everything(repository)

    compared = run_program(repository, "compare", "--live", str(live))

    assert "No edits" in compared.stdout


def test_compare_lists_new_screens_moved_screens_and_sticky_notes(repository: Path, live: Path) -> None:
    index = published_index(live)
    index["boards"]["note-form.dc.html"]["x"] = 5000
    index["boards"]["idea.dc.html"] = board(0, 900)
    index["notes"]["sticky"] = {"x": 0, "y": 0, "text": "Make this shorter"}
    (live / "canvas.json").write_text(json.dumps(index))
    (live / "idea.dc.html").write_text(screen("A new idea."))

    compared = run_program(repository, "compare", "--live", str(live)).stdout

    assert "New screen: idea.dc.html" in compared
    assert "Moved: note-form.dc.html" in compared
    assert "Make this shorter" in compared


def test_prepare_refuses_while_an_edit_has_not_been_brought_in(repository: Path, live: Path, tmp_path: Path) -> None:
    (live / "Main.dc.html").write_text(screen("Export your history."))
    output = tmp_path / "next"

    prepared = run_program(
        repository, "prepare", "--live", str(live), "--output", str(output), "--commit", "HEAD"
    )  # fmt: skip

    assert prepared.returncode == 1
    assert "Main.dc.html" in prepared.stderr
    assert "--brought-in Main.dc.html" in prepared.stderr
    assert not output.exists()


def test_prepare_refuses_when_the_owner_deleted_a_screen(repository: Path, live: Path, tmp_path: Path) -> None:
    (live / "note-form.dc.html").unlink()

    prepared = run_program(
        repository, "prepare", "--live", str(live), "--output", str(tmp_path / "next"), "--commit", "HEAD"
    )  # fmt: skip

    assert prepared.returncode == 1
    assert "note-form.dc.html" in prepared.stderr


def test_prepare_sends_only_what_changed_and_keeps_the_owners_layout_and_notes(
    repository: Path, live: Path, tmp_path: Path
) -> None:
    index = published_index(live)
    index["boards"]["Main.dc.html"]["x"] = -3000
    index["boards"]["idea.dc.html"] = board(0, 900)
    index["notes"]["sticky"] = {"x": 0, "y": 0, "text": "Make this shorter"}
    (live / "canvas.json").write_text(json.dumps(index))
    (live / "idea.dc.html").write_text(screen("A new idea."))
    (live / "Main.dc.html").write_text(screen("Export your history."))
    (repository / LIBRARY / "canvas" / "Main.dc.html").write_text(screen("Export your own history."))
    commit_everything(repository)
    output = tmp_path / "next"

    prepared = run_program(
        repository, "prepare", "--live", str(live), "--output", str(output), "--commit", "HEAD",
        "--brought-in", "Main.dc.html",
    )  # fmt: skip

    assert prepared.returncode == 0, prepared.stderr
    assert sorted(path.name for path in output.iterdir()) == ["Main.dc.html", "canvas.json"]
    assert "Export your own history." in (output / "Main.dc.html").read_text()
    after = published_index(output)
    assert after["boards"]["Main.dc.html"]["x"] == -3000
    assert "idea.dc.html" in after["boards"]
    assert after["notes"]["sticky"]["text"] == "Make this shorter"


def test_prepare_names_the_screens_goodall_no_longer_has(repository: Path, live: Path, tmp_path: Path) -> None:
    write_canvas(repository / LIBRARY / "canvas", {}, {"Main.dc.html": board(0, 0)})
    (repository / LIBRARY / "canvas" / "note-form.dc.html").unlink()
    commit_everything(repository)
    output = tmp_path / "next"

    prepared = run_program(
        repository, "prepare", "--live", str(live), "--output", str(output), "--commit", "HEAD"
    )  # fmt: skip

    assert "Remove: project/note-form.dc.html" in prepared.stdout
    assert "note-form.dc.html" not in published_index(output)["boards"]


def test_a_proposal_goes_on_the_canvas_with_the_real_screens(repository: Path, live: Path, tmp_path: Path) -> None:
    proposals = repository / LIBRARY / "proposals"
    proposals.mkdir()
    (proposals / "idea.dc.html").write_text(screen("A new idea."))
    boards = {"Main.dc.html": board(0, 0), "note-form.dc.html": board(1080, 0), "idea.dc.html": board(0, 900)}
    write_canvas(repository / LIBRARY / "canvas", {}, boards)
    commit_everything(repository)
    output = tmp_path / "next"

    run_program(repository, "prepare", "--live", str(live), "--output", str(output), "--commit", "HEAD")

    assert "A new idea." in (output / "idea.dc.html").read_text()


def test_a_canvas_that_does_not_say_where_it_came_from_needs_a_baseline(repository: Path, tmp_path: Path) -> None:
    unmarked = tmp_path / "unmarked"
    write_canvas(unmarked, {}, {})

    compared = run_program(repository, "compare", "--live", str(unmarked))

    assert compared.returncode == 1
    assert "--baseline" in compared.stderr
