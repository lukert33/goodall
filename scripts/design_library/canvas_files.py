# ruff: noqa: TID251
# TID251: this script runs outside goodall and reads earlier commits with git, which the runner is not for.
"""Keep the owner's design canvas and goodall's real pages in step (goodall-8m1e).

    python3 scripts/design_library/canvas_files.py compare --live <folder>
    python3 scripts/design_library/canvas_files.py prepare --live <folder> --output <folder> [--brought-in <file>]

The canvas is a Claude Design artifact: one `.dc.html` file per screen, and `canvas.json`, which lays them out and
holds the sticky notes. docs/surfaces/design-library/canvas/ holds the generated files, so git has their history.
docs/surfaces/design-library/README.md says how a round of edits goes.

What it is for. `compare` lists what the owner changed on the canvas since it was published. `prepare` writes the
files to publish next. `--live` is a folder holding the live canvas's `project/` files: only an agent session can
read or publish a Claude artifact, so it downloads them first and sends what `prepare` wrote afterwards.

Who calls it: an agent session, for both commands. build.py uses the functions that write one screen's file and
the layout.

Decisions a reader would otherwise reverse-engineer:

- A sticky note on the canvas says which commit it was published from. `compare` reads that commit from git, so
  a later change to a page is never mistaken for an edit of the owner's.
- `prepare` takes the files from a commit, not from the working folder, so the note can be trusted. The default is
  origin/main: the canvas shows what is merged.
- `prepare` refuses while a screen holds an edit nobody has said is brought in. Overwriting the owner's words is the
  one mistake this must not make.
- The owner's own screens, sticky notes and moves are kept. A screen they moved stays where they put it.
"""

import argparse
import difflib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

LIBRARY = "docs/surfaces/design-library"
LAYOUT_FILE = "canvas.json"
PUBLISHED_FROM_NOTE = "goodall-published-from"
FIRST_SCREEN = "setup-wizard-1-start"
SCREEN_WIDTH = 1000
MENU_WIDTH = 360
SPACE_BELOW = 120
SPACE_BESIDE = 80

# When the canvas was first made. Its editor wants the moment in every layout file; a fixed one keeps rebuilds equal.
CANVAS_MADE_AT = "2026-12-15T09:03:49Z"

# The canvas's pages: each has an id, a name, and which screens it holds, by the start of their names.
PAGES = [
    ("wizard", "1. Export wizard", ["setup-wizard-", "export-summary-page"]),
    ("setup", "2. New record and settings", ["setup-new-", "setup-settings-"]),
    ("notes", "3. Notes and mistakes", ["note-form-", "mistake-form-"]),
    (
        "activity",
        "4. Activity, work blocks, teardown",
        ["activity-", "work-blocks-", "teardown-", "backfill-", "insights-approval-"],
    ),
    ("menu", "5. Menu bar", ["menu-bar-", "update-page"]),
    ("parts", "6. Parts to reuse", ["parts-"]),
]
PROPOSALS_PAGE = ("proposals", "7. Proposals")


class CannotGoOn(Exception):
    """Something the person running this has to settle first. The message says what to do."""


# ---------------------------------------------------------------------------------------------------------
# Writing the files (build.py)
# ---------------------------------------------------------------------------------------------------------


def canvas_file_name(shot_name: str) -> str:
    """A screen's file. The canvas's editor opens on `Main.dc.html`, so the first screen has that name."""
    if shot_name == FIRST_SCREEN:
        return "Main.dc.html"
    return f"{shot_name}.dc.html"


def screen_width(shot_name: str) -> int:
    return MENU_WIDTH if shot_name.startswith("menu-bar-") else SCREEN_WIDTH


def screen_file_text(title: str, width: int, height: int, style: str, markup: str) -> str:
    """One screen as the canvas's editor wants it. `markup` is the page as canvas_screen.js left it, inside one
    element that stands in for the page's body, so the style rules for `body` are pointed at that element."""
    style = re.sub(r"(^|[\s,}])body(?=\s*[{,])", r"\1.gd-root", style)
    style = re.sub(r"\n\s*\n+", "\n", style).strip()
    title = title.replace("&", "&amp;")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
