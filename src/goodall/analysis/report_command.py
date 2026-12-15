"""`goodall report`: a preview report of the Claude Code, Codex and Antigravity history on this Mac, read in place.

Called by `cli.main`. The counting is goodall.analysis.preview_report; this
module turns the flags into a selection and shows the report as text or,
with `--json`, as one JSON document whose shape is given in
docs/analysis/preview-report.md.

It takes the same flags as `goodall backfill --dry-run` (Beads issue
goodall-1wj.3), added by the same `add_history_selection_arguments` and
read by the same `selection_from_flags`, so the two commands choose the
same sessions and threads (goodall-1wj.12): `--since` and `--until` (days, in this
Mac's local time, both included), `--repo` and `--exclude` (folders, each
repeatable), and `--include-unattributed`. Antigravity's conversations
are counted whatever those flags say, since Antigravity keeps no folder
for a conversation, and the text says so. It works without an eval set
up, and writes nothing in Claude Code's, Codex's or Antigravity's folders.

Exit codes: 0 when the report was shown, even when it found no session;
2 for a day goodall cannot read or a `--since` after its `--until`; 1 when
the preview timeline could not be built, with what to do next.

Decisions a reader would otherwise reverse-engineer:

- The word "preview" begins the output, so the report is never taken for
  an eval's record.
- The text never says how long anyone worked, gives no single share of the
  work, and calls nothing a mistake (docs/outreach/backfill-demo.md and
  docs/strategy-briefs/human-maintained/storytelling-context.md).
- Each kind of oversight moment lists at most OVERSIGHT_SHOWN_PER_KIND as
  text, and says how many more there are; `--json` lists every one.
- It reads local settings only to find the log directory and the record
  repo. The log directory's records name the agent sessions goodall
  started itself (ADR 0038, Beads issue goodall-oqwk), through the
  backfill's own goodall_started_from_settings, so both commands leave out
  the same ones. What keeps goodall from reading them is a problem line,
  never a stop. Its ActivityWatch copies and the record repo's work blocks
  give `--json` its `activity` (goodall.analysis.report_activity); the
  text says nothing of them yet, since those words are the owner's to
  choose (goodall-4ev6.3.2).
"""

import dataclasses
from dataclasses import dataclass
from datetime import datetime

from goodall.analysis import preview_report, report_activity
from goodall.analysis.preview_report import PreviewReport
from goodall.capture import backfill_inventory, claude_family, codex_family
from goodall.capture.backfill_command import (
    ANTIGRAVITY_NOT_CHOSEN_BY_FOLDER,
    goodall_started_from_settings,
    selection_from_flags,
)
from goodall.capture.work_block_commands import Clock
from goodall.core import exit_codes
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal

# How many oversight moments of each kind the text shows.
OVERSIGHT_SHOWN_PER_KIND = 5

# What each kind of oversight moment is called in the text.
OVERSIGHT_NAMES = {
    "interruption": "Interruption",
    "tool_call_rejection": "Rejected tool call",
    "question_answer": "Answered question",
    "plan_approval": "Plan approval",
    "permission_mode_change": "Permission-mode change",
}

# What each line of the steer section's prompts is called in the text.
PROMPT_LINE_NAMES = {
    preview_report.TYPED_BY_THE_PERSON: "Marked as the person's, in a session nothing marks as started by another",
    preview_report.TYPED_IN_A_SESSION_ANOTHER_STARTED: (
        "Marked as the person's, in a session another agent or the app started"
    ),
    preview_report.SENT_BY_ANOTHER: "Sent by another agent or a program",
    preview_report.UNDECIDED: "Sender undecided",
}


@dataclass(frozen=True)
class ReportRequest:
    """What the person asked `goodall report` for. The days and folders are as typed."""

    since: str | None = None
    until: str | None = None
    repos: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()
    include_unattributed: bool = False
    as_json: bool = False


