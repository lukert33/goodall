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
9. What the evidence holds, by its sharing level, and what it withholds.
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
  with it, and running the export again by hand gives the same export.
  "When" names it. Since rules version 7 (goodall-5cxp) a window marks
  the steps to look at beside the moments and cuts nothing: every export
  holds the whole range chosen, as the owner asked on 2026-12-13. The
  context will matter again for the middle format, which is to redact the
  records of the highlighted steps only.
- Several highlights (goodall-q55e, incident file version 3, rules version
  5): the person highlights a step, or a range of steps, as many times as
  they need, and each highlight has a context window of its own. They are
  numbered in the order the file gives them, which is the order the person
  made them. "When" and "The moment" name each highlight by its number,
  and "When" names each one's context. "Evidence" counts the steps the
  highlights cover (`highlighted_entries`): every entry from a highlight's
  first step to its last, from every application, counted once however
  many highlights hold it. In memory every step
  a highlight names is also one of the report's `moments`, so the parts
  that only need the marked steps ("Where", "Said afterwards") read a
  version 2 file and a version 3 file the same way.
- A note on each highlight (goodall-5gct, incident file version 4, rules
  version 6): the person's own words about what a highlight shows. "The
  moment" gives it after that highlight's steps, redacted like the claim,
  even when the export does not hold the steps. It is a sentence of the
  header only, never a field of its own for a program to read, so an
  export's free text stays where the claim already is.
- Part 9 names the sharing level by what the export holds (goodall-kmq9,
  rules version 8). A metadata export was always called "metadata only",
  and said every note was withheld, while parts 1, 5 and 6 quoted the
  person's words and each highlight's note. What the person enters for an
  export is what they mean to share first, so the lowest tier is now
  "metadata, with what the person entered for this export", and "note"
  left the list of what is withheld. The export that makes the header
  gives the level and the sentences (goodall.export.metadata_export,
  evidence_header_of), from the SHARING_LEVEL_ values here.
- The tier of the highlighted steps' records (goodall-5rj.6, rules
  version 9) carries the agent's words for the steps a highlight covers,
  redacted, and only those. Part 9 names it by what it holds, and part 8,
  which counts the agent's messages after the moment, says how many of
  them are among those records (`ExportFacts.records_carried`), since the
  rest are still withheld. Which entries the highlights cover is decided
  here once (highlighted_entry_indexes), for the count part 9 gives and
  for the records the export carries, so the two always agree. Of those,
  the export carries the records of the sessions a highlight names by its
  first or last step only (highlighted_entry_indexes_in_named_sessions),
  and part 9 says how many it leaves as metadata.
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
EVIDENCE_HEADER_RULES_VERSION = "9"

# The version of the incident file's shape (ADR 0028: a file goodall
# cannot rebuild keeps its shape, and a new shape raises this). Version 2
# added the optional [window] (goodall-p1ma); a version 1 file is read by
# `incident_version_1_to_2`, in memory, and never rewritten. Version 3
# (goodall-q55e) replaced [[moment]] and [window] with numbered
# [[highlight]] tables, each with its own window; a version 2 file is read
# as it always was, its moments and window kept as they were. Version 4
# (goodall-5gct) added an optional `note` to each highlight; a version 3
# file is read as it is, since it gives no note.
INCIDENT_FILE_SCHEMA_VERSION = 4

# The name a person knows each family of agent apps by, from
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
    "highlight",
)
WINDOW_KEYS = ("started_at", "ended_at")
HIGHLIGHT_KEYS = ("first", "last", "window", "note")
# The keys only one version's shape has: version 3 moved the moments and the
# window into each [[highlight]].
VERSION_2_ONLY_KEYS = ("moment", "window")
VERSION_3_ONLY_KEYS = ("highlight",)
# The key a highlight gains in version 4.
VERSION_4_HIGHLIGHT_KEYS = ("note",)
MOMENT_KEYS = ("kept_in", "path", "position", "content_block", "kind", "file", "line")

