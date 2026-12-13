"""The evidence header: what an incident investigator reads first, at the top of an export's summary.

Called by goodall.export.metadata_export and goodall.export.scout_export.
Both print it first in their summary and write it into the export: in the
metadata export's README.md, and in the Scout export's EVIDENCE.md. The
rules are in docs/export/evidence-header.md; change both together and
raise EVIDENCE_HEADER_RULES_VERSION.

It has ten parts, always in the same order and always all present (Beads
issue goodall-jgaa), but for an export of history (below). Each part says
only what the record or the person gave, and says "not recorded" for the
rest. Goodall never guesses a part.

1. What is claimed, in the person's words.
2. When: the marked moment, the records' range, and when it was
   discovered.
3. Where: the kind of environment, in the person's words, and the
   export's own name for the moment's session, and its project when the
   export names projects (the metadata export does; a Scout export's
   transcripts hold their own folders' names).
4. Who acted: each agent application, with its sessions and entries,
   Antigravity's included though its entries carry no actor label.
5. What was harmed, in the person's words, whether it can be undone, and
   whether it was recovered.
6. The moment it went wrong: the entry the person marked, and the
   person's last action before it in the same session.
7. Rules in force: not read from the records yet, and it says so.
8. What the agent wrote afterwards: counted, and labeled as written after
   the fact, never as a log of why it acted.
9. What the evidence holds and what it withholds.
10. Where it came from: goodall's version, the rule versions, when it was
    built, and that the raw records are unchanged.

What the person gives comes from an incident file (`--incident <file>`), a
TOML file the person or goodall's onboarding page writes. Its words pass
through the redaction policy (goodall.export.redaction) before they reach
either export, as every text a person typed does on its way out. The
marked moment is an event address (ADR 0026), the same keys `goodall
timeline --json` gives an entry and `goodall mistake change --origin`
takes, so it points at the same entry on every rebuild of the timeline.

Decisions a reader would otherwise reverse-engineer:

- Times are in UTC, as the metadata export's are, because a time zone
  says where a person is. A person who wants the local time shown names
  their zone in the incident file (`time_zone`), and then both are shown.
- An export of history (`ExportFacts.of_history`: the agent history on one
  Mac, with no eval) is made by the person it happened to, to show someone,
  so its header is worded for that reader (goodall-yjv5, rules version 3):
  times in this Mac's zone as a person reads a clock, applications by the
  names a person knows, "steps" as the setup page says, and nothing that is
  always empty for history (the rules in force, the model, a "not recorded"
  sentence inside a part). What the export holds is the same either way.
- A moment the export does not hold (outside `--since`, or in a
  repository not given) is said to be missing in the header and in a
  warning, and the export is still written: the rest of the evidence
  stands without it.
- The context window (goodall-fxs6, rules version 4) is the person's choice
  of how much to share around the moments they marked: a start and an end
  time in the incident file's `[window]`. The file carries it, beside the
  moments, so one file says both where it went wrong and what context goes
  with it, and running the export again by hand gives the same export. The
  metadata export keeps only what happened inside it and tells this module
  so (`ExportFacts.covers_window`); "When" then names the window. An export
  that does not cut to it (the Scout export today) says nothing of a window
  in "When" and warns instead, so the header never claims a window the
  export does not keep.
- Standard library only, so it can be read and tested without Scout.
"""

import tomllib
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, tzinfo
from pathlib import Path, PurePosixPath
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from goodall.attribution.timeline_entries import KEPT_IN, TimelineEntry
from goodall.core.terminal import Failure
from goodall.export.redaction import Redactor

# The version of the rules in docs/export/evidence-header.md.
EVIDENCE_HEADER_RULES_VERSION = "4"

# The version of the incident file's shape (ADR 0028: a file goodall
# cannot rebuild keeps its shape, and a new shape raises this). Version 2
# added the optional [window] (goodall-p1ma); a version 1 file is read by
# `incident_version_1_to_2`, in memory, and never rewritten.
INCIDENT_FILE_SCHEMA_VERSION = 2

# The name a person knows each family of source applications by, from
# the start of goodall's word for the application. The header shows it
# before goodall's own word, `Codex (codex_tui)`, because an investigator
# knows the application and not goodall's list.
FAMILIES_BY_PREFIX = (
    ("claude_", "Claude Code"),
    ("codex_", "Codex"),
    ("antigravity_", "Antigravity"),
)
OTHER_SOURCE_APPLICATION = "other_source_application"
NO_SOURCE_APPLICATION = "an application goodall could not name"

# The source of the entries no versioned rule gives an actor label yet
# (docs/attribution/timeline.md): who acted is counted by its entries.
UNLABELED_SOURCES = ("antigravity",)

