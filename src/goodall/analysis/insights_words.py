"""What goodall insights gives an agent: the chosen days' turns, redacted, newest first, cut to fit a limit.

Called by goodall.analysis.insights_command once the person has approved
the request on the page. The command reads each session's words
(goodall.attribution.session_words); this module keeps the turns inside
the chosen days, redacts them, orders the sessions, cuts them to the size
limit, and writes them as text or as the `--json` document whose shape is
in docs/analysis/insights-command.md.

Decisions a reader would otherwise reverse-engineer (defaults the analysis
seat took for the owner on goodall-4ev6.12):

- Only turns stamped inside the chosen days are given. A session that
  crosses the edge of the range gives only its part inside it. Less is
  given, and it matches the page's sentence, which names the days.
- Sessions go newest first, by their last turn given, and each is added
  whole while the output still fits. The first that does not fit, and
  every older one, is left out, so what is given is always the most recent
  stretch of work. Only when the newest session alone does not fit are its
  own turns given newest first, as many as fit.
- The limit is measured on what is printed, the notice of what was cut
  included: characters for Claude Code, UTF-8 bytes otherwise (the spike's
  Q2, docs/analysis/insights-command-spike.md). A notice that names more
  sessions and days than fit names the first ones and counts the rest.
- Redaction is the export's one shared policy (goodall.export.redaction,
  ADR 0017), run over every prompt, every reply and the project folder.
  Session ids and tool names are not redacted: ids say what was given, and
  tool names come from goodall's own list.

Standard library only.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date

from goodall.attribution.session_words import (
    SESSION_WORDS_RULES_VERSION,
    TURN_PROMPT,
    TURN_REPLY,
    SessionWords,
    Turn,
)
from goodall.capture.backfill_inventory import Selection
from goodall.export.redaction import REDACTION_POLICY_VERSION, Redactor

# The version of the `--json` document's shape. Raise it when a key changes meaning or goes.
INSIGHTS_VERSION = 1

# How a limit is measured.
CHARACTERS = "characters"
UTF8_BYTES = "bytes"

# The spike's limits (Q2): Claude Code shows about 30,000 characters inline;
# Codex cuts past 10,000 bytes, and goodall cannot tell the others' limits.
CLAUDE_CODE_LIMIT_CHARACTERS = 25_000
OTHER_LIMIT_BYTES = 8_000

# What each kind of turn is called in the text.
TURN_NAMES = {TURN_PROMPT: "Prompt", TURN_REPLY: "Reply"}


@dataclass(frozen=True)
class Limit:
    """The most the output may hold, and whether it is counted in characters or UTF-8 bytes."""

    size: int
    unit: str


def limit_for(asking_app_source: str | None) -> Limit:
    """Claude Code's limit when Claude Code is named as the asking app, and the smaller one otherwise."""
    if asking_app_source == "claude":
        return Limit(CLAUDE_CODE_LIMIT_CHARACTERS, CHARACTERS)
    return Limit(OTHER_LIMIT_BYTES, UTF8_BYTES)


def size_of(text: str, limit: Limit) -> int:
    """How big `text` is, counted the way `limit` counts."""
    if limit.unit == CHARACTERS:
        return len(text)
    return len(text.encode("utf-8"))


@dataclass
class SessionToGive:
    """One session's turns inside the days. `project` is its folder as a person reads it; None for Antigravity."""

    app_family: str
    app_name: str
    session_id: str
    project: str | None
    turns: list[Turn]

    def last_turn_at(self) -> date | None:
        if not self.turns:
            return None
        return self.turns[-1].at.date()


@dataclass(frozen=True)
class CutInside:
    """The one session whose own turns were cut: how many of its oldest turns were not given, and their days."""

    app_family: str
    session_id: str
    turns_left_out: int
    days: tuple[date, ...]


