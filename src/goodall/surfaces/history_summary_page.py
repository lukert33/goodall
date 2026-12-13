"""The wizard's last screen, Done: the page a person sees once the history export is made (goodall-j0lg).

Who calls it: goodall.surfaces.history_share, after `goodall export metadata`
has written its folder. `summary_of` reads the export's own `timeline.json`
for the evidence header and the counts, so the page shows exactly what the
export holds and never a second reading of the records.

Decisions a reader would otherwise reverse-engineer:

- The page has no script and no form, and its Content-Security-Policy lets
  it load nothing: it only shows words, so nothing on it can send anything.
  Every text is escaped, because the evidence header quotes the person's
  own words.
- Its one link opens the export's folder. It is a `file:` address of a
  folder on this Mac, which the browser opens itself (Safari hands it to
  Finder), so goodall needs nothing listening behind the page (ADR 0030).
- It is written beside the export, in the share folder, and not inside the
  `metadata` folder the person sends: it names where things are on this
  Mac, which the export never does. The page goodall onboard wrote for the
  wizard is deleted when that command ends, so this one cannot live there.
"""

import html
import json
from dataclasses import dataclass, field
from pathlib import Path

from goodall.surfaces import pages

PARTS_PLACE = "<!--GOODALL_EVIDENCE_PARTS-->"
FOLDER_PLACE = "<!--GOODALL_EXPORT_FOLDER-->"
FOLDER_LINK_PLACE = "GOODALL_EXPORT_FOLDER_LINK"
COUNTS_PLACE = "<!--GOODALL_EXPORT_COUNTS-->"
FILES_PLACE = "<!--GOODALL_EXPORT_FILES-->"
# The evidence header's parts that say what happened (docs/export/evidence-header.md). The page shows these at
# full size and the parts after them (how the export was made) smaller, and marks the moment when one was marked.
MOMENT_LABEL = "The moment"
PARTS_ABOUT_WHAT_HAPPENED = ("Claimed", "When", "Where", "Who acted", "What was harmed", MOMENT_LABEL)
WIZARD_STYLE_PLACE = "/*GOODALL_WIZARD_STYLE*/"


@dataclass
class ExportSummary:
    """What an export holds, as its own `timeline.json` says: the evidence header's parts, in order, and the counts.

    `highlighted` is how many of the entries the person's highlights cover,
    or None when the export names no highlights.
    """

    evidence: list[tuple[str, str]] = field(default_factory=list)
    entries: int = 0
    sessions: int = 0
    projects: int = 0
    highlighted: int | None = None


def summary_of(export_folder: Path) -> ExportSummary:
    """Read the summary of the export in `export_folder`; an empty one when its timeline cannot be read."""
    summary = ExportSummary()
    try:
        document = json.loads((export_folder / "timeline.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return summary
    if not isinstance(document, dict):
        return summary
    for part in list_in(document, "evidence"):
        if isinstance(part, dict) and isinstance(part.get("label"), str) and isinstance(part.get("text"), str):
            summary.evidence.append((part["label"], part["text"]))
    summary.entries = len(list_in(document, "entries"))
    summary.sessions = len(list_in(document, "sessions"))
    summary.projects = len(list_in(document, "projects"))
    highlighted = document.get("highlighted_entries")
    if isinstance(highlighted, int) and not isinstance(highlighted, bool):
        summary.highlighted = highlighted
    return summary


def list_in(document: dict[str, object], key: str) -> list[object]:
    """The list `document` holds under `key`; empty when it holds none."""
    value = document.get(key)
    if isinstance(value, list):
        return value
    return []


def counted(number: int, one: str, many: str) -> str:
    """A count with its noun: `1 session`, `6 sessions`."""
    return f"{number} {one if number == 1 else many}"


def counts_sentence(summary: ExportSummary) -> str:
    """What the export holds, in one line, and how many of its steps are highlighted when any highlight was made.

    The two numbers are said together so the highlighted steps are never
    read as the whole export (goodall-5cxp).
    """
    sentence = (
        f"{counted(summary.entries, 'step', 'steps')} from {counted(summary.sessions, 'session', 'sessions')} "
        f"in {counted(summary.projects, 'project', 'projects')}."
    )
    if summary.highlighted is not None:
        verb = "is" if summary.highlighted == 1 else "are"
        sentence += f" {summary.highlighted} of those steps {verb} highlighted."
    return sentence


def page_for(summary: ExportSummary, export_folder: Path) -> str:
    """The whole page: where the export is and what to do with it, what it holds, then the evidence header."""
    rows = []
    further_parts_seen = 0
    for label, text in summary.evidence:
        kind = ""
        if label == MOMENT_LABEL and not text.startswith("not recorded"):
            kind = ' class="moment"'
        elif label not in PARTS_ABOUT_WHAT_HAPPENED:
            further_parts_seen += 1
            kind = ' class="further first-further"' if further_parts_seen == 1 else ' class="further"'
        rows.append(f"      <dt{kind}>{html.escape(label)}</dt><dd{kind}>{html.escape(text)}</dd>")
    files = []
    try:
        for file in sorted(export_folder.iterdir()):
            files.append(f"<code>{html.escape(file.name)}</code>")
    except OSError:
        files = []
    return pages.filled_page(
        "history_summary_page.html",
        {
            PARTS_PLACE: "\n".join(rows),
            FOLDER_PLACE: html.escape(pages.as_written_for_people(export_folder)),
            FOLDER_LINK_PLACE: html.escape(export_folder.as_uri(), quote=True),
            COUNTS_PLACE: html.escape(counts_sentence(summary)),
            FILES_PLACE: ", ".join(files),
            WIZARD_STYLE_PLACE: pages.packaged_text("history_wizard_style.css"),
        },
        masthead_tagline=False,
    )