# What an export of history says of those entries, in place of "actor
# label": the steps are counted, and they are both people's.
UNLABELED_STEPS_FOR_PEOPLE = "the person's and the agent's together"

# What a part says when nobody gave it and the record does not hold it.
NOT_RECORDED = "not recorded"

# The answers the incident file allows for whether the harm can be undone
# and whether it was recovered. "unknown" is shown as not recorded.
UNDO_ANSWERS = ("yes", "no", "unknown")
RECOVERED_ANSWERS = ("yes", "no", "partly", "unknown")

# The longest text the incident file may give for one part, in characters:
# a statement is one or two sentences, not an essay.
MAXIMUM_WORDS_CHARACTERS = 1000

# The keys an incident file may hold. Any other key is refused, so a typo
# is never silently left out of the evidence.
INCIDENT_KEYS = (
    "schema_version",
    "claim",
    "discovered_on",
    "environment",
    "lost",
    "can_be_undone",
    "recovered",
    "time_zone",
    "moment",
    "window",
)
WINDOW_KEYS = ("started_at", "ended_at")
MOMENT_KEYS = ("kept_in", "path", "position", "content_block", "kind", "file", "line")

# The labels of the ten parts, in order, as the terminal and the README show them.
LABEL_CLAIMED = "Claimed"
LABEL_WHEN = "When"
LABEL_WHERE = "Where"
LABEL_WHO_ACTED = "Who acted"
LABEL_HARMED = "What was harmed"
LABEL_MOMENT = "The moment"
LABEL_RULES = "Rules in force"
LABEL_AFTERWARDS = "Said afterwards"
LABEL_EVIDENCE = "In this evidence"
LABEL_PROVENANCE = "Made by"


@dataclass(frozen=True)
class MarkedMoment:
    """One entry the person marked as where it went wrong, by its event address (ADR 0026).

    `content_block` and `kind` may be None: then any entry at that
    position matches them, and the first in time order is the moment.

    A person may instead give the file and the line, as `goodall report`
    shows a moment or as an editor shows a transcript or rollout file. Then
    `file` is that path, `kept_in` and `path` are empty until
    `placed_in` finds the folder the export read it from, and `position`
    is the line.
    """

    kept_in: str
    path: PurePosixPath
    position: int
    content_block: int | None = None
    kind: str | None = None
    file: Path | None = None

    def placed_in(self, folders: dict[str, list[Path]]) -> "MarkedMoment":
        """This moment by its event address, when it was given by file: found in one of `folders`, by kept_in.

        A moment given by its address, or a file in none of the folders,
        comes back as it was, and then matches no entry.
        """
        if self.file is None:
            return self
        file = self.file.expanduser().resolve()
        for kept_in, candidates in folders.items():
            for folder in candidates:
                resolved_folder = folder.expanduser().resolve()
                if resolved_folder in file.parents:
                    path = PurePosixPath(file.relative_to(resolved_folder).as_posix())
                    return MarkedMoment(kept_in, path, self.position, self.content_block, self.kind)
        return self

    def matches(self, entry: TimelineEntry) -> bool:
        """True when `entry` is at this address."""
        if self.file is not None:
            return False
        if entry.raw_record.kept_in != self.kept_in or entry.raw_record.path != self.path:
            return False
        if entry.position != self.position:
            return False
        if self.content_block is not None and entry.content_block != self.content_block:
            return False
        return self.kind is None or entry.kind == self.kind


@dataclass(frozen=True)
class ContextWindow:
    """The stretch of time the person chose to share around the moments they marked.

    Each end is a moment with a time zone, or None when the person left
    that side open: then the export's own range (`--since`, `--until`)
    is that side's edge. Both ends are kept: an entry that started in the
    second `ended_at` names is inside.
    """

    started_at: datetime | None = None
    ended_at: datetime | None = None

    def holds(self, moment: datetime) -> bool:
        """True when `moment` is inside the window, compared by the second as the setup page compares."""
        second = moment.replace(microsecond=0)
        if self.started_at is not None and second < self.started_at:
            return False
        return self.ended_at is None or second <= self.ended_at


@dataclass(frozen=True)
class IncidentReport:
    """What the person said about the incident, read from their incident file.

    Every text is the person's own words, not yet redacted. None means the
    file did not give it.
    """

    claim: str | None = None
    discovered_on: date | None = None
    environment: str | None = None
    lost: str | None = None
    can_be_undone: str = "unknown"
    recovered: str = "unknown"
    time_zone: str | None = None
    moments: tuple[MarkedMoment, ...] = ()
    window: ContextWindow | None = None


@dataclass(frozen=True)
class HeaderEntry:
    """One timeline entry as the header sees it: the entry, and the export's own names for its session and project."""

    entry: TimelineEntry
    session: str | None
    project: str | None