@dataclass
class Cut:
    """What the limit left out: whole sessions, and the older turns of the newest session when it was cut.

    `names_shown` is how many sessions and days the notice names; None
    names every one. It is lowered only when the notice itself would not fit.
    """

    limit: Limit
    sessions_left_out: list[SessionToGive] = field(default_factory=list)
    cut_inside: CutInside | None = None
    names_shown: int | None = None

    def days_left_out(self) -> list[date]:
        """Every local day that holds a turn the cut left out."""
        days: set[date] = set()
        for left_out in self.sessions_left_out:
            for turn in left_out.turns:
                days.add(local_day(turn))
        if self.cut_inside is not None:
            days.update(self.cut_inside.days)
        return sorted(days)


@dataclass
class InsightsWords:
    """Everything goodall insights gives for one approved request, before or after the cut."""

    first_day: date
    last_day: date
    asking_app: str | None
    sessions: list[SessionToGive]
    left_out: dict[str, int]
    problems: list[str]
    cut: Cut | None = None


def local_day(turn: Turn) -> date:
    """The day a turn was written, in this Mac's local time, as the days were chosen."""
    return turn.at.astimezone().date()


def turns_inside(words: SessionWords, selection: Selection) -> tuple[list[Turn], int]:
    """The session's turns stamped inside the selection's days, and how many were outside them."""
    kept = []
    outside = 0
    for turn in words.turns:
        if selection.holds(turn.at):
            kept.append(turn)
        else:
            outside += 1
    return kept, outside


def redacted(session: SessionToGive, redactor: Redactor) -> SessionToGive:
    """A copy of `session` with its project and every prompt and reply passed through the redaction policy."""
    turns = []
    for turn in session.turns:
        if turn.text is None:
            turns.append(turn)
        else:
            turns.append(replace(turn, text=redactor.redact_text(turn.text)))
    project = None
    if session.project is not None:
        project = redactor.redact_text(session.project)
    return replace(session, project=project, turns=turns)


def newest_first(sessions: list[SessionToGive]) -> list[SessionToGive]:
    """Sessions in the order they are given: the one with the latest turn first."""
    with_turns = []
    for session in sessions:
        if session.turns:
            with_turns.append(session)
    return sorted(with_turns, key=lambda session: session.turns[-1].at, reverse=True)


# ---------------------------------------------------------------------------
# The cut
# ---------------------------------------------------------------------------


def cut_to_fit(words: InsightsWords, limit: Limit, render: Callable[[InsightsWords], str]) -> InsightsWords:
    """`words` with as many of its sessions, newest first, as fit `limit` once rendered by `render`.

    `words.sessions` must already be newest first. Returns the words to
    print, with `cut` saying what was left out, or None when nothing was.
    """
    every_session = words.sessions
    given: list[SessionToGive] = []
    for index, session in enumerate(every_session):
        trial = with_cut(words, [*given, session], every_session[index + 1 :], None, limit)
        if not fits(render(trial), limit):
            break
        given.append(session)
    if len(given) == len(every_session):
        return replace(words, cut=None)
    if given:
        return named_to_fit(with_cut(words, given, every_session[len(given) :], None, limit), limit, render)
    return named_to_fit(cut_inside_newest(words, limit, render), limit, render)


def cut_inside_newest(words: InsightsWords, limit: Limit, render: Callable[[InsightsWords], str]) -> InsightsWords:
    """The newest session's own turns, newest first, as many as fit, and every other session left out."""
    newest = words.sessions[0]
    older = words.sessions[1:]
    kept: list[Turn] = []
    for turn in reversed(newest.turns):
        trial_turns = [turn, *kept]
        trial = with_cut(words, [replace(newest, turns=trial_turns)], older, (newest, trial_turns), limit)
        if not fits(render(trial), limit):
            break
        kept = trial_turns
    given: list[SessionToGive] = []
    if kept:
        given.append(replace(newest, turns=kept))
    return with_cut(words, given, older, (newest, kept), limit)