def run_report(terminal: Terminal, runner: Runner, clock: Clock, request: ReportRequest) -> int:
    """Build the preview report, show it, and return the exit code."""
    selection = selection_from_flags(request.since, request.until, request.repos, request.excludes)
    if isinstance(selection, Failure):
        failure = report_failure_for(selection)
        if request.as_json:
            terminal.write_json(failure_document(failure, []))
        else:
            terminal.show_failure(failure)
        return exit_codes.USAGE_ERROR
    goodall_started, settings_problems = goodall_started_from_settings()
    report = preview_report.build_report(
        selection,
        request.include_unattributed,
        runner,
        claude_family.claude_projects_folder(),
        backfill_inventory.desktop_sessions_folder(),
        clock(),
        goodall_started,
    )
    report.problems[:0] = settings_problems
    report.activity = report_activity.activity_from_settings(selection, report.problems)
    if not report.built:
        failure = preview_not_built_failure(report)
        if request.as_json:
            terminal.write_json(failure_document(failure, report.problems))
        else:
            terminal.show_failure(failure)
        return exit_codes.ERROR

    if request.as_json:
        terminal.write_json(preview_report.report_as_json(report, request.since, request.until))
        return exit_codes.SUCCESS
    show_report(terminal, report, request.since, request.until)
    return exit_codes.SUCCESS


def failure_document(failure: Failure, problems: list[str]) -> dict[str, object]:
    """The JSON document written in place of a report, in the shape docs/analysis/preview-report.md gives."""
    return {
        "preview": True,
        "schema_version": preview_report.REPORT_SCHEMA_VERSION,
        "failures": [failure.as_json()],
        "problems": problems,
    }


def local_time(moment: datetime | None) -> str:
    """A moment as a person reads it here: local date and time, to the minute."""
    if moment is None:
        return "none"
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


def show_report(terminal: Terminal, report: PreviewReport, since: str | None, until: str | None) -> None:
    """Write the report's four sections as text."""
    terminal.show_paragraph(
        "PREVIEW: a report built from the Claude Code, Codex and Antigravity history on this Mac, read where each "
        "keeps it. No transcript was copied, and nothing in Claude Code's, Codex's or Antigravity's folders was "
        "changed. "
        "It shows counts, times, folders and where each moment is, and no prompt, reply or tool output."
    )
    show_coverage(terminal, report, since, until)
    if report.sessions_found == 0 and report.codex_threads_found == 0 and report.antigravity_conversations_found == 0:
        terminal.show_paragraph(
            "No Claude Code session, Codex thread or Antigravity conversation has a record in this range for the "
            "folders chosen. Try a wider range with --since and --until, leave out --repo, or add "
            "--include-unattributed to count sessions and threads goodall could not place in a repository."
        )
        show_problems(terminal, report)
        return
    show_repositories(terminal, report)
    show_steer(terminal, report)
    show_oversight(terminal, report)
    show_problems(terminal, report)


def codex_unreadable_fact(thread_count: int) -> str:
    """How many Codex threads goodall could not read, and why, in the backfill's words.

    On a Python with compression.zstd (3.14 on), the inventory reads a
    compressed rollout file, so the only ones left unread are cut short or
    damaged (goodall.capture.backfill_inventory). Before 3.14 no compressed
    file can be read at all.
    """
    if thread_count == 1:
        counted = "1 thread"
        files = "its file is"
    else:
        counted = f"{thread_count} threads"
        files = "their files are"
    if codex_family.standard_library_zstd() is None:
        return f"{counted} (compressed by Codex, and goodall cannot read a compressed file on this version of Python)"
    return f"{counted} (compressed by Codex, and {files} cut short or damaged)"