# What part 9 calls the sharing level of a metadata export, by what it holds
# (goodall-kmq9, rules version 8). The lowest tier is no longer "metadata
# only" once the person entered anything for the export: their words and
# highlights are in it, first. A Scout export gives its own two levels
# (goodall.export.scout_export).
SHARING_LEVEL_METADATA_ONLY = "metadata only"
SHARING_LEVEL_WITH_ENTERED = "metadata, with what the person entered for this export"
SHARING_LEVEL_WITH_ENTERED_AND_RECORDED = (
    "metadata, with what the person entered for this export and the annotations they recorded at the time"
)
SHARING_LEVEL_WITH_RECORDED_ALONE = "metadata, with the annotations the person recorded at the time"
# The tier above (goodall-5rj.6, rules version 9): the records of the
# highlighted steps, redacted. A highlight is something the person entered,
# so this tier always holds what they entered too.
SHARING_LEVEL_WITH_ENTERED_AND_HIGHLIGHTED_RECORDS = (
    "metadata, with what the person entered for this export and the records of the highlighted steps"
)
SHARING_LEVEL_WITH_ENTERED_RECORDED_AND_HIGHLIGHTED_RECORDS = (
    "metadata, with what the person entered for this export, the annotations they recorded at the time, and the "
    "records of the highlighted steps"
)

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
class Highlight:
    """One step, or a range of steps, the person highlighted for investigators, with its own context (version 3).

    `number` counts from 1 in the order the incident file gives them, the
    order the person made them. `last` is None for a single step. `window`
    is the context the person chose to share around this highlight, or None
    when they chose none: then the highlight shares the export's whole range.
    `note` is the person's own words about this highlight, not yet
    redacted, or None when they wrote none (version 4).
    """

    number: int
    first: MarkedMoment
    last: MarkedMoment | None
    window: ContextWindow | None
    note: str | None = None


@dataclass(frozen=True)
class IncidentReport:
    """What the person said about the incident, read from their incident file.

    Every text is the person's own words, not yet redacted. None means the
    file did not give it.

    A version 2 file gives `moments` and one `window`. A version 3 file
    gives `highlights`, and `moments` then holds every step they name, in
    order: each highlight's first step, then its last.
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
    highlights: tuple[Highlight, ...] = ()


def entered_for_the_export(report: IncidentReport | None) -> bool:
    """True when the person entered anything for this export: words, a highlight, or a marked moment.

    That is what makes the lowest tier more than metadata, and part 9 says
    so only when it is true of this export.
    """
    if report is None:
        return False
    for words in (report.claim, report.environment, report.lost):
        if words is not None:
            return True
    return len(report.highlights) > 0 or len(report.moments) > 0


@dataclass(frozen=True)
class HeaderEntry:
    """One timeline entry as the header sees it: the entry, and the export's own names for its session and project."""

    entry: TimelineEntry
    session: str | None
    project: str | None


