"""Tests that no page types out the agent apps goodall reads (the owner's comment on the design canvas).

A sentence that names them all has to change when goodall learns to read
another one. page_agent_apps.js holds the one list, and the pages fill a
sentence in from it, inside an element marked data-filled-in.
"""

from pathlib import Path

from goodall.attribution import activity_summary

SURFACES = Path(__file__).parents[2] / "src" / "goodall" / "surfaces"
THE_ONE_LIST = "page_agent_apps.js"


def test_no_page_names_two_agent_apps_in_one_line_outside_the_one_list() -> None:
    typed_out = []
    for pattern in ("*.html", "*.js"):
        for source in SURFACES.glob(pattern):
            if source.name == THE_ONE_LIST:
                continue
            for number, line in enumerate(source.read_text().splitlines(), start=1):
                if line.strip().startswith("//"):
                    continue
                named = [name for name in activity_summary.TOOL_NAMES.values() if name in line]
                if len(named) > 1:
                    typed_out.append(f"{source.name}:{number}")

    assert typed_out == [], f"Fill the names in from {THE_ONE_LIST} instead"