def show_coverage(terminal: Terminal, report: PreviewReport, since: str | None, until: str | None) -> None:
    terminal.show_paragraph("Coverage")
    range_asked = f"{since or 'the first record'} to {until or 'now'}, local time"
    range_found = "no record found"
    if report.first_record_at is not None:
        range_found = f"{local_time(report.first_record_at)} to {local_time(report.last_record_at)}"
    terminal.show_facts(
        [
            ("Range asked", range_asked),
            ("Range found", range_found),
            ("Sessions found", str(report.sessions_found)),
            (
                "Listed, no transcript",
                f"{report.sessions_known_to_be_gone} (the desktop app lists them; no transcript of them is here)",
            ),
            ("Codex threads found", str(report.codex_threads_found)),
            ("Codex, unreadable", codex_unreadable_fact(report.codex_threads_unreadable)),
            ("Antigravity conversations found", str(report.antigravity_conversations_found)),
            ("Not read", ", ".join(preview_report.SOURCES_NOT_READ.values())),
        ]
    )
    if report.antigravity_conversations_found:
        terminal.show_paragraph(ANTIGRAVITY_NOT_CHOSEN_BY_FOLDER)
    if report.unmatched_folders:
        folders = []
        for folder in report.unmatched_folders:
            folders.append(str(folder))
        terminal.show_paragraph(
            "No session or thread in the range asked worked in: "
            + ", ".join(folders)
            + ". Goodall compares a folder's path as written, capital letters included."
        )
    if report.unattributed_sessions_left_out or report.unattributed_codex_threads_left_out:
        terminal.show_paragraph(
            "Not counted, because goodall could not name their repository: Claude Code sessions, "
            f"{report.unattributed_sessions_left_out}; Codex threads, {report.unattributed_codex_threads_left_out}. "
            "Add --include-unattributed to count them as one group."
        )
    if report.goodall_started_sessions_left_out or report.goodall_started_codex_threads_left_out:
        terminal.show_paragraph(
            "Not counted, because goodall started them itself: Claude Code sessions, "
            f"{report.goodall_started_sessions_left_out}; Codex threads, "
            f"{report.goodall_started_codex_threads_left_out}. A session goodall started that a person then "
            "resumed is counted as theirs."
        )
    terminal.show_paragraph(
        "Claude Code removes old transcripts by its own retention setting, so the range found can start later "
        "than the range asked."
    )


def show_repositories(terminal: Terminal, report: PreviewReport) -> None:
    terminal.show_paragraph("By repository")
    rows = []
    for summary in report.repositories:
        name = str(summary.repository) if summary.repository is not None else "(not in a repository goodall found)"
        rows.append(
            [
                name,
                str(summary.sessions),
                str(summary.interactive_sessions),
                str(summary.headless_sessions),
                str(summary.other_sessions),
                str(summary.codex_threads),
                str(summary.active_days),
                f"{summary.seconds_with_agent_activity / 3600:.1f}",
                str(summary.sessions_known_to_be_gone),
            ]
        )
    terminal.show_rows(
        [
            "Repository",
            "Sessions",
            "Terminal or app",
            "SDK",
            "Other",
            "Codex threads",
            "Days",
            "Agent-active hours",
            "No transcript",
        ],
        rows,
    )
    terminal.show_paragraph(
        "Sessions, Terminal or app, SDK and Other count Claude Code sessions. Terminal or app counts sessions "
        "whose records name Claude Code in a terminal or the desktop app's Code tab; SDK, those that name the SDK. "
        "A program can start Claude Code in a terminal too. Codex threads are counted on their own, with no such "
        "split; a subagent's thread counts as a thread."
    )
    show_antigravity(terminal, report)
    terminal.show_paragraph(
        "Agent-active hours join the times of records written no more than 15 minutes apart. They say when "
        "Claude Code, Codex or Antigravity was writing records, not how long anyone spent on the work."
    )


def show_antigravity(terminal: Terminal, report: PreviewReport) -> None:
    """The Antigravity conversations' line, after the repositories: one group, in no repository."""
    summary = report.antigravity
    if summary.conversations == 0:
        return
    terminal.show_paragraph("Antigravity, in no repository")
    terminal.show_facts(
        [
            ("Conversations", str(summary.conversations)),
            ("Days", str(summary.active_days)),
            ("Agent-active hours", f"{summary.seconds_with_agent_activity / 3600:.1f}"),
            ("Steps in the timeline", str(summary.timeline_entries)),
        ]
    )
    terminal.show_paragraph(
        "Antigravity's steps are counted, not yet read for who sent them, so they are in neither the steer "
        "lines nor the oversight moments below."
    )


