"""The wizard's last screen, Done: the page a person sees once the history export is made (goodall-j0lg).

Who calls it: goodall.surfaces.history_share, after `goodall export metadata`
has written its folder. `summary_of` reads the export's own `timeline.json`
for the counts and the annotations, so the page shows exactly what the
export holds and never a second reading of the records.

Decisions a reader would otherwise reverse-engineer:

- The page has no script and no form, and its Content-Security-Policy lets
  it load nothing: it only shows words, so nothing on it can send anything.
  Every text is escaped, because an annotation is the person's own words.
- It does not repeat how the export opens: that is the first thing in the
  export's README, and the owner asked for this page to stay small until
  there is a page in the export itself to open from here (2026-12-15).
- Its one link opens the export's folder. It is a `file:` address of a
  folder on this Mac, which the browser opens itself (Safari hands it to
  Finder), so goodall needs nothing listening behind the page (ADR 0030).
- The notes and mistakes recorded at the time are shown only when the
  export holds them (`notes_and_mistakes` in its `timeline.json`,
  goodall.export.notes_and_mistakes): already redacted, each said to be from the time. The
  person sees here every word that leaves that they did not write on
  the wizard's own pages.
- The records of the highlighted steps (`--highlighted-records`,
  goodall-3upe) are counted, not shown: each is part of a transcript, too
  long for this page. The page says they are in the export and where to
  read them, and stops promising that nothing from the sessions is.
- It is written beside the export, in the share folder, and not inside the
  `metadata` folder the person sends: it names where things are on this
  Mac, which the export never does. The page goodall onboard wrote for the
  wizard is deleted when that command ends, so this one cannot live there.
"""

import html
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from goodall.export import notes_and_mistakes
from goodall.export.evidence_header import TimeShown
from goodall.surfaces import pages

FOLDER_PLACE = "<!--GOODALL_EXPORT_FOLDER-->"
FOLDER_LINK_PLACE = "GOODALL_EXPORT_FOLDER_LINK"
COUNTS_PLACE = "<!--GOODALL_EXPORT_COUNTS-->"
RECORDED_PLACE = "<!--GOODALL_NOTES_AND_MISTAKES-->"
NOT_IN_IT_PLACE = "<!--GOODALL_NOT_IN_THE_EXPORT-->"
FILES_PLACE = "<!--GOODALL_EXPORT_FILES-->"
WIZARD_STYLE_PLACE = "/*GOODALL_WIZARD_STYLE*/"


@dataclass
class ExportSummary:
    """What an export holds, as its own `timeline.json` says: the evidence header's parts, in order, and the counts.

    This page does not show `evidence`; the activity page's own last screen does (goodall.surfaces.activity_export).

    `highlighted` is how many of the entries the person's highlights cover,
    or None when the export names no highlights. `recorded` holds each note
    and marked mistake the export carries, as (kind, when it was written,
    its redacted words), in the export's order; empty for an export that
    carries none. `records` is how many entries carry their redacted
    record, which only the format with the highlighted steps' records gives.
    """

    evidence: list[tuple[str, str]] = field(default_factory=list)
    entries: int = 0
    sessions: int = 0
    projects: int = 0
    highlighted: int | None = None
    recorded: list[tuple[str, str, str]] = field(default_factory=list)
    records: int = 0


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
    for entry in list_in(document, "entries"):
        # A highlighted step whose record could not be carried has `"record": null`; it is not counted.
        if isinstance(entry, dict) and entry.get("record") is not None:
            summary.records += 1
    summary.sessions = len(list_in(document, "sessions"))
    summary.projects = len(list_in(document, "projects"))
    highlighted = document.get("highlighted_entries")
    if isinstance(highlighted, int) and not isinstance(highlighted, bool):
        summary.highlighted = highlighted
    for document_recorded in list_in(document, "notes_and_mistakes"):
        if not isinstance(document_recorded, dict):
            continue
        kind = document_recorded.get("kind")
        written_at = document_recorded.get("written_at")
        text = document_recorded.get("text")
        if kind in notes_and_mistakes.RECORDED_KINDS and isinstance(written_at, str) and isinstance(text, str):
            summary.recorded.append((str(kind), written_at, text))
    return summary


