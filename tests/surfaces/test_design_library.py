"""Tests that the design library's index, copy and pictures agree (goodall-d4kp).

The library (docs/surfaces/design-library/) is retaken by scripts/design_library/build.py, which needs
Chrome and Node, so these tests do not run it. They check what a person reviewing the library relies on: every
picture is listed in the index with how to reach it, every screen's words are in copy.md, nothing points at a
missing picture, every screen has its canvas file, the library was rebuilt after the last change to a page, and the
made-up Mac's paths do not name this one.
"""

import hashlib
import json
import re
from pathlib import Path

REPOSITORY = Path(__file__).parents[2]
LIBRARY = REPOSITORY / "docs" / "surfaces" / "design-library"


def pictures_on_disk() -> set[str]:
    names = set()
    for picture in (LIBRARY / "images").glob("*.png"):
        names.add(picture.name)
    return names


def pictures_linked_in(file_name: str) -> list[str]:
    text = (LIBRARY / file_name).read_text()
    return re.findall(r"\(images/([^)]+\.png)\)", text)


def test_every_picture_is_listed_in_the_index_and_every_listed_picture_exists() -> None:
    listed = set(pictures_linked_in("index.md"))

    assert listed == pictures_on_disk()


def test_every_picture_has_its_words_in_the_copy_file() -> None:
    copied = set(pictures_linked_in("copy.md"))

    assert copied == pictures_on_disk()


def test_the_index_says_when_the_pictures_were_taken_and_how_to_retake_them() -> None:
    index = (LIBRARY / "index.md").read_text()

    assert re.search(r"Taken \d{4}-\d{2}-\d{2}", index)
    assert "scripts/design_library/build.py" in index


def test_the_library_names_no_real_account_or_folder() -> None:
    for file in [LIBRARY / "index.md", LIBRARY / "copy.md", *(LIBRARY / "canvas").iterdir()]:
        text = file.read_text()
        assert "/var/folders" not in text, file.name
        assert not re.search(r"/Users/(?!example)", text), file.name


def canvas_files_in(folder: str) -> set[str]:
    names = set()
    for file in (LIBRARY / folder).glob("*.dc.html"):
        names.add(file.name)
    return names


def test_every_picture_has_its_canvas_file_and_every_canvas_file_its_picture() -> None:
    expected = set()
    for picture in pictures_on_disk():
        expected.add(picture.replace(".png", ".dc.html"))
    # The canvas opens on Main.dc.html, its editor's name for the first screen.
    expected.remove("setup-wizard-1-start.dc.html")
    expected.add("Main.dc.html")

    assert canvas_files_in("canvas") == expected


def test_the_canvas_lays_out_every_screen_and_every_proposal() -> None:
    index = json.loads((LIBRARY / "canvas" / "canvas.json").read_text())

    assert set(index["boards"]) == canvas_files_in("canvas") | canvas_files_in("proposals")


def test_the_library_was_rebuilt_after_the_last_change_to_a_page() -> None:
    recorded = json.loads((LIBRARY / "sources.json").read_text())
    surfaces = REPOSITORY / "src" / "goodall" / "surfaces"
    changed = []
    for name, fingerprint in recorded.items():
        source = REPOSITORY / name
        if not source.exists() or hashlib.sha256(source.read_bytes()).hexdigest() != fingerprint:
            changed.append(name)
    for pattern in ("*.html", "*.css", "*.js"):
        for source in surfaces.glob(pattern):
            name = source.relative_to(REPOSITORY).as_posix()
            if name not in recorded:
                changed.append(name)

    assert changed == [], (
        "The design library was not rebuilt after these changed. Run `uv run python scripts/design_library/build.py` "
        "on a Mac with Chrome and commit what it writes; a screen that looks the same keeps its picture."
    )