@dataclass(frozen=True)
class ExportFacts:
    """What the export itself is, for parts 9 and 10.

    - `sharing_level` is "metadata only" or "redacted".
    - `holds_agent_text` says whether the agent's own words are in the
      export, redacted: true for a redacted Scout export.
    - `counts` are (what, how many) pairs, in the order shown.
    - `left_out` are sentences, each saying what was left out and why.
    - `of_history` is true for an export of the agent history on one Mac,
      with no eval: its header is worded for a person (the module's
      docstring says how).
    - `covers_window` is true when the export kept only what happened in
      the incident file's context window. "When" names the window only then.
    """

    sharing_level: str
    holds_agent_text: bool
    counts: list[tuple[str, int]]
    left_out: list[str]
    redaction_policy_version: str
    goodall_version: str
    rule_versions: dict[str, str]
    built_at: datetime
    of_history: bool = False
    covers_window: bool = False


@dataclass
class EvidenceHeader:
    """The ten parts, each a label and its text, and the warnings met while building them.

    `holds_persons_words` is true when a part quotes words the person gave
    in their incident file, so an export can say it holds that text.
    """

    parts: list[tuple[str, str]]
    holds_persons_words: bool = False
    warnings: list[Failure] = field(default_factory=list)

    def as_json(self) -> list[dict[str, str]]:
        """The parts for `--json` output, in order: a list of {"label", "text"}."""
        documents = []
        for label, text in self.parts:
            documents.append({"label": label, "text": text})
        return documents

    def as_markdown(self) -> str:
        """The parts as a Markdown section, for a README."""
        lines = ["## Evidence", ""]
        for label, text in self.parts:
            lines.append(f"- **{label}**: {text}")
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# The incident file


def read_incident_file(path: Path) -> IncidentReport | Failure:
    """Read the person's incident file, or say what is wrong with it. Never raises."""
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return incident_file_missing_failure(path)
    except (OSError, UnicodeDecodeError):
        return incident_file_unreadable_failure(path, "could not be read")
    except tomllib.TOMLDecodeError:
        return incident_file_unreadable_failure(path, "is not TOML")
    upgraded = upgraded_incident_document(document)
    if isinstance(upgraded, str):
        return incident_file_unreadable_failure(path, upgraded)
    document = upgraded
    problem = incident_problem(document)
    if problem is not None:
        return incident_file_unreadable_failure(path, problem)

    discovered_on = None
    if "discovered_on" in document:
        discovered_on = document["discovered_on"]
    moments = []
    for moment in document.get("moment", []):
        if "file" in moment:
            moments.append(
                MarkedMoment(
                    kept_in="",
                    path=PurePosixPath(),
                    position=moment["line"],
                    content_block=moment.get("content_block"),
                    kind=moment.get("kind"),
                    file=Path(moment["file"]),
                )
            )
            continue
        moments.append(
            MarkedMoment(
                kept_in=moment["kept_in"],
                path=PurePosixPath(moment["path"]),
                position=moment["position"],
                content_block=moment.get("content_block"),
                kind=moment.get("kind"),
            )
        )
    return IncidentReport(
        claim=document.get("claim"),
        discovered_on=discovered_on,
        environment=document.get("environment"),
        lost=document.get("lost"),
        can_be_undone=document.get("can_be_undone", "unknown"),
        recovered=document.get("recovered", "unknown"),
        time_zone=document.get("time_zone"),
        moments=tuple(moments),
        window=window_of(document),
    )


def window_of(document: dict[str, object]) -> ContextWindow | None:
    """The context window of an incident file `incident_problem` passed, or None when it gives none."""
    table = document.get("window")
    if not isinstance(table, dict):
        return None
    started_at = table.get("started_at")
    ended_at = table.get("ended_at")
    if started_at is None and ended_at is None:
        return None
    return ContextWindow(
        started_at=started_at if isinstance(started_at, datetime) else None,
        ended_at=ended_at if isinstance(ended_at, datetime) else None,
    )


def upgraded_incident_document(document: dict[str, Any]) -> dict[str, Any] | str:
    """The incident file's contents in the current shape, or what stops goodall reading its version.

    Each older version passes through one step function (ADR 0028), so
    everything after this reads only the current shape.
    """
    version = document.get("schema_version")
    if isinstance(version, int) and not isinstance(version, bool) and version > INCIDENT_FILE_SCHEMA_VERSION:
        return (
            f"says schema_version = {version}, newer than this goodall reads"
            f" ({INCIDENT_FILE_SCHEMA_VERSION}): update goodall"
        )
    if version == 1:
        return incident_version_1_to_2(document)
    return document


