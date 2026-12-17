"""Unit tests for goodall.attribution.timeline_gaps: which applications' work a work block's entries leave out."""

from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath

from goodall.attribution import timeline_gaps
from goodall.attribution.timeline_entries import IN_LOG_DIRECTORY, RawRecordPointer, TimelineEntry

STARTED_AT = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
SHOWN_UNTIL_AT = STARTED_AT + timedelta(hours=1)
POINTER = RawRecordPointer(IN_LOG_DIRECTORY, PurePosixPath("synthetic/record.jsonl"))


def focus(application: str, minutes_in: float, minutes_long: float | None) -> TimelineEntry:
    """An application in front, as ActivityWatch's entries are, starting `minutes_in` after the work block."""
    duration_seconds = None if minutes_long is None else minutes_long * 60
    return TimelineEntry(
        started_at=STARTED_AT + timedelta(minutes=minutes_in),
        duration_seconds=duration_seconds,
        source="activitywatch",
        kind="application_focus",
        actor="human",
        raw_record=POINTER,
        position=1,
        application=application,
    )


def agent_entry(source: str, source_application: str | None) -> TimelineEntry:
    """One entry of an agent session."""
    return TimelineEntry(
        started_at=STARTED_AT + timedelta(minutes=5),
        duration_seconds=None,
        source=source,
        kind="message_text",
        actor="ai",
        raw_record=POINTER,
        position=1,
        source_application=source_application,
    )


def kinds_and_words(entries: list[TimelineEntry], antigravity_conversations: int = 0) -> list[tuple[str, str]]:
    """Each warning's kind and what it says happened."""
    warnings = timeline_gaps.gap_warnings(entries, STARTED_AT, SHOWN_UNTIL_AT, antigravity_conversations)
    found = []
    for warning in warnings:
        found.append((warning.kind, warning.what_happened))
    return found


def test_the_claude_app_in_front_with_only_terminal_sessions_is_named() -> None:
    entries = [focus("Claude", 0, 4), focus("Claude", 30, 20), agent_entry("claude", "claude_code_terminal")]

    assert kinds_and_words(entries) == [
        (
            "application_in_front_without_agent_session",
            "The Claude app was in front for 24 minutes of this work block, "
            "and no agent session from it is in the timeline.",
        )
    ]


def test_the_claude_app_in_front_with_a_code_tab_session_is_not_named() -> None:
    entries = [focus("Claude", 0, 4), agent_entry("claude", "claude_desktop_code_tab")]

    assert kinds_and_words(entries) == []


def test_the_chatgpt_app_counts_only_codex_threads_it_wrote() -> None:
    from_terminal = [focus("ChatGPT", 0, 10), agent_entry("codex", "codex_tui")]
    from_the_app = [focus("ChatGPT", 0, 10), agent_entry("codex", "codex_desktop")]

    assert [kind for kind, _ in kinds_and_words(from_terminal)] == ["application_in_front_without_agent_session"]
    assert kinds_and_words(from_the_app) == []


def test_the_codex_app_counts_any_thread_but_a_terminals_or_codex_execs() -> None:
    from_terminal = [focus("Codex", 0, 10), agent_entry("codex", "codex_tui"), agent_entry("codex", "codex_exec")]
    unlisted_originator = [focus("Codex", 0, 10), agent_entry("codex", "other_source_application")]
    from_the_chatgpt_app = [focus("Codex", 0, 10), agent_entry("codex", "codex_desktop")]
    a_claude_entry = [focus("Codex", 0, 10), agent_entry("claude", "other_source_application")]

    assert [kind for kind, _ in kinds_and_words(from_terminal)] == ["application_in_front_without_agent_session"]
    assert kinds_and_words(unlisted_originator) == []
    assert kinds_and_words(from_the_chatgpt_app) == []
    assert [kind for kind, _ in kinds_and_words(a_claude_entry)] == ["application_in_front_without_agent_session"]


def test_time_in_front_after_the_moment_shown_until_is_not_counted() -> None:
    # A running work block is shown up to a moment; ActivityWatch's open
    # stretch may run past it.
    shown_until_at = STARTED_AT + timedelta(minutes=12)
    warnings = timeline_gaps.gap_warnings([focus("Claude", 5, 30)], STARTED_AT, shown_until_at, 0)

    assert "for 7 minutes of" in warnings[0].what_happened