def with_cut(
    words: InsightsWords,
    given: list[SessionToGive],
    left_out: list[SessionToGive],
    newest_cut: tuple[SessionToGive, list[Turn]] | None,
    limit: Limit,
) -> InsightsWords:
    """`words` giving `given`, with the cut notice for what is left out; no notice when nothing is."""
    cut_inside = None
    if newest_cut is not None:
        newest, kept = newest_cut
        not_given = newest.turns[: len(newest.turns) - len(kept)]
        days = set()
        for turn in not_given:
            days.add(local_day(turn))
        if not_given:
            cut_inside = CutInside(newest.app_family, newest.session_id, len(not_given), tuple(sorted(days)))
    if not left_out and cut_inside is None:
        return replace(words, sessions=given, cut=None)
    return replace(words, sessions=given, cut=Cut(limit, list(left_out), cut_inside))


def named_to_fit(words: InsightsWords, limit: Limit, render: Callable[[InsightsWords], str]) -> InsightsWords:
    """`words` with its notice naming fewer sessions and days, halving, until the output fits.

    Only a cut of hundreds of sessions needs this: the notice alone is then
    larger than the limit. The notice still counts every one.
    """
    if words.cut is None or fits(render(words), limit):
        return words
    names_shown = max(len(words.cut.sessions_left_out), len(words.cut.days_left_out()))
    while names_shown > 0:
        names_shown = names_shown // 2
        trial = replace(words, cut=replace(words.cut, names_shown=names_shown))
        if fits(render(trial), limit):
            return trial
    return replace(words, cut=replace(words.cut, names_shown=0))


def fits(text: str, limit: Limit) -> bool:
    return size_of(text, limit) <= limit.size


# ---------------------------------------------------------------------------
# The text
# ---------------------------------------------------------------------------


def text_of(words: InsightsWords) -> str:
    """The words as plain text, for the agent that asked: a header, each session, then what was left out."""
    lines = [
        f"Words of {count_of(len(words.sessions), 'session')} from {words.first_day.isoformat()} to "
        f"{words.last_day.isoformat()}, which the person approved on goodall's page.",
        "Each prompt is the person's and each reply is the agent's. Each tool call is named, and its input and "
        "output are left out.",
        f"Goodall's export redaction policy, version {REDACTION_POLICY_VERSION}, ran over these words first: a "
        "word in square brackets, such as [EMAIL_1], stands for what it replaced.",
    ]
    for session in words.sessions:
        lines.append("")
        heading = f"## {session.app_name} session {session.session_id}"
        if session.project is not None:
            heading += f", in {session.project}"
        lines.append(heading)
        for turn in session.turns:
            lines.append("")
            lines.extend(turn_lines(turn))
    lines.extend(cut_lines(words.cut))
    lines.extend(left_out_lines(words.left_out))
    if words.problems:
        lines.append("")
        lines.append("## Not everything could be read")
        lines.extend(words.problems)
    return "\n".join(lines) + "\n"


def turn_lines(turn: Turn) -> list[str]:
    """One turn: a line saying what it is and when, then its words."""
    when = turn.at.astimezone().strftime("%Y-%m-%d %H:%M")
    if turn.text is None:
        return [f"### Tool call, {when}: {turn.tool}"]
    return [f"### {TURN_NAMES.get(turn.kind, turn.kind)}, {when}", turn.text]


def cut_lines(cut: Cut | None) -> list[str]:
    """The notice of what the limit left out, naming each session and day up to `names_shown`."""
    if cut is None:
        return []
    lines = ["", "## Cut to fit"]
    lines.append(
        f"Goodall gives at most {cut.limit.size:,} {cut.limit.unit} at a time, so it gave the newest sessions "
        "and left out the older ones."
    )
    if cut.cut_inside is not None:
        lines.append(
            f"Session {cut.cut_inside.session_id} alone was larger than that, so only its newest turns were "
            f"given. Older turns left out: {cut.cut_inside.turns_left_out}."
        )
    if cut.sessions_left_out:
        names = []
        for left_out in cut.sessions_left_out:
            names.append(f"{left_out.app_name} {left_out.session_id}")
        lines.append(f"Sessions left out ({len(names)}): " + named_up_to(names, cut.names_shown) + ".")
    days = []
    for day in cut.days_left_out():
        days.append(day.isoformat())
    lines.append(f"Days with turns left out ({len(days)}): " + named_up_to(days, cut.names_shown) + ".")
    lines.append("To read them, the person can ask again for fewer days.")
    return lines