@dataclass(frozen=True)
class ExportFacts:
    """What the export itself is, for parts 9 and 10.

    - `sharing_level` is one of the SHARING_LEVEL_ values above for a
      metadata export, or a Scout export's own "redacted" or "full text,
      not redacted".
    - `holds_agent_text` says whether the agent's own words are in the
      export, redacted: true for a redacted Scout export.
    - `counts` are (what, how many) pairs, in the order shown.
    - `left_out` are sentences, each saying what was left out and why.
    - `of_history` is true for an export of the agent history on one Mac,
      with no eval: its header is worded for a person (the module's
      docstring says how).
    - `records_carried` are the places, in the header's entries, of the
      entries whose record the export carries, redacted: the highlighted
      steps', in the tier that holds them. Empty otherwise.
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
    records_carried: frozenset[int] = frozenset()


@dataclass
class EvidenceHeader:
    """The ten parts, each a label and its text, and the warnings met while building them.

    `holds_persons_words` is true when a part quotes words the person gave
    in their incident file, so an export can say it holds that text.
    `highlighted_entries` is how many of the exported entries the
    incident file's highlights cover (highlighted_entry_indexes).
    """

    parts: list[tuple[str, str]]
    holds_persons_words: bool = False
    highlighted_entries: int = 0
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
        moments.append(marked_moment_of(moment))
    highlights = []
    for number, table in enumerate(document.get("highlight", []), start=1):
        first = marked_moment_of(table["first"])
        moments.append(first)
        last = None
        if "last" in table:
            last = marked_moment_of(table["last"])
            moments.append(last)
        highlights.append(Highlight(number, first, last, window_of(table), table.get("note")))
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
        highlights=tuple(highlights),
    )


def marked_moment_of(moment: dict[str, Any]) -> MarkedMoment:
    """One step, by its event address or by its file and line, from a table `moment_problem` passed."""
    if "file" in moment:
        return MarkedMoment(
            kept_in="",
            path=PurePosixPath(),
            position=moment["line"],
            content_block=moment.get("content_block"),
            kind=moment.get("kind"),
            file=Path(moment["file"]),
        )
    return MarkedMoment(
        kept_in=moment["kept_in"],
        path=PurePosixPath(moment["path"]),
        position=moment["position"],
        content_block=moment.get("content_block"),
        kind=moment.get("kind"),
    )


def window_of(document: dict[str, object]) -> ContextWindow | None:
    """The context window of an incident file, or of one of its highlights, or None when it gives none.

    `document` has passed `incident_problem`.
    """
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
    if version == 3:
        # Version 4 only added a highlight's note, so a version 3 file is
        # read as it is. One that gives a note was written for version 4.
        highlights = document.get("highlight", [])
        if isinstance(highlights, list):
            for number, highlight in enumerate(highlights, start=1):
                if not isinstance(highlight, dict):
                    continue
                for key in VERSION_4_HIGHLIGHT_KEYS:
                    if key in highlight:
                        return f"says highlight {number} gives {key}, which needs schema_version = 4"
    if version == 2:
        # Version 3 moved the moments and the window into each highlight. A
        # version 2 file is read in its own shape (`incident_problem`), since
        # its moments, sharing one window, are not highlights the person made.
        for key in VERSION_3_ONLY_KEYS:
            if key in document:
                return f"gives [[{key}]], which needs schema_version = 3"
    return document


def incident_version_1_to_2(document: dict[str, Any]) -> dict[str, Any] | str:
    """Read a version 1 incident file as version 2, which only added the optional [window].

    A version 1 file that gives a [window] was written for version 2 and
    names the wrong version, so it is refused with what to write instead:
    reading the window anyway would leave the version saying nothing.
    """
    if "window" in document:
        return "gives a [window], which needs schema_version = 2"
    if "highlight" in document:
        return "gives [[highlight]], which needs schema_version = 3"
    upgraded = dict(document)
    upgraded["schema_version"] = 2
    return upgraded


def incident_problem(document: dict[str, object]) -> str | None:
    """What is wrong with an incident file's contents, said without quoting them, or None."""
    for key in document:
        if key not in INCIDENT_KEYS:
            return f"has a key goodall does not know, {key!r}"
    version = document.get("schema_version")
    if version not in (2, 3, INCIDENT_FILE_SCHEMA_VERSION) or isinstance(version, bool):
        return f"does not say schema_version = {INCIDENT_FILE_SCHEMA_VERSION}"
    if version != 2:
        for key in VERSION_2_ONLY_KEYS:
            if key in document:
                return f"gives {key}, which version {version} gives inside each [[highlight]] instead"
    for key in ("claim", "environment", "lost"):
        problem = words_problem(document, key)
        if problem is not None:
            return problem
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
        problem = window_problem(document["window"])
        if problem is not None:
            return problem
    highlights = document.get("highlight", [])
    if not isinstance(highlights, list):
        return "gives highlight as something other than a list of [[highlight]] tables"
    for number, highlight in enumerate(highlights, start=1):
        problem = highlight_problem(highlight)
        if problem is not None:
            return f"says highlight {number} {problem}"
    return None


