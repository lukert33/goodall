"""The notes and mistakes a person recorded with goodall at the time, for the export tier that carries them.

Called by goodall.export.metadata_export, when the person asked for the
tier above the lowest one (`--notes-and-mistakes`, or the format with
"contemporaneous annotations" on the setup page, which calls a note and a
marked mistake both annotations),
and by goodall.surfaces.history_share, which tells the page which days hold
one so the page can say how many the days chosen hold. The rules are in
docs/export/metadata-export.md ("The tiers"); change both together and
raise METADATA_EXPORT_RULES_VERSION.

Three kinds of words can be in an export of this family, and this module
is about the third only (Beads issue goodall-kmq9, the owner's request of
2026-12-14):

1. Nothing anyone wrote: times and words from goodall's fixed lists.
2. What the person entered when they made the export: their incident
   file's words and each highlight's note (goodall.export.evidence_header).
   They mean to share those, so the lowest tier holds them, first.
3. What they wrote while the work went on: a note (`goodall annotate`, ADR
   0029) and a marked mistake (`goodall mistake mark`, ADR 0039), kept in
   the record repo. They were written for the record, not for a reader, so
   they leave only when the person chooses this tier (ADR 0047).

Decisions a reader would otherwise reverse-engineer:

- A note is never edited, so its words are the ones written at the time.
  A marked mistake may be changed later (ADR 0039). The export carries its
  words as the person last saved them, never an earlier version from git:
  a person who took something out of a mistake meant it gone. The README
  says which is which.
- Only the prose and its moments leave. A record's id holds the
  contributor's id, a mistake origin is a pointer into the raw records,
  and a postmortem summary and the judgments beside it (impact, who made
  it, where it was caught) were added looking back, so none of them is
  "recorded at the time".
- The words pass the same redaction policy as the person's incident words
  (goodall.export.redaction), with the same Redactor, so a value replaced
  in both gets the same placeholder.
- A record that cannot be read is left out and counted, never named: its
  file name holds the contributor's id.
- Standard library only, like the rest of the metadata export.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from goodall.attribution.timeline_records import read_record_files
from goodall.capture import records
from goodall.export.redaction import Redactor

# What `kind` says in timeline.json's `notes_and_mistakes`.
KIND_NOTE = "note"
KIND_MISTAKE = "mistake"
RECORDED_KINDS = (KIND_NOTE, KIND_MISTAKE)

# Who wrote every note and marked every mistake: goodall refuses both when
# an agent runs the command (goodall.core.caller), so the actor is a fixed
# word, the timeline's own for a person.
WRITTEN_BY = "human"

# The heading of the README's section, which the Done page looks for too.
SECTION_HEADING = "Annotations recorded at the time"


@dataclass(frozen=True)
class RecordedWords:
    """One note or one marked mistake, as read from the record repo: not yet redacted.

    `occurred_at` is the moment a note is about, or the moment a mistake
    was marked. `written_at` is when a note was written, which is later
    than `occurred_at` when the person backdated it; for a mistake it is
    the moment it was marked.
    """

    kind: str
    occurred_at: datetime
    written_at: datetime
    text: str


@dataclass
class Gathered:
    """The notes and mistakes of a range, in time order, and how many records could not be read."""

    recorded: list[RecordedWords] = field(default_factory=list)
    unreadable: int = 0

    def count_of(self, kind: str) -> int:
        """How many of one kind were gathered."""
        count = 0
        for words in self.recorded:
            if words.kind == kind:
                count += 1
        return count


def gather(record_repo: Path | None, first_day: date | None = None, last_day: date | None = None) -> Gathered:
    """Every note and marked mistake in the record repo whose moment is in the days given. Never raises.

    The days are whole, in this Mac's time zone, as `--since` and `--until`
    are; None leaves that side open. A note's moment is the one it is
    about (`occurred_at`), which is where the timeline places it. With no
    record repo (goodall was never set up to record on this account) there
    is nothing to gather.
    """
    gathered = Gathered()
    if record_repo is None:
        return gathered
    problems: list[str] = []
    for folder_name in records.NOTE_FOLDERS:
        for note, _pointer in read_record_files(record_repo, folder_name, "*.md", records.parse_note, problems):
            gathered.recorded.append(RecordedWords(KIND_NOTE, note.occurred_at, note.written_at, note.body))
    mistakes = read_record_files(record_repo, records.MISTAKES_FOLDER, "*.md", records.parse_mistake, problems)
    for mistake, _pointer in mistakes:
        gathered.recorded.append(RecordedWords(KIND_MISTAKE, mistake.marked_at, mistake.marked_at, mistake.text))
    gathered.unreadable = len(problems)
    in_range = []
    for words in gathered.recorded:
        day = words.occurred_at.astimezone().date()
        if first_day is not None and day < first_day:
            continue
        if last_day is not None and day > last_day:
            continue
        in_range.append(words)
    in_range.sort(key=lambda words: words.occurred_at)
    gathered.recorded = in_range
    return gathered


def days_recorded(record_repo: Path | None) -> list[dict[str, str]]:
    """The day of every note and marked mistake in the record repo, for the setup page: `{"kind", "day"}`.

    The day is in this Mac's time zone, as the page's own days are, so the
    page counts for the days a person picks exactly what `gather` would
    find. No word of any note or mistake is given: the page only says how
    many there are.
    """
    days = []
    for words in gather(record_repo).recorded:
        days.append({"kind": words.kind, "day": words.occurred_at.astimezone().date().isoformat()})
    return days


def minute_of(moment: datetime) -> str:
    """A moment cut to its minute, in UTC, as every time in the metadata export is: `2026-11-16T09:35Z`."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def released(gathered: Gathered, redactor: Redactor, work_block_of: dict[int, str | None]) -> list[dict[str, object]]:
    """What timeline.json holds under `notes_and_mistakes`: each one's kind, moments, actor and redacted words.

    `work_block_of` gives the export's own id of the work block each one
    was recorded in, by its place in `gathered.recorded`, or None.
    """
    documents: list[dict[str, object]] = []
    for place, words in enumerate(gathered.recorded):
        documents.append(
            {
                "kind": words.kind,
                "occurred_at": minute_of(words.occurred_at),
                "written_at": minute_of(words.written_at),
                "actor": WRITTEN_BY,
                "work_block": work_block_of.get(place),
                "text": redactor.redact_text(" ".join(words.text.split()), guess_random_looking=True),
            }
        )
    return documents