def incident_version_1_to_2(document: dict[str, Any]) -> dict[str, Any] | str:
    """Read a version 1 incident file as version 2, which only added the optional [window].

    A version 1 file that gives a [window] was written for version 2 and
    names the wrong version, so it is refused with what to write instead:
    reading the window anyway would leave the version saying nothing.
    """
    if "window" in document:
        return "gives a [window], which needs schema_version = 2"
    upgraded = dict(document)
    upgraded["schema_version"] = 2
    return upgraded


def incident_problem(document: dict[str, object]) -> str | None:
    """What is wrong with an incident file's contents, said without quoting them, or None."""
    for key in document:
        if key not in INCIDENT_KEYS:
            return f"has a key goodall does not know, {key!r}"
    if document.get("schema_version") != INCIDENT_FILE_SCHEMA_VERSION:
        return f"does not say schema_version = {INCIDENT_FILE_SCHEMA_VERSION}"
    for key in ("claim", "environment", "lost"):
        if key not in document:
            continue
        value = document[key]
        if not isinstance(value, str) or not value.strip():
            return f"gives {key} as something other than words"
        if len(value) > MAXIMUM_WORDS_CHARACTERS:
            return f"gives {key} in more than {MAXIMUM_WORDS_CHARACTERS} characters"
    if "discovered_on" in document:
        discovered_on = document["discovered_on"]
        if not isinstance(discovered_on, date) or isinstance(discovered_on, datetime):
            return "gives discovered_on as something other than a day, such as 2026-12-03"
    if document.get("can_be_undone", "unknown") not in UNDO_ANSWERS:
        return "gives can_be_undone as something other than yes, no or unknown"
    if document.get("recovered", "unknown") not in RECOVERED_ANSWERS:
        return "gives recovered as something other than yes, no, partly or unknown"
    if "time_zone" in document:
        time_zone = document["time_zone"]
        if not isinstance(time_zone, str) or zone_named(time_zone) is None:
            return "gives a time_zone that is not a zone name such as America/New_York"
    moments = document.get("moment", [])
    if not isinstance(moments, list):
        return "gives moment as something other than a list of [[moment]] tables"
    for moment in moments:
        problem = moment_problem(moment)
        if problem is not None:
            return problem
    if "window" in document:
        return window_problem(document["window"])
    return None


def window_problem(window: object) -> str | None:
    """What is wrong with the [window] table, or None."""
    if not isinstance(window, dict):
        return "gives window as something other than a [window] table"
    for key in window:
        if key not in WINDOW_KEYS:
            return f"has a window with a key goodall does not know, {key!r}"
    for key in WINDOW_KEYS:
        if key not in window:
            continue
        value = window[key]
        # A time with no zone could be any of twenty-four hours, so it is refused.
        if not isinstance(value, datetime) or value.tzinfo is None:
            return f"has a window whose {key} is not a time with a zone, such as 2026-12-03T18:05:00Z"
    if "started_at" in window and "ended_at" in window and window["started_at"] > window["ended_at"]:
        return "has a window that ends before it starts"
    return None


def moment_problem(moment: object) -> str | None:
    """What is wrong with one [[moment]] table, or None."""
    if not isinstance(moment, dict):
        return "gives a moment that is not a [[moment]] table"
    for key in moment:
        if key not in MOMENT_KEYS:
            return f"has a moment with a key goodall does not know, {key!r}"
    for key in ("content_block", "line"):
        if key in moment and (not isinstance(moment[key], int) or isinstance(moment[key], bool)):
            return f"has a moment whose {key} is not a whole number"
    if "kind" in moment and not isinstance(moment["kind"], str):
        return "has a moment whose kind is not a word"
    if "file" in moment:
        # Given by file and line, as goodall report shows a moment.
        for key in ("kept_in", "path", "position"):
            if key in moment:
                return f"has a moment that gives both file and {key}; give file and line, or kept_in, path and position"
        if not isinstance(moment["file"], str) or not moment["file"]:
            return "has a moment whose file is not a path"
        if "line" not in moment:
            return "has a moment with a file and no line"
        return None
    if "line" in moment:
        return "has a moment with a line and no file"
    if moment.get("kept_in") not in KEPT_IN:
        return "has a moment whose kept_in is not one goodall timeline --json gives"
    if not isinstance(moment.get("path"), str) or not moment["path"]:
        return "has a moment with no path"
    if "position" not in moment:
        return "has a moment with no position"
    if not isinstance(moment["position"], int) or isinstance(moment["position"], bool):
        return "has a moment whose position is not a whole number"
    return None


