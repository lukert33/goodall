"""What goodall insights provides an agent: the chosen days' turns, redacted, newest first, cut to fit a limit.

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
  own turns given newest first, as many as fit; and when its newest turn
  alone does not fit, the beginning of that turn is given, marked where it
  was cut (TURN_CUT_MARK), so a request never gives nothing for size.
- The limit is measured on what is printed, the notice of what was cut
  included: characters for Claude Code, UTF-8 bytes otherwise (the spike's
  Q2, docs/analysis/insights-command-spike.md). Words come first: the cut
  is decided with the notice naming nothing and listing no problem, and
  only then are names and problems added, as many as still fit, the rest
  counted. So the output never passes the limit, and a long list of what
  was left out never takes the place of words.
- Redaction is the export's one shared policy (goodall.export.redaction,
  ADR 0017), run over every prompt, every reply, every tool name and the
  project folder. Tool names are redacted because Antigravity's are written
  as its steps give them, and an MCP tool's name may name its server.
  Session ids are not: they say what was given.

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

# Put in place of the rest of a turn too long to give whole.
TURN_CUT_MARK = "[goodall cut the rest of this turn to fit]"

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
    return len(as_utf8(text))


def as_utf8(text: str) -> bytes:
    """`text` as UTF-8. A lone surrogate, which a damaged record can hold, becomes a question mark, not an error."""
    return text.encode("utf-8", errors="replace")


@dataclass
class SessionToGive:
    """One session's turns inside the days. `project` is its folder as a person reads it; None for Antigravity."""

    app_family: str
    app_name: str
    session_id: str
    project: str | None
    turns: list[Turn]


@dataclass(frozen=True)
class CutInside:
    """The one session whose own turns were cut: how many of its oldest turns were not given, and their days.

    `turn_cut_short` is True when even its newest turn did not fit, and
    only the beginning of that turn was given.
    """

    app_family: str
    session_id: str
    turns_left_out: int
    days: tuple[date, ...]
    turn_cut_short: bool = False


@dataclass
class Cut:
    """What the limit left out: whole sessions, and the older turns of the newest session when it was cut.

    `names_shown` is how many sessions and days the notice names; None
    names every one. The cut is decided with none named (module docstring).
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
    """Everything goodall insights provides for one approved request, before or after the cut."""

    first_day: date
    last_day: date
    asking_app: str | None
    sessions: list[SessionToGive]
    left_out: dict[str, int]
    problems: list[str]
    cut: Cut | None = None
    problems_shown: int | None = None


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
        text = None
        if turn.text is not None:
            text = redactor.redact_text(turn.text)
        tool = None
        if turn.tool is not None:
            tool = redactor.redact_text(turn.tool)
        turns.append(replace(turn, text=text, tool=tool))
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
    print, with `cut` saying what was left out, or None when nothing was,
    and as many problems and left-out names shown as still fit.
    """
    every_session = words.sessions
    given: list[SessionToGive] = []
    for index, session in enumerate(every_session):
        trial = with_cut(words, [*given, session], every_session[index + 1 :], None, limit)
        if not fits(render(terse(trial)), limit):
            break
        given.append(session)
    if len(given) == len(every_session):
        decided = replace(words, cut=None)
    elif given:
        decided = with_cut(words, given, every_session[len(given) :], None, limit)
    else:
        decided = cut_inside_newest(words, limit, render)
    return shown_to_fit(decided, limit, render)


def terse(words: InsightsWords) -> InsightsWords:
    """`words` with the notice naming nothing and no problem listed: how the cut is decided."""
    cut = words.cut
    if cut is not None:
        cut = replace(cut, names_shown=0)
    return replace(words, cut=cut, problems_shown=0)


def cut_inside_newest(words: InsightsWords, limit: Limit, render: Callable[[InsightsWords], str]) -> InsightsWords:
    """The newest session's own turns, newest first, as many as fit, and every other session left out.

    When not even its newest turn fits, the beginning of that turn is given,
    as long as fits, followed by TURN_CUT_MARK.
    """
    newest = words.sessions[0]
    older = words.sessions[1:]
    kept: list[Turn] = []
    for turn in reversed(newest.turns):
        trial_turns = [turn, *kept]
        trial = with_cut(words, [replace(newest, turns=trial_turns)], older, (newest, trial_turns), limit)
        if not fits(render(terse(trial)), limit):
            break
        kept = trial_turns
    if kept:
        return with_cut(words, [replace(newest, turns=kept)], older, (newest, kept), limit)

    newest_turn = newest.turns[-1]
    text = newest_turn.text or ""
    shortest = 0
    longest = len(text)
    best: Turn | None = None
    # The longest beginning of the turn that fits, found by halving: a longer beginning never fits better.
    while shortest <= longest:
        middle = (shortest + longest) // 2
        cut_turn = replace(newest_turn, text=text[:middle] + " " + TURN_CUT_MARK)
        trial = with_cut(words, [replace(newest, turns=[cut_turn])], older, (newest, [cut_turn]), limit, True)
        if fits(render(terse(trial)), limit):
            best = cut_turn
            shortest = middle + 1
        else:
            longest = middle - 1
    if best is None:
        return with_cut(words, [], older, (newest, []), limit)
    return with_cut(words, [replace(newest, turns=[best])], older, (newest, [best]), limit, turn_cut_short=True)