def test_time_in_front_is_cut_to_the_work_block() -> None:
    # Ten minutes before it began and ten after it ended are not counted.
    entries = [focus("Claude", -10, 15), focus("Claude", 55, 15)]

    words = kinds_and_words(entries)[0][1]

    assert "for 10 minutes of" in words


def test_a_moment_in_front_or_one_with_no_duration_is_under_a_minute() -> None:
    assert "for under a minute of" in kinds_and_words([focus("Claude", 0, None)])[0][1]
    assert "for under a minute of" in kinds_and_words([focus("Claude", 0, 0.5)])[0][1]


def test_an_application_never_in_front_is_not_named() -> None:
    assert kinds_and_words([focus("Safari", 0, 30)]) == []


def test_antigravity_is_named_when_in_front_or_heard_from_whatever_else_is_there() -> None:
    in_front = kinds_and_words([focus("Antigravity", 0, 3)])
    heard_from = kinds_and_words([], antigravity_conversations=2)
    both = kinds_and_words([focus("Antigravity", 0, 3)], antigravity_conversations=1)

    assert in_front == [
        (
            "agent_sessions_not_in_timeline",
            "Antigravity was in front for 3 minutes of this work block, "
            "but none of its agent sessions are in the timeline.",
        )
    ]
    assert heard_from == [
        (
            "agent_sessions_not_in_timeline",
            "2 Antigravity conversations were active during this work block, "
            "but none of its agent sessions are in the timeline.",
        )
    ]
    assert both[0][1] == (
        "Antigravity was in front for 3 minutes of this work block, "
        "and 1 Antigravity conversation was active during it, "
        "but none of its agent sessions are in the timeline."
    )


def test_every_warning_but_the_claude_apps_says_what_to_do_next() -> None:
    entries = [focus("Claude", 0, 1), focus("ChatGPT", 0, 1), focus("Codex", 0, 1), focus("Antigravity", 0, 1)]

    warnings = timeline_gaps.gap_warnings(entries, STARTED_AT, SHOWN_UNTIL_AT, 0)

    assert len(warnings) == 4
    # The owner's words for the Claude app end with no next step (goodall-ui7k, 2026-12-16).
    assert warnings[0].what_to_do_next == ""
    for warning in warnings[1:]:
        assert "goodall annotate" in warning.what_to_do_next


def fork_without_its_start(minutes_in: float) -> TimelineEntry:
    """The entry a Codex thread forked from a thread not in the timeline begins with (timeline Codex rule 13)."""
    return TimelineEntry(
        started_at=STARTED_AT + timedelta(minutes=minutes_in),
        duration_seconds=None,
        source="codex",
        kind="forked_from_thread_not_in_timeline",
        actor="harness",
        raw_record=POINTER,
        position=1,
        source_application="codex_tui",
    )


def test_a_codex_thread_forked_from_a_thread_not_in_the_timeline_is_named() -> None:
    warnings = timeline_gaps.gap_warnings(
        [fork_without_its_start(5), agent_entry("codex", "codex_tui")], STARTED_AT, SHOWN_UNTIL_AT, 0
    )

    assert [(warning.kind, warning.what_happened) for warning in warnings] == [
        (
            "forked_thread_start_not_in_timeline",
            "A Codex thread in this work block was forked from another thread, "
            "and the part before the fork is not in the timeline.",
        )
    ]
    assert warnings[0].why == (
        "Codex writes only what happens after a fork to the forked thread's file. "
        "Goodall copies a Codex thread only when it has a record inside a work block."
    )
    assert warnings[0].what_to_do_next == (
        "If the part before the fork matters to this work, say what it held in a note with `goodall annotate`, "
        "so the record shows it."
    )


def test_several_forked_codex_threads_are_counted_in_one_warning_after_the_applications() -> None:
    entries = [fork_without_its_start(5), fork_without_its_start(20), focus("Claude", 0, 4)]

    assert kinds_and_words(entries) == [
        (
            "application_in_front_without_agent_session",
            "The Claude app was in front for 4 minutes of this work block, "
            "and no agent session from it is in the timeline.",
        ),
        (
            "forked_thread_start_not_in_timeline",
            "2 Codex threads in this work block were forked from other threads, "
            "and the parts before the forks are not in the timeline.",
        ),
    ]


def test_a_codex_thread_with_no_fork_without_its_start_is_not_named() -> None:
    assert kinds_and_words([agent_entry("codex", "codex_tui")]) == []