def highlight_problem(highlight: object) -> str | None:
    """What is wrong with one [[highlight]] table, said after its number, or None."""
    if not isinstance(highlight, dict):
        return "is not a [[highlight]] table"
    for key in highlight:
        if key not in HIGHLIGHT_KEYS:
            return f"has a key goodall does not know, {key!r}"
    if "first" not in highlight:
        return "has no first step"
    for key in ("first", "last"):
        if key not in highlight:
            continue
        problem = moment_problem(highlight[key], noun="step")
        if problem is not None:
            return problem
    problem = words_problem(highlight, "note")
    if problem is not None:
        return problem
    if "window" in highlight:
        return window_problem(highlight["window"])
    return None


def words_problem(table: dict[str, object], key: str) -> str | None:
    """What is wrong with the person's words under `key` in `table`, which may leave them out, or None."""
    if key not in table:
        return None
    value = table[key]
    if not isinstance(value, str) or not value.strip():
        return f"gives {key} as something other than words"
    if len(value) > MAXIMUM_WORDS_CHARACTERS:
        return f"gives {key} in more than {MAXIMUM_WORDS_CHARACTERS} characters"
    return None


def window_problem(window: object) -> str | None:
    """What is wrong with a [window] table, or None."""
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


def moment_problem(moment: object, noun: str = "moment") -> str | None:
    """What is wrong with one [[moment]] table, or with a highlight's step when `noun` is "step", or None."""
    if not isinstance(moment, dict):
        if noun == "moment":
            return "gives a moment that is not a [[moment]] table"
        return f"gives a {noun} that is not a table"
    for key in moment:
        if key not in MOMENT_KEYS:
            return f"has a {noun} with a key goodall does not know, {key!r}"
    for key in ("content_block", "line"):
        if key in moment and (not isinstance(moment[key], int) or isinstance(moment[key], bool)):
            return f"has a {noun} whose {key} is not a whole number"
    if "kind" in moment and not isinstance(moment["kind"], str):
        return f"has a {noun} whose kind is not a word"
    if "file" in moment:
        # Given by file and line, as goodall report shows a moment.
        for key in ("kept_in", "path", "position"):
            if key in moment:
                return f"has a {noun} that gives both file and {key}; give file and line, or kept_in, path and position"
        if not isinstance(moment["file"], str) or not moment["file"]:
            return f"has a {noun} whose file is not a path"
        if "line" not in moment:
            return f"has a {noun} with a file and no line"
        return None
    if "line" in moment:
        return f"has a {noun} with a line and no file"
    if moment.get("kept_in") not in KEPT_IN:
        return f"has a {noun} whose kept_in is not one goodall timeline --json gives"
    if not isinstance(moment.get("path"), str) or not moment["path"]:
        return f"has a {noun} with no path"
    if "position" not in moment:
        return f"has a {noun} with no position"
    if not isinstance(moment["position"], int) or isinstance(moment["position"], bool):
        return f"has a {noun} whose position is not a whole number"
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
    for highlight in report.highlights:
        if highlight.note is not None:
            header.holds_persons_words = True
    time_zone = None
    if report.time_zone is not None:
        time_zone = zone_named(report.time_zone)
    shown = TimeShown(time_zone, facts.of_history)

    marked: list[HeaderEntry] = []
    for given_moment in report.moments:
        found = exported_entry_at(given_moment, header_entries, folders)
        if found is None:
            header.warnings.append(moment_not_exported_warning())
        elif found not in marked:
            marked.append(found)
    marked.sort(key=lambda header_entry: header_entry.entry.started_at)
    found_highlights = []
    for highlight in report.highlights:
        first = exported_entry_at(highlight.first, header_entries, folders)
        last = first
        if highlight.last is not None:
            last = exported_entry_at(highlight.last, header_entries, folders)
        found_highlights.append(FoundHighlight(highlight, first, last))

    of_history = facts.of_history
    header.parts.append((LABEL_CLAIMED, persons_words(report.claim, redactor, of_history)))
    header.highlighted_entries = len(covered_by_highlights(found_highlights, header_entries))
    if found_highlights:
        header.parts.append((LABEL_WHEN, highlights_when_text(report, found_highlights, header_entries, shown)))
    else:
        header.parts.append((LABEL_WHEN, when_text(report, marked, header_entries, shown, report.window)))
    header.parts.append((LABEL_WHERE, where_text(report, marked, redactor, of_history)))
    header.parts.append((LABEL_WHO_ACTED, who_acted_text(header_entries, of_history)))
    header.parts.append((LABEL_HARMED, harmed_text(report, redactor, of_history)))
    if found_highlights:
        header.parts.append((LABEL_MOMENT, highlights_moment_text(found_highlights, header_entries, shown, redactor)))
    else:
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
    highlighted = header.highlighted_entries if found_highlights else None
    header.parts.append((LABEL_EVIDENCE, evidence_text(facts, header.holds_persons_words, highlighted)))
    header.parts.append((LABEL_PROVENANCE, provenance_text(facts, shown)))
    return header