<style>
body{{margin:0}}
{style}
</style>
</helmet>
<div class="gd-root" style="width: {width}px; min-height: {height}px">
{markup}
</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{{"$preview":{{"width":{width},"height":{height}}}}}'>
class Component extends DCLogic {{
renderVals() {{
return {{}};
}}
}}
</script>
</body>
</html>
"""


def size_in(screen_text: str) -> tuple[int, int]:
    """The width and height a screen's file says it needs."""
    found = re.search(r'"\$preview":\s*\{\s*"width":\s*(\d+),\s*"height":\s*(\d+)', screen_text)
    if found is None:
        raise CannotGoOn('A canvas file does not say its size. Add "$preview" to its data-props, as the others have.')
    return int(found.group(1)), int(found.group(2))


def title_in(screen_text: str) -> str:
    found = re.search(r"<title>(.*?)</title>", screen_text)
    return found.group(1).replace("&amp;", "&") if found else ""


def column_of(shot_name: str) -> str:
    """Which column a screen stands in. The wizard's screens share one for each step, so a step's states stand under
    one another; every other screen has its own."""
    step = re.match(r"setup-wizard-\d", shot_name)
    return step.group(0) if step else shot_name


def layout(shot_names: list[str], canvas_folder: Path, proposals_folder: Path) -> dict[str, Any]:
    """The layout file: every screen on its page, left to right in the order a person meets them, then proposals."""
    groups: list[tuple[str, list[tuple[str, Path]]]] = []
    for page_id, _, starts in PAGES:
        on_page = []
        for name in shot_names:
            if name.startswith(tuple(starts)):
                on_page.append((column_of(name), canvas_folder / canvas_file_name(name)))
        groups.append((page_id, on_page))
    proposals = [(file.name, file) for file in sorted(proposals_folder.glob("*.dc.html"))]
    pages = [{"id": page_id, "name": page_name} for page_id, page_name, _ in PAGES]
    if proposals:
        groups.append((PROPOSALS_PAGE[0], proposals))
        pages.append({"id": PROPOSALS_PAGE[0], "name": PROPOSALS_PAGE[1]})

    boards: dict[str, dict[str, Any]] = {}
    for page_id, on_page in groups:
        x, y, column, column_width = 0, 0, "", 0
        for this_column, file in on_page:
            text = file.read_text()
            width, height = size_in(text)
            if column not in ("", this_column):
                x += column_width + SPACE_BESIDE
                y, column_width = 0, 0
            column = this_column
            column_width = max(column_width, width)
            boards[file.name] = {"x": x, "y": y, "w": width, "h": height, "title": title_in(text), "page": page_id}
            y += height + SPACE_BELOW
    return {
        "v": 3,
        "createdOnFiles": {"v": 1, "at": CANVAS_MADE_AT},
        "title": "Goodall copy deck",
        "launch": {"view": "canvas", "page": PAGES[0][0]},
        "pages": pages,
        "boards": boards,
        "order": list(boards),
        "notes": {},
        "designSystems": [],
    }


# ---------------------------------------------------------------------------------------------------------
# Reading versions of the canvas
# ---------------------------------------------------------------------------------------------------------


