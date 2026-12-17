"""What `goodall timeline` says about work in a work block that is not in its entries.

Who calls it: goodall.attribution.timeline_command, for the work block
`goodall timeline` shows, ended or still running, and for a work block that
has just ended, which `goodall stop`, `pause`, `start` and `status` show
(goodall-ui7k). It returns warnings, shown on standard error and in the
`warnings` of `--json`, so each document keeps its shape.

A reader of a timeline sees only what goodall recorded. When the person
spent time in an application that holds agent sessions goodall does not
copy (a Cowork conversation in the Claude app, a chat in the ChatGPT app),
or in one whose sessions goodall copies but does not yet turn into entries
(Antigravity), the timeline alone suggests that work never happened. And
a Codex thread forked from a thread goodall did not copy begins partway
through. Each warning here names one such application, from the first two
kinds of evidence, or counts such threads, from the third:

1. ActivityWatch saw an agent app in front (an `application_focus`
   entry), and no entry in the work block came from that application's
   agent sessions. Which entries count is fixed per application, in
   CAPTURED_FROM below.
2. Antigravity was in front, or one of its conversations sent goodall a
   heartbeat during the work block. Its sessions are copied into the log
   directory (docs/capture/source-applications.md) but no module builds
   entries from them yet (Beads goodall-fs9.36), so it is named whatever
   else the timeline holds.
3. A Codex thread in the work block was forked from a thread the timeline
   does not hold, so it begins with no first prompt: the entry
   `forked_from_thread_not_in_timeline` says so (goodall.attribution.timeline_codex,
   rule 13). One warning counts every such thread.

Only ActivityWatch says what was in front, so without it, rule 1 says
nothing. Nothing here is a rule about what an entry holds, so the timeline's
rules version does not change with it; the rules are written out in
docs/attribution/timeline.md, "What the timeline leaves out".
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from goodall.attribution.timeline_entries import (
    KIND_FORKED_FROM_THREAD_NOT_IN_TIMELINE,
    SOURCE_CLAUDE,
    SOURCE_CODEX,
    TimelineEntry,
)
from goodall.core.durations import describe_time
from goodall.core.terminal import Failure

# The ActivityWatch kind for an application in front (goodall.attribution.activitywatch,
# ApplicationFocus); timeline_entries has no constant for it.
KIND_APPLICATION_FOCUS = "application_focus"

# The command a person runs to add a note to the record.
ANNOTATE_COMMAND = "goodall annotate"

ANTIGRAVITY = "Antigravity"


@dataclass(frozen=True)
class CapturedFrom:
    """An agent app as ActivityWatch names it, and which entries come from its agent sessions.

    An entry comes from it when its `source` is `source` and its
    `source_application` is one of `source_applications`. `described` names
    the application for a person, `not_copied` says why its work may be
    missing, and `what_to_do_next` what to do about it, or nothing.
    """

    application: str
    source: str
    source_applications: tuple[str, ...]
    described: str
    not_copied: str
    what_to_do_next: str = (
        f"If you worked there, say what you did in a note with `{ANNOTATE_COMMAND}`, so the record shows it."
    )


# The Claude app's agent sessions are its Code tab's (`claude-desktop`);
# Claude Code in a terminal is in another window, so its entries do not
# count. Its words are the project owner's, to use exactly (goodall-ui7k,
# 2026-12-16): they claim no cause goodall does not know for sure, and end
# with no next step. The ChatGPT app carries Codex, whose threads it writes as
# `Codex Desktop`. The Codex app has not been seen writing a thread, so a
# Codex entry from `Codex Desktop` or from an originator goodall does not
# list counts for it; `codex exec` and the terminal's `codex` do not.
CAPTURED_FROM = (
    CapturedFrom(
        application="Claude",
        source=SOURCE_CLAUDE,
        source_applications=("claude_desktop_code_tab",),
        described="the Claude app",
        not_copied="This is likely because the active sessions were in the Anthropic cloud, "
        "and not logging transcripts locally.",
        what_to_do_next="",
    ),
    CapturedFrom(
        application="ChatGPT",
        source=SOURCE_CODEX,
        source_applications=("codex_desktop",),
        described="the ChatGPT app",
        not_copied="Goodall copies each Codex thread the ChatGPT app wrote with a record inside the work block, "
        "and found none. A ChatGPT chat is not copied.",
    ),
    CapturedFrom(
        application="Codex",
        source=SOURCE_CODEX,
        source_applications=("codex_desktop", "other_source_application"),
        described="the Codex app",
        not_copied="Goodall copies each Codex thread with a record inside the work block, and found none "
        "but threads from `codex` in a terminal or `codex exec`.",
    ),
)


def gap_warnings(
    entries: list[TimelineEntry],
    started_at: datetime,
    shown_until_at: datetime,
    antigravity_conversation_count: int,
) -> list[Failure]:
    """One warning for each application whose work in this work block is not in its entries, in a fixed order.

    `entries` are all the work block's entries, bookkeeping included, and
    `antigravity_conversation_count` is how many Antigravity conversations
    its heartbeats named. The order is the applications', then Antigravity,
    then forked Codex threads.
    """
    warnings: list[Failure] = []
    for captured_from in CAPTURED_FROM:
        time_in_front = time_in_front_of(entries, captured_from.application, started_at, shown_until_at)
        if time_in_front is None:
            continue
        if has_entry_from(entries, captured_from):
            continue
        warnings.append(
            Failure(
                kind="application_in_front_without_agent_session",
                what_happened=(
                    f"{capitalized(captured_from.described)} was in front for {describe_time(time_in_front)} "
                    "of this work block, and no agent session from it is in the timeline."
                ),
                why=captured_from.not_copied,
                what_to_do_next=captured_from.what_to_do_next,
            )
        )
    antigravity_in_front = time_in_front_of(entries, ANTIGRAVITY, started_at, shown_until_at)
    if antigravity_in_front is not None or antigravity_conversation_count > 0:
        warnings.append(antigravity_warning(antigravity_in_front, antigravity_conversation_count))
    fork_count = 0
    for entry in entries:
        if entry.kind == KIND_FORKED_FROM_THREAD_NOT_IN_TIMELINE:
            fork_count += 1
    if fork_count > 0:
        warnings.append(forked_thread_warning(fork_count))
    return warnings


def forked_thread_warning(fork_count: int) -> Failure:
    """The warning that Codex threads in this work block begin at a fork, and the part before it is not in the timeline.

    The words claim no more than goodall knows: Codex keeps the part before
    a fork in the thread forked from, and goodall copies only threads with a
    record inside a work block. Whether that thread was ever copied, or was
    copied and deleted since, is not said.
    """
    if fork_count == 1:
        what_happened = (
            "A Codex thread in this work block was forked from another thread, "
            "and the part before the fork is not in the timeline."
        )
    else:
        what_happened = (
            f"{fork_count} Codex threads in this work block were forked from other threads, "
            "and the parts before the forks are not in the timeline."
        )
    return Failure(
        kind="forked_thread_start_not_in_timeline",
        what_happened=what_happened,
        why=(
            "Codex writes only what happens after a fork to the forked thread's file. "
            "Goodall copies a Codex thread only when it has a record inside a work block."
        ),
        what_to_do_next=(
            "If the part before the fork matters to this work, say what it held in a note with "
            f"`{ANNOTATE_COMMAND}`, so the record shows it."
        ),
    )


def antigravity_warning(time_in_front: timedelta | None, conversation_count: int) -> Failure:
    """The warning that Antigravity was used in this work block, and its sessions are not in the timeline."""
    seen: list[str] = []
    # The conversations are "during it" after the time in front, which names the work block.
    during = "during this work block"
    if time_in_front is not None:
        seen.append(f"Antigravity was in front for {describe_time(time_in_front)} of this work block")
        during = "during it"
    if conversation_count == 1:
        seen.append(f"1 Antigravity conversation was active {during}")
    elif conversation_count > 1:
        seen.append(f"{conversation_count} Antigravity conversations were active {during}")
    return Failure(
        kind="agent_sessions_not_in_timeline",
        what_happened=f"{', and '.join(seen)}, but none of its agent sessions are in the timeline.",
        why=(
            "Goodall copies Antigravity's agent sessions into the log directory when the work block ends, "
            "but does not yet turn them into timeline entries."
        ),
        what_to_do_next=(
            "Run `goodall logs` to see what was recorded for the work block. To put what you did in the record, "
            f"add a note with `{ANNOTATE_COMMAND}`."
        ),
    )


def time_in_front_of(
    entries: list[TimelineEntry], application: str, started_at: datetime, shown_until_at: datetime
) -> timedelta | None:
    """How long ActivityWatch saw an application in front within the work block; None when it never did.

    Each stretch is cut to the work block, since an entry that overlaps it
    may begin before it or end after. A stretch with no duration still
    counts as seen.
    """
    seen = False
    total = timedelta()
    for entry in entries:
        if entry.kind != KIND_APPLICATION_FOCUS or entry.application != application:
            continue
        seen = True
        if entry.duration_seconds is None:
            continue
        stretch_start = max(entry.started_at, started_at)
        stretch_end = min(entry.started_at + timedelta(seconds=entry.duration_seconds), shown_until_at)
        if stretch_end > stretch_start:
            total += stretch_end - stretch_start
    if not seen:
        return None
    return total


def has_entry_from(entries: list[TimelineEntry], captured_from: CapturedFrom) -> bool:
    """Whether any entry came from the application's agent sessions."""
    for entry in entries:
        if entry.source == captured_from.source and entry.source_application in captured_from.source_applications:
            return True
    return False


def capitalized(text: str) -> str:
    """The text with its first letter made a capital, the rest unchanged."""
    return text[:1].upper() + text[1:]