@dataclass(frozen=True)
class FoundHighlight:
    """A highlight and the exported entries at its first and last step, each None when the export does not hold it.

    For a highlight of a single step, `last` is the same entry as `first`.
    """

    highlight: Highlight
    first: HeaderEntry | None
    last: HeaderEntry | None

    def is_one_step(self) -> bool:
        """True when the highlight names one step, or a range whose first and last step are the same entry."""
        return self.highlight.last is None or self.first == self.last


def highlighted_entry_indexes(
    report: IncidentReport | None, header_entries: list[HeaderEntry], folders: dict[str, list[Path]] | None = None
) -> list[int]:
    """The places, in `header_entries`, of the entries the report's highlights cover, in order.

    The metadata export carries the records of these entries in the tier
    that holds them; build_evidence_header counts the same ones.
    """
    return sorted(covered_by_highlights(found_highlights_of(report, header_entries, folders), header_entries))


def highlighted_entry_indexes_in_named_sessions(
    report: IncidentReport | None, header_entries: list[HeaderEntry], folders: dict[str, list[Path]] | None = None
) -> set[int]:
    """The places of the highlighted entries in a session a highlight names by its first or last step.

    A range covers every application's steps in its stretch of time
    (covered_by_highlights), so it can cover the steps of a session working
    in parallel, in another project. Counting them is harmless; carrying
    their words is not, so the metadata export carries the records of
    these entries only (the coordinator's default on goodall-5rj.6). A
    highlight of one step names that step, whatever its session.
    """
    named: set[int] = set()
    for found in found_highlights_of(report, header_entries, folders):
        if found.first is None or found.last is None:
            continue
        sessions = {found.first.session, found.last.session} - {None}
        for index in covered_by_highlights([found], header_entries):
            if found.is_one_step() or header_entries[index].session in sessions:
                named.add(index)
    return named


def found_highlights_of(
    report: IncidentReport | None, header_entries: list[HeaderEntry], folders: dict[str, list[Path]] | None
) -> list[FoundHighlight]:
    """Each of the report's highlights, with the exported entries at its first and last step."""
    if report is None:
        return []
    found_highlights = []
    for highlight in report.highlights:
        first = exported_entry_at(highlight.first, header_entries, folders)
        last = first
        if highlight.last is not None:
            last = exported_entry_at(highlight.last, header_entries, folders)
        found_highlights.append(FoundHighlight(highlight, first, last))
    return found_highlights


def covered_by_highlights(found_highlights: list[FoundHighlight], header_entries: list[HeaderEntry]) -> set[int]:
    """The places of the exported entries the highlights cover: each from its first step to its last, once each.

    A highlight of one step covers that step. For a range, every
    application's entries between its first and last step's times count, because a
    highlight is a stretch of time the person pointed at, and the steps of
    another application in it are part of what they saw. A highlight whose
    steps the export does not hold covers nothing.
    """
    covered: set[int] = set()
    for found in found_highlights:
        if found.first is None or found.last is None:
            continue
        if found.is_one_step():
            # A step alone covers itself, not the other steps that started in the same second.
            covered.add(header_entries.index(found.first))
            continue
        earlier_at = min(found.first.entry.started_at, found.last.entry.started_at)
        later_at = max(found.first.entry.started_at, found.last.entry.started_at)
        for index, header_entry in enumerate(header_entries):
            if earlier_at <= header_entry.entry.started_at <= later_at:
                covered.add(index)
    return covered


