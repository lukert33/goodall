"""No page goodall shows puts placeholder text inside a free-text field.

The owner's rule (2026-12-14): a text box or text area starts empty. Example
words shown inside a field read as an answer already given, and vanish when
the person starts typing. A hint belongs in the field's help line instead.
This scans every page's source (HTML templates, scripts and the Python that
builds pages) for the placeholder attribute and its script forms. CSS that
styles `::placeholder` is not a placeholder and is left alone.
"""

import re
from pathlib import Path

SURFACES_FOLDER = Path(__file__).resolve().parents[2] / "src" / "goodall" / "surfaces"
PAGE_SOURCE_SUFFIXES = {".html", ".js", ".py"}
PLACEHOLDER_IN_SOURCE = re.compile(r"""placeholder\s*=|\.placeholder\s*=|setAttribute\(\s*["']placeholder""")


def test_no_surface_page_gives_a_field_placeholder_text() -> None:
    offending_lines = []
    for source_file in sorted(SURFACES_FOLDER.rglob("*")):
        if source_file.suffix not in PAGE_SOURCE_SUFFIXES:
            continue
        for line_number, line in enumerate(source_file.read_text().splitlines(), start=1):
            if PLACEHOLDER_IN_SOURCE.search(line):
                offending_lines.append(f"{source_file.name}:{line_number}")
    assert offending_lines == [], f"fields with placeholder text, which must start empty: {offending_lines}"