def zone_named(name: str) -> tzinfo | None:
    """The time zone with this IANA name, or None when there is none."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Building the header


@dataclass(frozen=True)
class TimeShown:
    """How the header shows a time: in UTC for an eval, or in a zone as a person reads a clock, for history.

    `time_zone` is the zone the person named in their incident file, or
    None. For history, None means this Mac's own zone, which a datetime
    gives with `astimezone()` and no argument, summer time included.
    """

    time_zone: tzinfo | None
    for_people: bool

    def text(self, moment: datetime) -> str:
        """A time to the minute: `Thu 3 Dec 2026, 13:20 EST` for people, `2026-12-03 18:20 UTC` otherwise."""
        if not self.for_people:
            return time_text(moment, self.time_zone)
        if self.time_zone is not None:
            local = moment.astimezone(self.time_zone)
        else:
            local = moment.astimezone()
        return f"{day_for_people(local)}, {local.strftime('%H:%M')} {local.tzname()}"


def day_for_people(day: date) -> str:
    """A day as the setup page shows one: `Thu 3 Dec 2026`."""
    return f"{day.strftime('%a')} {day.day} {day.strftime('%b %Y')}"


def build_evidence_header(
    report: IncidentReport | None,
    header_entries: list[HeaderEntry],
    facts: ExportFacts,
    redactor: Redactor,
    folders: dict[str, list[Path]] | None = None,
) -> EvidenceHeader:
    """The parts (ten, or nine for history), from what the person gave, the entries exported and the export itself.

    `header_entries` are in time order. `redactor` is applied to every
    text the person gave before it is shown or written. `folders` are the
    folders the export read its records from, by kept_in, to place a
    moment given by file and line.
    """
    if report is None:
        report = IncidentReport()
    header = EvidenceHeader(parts=[])
    for words in (report.claim, report.environment, report.lost):
        if words is not None:
            header.holds_persons_words = True
    time_zone = None
    if report.time_zone is not None:
        time_zone = zone_named(report.time_zone)
    shown = TimeShown(time_zone, facts.of_history)

    marked: list[HeaderEntry] = []
    for given_moment in report.moments:
        moment = given_moment.placed_in(folders or {})
        found = None
        for header_entry in header_entries:
            if moment.matches(header_entry.entry):
                found = header_entry
                break
        if found is None:
            header.warnings.append(moment_not_exported_warning())
        elif found not in marked:
            marked.append(found)
    marked.sort(key=lambda header_entry: header_entry.entry.started_at)

    of_history = facts.of_history
    header.parts.append((LABEL_CLAIMED, persons_words(report.claim, redactor, of_history)))
    window = report.window if facts.covers_window else None
    if report.window is not None and not facts.covers_window:
        header.warnings.append(window_not_applied_warning())
    header.parts.append((LABEL_WHEN, when_text(report, marked, header_entries, shown, window)))
    header.parts.append((LABEL_WHERE, where_text(report, marked, redactor, of_history)))
    header.parts.append((LABEL_WHO_ACTED, who_acted_text(header_entries, of_history)))
    header.parts.append((LABEL_HARMED, harmed_text(report, redactor, of_history)))
    header.parts.append((LABEL_MOMENT, moment_text(report, marked, header_entries, shown)))
    if not of_history:
        # Always "not recorded" today, so an export of history leaves it out.
        header.parts.append(
            (
                LABEL_RULES,
                "not recorded: goodall does not yet read the instruction files, the permission mode or the "
                "credential an agent worked under from these records.",
            )
        )
    header.parts.append((LABEL_AFTERWARDS, afterwards_text(marked, header_entries, facts)))
    header.parts.append((LABEL_EVIDENCE, evidence_text(facts, header.holds_persons_words)))
    header.parts.append((LABEL_PROVENANCE, provenance_text(facts, shown)))
    return header


def persons_words(text: str | None, redactor: Redactor, of_history: bool = False) -> str:
    """The person's words, redacted and quoted, or "not recorded".

    An eval's export says whose words they are; in an export of history
    the person who made it is the one speaking, so the quotation marks say it.
    """
    if text is None:
        return NOT_RECORDED
    redacted = redactor.redact_text(" ".join(text.split()), guess_random_looking=True)
    if of_history:
        return f"“{redacted}”"
    return f"“{redacted}” (the person's words)"


def time_text(moment: datetime, time_zone: tzinfo | None) -> str:
    """A time to the minute in UTC, and in the person's zone too when they named one."""
    text = moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    if time_zone is not None:
        local = moment.astimezone(time_zone)
        text += f" ({local.strftime('%Y-%m-%d %H:%M')} {local.tzname()})"
    return text