def exported_entry_at(
    given_moment: MarkedMoment, header_entries: list[HeaderEntry], folders: dict[str, list[Path]] | None
) -> HeaderEntry | None:
    """The exported entry at a marked or highlighted step, or None when the export does not hold it."""
    moment = given_moment.placed_in(folders or {})
    for header_entry in header_entries:
        if moment.matches(header_entry.entry):
            return header_entry
    return None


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
    """Part 2: the marked moment or moments, the context chosen, the range of the records, and the day discovered.

    `window` is the context the person chose around the moments, or None
    when they chose none. It marks; it cuts nothing (rule 10). For history, a sentence that would only say "not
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


def highlights_when_text(
    report: IncidentReport,
    found_highlights: list[FoundHighlight],
    header_entries: list[HeaderEntry],
    shown: TimeShown,
) -> str:
    """Part 2 for a version 3 incident file: each highlight by its number, with its context, then as `when_text`."""
    step_word = "step" if shown.for_people else "entry"
    steps_word = "steps" if shown.for_people else "entries"
    sentences = []
    for found in found_highlights:
        number = found.highlight.number
        if found.first is None or found.last is None:
            sentences.append(f"Highlight {number}: not among the records exported.")
            continue
        if found.is_one_step():
            sentence = f"Highlight {number}: the {step_word} at {shown.text(found.first.entry.started_at)}"
        else:
            # The file may give the range's ends in either order; the header reads forward in time.
            earlier_at = min(found.first.entry.started_at, found.last.entry.started_at)
            later_at = max(found.first.entry.started_at, found.last.entry.started_at)
            first = shown.text(earlier_at)
            last = shown.text(later_at)
            sentence = f"Highlight {number}: the {steps_word} from {first} to {last}"
            if first == last:
                # Steps seconds apart share a minute, and "from 18:20 to 18:20" would read as a mistake.
                sentence = f"Highlight {number}: the {steps_word} at {first}"
        window = found.highlight.window
        if window is not None:
            sentence += "; " + window_sentence(window, shown, "context chosen by the person")
        else:
            sentence += "."
        sentences.append(sentence)
    rest = when_text(report, [], header_entries, shown)
    if rest.startswith("The moment: not recorded. "):
        rest = rest.removeprefix("The moment: not recorded. ")
    if rest != NOT_RECORDED:
        sentences.append(rest)
    return " ".join(sentences)


def window_sentence(window: ContextWindow, shown: TimeShown, opening: str = "The context chosen by the person") -> str:
    """The context window in words: the steps the person chose to look at around the moments they marked."""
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
        last_action = last_action_sentence(header_entry, header_entries, shown)
        if last_action is not None:
            sentences.append(last_action)
    if len(report.moments) > len(marked):
        sentences.append("Another moment marked is not among the records exported.")
    return " ".join(sentences)


def highlights_moment_text(
    found_highlights: list[FoundHighlight], header_entries: list[HeaderEntry], shown: TimeShown, redactor: Redactor
) -> str:
    """Part 6 for a version 3 or 4 incident file: each highlight's first and last step, by its number, and its note.

    Each step is described as `moment_text` describes a marked one, with
    the person's last action before it in its session. A highlight's note
    (version 4) follows its steps, redacted, and is shown even when the
    export does not hold the steps: it is what the person said, and still
    tells an investigator what to look for.
    """
    sentences = []
    for found in found_highlights:
        sentences.extend(one_highlight_sentences(found, header_entries, shown))
        note = found.highlight.note
        if note is not None:
            number = found.highlight.number
            sentences.append(f"Note on highlight {number}: {persons_words(note, redactor, shown.for_people)}.")
    return " ".join(sentences)


def one_highlight_sentences(found: FoundHighlight, header_entries: list[HeaderEntry], shown: TimeShown) -> list[str]:
    """One highlight's steps in words for part 6, each with the person's last action before it."""
    number = found.highlight.number
    if found.first is None or found.last is None:
        return [f"Highlight {number}: not among the records exported."]
    sentences = []
    if found.is_one_step():
        steps = [(found.first, "highlighted by the person")]
    else:
        steps = [
            (found.first, "the first step highlighted by the person"),
            (found.last, "the last step highlighted by the person"),
        ]
    for header_entry, what in steps:
        entry = header_entry.entry
        application = application_words(entry.source_application, shown.for_people)
        sentences.append(
            f"Highlight {number}, at {shown.text(entry.started_at)}, "
            f"{describe_entry(entry, shown.for_people)}, in {application}, {what}."
        )
        last_action = last_action_sentence(header_entry, header_entries, shown)
        if last_action is not None:
            sentences.append(last_action)
    return sentences


def last_action_sentence(header_entry: HeaderEntry, header_entries: list[HeaderEntry], shown: TimeShown) -> str | None:
    """The person's last action before this entry in its session, in words; None for history's Antigravity steps.

    No rule says which of Antigravity's steps were the person's, so "not
    recorded" would read as if the person did nothing.
    """
    entry = header_entry.entry
    if shown.for_people and entry.source in UNLABELED_SOURCES:
        return None
    last_human = None
    for earlier in header_entries:
        if earlier.entry.started_at >= entry.started_at:
            break
        if earlier.session == header_entry.session and earlier.entry.actor == "human":
            last_human = earlier
    # An export of history says "step", as the setup page does.
    action = "step" if shown.for_people else "action"
    if last_human is None:
        return f"The person's last {action} before it in that session: not recorded."
    return (
        f"The person's last {action} before it in that session: "
        f"{describe_entry(last_human.entry, shown.for_people)} at {shown.text(last_human.entry.started_at)}."
    )


def afterwards_text(marked: list[HeaderEntry], header_entries: list[HeaderEntry], facts: ExportFacts) -> str:
    """Part 8: how many messages the agent wrote after the moment, in the moment's session, and what they are."""
    if not marked:
        return f"{NOT_RECORDED}: with no moment marked, there is no after."
    last_marked = marked[-1]
    count = 0
    carried = 0
    for index, header_entry in enumerate(header_entries):
        entry = header_entry.entry
        if entry.started_at <= last_marked.entry.started_at or header_entry.session != last_marked.session:
            continue
        if entry.actor == "ai" and entry.kind == "message_text":
            count += 1
            if index in facts.records_carried:
                carried += 1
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
    elif carried == count:
        as_what = "the record of a highlighted step" if count == 1 else "the records of highlighted steps"
        where = f"{its} text is in this export, redacted, as {as_what}."
    elif carried > 0:
        where = (
            f"The text of {carried} of them is in this export, redacted, as a highlighted step's record; the rest "
            "is withheld."
        )
    return f"{counted} written after the fact, not a log of why it acted. {where}"