def with_cut(
    words: InsightsWords,
    given: list[SessionToGive],
    left_out: list[SessionToGive],
    newest_cut: tuple[SessionToGive, list[Turn]] | None,
    limit: Limit,
    turn_cut_short: bool = False,
) -> InsightsWords:
    """`words` giving `given`, with the cut notice for what is left out; no notice when nothing is.

    `newest_cut` is the newest session and the turns of it that are given,
    when its own turns were cut; `turn_cut_short` says the newest of those
    is only the beginning of that turn.
    """
    cut_inside = None
    if newest_cut is not None:
        newest, kept = newest_cut
        not_given = newest.turns[: len(newest.turns) - len(kept)]
        days = set()
        for turn in not_given:
            days.add(local_day(turn))
        if not_given or turn_cut_short:
            cut_inside = CutInside(
                newest.app_family, newest.session_id, len(not_given), tuple(sorted(days)), turn_cut_short
            )
    if not left_out and cut_inside is None:
        return replace(words, sessions=given, cut=None)
    return replace(words, sessions=given, cut=Cut(limit, list(left_out), cut_inside))


def shown_to_fit(words: InsightsWords, limit: Limit, render: Callable[[InsightsWords], str]) -> InsightsWords:
    """`words` naming as many left-out sessions and days, then problems, as fit with the words already chosen."""
    shown = terse(words)
    if shown.cut is not None and words.cut is not None:
        name_count = max(len(words.cut.sessions_left_out), len(words.cut.days_left_out()))
        cut = shown.cut

        def with_names(count: int | None) -> InsightsWords:
            return replace(shown, cut=replace(cut, names_shown=count))

        shown = with_names(most_that_fit(name_count, with_names, limit, render))
    named = shown

    def with_problems(count: int | None) -> InsightsWords:
        return replace(named, problems_shown=count)

    return with_problems(most_that_fit(len(words.problems), with_problems, limit, render))


def most_that_fit(
    total: int,
    showing: Callable[[int | None], InsightsWords],
    limit: Limit,
    render: Callable[[InsightsWords], str],
) -> int | None:
    """None when all `total` fit; otherwise the most, found by halving, that fit. 0 is taken to fit, as the cut did."""
    if fits(render(showing(None)), limit):
        return None
    shortest = 0
    longest = total
    best = 0
    while shortest <= longest:
        middle = (shortest + longest) // 2
        if fits(render(showing(middle)), limit):
            best = middle
            shortest = middle + 1
        else:
            longest = middle - 1
    return best


def fits(text: str, limit: Limit) -> bool:
    return size_of(text, limit) <= limit.size


# ---------------------------------------------------------------------------
# The text
# ---------------------------------------------------------------------------


def text_of(words: InsightsWords) -> str:
    """The words as plain text, for the agent that asked: a header, each session, then what was left out."""
    noun = "Transcript" if len(words.sessions) == 1 else "Transcripts"
    lines = [
        f"{noun} of {count_of(len(words.sessions), 'session')} from {words.first_day.isoformat()} to "
        f"{words.last_day.isoformat()}, which the person approved on goodall's page.",
        "Each prompt is the person's and each reply is the agent's. Each tool call is named, and its input and "
        "output are left out.",
        f"Goodall's export redaction policy, version {REDACTION_POLICY_VERSION}, ran over these transcripts first: a "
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
        shown = shown_up_to(words.problems, words.problems_shown)
        lines.extend(shown)
        if len(shown) < len(words.problems):
            lines.append(f"And {count_of(len(words.problems) - len(shown), 'more problem')}, left out to fit.")
    return "\n".join(lines) + "\n"


def shown_up_to(items: list[str], shown: int | None) -> list[str]:
    """All of `items`, or the first `shown` of them."""
    if shown is None:
        return list(items)
    return items[:shown]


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
        f"Goodall provides at most {cut.limit.size:,} {cut.limit.unit} at a time, so it provided the newest turns "
        "and left out older ones."
    )
    if cut.cut_inside is not None:
        lines.append(
            f"Session {cut.cut_inside.session_id} alone was larger than that, so only its newest turns were "
            f"provided. Older turns left out: {cut.cut_inside.turns_left_out}."
        )
        if cut.cut_inside.turn_cut_short:
            lines.append(f"Its newest turn alone was larger still, so it ends at {TURN_CUT_MARK}.")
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
        "problems": shown_up_to(words.problems, words.problems_shown),
        "problems_not_shown": len(words.problems) - len(shown_up_to(words.problems, words.problems_shown)),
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
            "turn_cut_short": cut.cut_inside.turn_cut_short,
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