def named_up_to(names: list[str], names_shown: int | None) -> str:
    """The names, or the first `names_shown` of them and how many more."""
    if names_shown is None or names_shown >= len(names):
        return ", ".join(names)
    shown = ", ".join(names[:names_shown])
    more = f"and {len(names) - names_shown} more"
    if not shown:
        return more
    return f"{shown}, {more}"


def left_out_lines(left_out: dict[str, int]) -> list[str]:
    """What was left out before the cut, by reason, counted; nothing when nothing was."""
    reasons = []
    for reason, count in left_out.items():
        if count:
            reasons.append(f"{reason}: {count}")
    if not reasons:
        return []
    return ["", "## Left out", *reasons]


def count_of(count: int, noun: str) -> str:
    """ "1 session" or "3 sessions"."""
    if count == 1:
        return f"1 {noun}"
    return f"{count} {noun}s"


# ---------------------------------------------------------------------------
# The JSON document
# ---------------------------------------------------------------------------


def document_of(words: InsightsWords) -> dict[str, object]:
    """The `--json` document, insights_version 1 (docs/analysis/insights-command.md)."""
    sessions: list[object] = []
    for session in words.sessions:
        turns: list[object] = []
        for turn in session.turns:
            turns.append(
                {
                    "at": turn.at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "kind": turn.kind,
                    "text": turn.text,
                    "tool": turn.tool,
                }
            )
        sessions.append(
            {
                "app_family": session.app_family,
                "session_id": session.session_id,
                "project": session.project,
                "turns": turns,
            }
        )
    return {
        "insights_version": INSIGHTS_VERSION,
        "outcome": "given",
        "first_day": words.first_day.isoformat(),
        "last_day": words.last_day.isoformat(),
        "asking_app": words.asking_app,
        "sessions": sessions,
        "left_out": dict(words.left_out),
        "cut": cut_document(words.cut),
        "problems": list(words.problems),
        "redaction_policy_version": REDACTION_POLICY_VERSION,
        "session_words_rules_version": SESSION_WORDS_RULES_VERSION,
    }


def cut_document(cut: Cut | None) -> dict[str, object] | None:
    """The cut as JSON, naming sessions and days as the text does; None when nothing was cut."""
    if cut is None:
        return None
    sessions: list[dict[str, str]] = []
    for left_out in cut.sessions_left_out:
        sessions.append({"app_family": left_out.app_family, "session_id": left_out.session_id})
    days = []
    for day in cut.days_left_out():
        days.append(day.isoformat())
    cut_inside: dict[str, object] | None = None
    if cut.cut_inside is not None:
        cut_inside = {
            "app_family": cut.cut_inside.app_family,
            "session_id": cut.cut_inside.session_id,
            "turns_left_out": cut.cut_inside.turns_left_out,
        }
    shown = cut.names_shown
    return {
        "limit": cut.limit.size,
        "unit": cut.limit.unit,
        "sessions_left_out": sessions if shown is None else sessions[:shown],
        "sessions_left_out_count": len(sessions),
        "days_left_out": days if shown is None else days[:shown],
        "days_left_out_count": len(days),
        "cut_inside": cut_inside,
    }


def json_text_of(words: InsightsWords) -> str:
    """The document exactly as the terminal writes it (Terminal.write_json), so its size is what is measured."""
    return json.dumps(document_of(words), indent=2) + "\n"