def evidence_text(facts: ExportFacts, holds_persons_words: bool, highlighted: int | None = None) -> str:
    """Part 9: the sharing level, the counts, the redaction policy, and what was left out and why.

    `highlighted` is how many of the entries the highlights cover, or None
    when the incident file gives no highlights. It is said beside the
    count of all entries so the two cannot be taken for each other
    (goodall-5cxp: a person read the highlighted steps as the whole export).
    """
    counts = []
    for what, count in facts.counts:
        counts.append(counted(count, what))
    sentences = [f"Sharing level: {facts.sharing_level}.", f"Holds {', '.join(counts)}."]
    if highlighted is not None and facts.counts:
        steps_word = facts.counts[0][0]
        verb = "is" if highlighted == 1 else "are"
        sentences.append(f"{highlighted} of those {steps_word} {verb} highlighted.")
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
    ~/goodall-exports/ (src/goodall/surfaces/history_share.py), so that is the
    example given.
    """
    return Failure(
        kind="incident_file_missing",
        what_happened=f"There is no file at {path.absolute()}. Nothing was exported.",
        why="goodall looks for a file name given without a folder in the folder the command is run from.",
        what_to_do_next=(
            "Give the incident file's full path, for example --incident ~/goodall-exports/<name>.incident.toml, in "
            "the folder the setup page writes it to, and run the export again; or leave out --incident to export "
            "with every part the person gives shown as not recorded."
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