def show_steer(terminal: Terminal, report: PreviewReport) -> None:
    steer = report.steer
    terminal.show_paragraph("Steer: the person's actions in the transcripts and rollout files, by provisional category")
    category_facts = []
    for category in sorted(steer.actions_by_category):
        category_facts.append((category.replace("_", " "), str(steer.actions_by_category[category])))
    if category_facts:
        terminal.show_facts(category_facts)
    prompt_facts = []
    for key, name in PROMPT_LINE_NAMES.items():
        prompt_facts.append((name, str(steer.prompts.get(key, 0))))
    terminal.show_paragraph("Prompts, by who sent them")
    terminal.show_facts(prompt_facts)
    terminal.show_paragraph(
        f"The desktop app's session file was found for {steer.sessions_with_desktop_metadata} of "
        f"{report.sessions_found} sessions. A session with none, such as one started in a terminal, has "
        "nothing to mark it as started by another, so its prompts are on the first line. So are the Codex "
        "prompts goodall marks as the person's, from a thread Codex's terminal interface or desktop app wrote; the "
        "Claude desktop app keeps no file about a Codex thread. A Codex prompt whose sender its thread does not "
        "say is undecided, and messages between the agents of one Codex run are not counted."
    )
    if steer.prompts_marked_human_with_unusual_delivery:
        terminal.show_paragraph(
            f"Of the prompts marked as the person's, {steer.prompts_marked_human_with_unusual_delivery} carry a "
            "field that marks an unusual delivery path (textNotTyped, sentAtMs or queueSkipSlashCommands)."
        )


def show_oversight(terminal: Terminal, report: PreviewReport) -> None:
    terminal.show_paragraph("Oversight moments, each with the transcript file and line it came from")
    if report.codex_threads_found or report.antigravity_conversations_found:
        terminal.show_paragraph(
            "Only Claude Code's transcripts are read for these; goodall reads none from Codex or Antigravity yet."
        )
    if not report.oversight:
        terminal.show_paragraph("None in this range.")
        return
    for kind, name in OVERSIGHT_NAMES.items():
        moments = []
        for moment in report.oversight:
            if moment.kind == kind:
                moments.append(moment)
        if not moments:
            continue
        rows = []
        for moment in moments[:OVERSIGHT_SHOWN_PER_KIND]:
            place = str(moment.file) if moment.line is None else f"{moment.file}:{moment.line}"
            rows.append([local_time(moment.at), place])
        terminal.show_paragraph(f"{name}: {len(moments)}")
        terminal.show_rows(["When", "Where"], rows)
        hidden = len(moments) - OVERSIGHT_SHOWN_PER_KIND
        if hidden > 0:
            terminal.show_paragraph(f"And {hidden} more. goodall report --json lists every one.")


def show_problems(terminal: Terminal, report: PreviewReport) -> None:
    if not report.problems:
        return
    terminal.show_paragraph("Not everything could be read")
    for problem in report.problems:
        terminal.show_paragraph(problem)


def report_failure_for(selection_failure: Failure) -> Failure:
    """The report's own words for a flag the shared selection refused, keeping the report's failure kinds.

    `report_range_backwards` is what `--json` said before the report shared
    the backfill's flags, and is kept; a day goodall cannot read was refused
    by argparse then, and is `report_date_invalid` now.
    """
    if selection_failure.kind == "backfill_range_backward":
        return range_backwards_failure()
    return dataclasses.replace(
        selection_failure,
        kind="report_date_invalid",
        what_happened=selection_failure.what_happened.replace("Nothing was listed.", "The report was not built."),
        # The backfill's suggested commands; the advice in its words holds for the report too.
        commands_to_try=(),
    )


def range_backwards_failure() -> Failure:
    return Failure(
        kind="report_range_backwards",
        what_happened="The report was not built.",
        why="The day given with --since is after the day given with --until.",
        what_to_do_next="Give a --since on or before the --until, or leave one of them out.",
    )


def preview_not_built_failure(report: PreviewReport) -> Failure:
    why = "The preview timeline could not be built."
    if report.problems:
        why = report.problems[-1]
    return Failure(
        kind="preview_not_built",
        what_happened=(
            "The report was not built, and nothing in Claude Code's, Codex's or Antigravity's folders was changed."
        ),
        why=why,
        what_to_do_next="Check that the folder for temporary files has room, then run goodall report again.",
    )