def recorded_counts(summary: ExportSummary) -> tuple[int, int]:
    """How many notes and how many mistakes the export holds."""
    notes = 0
    mistakes = 0
    for kind, _written_at, _text in summary.recorded:
        if kind == notes_and_mistakes.KIND_NOTE:
            notes += 1
        else:
            mistakes += 1
    return notes, mistakes


def time_for_people(minute: str) -> str:
    """One of the export's times, `2026-11-30T20:00Z`, as the evidence header shows a time to a person.

    A time that is not in that shape is shown as it is.
    """
    try:
        moment = datetime.strptime(minute, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)
    except ValueError:
        return minute
    return TimeShown(None, for_people=True).text(moment)


def recorded_block(summary: ExportSummary) -> str:
    """The page's block for the notes and mistakes the export holds; nothing when it holds none."""
    if not summary.recorded:
        return ""
    items = []
    for kind, written_at, text in summary.recorded:
        label = "Note, written at the time"
        if kind == notes_and_mistakes.KIND_MISTAKE:
            label = "Mistake marked at the time"
        items.append(
            f"      <li><strong>{label}</strong> "
            f'<span class="small muted">{html.escape(time_for_people(written_at))}</span><br>'
            f"“{html.escape(text)}”</li>"
        )
    return (
        "  <h2>Annotations you recorded during goodall work blocks</h2>\n"
        '  <div class="found-card recorded">\n    <ul>\n' + "\n".join(items) + "\n    </ul>\n  </div>"
    )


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
    if summary.recorded:
        notes, mistakes = recorded_counts(summary)
        sentence += (
            f" It also holds the {notes_and_mistakes.counted_words(notes, mistakes)} you recorded with "
            "goodall at the time, with keys and addresses replaced."
        )
    if summary.records:
        records = (
            "record of 1 highlighted step"
            if summary.records == 1
            else f"records of {summary.records} highlighted steps"
        )
        sentence += f" It also holds the redacted {records}."
    return sentence


def not_in_it_sentence(summary: ExportSummary) -> str:
    """What the export leaves out, said so that it stays true when the export holds notes and mistakes.

    A note is the person's own prose and may name a file, so with notes in
    the export the page promises only what it can: nothing from the
    sessions themselves. With the highlighted steps' records it promises
    less again: only those steps from the sessions are in it.
    """
    if summary.records:
        sentence = (
            "From your sessions, only the steps you highlighted are in it, redacted: read them in timeline.json "
            "before you send the folder."
        )
        if summary.recorded:
            sentence += (
                " Your annotations are in it as you wrote them, with keys and addresses replaced: read them below."
            )
        return sentence
    if not summary.recorded:
        return "No prompt, reply, command, file name or path is in it."
    return (
        "No prompt, reply or command from your sessions is in it. Your annotations are in it as you wrote "
        "them, with keys and addresses replaced: read them below before you send the folder."
    )


def page_for(summary: ExportSummary, export_folder: Path) -> str:
    """The whole page: where the export is and what to do with it, and what it holds."""
    files = []
    try:
        for file in sorted(export_folder.iterdir()):
            files.append(f"<code>{html.escape(file.name)}</code>")
    except OSError:
        files = []
    return pages.filled_page(
        "history_summary_page.html",
        {
            FOLDER_PLACE: html.escape(pages.as_written_for_people(export_folder)),
            FOLDER_LINK_PLACE: html.escape(export_folder.as_uri(), quote=True),
            COUNTS_PLACE: html.escape(counts_sentence(summary)),
            RECORDED_PLACE: recorded_block(summary),
            NOT_IN_IT_PLACE: html.escape(not_in_it_sentence(summary)),
            FILES_PLACE: ", ".join(files),
            WIZARD_STYLE_PLACE: pages.packaged_text("history_wizard_style.css"),
        },
        masthead_tagline=False,
    )