def counted_words(notes: int, mistakes: int) -> str:
    """How many there are, in words: `3 annotations (2 notes and 1 mistake marked)`, `1 annotation (1 note)`.

    A note and a marked mistake are both called annotations wherever a
    person reads about them, and a mistake is "marked", never "theirs":
    the person recorded it, and whose mistake it was is not something
    these words say (the owner's review of goodall-kmq9, 2026-12-14).
    """
    parts = []
    if notes > 0:
        parts.append("1 note" if notes == 1 else f"{notes} notes")
    if mistakes > 0:
        parts.append("1 mistake marked" if mistakes == 1 else f"{mistakes} mistakes marked")
    if not parts:
        return "no annotations"
    total = notes + mistakes
    noun = "annotation" if total == 1 else "annotations"
    return f"{total} {noun} ({' and '.join(parts)})"


def counts_in(documents: list[dict[str, object]]) -> tuple[int, int]:
    """How many notes and how many mistakes a released list holds."""
    notes = 0
    mistakes = 0
    for document in documents:
        if document["kind"] == KIND_NOTE:
            notes += 1
        elif document["kind"] == KIND_MISTAKE:
            mistakes += 1
    return notes, mistakes


def as_markdown(
    gathered: Gathered,
    documents: list[dict[str, object]],
    time_text: Callable[[datetime], str],
    redaction_policy_version: str,
) -> str:
    """The README's section: what these are and when they were written, then each one, redacted, in time order.

    `documents` are `released(gathered, ...)`, so the two are walked
    together: the times come from the records, shown as the evidence
    header shows a time (`time_text`), and the words from the documents,
    which are the redacted ones.
    """
    notes, mistakes = counts_in(documents)
    lines = [
        f"## {SECTION_HEADING}",
        "",
        f"The person recorded these with goodall while the work went on, before this export was made: "
        f"{counted_words(notes, mistakes)}, in time order. Each passed redaction policy version "
        f"{redaction_policy_version}, which replaces keys, addresses and the like with placeholders. A note is "
        "never changed after it is written. The account of a marked mistake is as the person last saved it.",
        "",
    ]
    for words, document in zip(gathered.recorded, documents, strict=True):
        text = document["text"]
        if words.kind == KIND_MISTAKE:
            lines.append(
                f"- **Mistake marked**, recorded at the time by the person, {time_text(words.occurred_at)}: “{text}”"
            )
        elif minute_of(words.occurred_at) == minute_of(words.written_at):
            lines.append(f"- **Note**, written at the time by the person, {time_text(words.written_at)}: “{text}”")
        else:
            # A note the person backdated: it says when it was written, and the moment it is about.
            lines.append(
                f"- **Note** about {time_text(words.occurred_at)}, written by the person at "
                f"{time_text(words.written_at)}: “{text}”"
            )
    return "\n".join(lines) + "\n"
