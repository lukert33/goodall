"""Tests that the design library's index, copy and pictures agree (goodall-d4kp).

The library (docs/surfaces/design-library/) is retaken by scripts/design_library/build.py, which needs
Chrome and Node, so these tests do not run it. They check what a person reviewing the library relies on: every
picture is listed in the index with how to reach it, every screen's words are in copy.md, nothing points at a
missing picture, and the made-up Mac's paths do not name this one.
"""

import re
from pathlib import Path

LIBRARY = Path(__file__).parents[2] / "docs" / "surfaces" / "design-library"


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
    for file_name in ("index.md", "copy.md"):
        text = (LIBRARY / file_name).read_text()
        assert "/var/folders" not in text
        assert not re.search(r"/Users/(?!example)", text), file_name