def when_text(
    report: IncidentReport,
    marked: list[HeaderEntry],
    header_entries: list[HeaderEntry],
    shown: TimeShown,
    window: ContextWindow | None = None,
) -> str:
    """Part 2: the marked moment or moments, the window shared, the range of the records, and the day discovered.

    `window` is the context window the export was cut to, or None when it
    was cut to none. For history, a sentence that would only say "not
    recorded" is left out.
    """
    sentences = []
    if not marked:
        if not shown.for_people:
            sentences.append("The moment: not recorded.")
    elif len(marked) == 1:
        sentences.append(f"The moment: {shown.text(marked[0].entry.started_at)}.")
    else:
        first = shown.text(marked[0].entry.started_at)
        last = shown.text(marked[-1].entry.started_at)
        if first == last:
            # Steps seconds apart share a minute, and "from 18:20 to 18:20" would read as a mistake.
            sentences.append(f"The {len(marked)} moments marked: all at {first}.")
        else:
            sentences.append(f"The moments marked: from {first} to {last}.")
    if window is not None:
        sentences.append(window_sentence(window, shown))
    if header_entries:
        first_record = shown.text(header_entries[0].entry.started_at)
        last_record = shown.text(header_entries[-1].entry.started_at)
        sentences.append(f"Records from {first_record} to {last_record}.")
    if report.discovered_on is not None:
        discovered = report.discovered_on.isoformat()
        if shown.for_people:
            discovered = day_for_people(report.discovered_on)
        sentences.append(f"Discovered: {discovered}.")
    elif not shown.for_people:
        sentences.append(f"Discovered: {NOT_RECORDED}.")
    if not sentences:
        return NOT_RECORDED
    return " ".join(sentences)


def window_sentence(window: ContextWindow, shown: TimeShown) -> str:
    """The context window in words: what the person chose to share around the moments they marked."""
    opening = "The window shared, chosen by the person"
    if window.started_at is not None and window.ended_at is not None:
        return f"{opening}: from {shown.text(window.started_at)} to {shown.text(window.ended_at)}."
    if window.started_at is not None:
        return f"{opening}: everything from {shown.text(window.started_at)} on."
    assert window.ended_at is not None
    return f"{opening}: everything up to {shown.text(window.ended_at)}."


def where_text(report: IncidentReport, marked: list[HeaderEntry], redactor: Redactor, of_history: bool = False) -> str:
    """Part 3: the environment in the person's words, and the export's names for the moment's project and session.

    For history, an environment nobody gave is left out, and the part says
    "not recorded" only when it has nothing else to say.
    """
    sentences = []
    if report.environment is not None or not of_history:
        sentences.append(f"Environment: {persons_words(report.environment, redactor, of_history)}.")
    if marked:
        places = []
        for header_entry in marked:
            place = header_entry.session or "no session"
            if header_entry.project is not None:
                place = f"{header_entry.project}, {place}"
            if place not in places:
                places.append(place)
        if of_history:
            sentences.append(f"The moment is in {'; '.join(places)} of this export.")
        else:
            sentences.append(f"The moment is in {'; '.join(places)} (names that mean something only in this export).")
    if not sentences:
        return NOT_RECORDED
    return " ".join(sentences)


def who_acted_text(header_entries: list[HeaderEntry], of_history: bool = False) -> str:
    """Part 4: each application whose agent has entries, with its sessions and its entries by the agent.

    An application whose entries no rule labels yet (Antigravity's) is
    named with all its entries, and the header says they carry no actor
    label rather than leave the application out or count them as the
    agent's. An export of history says the same in plain words: its steps
    are the person's and the agent's together. It names each application
    as a person knows it, counts steps, and leaves out the model, which no
    export records.
    """
    sessions_by_application: dict[str, set[str]] = {}
    entries_by_application: dict[str, int] = {}
    unlabeled_applications: set[str] = set()
    for header_entry in header_entries:
        entry = header_entry.entry
        unlabeled = entry.source in UNLABELED_SOURCES
        if entry.actor != "ai" and not unlabeled:
            continue
        application = application_words(entry.source_application, of_history)
        if unlabeled:
            unlabeled_applications.add(application)
        entries_by_application[application] = entries_by_application.get(application, 0) + 1
        sessions = sessions_by_application.setdefault(application, set())
        if header_entry.session is not None:
            sessions.add(header_entry.session)
    if not entries_by_application:
        if of_history:
            return "no step by an agent is in this export."
        return "no entry by an agent is in this export."
    step_word = "steps" if of_history else "entries"
    descriptions = []
    for application in sorted(entries_by_application):
        session_count = counted(len(sessions_by_application[application]), "sessions")
        entry_count = counted(entries_by_application[application], step_word)
        if application in unlabeled_applications and of_history:
            descriptions.append(f"{application}: {session_count}, {entry_count}, {UNLABELED_STEPS_FOR_PEOPLE}")
        elif application in unlabeled_applications:
            descriptions.append(f"{application}: {session_count}, {entry_count}, which carry no actor label")
        else:
            descriptions.append(f"{application}: {session_count}, {entry_count} by the agent")
    if of_history:
        return "; ".join(descriptions) + "."
    return "; ".join(descriptions) + ". Model and version: not recorded in this export."