def git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(["git", *arguments], cwd=repository, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise CannotGoOn(f"git {' '.join(arguments)} failed: {completed.stderr.strip()}\nRun `git fetch origin`.")
    return completed.stdout


def files_at_commit(repository: Path, commit: str) -> dict[str, str]:
    """The canvas's files as a commit holds them: the real screens, the proposals and the layout."""
    folders = [f"{LIBRARY}/canvas", f"{LIBRARY}/proposals"]
    files = {}
    for path in git(repository, "ls-tree", "-r", "--name-only", commit, "--", *folders).splitlines():
        if path.endswith((".dc.html", f"/{LAYOUT_FILE}")):
            files[Path(path).name] = git(repository, "show", f"{commit}:{path}")
    if LAYOUT_FILE not in files:
        raise CannotGoOn(f"Commit {commit} holds no canvas. Name one that does, or use --baseline <folder>.")
    return files


def files_in_folder(folder: Path) -> dict[str, str]:
    files = {}
    for path in sorted(folder.iterdir()):
        if path.name.endswith(".dc.html") or path.name == LAYOUT_FILE:
            files[path.name] = path.read_text()
    if LAYOUT_FILE not in files:
        raise CannotGoOn(f"{folder} holds no {LAYOUT_FILE}. Save every file of the canvas's project/ folder there.")
    return files


def published_version(live: dict[str, str], baseline: Path | None, repository: Path) -> dict[str, str]:
    """The canvas as it was last published: the version the owner's edits are measured from."""
    if baseline is not None:
        return files_in_folder(baseline)
    note = json.loads(live[LAYOUT_FILE]).get("notes", {}).get(PUBLISHED_FROM_NOTE, {})
    found = re.search(r"commit ([0-9a-f]{7,40})", str(note.get("text", "")))
    if found is None:
        raise CannotGoOn(
            "The canvas does not say which commit it was published from. Give the files it was published with: "
            "--baseline <folder>."
        )
    return files_at_commit(repository, found.group(1))


def screens(files: dict[str, str]) -> set[str]:
    return set(files) - {LAYOUT_FILE}


def edited_screens(live: dict[str, str], published: dict[str, str]) -> list[str]:
    """The published screens the owner changed or deleted."""
    edited = []
    for name in sorted(screens(published)):
        if live.get(name) != published[name]:
            edited.append(name)
    return edited


# ---------------------------------------------------------------------------------------------------------
# compare
# ---------------------------------------------------------------------------------------------------------


def in_pieces(screen_text: str) -> list[str]:
    """A screen cut before each tag, so a changed word shows as one short line."""
    pieces = []
    for piece in re.split(r"(?=<)", screen_text):
        if piece.strip():
            pieces.append(piece.strip())
    return pieces


def compare(live: dict[str, str], published: dict[str, str]) -> str:
    lines = []
    for name in edited_screens(live, published):
        if name not in live:
            lines += [f"Deleted: {name}", ""]
            continue
        lines.append(f"Edited: {name} ({title_in(published[name])})")
        difference = difflib.unified_diff(in_pieces(published[name]), in_pieces(live[name]), lineterm="", n=1)
        lines += [*list(difference)[2:], ""]
    for name in sorted(screens(live) - screens(published)):
        lines += [f"New screen: {name} ({title_in(live[name])})", ""]

    live_layout = json.loads(live[LAYOUT_FILE])
    published_layout = json.loads(published[LAYOUT_FILE])
    for name, board in live_layout["boards"].items():
        before = published_layout["boards"].get(name)
        if before is not None and (board["x"], board["y"]) != (before["x"], before["y"]):
            lines.append(f"Moved: {name}")
    for note_id, note in live_layout.get("notes", {}).items():
        if note_id != PUBLISHED_FROM_NOTE and note != published_layout.get("notes", {}).get(note_id):
            lines.append(f"Note: {note.get('text', '(a drawing)')}")
    if not lines:
        return "No edits since the canvas was published."
    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------------------------------------
# prepare
# ---------------------------------------------------------------------------------------------------------


def next_layout(
    live: dict[str, Any], published: dict[str, Any], new: dict[str, Any], removed: list[str], commit: str
) -> dict[str, Any]:
    """The live layout with the new version's screens put in, and everything the owner did to it kept."""
    merged = {**new, **live}
    boards = dict(live["boards"])
    for name in removed:
        boards.pop(name, None)
    for name, board in new["boards"].items():
        mine = {**boards.get(name, {}), **board}
        before = published["boards"].get(name)
        if name in boards and before is not None:
            for side in ("x", "y"):
                if boards[name][side] != before[side]:
                    mine[side] = boards[name][side]
        boards[name] = mine
    merged["boards"] = boards
    order = [name for name in live["order"] if name in boards]
    merged["order"] = order + [name for name in boards if name not in order]
    page_ids = {page["id"] for page in live.get("pages", [])}
    merged["pages"] = live.get("pages", []) + [page for page in new.get("pages", []) if page["id"] not in page_ids]

    day = datetime.now(UTC).date().isoformat()
    note = {
        "x": 0,
        "y": -260,
        "w": 420,
        "text": f"These screens are goodall's real pages at commit {commit[:12]}, published {day}. Leave this note "
        "here: it is how your edits are found.",
    }
    if new.get("pages"):
        note["page"] = new["pages"][0]["id"]
    existing = live.get("notes", {}).get(PUBLISHED_FROM_NOTE, {})
    merged["notes"] = {**live.get("notes", {}), PUBLISHED_FROM_NOTE: {**note, **existing, "text": note["text"]}}
    return merged


def prepare(
    live: dict[str, str], published: dict[str, str], new: dict[str, str], commit: str, brought_in: list[str]
) -> tuple[dict[str, str], list[str]]:
    """The files to publish, and the names of the screens to remove from the canvas."""
    waiting = [name for name in edited_screens(live, published) if name not in brought_in]
    for name in sorted(screens(live) & screens(new) - screens(published)):
        if live[name] != new[name] and name not in brought_in:
            waiting.append(name)
    if waiting:
        arguments = " ".join(f"--brought-in {name}" for name in waiting)
        raise CannotGoOn(
            f"The owner changed these on the canvas: {', '.join(waiting)}. Nothing was written. Run compare to see "
            f"the changes, bring them into goodall's pages, and then add: {arguments}"
        )
    removed = sorted((screens(published) & screens(live)) - screens(new))
    to_publish = {}
    for name in sorted(screens(new)):
        if live.get(name) != new[name]:
            to_publish[name] = new[name]
    merged = next_layout(
        json.loads(live[LAYOUT_FILE]), json.loads(published[LAYOUT_FILE]), json.loads(new[LAYOUT_FILE]), removed, commit
    )
    to_publish[LAYOUT_FILE] = json.dumps(merged, indent=1) + "\n"
    return to_publish, removed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["compare", "prepare"])
    parser.add_argument("--live", type=Path, required=True, help="a folder holding the live canvas's project/ files")
    parser.add_argument("--baseline", type=Path, help="the files it was published with, if it does not name a commit")
    parser.add_argument("--output", type=Path, help="prepare: a new folder for the files to publish")
    parser.add_argument("--commit", default="origin/main", help="prepare: the version to publish")
    parser.add_argument("--brought-in", action="append", default=[], help="prepare: an edited screen now in goodall")
    parser.add_argument("--repository", type=Path, default=Path(__file__).resolve().parents[2])
    arguments = parser.parse_args()
    if arguments.command == "prepare" and arguments.output is None:
        parser.error("prepare needs --output <folder>")
    try:
        live = files_in_folder(arguments.live)
        published = published_version(live, arguments.baseline, arguments.repository)
        if arguments.command == "compare":
            print(compare(live, published))
            return 0
        commit = git(arguments.repository, "rev-parse", "--verify", f"{arguments.commit}^{{commit}}").strip()
        new = files_at_commit(arguments.repository, commit)
        to_publish, removed = prepare(live, published, new, commit, arguments.brought_in)
        if arguments.output.exists():
            raise CannotGoOn(f"{arguments.output} exists already. Name a new folder.")
    except CannotGoOn as problem:
        print(problem, file=sys.stderr)
        return 1
    arguments.output.mkdir(parents=True)
    for name, text in to_publish.items():
        (arguments.output / name).write_text(text)
        print(f"Publish: project/{name}")
    for name in removed:
        print(f"Remove: project/{name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