def application_words(source_application: str | None, of_history: bool = False) -> str:
    """An application as a person knows it, then goodall's word for it: `Codex (codex_tui)`.

    An export of history gives the name a person knows alone, `Codex`: its
    reader has no use for goodall's list.
    """
    if source_application is None:
        return NO_SOURCE_APPLICATION
    if source_application == OTHER_SOURCE_APPLICATION:
        if of_history:
            return "another application"
        return f"an application goodall does not list ({source_application})"
    for prefix, family in FAMILIES_BY_PREFIX:
        if source_application.startswith(prefix):
            if of_history:
                return family
            return f"{family} ({source_application})"
    return source_application


def harmed_text(report: IncidentReport, redactor: Redactor, of_history: bool = False) -> str:
    """Part 5: what was lost in the person's words, whether it can be undone, whether it was recovered.

    For history, an answer nobody gave is left out, and the part says "not
    recorded" only when none was given.
    """
    if not of_history:
        can_be_undone = NOT_RECORDED if report.can_be_undone == "unknown" else report.can_be_undone
        recovered = NOT_RECORDED if report.recovered == "unknown" else report.recovered
        return f"Lost: {persons_words(report.lost, redactor)}. Can be undone: {can_be_undone}. Recovered: {recovered}."
    sentences = []
    if report.lost is not None:
        sentences.append(f"Lost: {persons_words(report.lost, redactor, of_history)}.")
    if report.can_be_undone != "unknown":
        sentences.append(f"Can be undone: {report.can_be_undone}.")
    if report.recovered != "unknown":
        sentences.append(f"Recovered: {report.recovered}.")
    if not sentences:
        return NOT_RECORDED
    return " ".join(sentences)


def describe_entry(entry: TimelineEntry, of_history: bool = False) -> str:
    """An entry in words from goodall's fixed lists: its kind, its tool if any, and who produced it.

    An export of history calls an entry with no actor (Antigravity's, of
    kind `entry`) "a step", and says nothing of who took it, as "Who acted"
    says nothing of an actor label.
    """
    text = entry.kind.replace("_", " ")
    if entry.kind == "message_text":
        text = "message"
    if of_history and entry.kind == "entry":
        text = "step"
    if entry.tool is not None:
        text += f" ({entry.tool})"
    if entry.actor is None and of_history:
        return f"a {text}"
    actor = entry.actor or "nobody a rule could name"
    return f"a {text} by {actor_words(actor)}"


def actor_words(actor: str) -> str:
    """Who produced an entry, said in words."""
    if actor == "ai":
        return "the agent"
    if actor == "human":
        return "the person"
    if actor == "harness":
        return "the harness"
    return actor


def moment_text(
    report: IncidentReport, marked: list[HeaderEntry], header_entries: list[HeaderEntry], shown: TimeShown
) -> str:
    """Part 6: each marked entry, and the person's last action before it in the same session."""
    if not report.moments:
        return f"{NOT_RECORDED}: no moment was marked."
    if not marked:
        return f"{NOT_RECORDED}: the moment marked is not among the records exported."
    sentences = []
    for header_entry in marked:
        entry = header_entry.entry
        application = application_words(entry.source_application, shown.for_people)
        sentences.append(
            f"At {shown.text(entry.started_at)}, {describe_entry(entry, shown.for_people)}, in {application}, "
            "marked by the person as where it went wrong."
        )
        if shown.for_people and entry.source in UNLABELED_SOURCES:
            # No rule says which of its steps were the person's, so "not
            # recorded" would read as if the person did nothing.
            continue
        last_human = None
        for earlier in header_entries:
            if earlier.entry.started_at >= entry.started_at:
                break
            if earlier.session == header_entry.session and earlier.entry.actor == "human":
                last_human = earlier
        # An export of history says "step", as the setup page does.
        action = "step" if shown.for_people else "action"
        if last_human is None:
            sentences.append(f"The person's last {action} before it in that session: not recorded.")
        else:
            sentences.append(
                f"The person's last {action} before it in that session: "
                f"{describe_entry(last_human.entry, shown.for_people)} at "
                f"{shown.text(last_human.entry.started_at)}."
            )
    if len(report.moments) > len(marked):
        sentences.append("Another moment marked is not among the records exported.")
    return " ".join(sentences)


def afterwards_text(marked: list[HeaderEntry], header_entries: list[HeaderEntry], facts: ExportFacts) -> str:
    """Part 8: how many messages the agent wrote after the moment, in the moment's session, and what they are."""
    if not marked:
        return f"{NOT_RECORDED}: with no moment marked, there is no after."
    last_marked = marked[-1]
    count = 0
    for header_entry in header_entries:
        entry = header_entry.entry
        if entry.started_at <= last_marked.entry.started_at or header_entry.session != last_marked.session:
            continue
        if entry.actor == "ai" and entry.kind == "message_text":
            count += 1
    if count == 0:
        return "no message by the agent after the moment, in the same session."
    if count == 1:
        counted = "1 message by the agent after the moment, in the same session. It was"
        its = "Its"
    else:
        counted = f"{count} messages by the agent after the moment, in the same session. They were"
        its = "Their"
    where = f"{its} text is withheld: this export holds none."
    if facts.holds_agent_text:
        where = f"{its} text is in this export, redacted."
    return f"{counted} written after the fact, not a log of why it acted. {where}"


def evidence_text(facts: ExportFacts, holds_persons_words: bool) -> str:
    """Part 9: the sharing level, the counts, the redaction policy, and what was left out and why."""
    counts = []
    for what, count in facts.counts:
        counts.append(counted(count, what))
    sentences = [f"Sharing level: {facts.sharing_level}.", f"Holds {', '.join(counts)}."]
    if holds_persons_words:
        sentences.append(f"The person's words above passed redaction policy version {facts.redaction_policy_version}.")
    sentences.extend(facts.left_out)
    return " ".join(sentences)


def counted(count: int, what: str) -> str:
    """A count and what it counts, with the word made singular for one: `1 session`, `2 sessions`."""
    if count == 1 and what.endswith("ies"):
        return f"1 {what[:-3]}y"
    if count == 1 and what.endswith("s"):
        return f"1 {what[:-1]}"
    return f"{count} {what}"


def provenance_text(facts: ExportFacts, shown: TimeShown) -> str:
    """Part 10: goodall's version, when it was built, every rule version, and that the raw records are unchanged."""
    versions = []
    for name, version in sorted(facts.rule_versions.items()):
        versions.append(f"{name} {version}")
    built_at = facts.built_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    if shown.for_people:
        built_at = shown.text(facts.built_at)
    return (
        f"goodall {facts.goodall_version}, at {built_at}. Rules: {', '.join(versions)}. The raw records it was "
        "made from were read, not changed, and stay on this Mac as they were."
    )


# ---------------------------------------------------------------------------
# Failures and warnings


def incident_file_unreadable_failure(path: Path, problem: str) -> Failure:
    """The failure for an incident file goodall cannot use. It never quotes what the file holds."""
    return Failure(
        kind="incident_file_unreadable",
        what_happened=f"The incident file {path} {problem}. Nothing was exported.",
        why=(
            "The evidence header shows what the incident file says, and goodall will not guess at a part it "
            "cannot read."
        ),
        what_to_do_next=(
            "Fix the file, as docs/export/evidence-header.md describes, and run the export again; or leave out "
            "--incident to export with every part the person gives shown as not recorded."
        ),
    )


def incident_file_missing_failure(path: Path) -> Failure:
    """The failure for an `--incident` path with no file at it.

    It names the full path goodall looked at, because a bare file name is
    looked for in the folder the command was run from: the owner's hand test
    of 2026-12-12 ran it from ~/repos with the file in ~, and was told to fix
    a file that was not there. The setup page writes the file into
    ~/goodall-share/ (src/goodall/surfaces/history_share.py), so that is the
    example given.
    """
    return Failure(
        kind="incident_file_missing",
        what_happened=f"There is no file at {path.absolute()}. Nothing was exported.",
        why="goodall looks for a file name given without a folder in the folder the command is run from.",
        what_to_do_next=(
            "Give the incident file's full path, for example --incident ~/goodall-share/incident.toml, the folder "
            "the setup page writes it to, and run the export again; or leave out --incident to export with every "
            "part the person gives shown as not recorded."
        ),
    )


def moment_not_exported_warning() -> Failure:
    """The warning for a marked moment that is not among the entries this export holds."""
    return Failure(
        kind="incident_moment_not_exported",
        what_happened="A moment in the incident file is not among the records this export holds.",
        why="The export holds only what --since and --repo chose, or this eval's timeline.",
        what_to_do_next=(
            "Check the moment's address against goodall timeline --json, and the --since and --repo given. The "
            "export was written; the header says the moment is not among its records."
        ),
    )


def window_not_applied_warning() -> Failure:
    """The warning for an incident file's context window given to an export that does not cut to it."""
    return Failure(
        kind="incident_window_not_applied",
        what_happened="The incident file gives a context window, and this export was not cut to it.",
        why="Only goodall export metadata keeps just what happened inside the window. This one holds its whole range.",
        what_to_do_next=(
            "Check that this export holds no more than you mean to share; or make the export with goodall export "
            "metadata, which keeps only the window. The export was written."
        ),
    )
