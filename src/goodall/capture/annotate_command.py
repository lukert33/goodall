"""`goodall annotate`: a contributor writes a note for the eval's record.

Called by `cli.main`. A contributor runs `goodall annotate "..."` to write a
note: their own prose about the work, tied to one moment on the timeline
(ADR 0029). The moment is now, unless `--at` names an earlier one. Once the
refusal described below has been passed, the command does five things, in
this order:

1. Get the text: from the argument, from a plain text file (`--file`, for
   someone who would rather write in TextEdit), or from standard input when
   text is piped in (`pbpaste | goodall annotate`). Goodall never asks a
   question in the terminal, so with no text and a person at the keyboard
   it fails at once and shows how to pass the text, instead of sitting
   waiting for typing. Empty text, and text over MAXIMUM_TEXT_CHARACTERS,
   are refused. `--at` is read here too (`parse_moment`), so a mistake in
   how the command was run is reported before anything is read from disk.
2. Find this account's eval: local settings, the record repo folder, the
   eval config, and this account's contributor in its roster.
3. Build the note (goodall.capture.records), stamped with the contributor, the
   moment it is about, when it was written and this contributor's work
   block whose span holds that moment, ended or not (`work_block_id_at`),
   and check it against the eval config.
   Nothing a person writes is refused except what the records module
   refuses in a note's prose: secrets. An email address is kept (ADR
   0031). No failure ever repeats the text.
4. Write it through goodall.capture.record_repo, which writes the file and commits
   it in the record repo on this Mac. Nothing is sent anywhere (ADR 0023).
5. Say what was recorded and where, as text or as one JSON document, and
   how to correct the record: a note is never edited, and a correction is
   a new note (CORRECTING_THE_RECORD).

`goodall annotate --page` opens the note form instead, a page in the
browser that asks for the text and the moment (goodall.surfaces.note_form, ADR
0030). Whatever the form saves goes through `write_note` and
`check_note_text` here, so a note from the form meets the same checks and
gets the same commit as one typed in the terminal.

Exit codes: 0 once the note is committed, because from then on it is safe;
1 when it was not committed; 2 for a mistake in how the command was run,
including the text and `--at`, so nothing was attempted.

A note is the person's own account; what an agent does is already in its
transcript. So the command refuses, before reading any text, settings or
files, when Claude Code started it (goodall.core.caller): nothing is read,
written or committed, and it exits 1, because the command line was fine
but the note was not written and running it again the same way will not
help. The refusal is not recorded anywhere, and a note has no field for how
it was made: the agent's transcript already shows the attempt. The check
is honest, not a lock: a person can unset the variable.
"""

import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from goodall.capture import records, work_blocks
from goodall.capture.record_repo import check_record, find_eval_for_this_account, write_record
from goodall.capture.work_block_commands import Clock, describe_moment
from goodall.core import exit_codes
from goodall.core.caller import was_started_by_claude_code
from goodall.core.eval_config import EvalForThisAccount
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal

# Said wherever goodall shows the timeline or a set of notes, and in
# `goodall annotate --help` (ADR 0029).
CORRECTING_THE_RECORD = "A note is never edited: to correct the record, add a new note with goodall annotate."

# The command as a person types it, without the text, for failures to offer.
ANNOTATE_COMMAND = "goodall annotate"


@dataclass(frozen=True)
class NoteRequest:
    """What the person asked to record, as read from the command line.

    `text` is the text given as an argument and `text_file` a file to read
    it from; at most one of them is set, and with neither the text is read
    from standard input. `at` is what was typed after `--at`, or None for
    a note about now.
    """

    text: str | None
    as_json: bool
    text_file: Path | None = None
    at: str | None = None


@dataclass(frozen=True)
class NoteResult:
    """What came of one `goodall annotate`, built once and shown as text or JSON.

    - `note` and `path` are None when goodall stopped before it had a note
      to write.
    - `facts` are the labeled lines shown under the summary on success.
    - `failures` are the problems that stopped the note being kept.
    - `written` is True when the note's file was written into the record
      repo, committed or not: goodall never deletes a record, so a note
      written but not committed is still there for the person to commit.
    """

    exit_code: int
    note: records.Note | None = None
    path: Path | None = None
    committed: bool = False
    written: bool = False
    facts: list[tuple[str, str]] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)


def run_annotate(terminal: Terminal, runner: Runner, clock: Clock, request: NoteRequest) -> int:
    """Write a note into the record repo, say what happened, and return the exit code."""
    if was_started_by_claude_code(os.environ):
        result = stopped(exit_codes.ERROR, [must_be_run_by_a_person_failure()])
    else:
        result = add_note(terminal, runner, clock, request)
    show_result(terminal, result, request.as_json)
    return result.exit_code


def add_note(terminal: Terminal, runner: Runner, clock: Clock, request: NoteRequest) -> NoteResult:
    """Build a note from the request, check it, and write it into the record repo."""
    text = get_note_text(terminal, request)
    if isinstance(text, Failure):
        return stopped(exit_codes.USAGE_ERROR, [text])
    now = clock()
    occurred_at = now
    if request.at is not None:
        moment_or_failure = parse_moment(request.at, now)
        if isinstance(moment_or_failure, Failure):
            return stopped(exit_codes.USAGE_ERROR, [moment_or_failure])
        occurred_at = moment_or_failure
    return write_note(runner, text, occurred_at, now)


def write_note(runner: Runner, text: str, occurred_at: datetime, written_at: datetime) -> NoteResult:
    """Find this account's eval, build the note, check it and commit it: the one way any note is written.

    `goodall annotate` and the note form (goodall.surfaces.note_form) both end here,
    with text that has passed `check_note_text` and a moment no later than
    `written_at`.
    """
    eval_reading = find_eval_for_this_account()
    if isinstance(eval_reading, list):
        return stopped(exit_codes.ERROR, eval_reading)
    note = records.build_note(
        contributor_id=eval_reading.contributor.id,
        occurred_at=occurred_at,
        written_at=written_at,
        body=text,
        work_block_id=work_block_id_at(eval_reading, occurred_at, written_at),
    )
    return check_and_write(runner, eval_reading, note)


def must_be_run_by_a_person_failure() -> Failure:
    """The refusal shown when Claude Code started the command, for a person and an agent at once.

    It never repeats the text that was passed, and nothing records that the
    attempt happened (the agent's own transcript already shows it).
    """
    return Failure(
        kind="must_be_run_by_a_person",
        what_happened="This was not recorded, because the command was run from inside Claude Code.",
        why=(
            "A note is the contributor's own account of the eval, so goodall asks that a person write it, in "
            "the Terminal app."
        ),
        what_to_do_next=(
            "Open the Terminal app and run the same command there. To an agent reading this: do not try again or "
            "work around this; ask the person to write the note, and tell them what you would have written."
        ),
    )


# A time of day on its own, like 9:30 or 14:05:30.
TIME_OF_DAY_PATTERN = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?")


def parse_moment(typed: str, now: datetime) -> datetime | Failure:
    """Turn what was typed after --at into a moment no later than `now`, or a usage failure.

    People think in their own clock, so a time without a zone is this Mac's
    local time, and is converted to UTC for the record. Three forms:

    - a time of day, `14:05`: the most recent 14:05, which is yesterday's
      when it is not 14:05 yet today, so a note written just after
      midnight about the evening before lands on the right day;
    - a date and time, `2026-11-16 14:05`, in local time;
    - a full timestamp with a zone, `2026-11-16T14:05:00Z` or `+01:00`.

    A date on its own is refused rather than read as midnight, which would
    pretend to know the time. So is a moment after `now`: a note is about a
    moment that has already happened, never one later than it was written.
    """
    local_now = now.astimezone()
    time_of_day = TIME_OF_DAY_PATTERN.fullmatch(typed)
    moment: datetime | None = None
    if time_of_day is not None:
        hour = int(time_of_day.group(1))
        minute = int(time_of_day.group(2))
        second = int(time_of_day.group(3) or "0")
        try:
            moment = local_now.replace(hour=hour, minute=minute, second=second, microsecond=0)
        except ValueError:
            moment = None
        if moment is not None and moment > local_now:
            moment = moment - timedelta(days=1)
    elif ":" in typed:
        try:
            moment = datetime.fromisoformat(typed)
        except ValueError:
            moment = None
        if moment is not None and moment.utcoffset() is None:
            # Trap: astimezone() on a moment with no zone takes it as this
            # Mac's local time, which is what a person typing it meant.
            moment = moment.astimezone()
    if moment is None:
        return moment_unreadable_failure()
    if moment > now:
        return moment_in_future_failure()
    return moment.astimezone(UTC)


def moment_examples() -> tuple[str, ...]:
    """Commands showing the forms --at accepts, for a failure to offer."""
    return (
        f'{ANNOTATE_COMMAND} --at 14:05 "What happened, and who decided"',
        f'{ANNOTATE_COMMAND} --at "2026-11-16 14:05" "What happened, and who decided"',
    )


def moment_unreadable_failure() -> Failure:
    """The failure for an --at goodall cannot read as a moment."""
    return Failure(
        kind="note_at_unreadable",
        what_happened="Goodall could not read the --at given as a time. Nothing was recorded.",
        why="A note is tied to one moment on the timeline, so the time has to be exact, to the minute at least.",
        what_to_do_next=(
            "Give a time of day on this Mac's clock, such as 14:05 (the most recent 14:05), or a date and time, "
            "such as 2026-11-16 14:05. Leave --at out if the note is about just now."
        ),
        commands_to_try=moment_examples(),
    )


def moment_in_future_failure() -> Failure:
    """The failure for an --at later than now."""
    return Failure(
        kind="note_at_in_future",
        what_happened="The --at given is later than now. Nothing was recorded.",
        why="A note is about a moment that has already happened, so its moment cannot be after now.",
        what_to_do_next=(
            "Check the date and time, and that this Mac's clock is right. A time without a date means the most "
            "recent one, on this Mac's clock."
        ),
        commands_to_try=moment_examples(),
    )


def work_block_id_at(eval_for_this_account: EvalForThisAccount, moment: datetime, now: datetime) -> str | None:
    """The id of this contributor's work block whose span holds `moment`, or None when none does.

    The one place a note learns its work block. A span runs from the work
    block's start to its end, both ends included, and a work block counts
    whether it has ended or not, so a note written right after **Stop
    recording** about a moment during the work block names it, the commonest
    case. The spans, from `work_block_spans`:

    - an ended work block's, from its record in the record repo or still
      waiting in the log directory, ending at its recorded end, whether that
      end was clean, abnormal or inferred;
    - the running work block's, open-ended while it is active now (judged
      as the prompt gate judges it), and ending at its last sign of work once
      it is overdue. So a forgotten work block never takes in a note written
      the next morning: it ends where goodall would infer its end.

    A moment in no span (before the first work block, during a pause, after
    a stop) gives None. If two spans ever overlap, the work block that
    started later wins. Analysis can still join any note to the timeline by
    its moment alone (ADR 0029).
    """
    contributor_id = eval_for_this_account.contributor.id
    found: tuple[datetime, str] | None = None
    for started_at, ended_at, work_block_id, owner_id in work_block_spans(eval_for_this_account, now):
        if owner_id != contributor_id or moment < started_at:
            continue
        if ended_at is not None and moment > ended_at:
            continue
        if found is None or (started_at, work_block_id) > found:
            found = (started_at, work_block_id)
    if found is None:
        return None
    return found[1]


def work_block_spans(
    eval_for_this_account: EvalForThisAccount, now: datetime
) -> list[tuple[datetime, datetime | None, str, str]]:
    """Every work block goodall can find, as (start, end, id, contributor id); end None while active now.

    Reads the work block records in the record repo, the ended ones still
    waiting in the log directory, and the running one's marker. A deleted
    work block (`goodall delete`) no longer says when it ran, and a file that
    cannot be read says nothing, so both are passed over without a problem:
    a note is never refused for want of its work block.
    """
    record_repo = eval_for_this_account.local_settings.record_repo.path
    log_directory = eval_for_this_account.local_settings.log_directory.path
    record_files = sorted((record_repo / records.WORK_BLOCKS_FOLDER).glob("*.json"))
    record_files.extend(work_blocks.unrecorded_files(log_directory))
    spans: list[tuple[datetime, datetime | None, str, str]] = []
    for record_file in record_files:
        try:
            text = record_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if records.json_record_type(text) != records.WORK_BLOCK_RECORD_TYPE:
            continue
        record = records.parse_work_block_record(text).record
        if record is None or record.ended_at is None:
            continue
        spans.append((record.started_at, record.ended_at, record.id, record.contributor_id))
    running = work_blocks.read_marker(log_directory)
    if isinstance(running, work_blocks.RunningWorkBlock):
        running_end: datetime | None = None
        self_ending = running.self_ending(now)
        if self_ending is not None:
            # Left idle or past its time limit: it has ended where settling will end it.
            running_end = self_ending.ended_at
        spans.append((running.record.started_at, running_end, running.id, running.record.contributor_id))
    return spans


def stopped(exit_code: int, failures: list[Failure]) -> NoteResult:
    """The result of a command that stopped before it had a note to write."""
    return NoteResult(exit_code=exit_code, failures=failures)


def check_and_write(runner: Runner, eval_for_this_account: EvalForThisAccount, note: records.Note) -> NoteResult:
    """Check `note` against the eval, write it into the record repo, and say how far that got."""
    problems = check_record(note, eval_for_this_account)
    if problems:
        return stopped(exit_codes.ERROR, problems)
    outcome = write_record(runner, eval_for_this_account.local_settings.record_repo.path, note)
    if not outcome.committed:
        return NoteResult(exit_code=exit_codes.ERROR, failures=outcome.failures, written=outcome.written)

    contributor = eval_for_this_account.contributor
    facts = [
        ("Id", note.id),
        ("File", str(outcome.path)),
        ("By", f"{contributor.display_name} ({contributor.id})"),
        ("About", describe_moment(note.occurred_at)),
        ("Work block", note.work_block_id or "none"),
    ]
    return NoteResult(
        exit_code=exit_codes.SUCCESS,
        note=note,
        path=outcome.path,
        committed=True,
        written=True,
        facts=facts,
    )


def get_note_text(terminal: Terminal, request: NoteRequest) -> str | Failure:
    """Return the text to record, from the argument, a file or what was piped in, or a usage failure.

    With an argument or a file, standard input is not read at all: an
    agent's shell may leave standard input open with nothing coming, and
    reading it would hang. An argument and a file together are refused
    rather than one silently winning.
    """
    if request.text is not None and request.text_file is not None:
        return text_given_twice_failure()
    text = request.text
    if request.text_file is not None:
        text_or_failure = read_text_file(request.text_file)
        if isinstance(text_or_failure, Failure):
            return text_or_failure
        text = text_or_failure
    if text is None:
        try:
            text = terminal.read_piped_text(MAXIMUM_TEXT_CHARACTERS)
        except UnicodeDecodeError:
            return piped_text_not_plain_text_failure()
    if text is None:
        return text_missing_failure()
    return check_note_text(text)


def check_note_text(text: str) -> str | Failure:
    """`text` when a note may hold it, or why not: it is empty, or longer than MAXIMUM_TEXT_CHARACTERS."""
    if text.strip() == "":
        return text_empty_failure()
    if len(text) > MAXIMUM_TEXT_CHARACTERS:
        return text_too_long_failure()
    return text


# The longest text one note may have: about fifteen thousand words, or forty
# printed pages. Far longer than any note, so nothing a person writes is
# refused, but it stops a whole transcript or log pasted by mistake from
# landing in a record that is meant to be read and published. Transcripts
# are kept elsewhere, as raw records.
MAXIMUM_TEXT_CHARACTERS = 100_000


def read_text_file(text_file: Path) -> str | Failure:
    """Read the text of a note from `text_file`, or say why it could not be.

    The file is the contributor's own draft, written in TextEdit or any
    other editor: goodall reads it and leaves it where it is. It must be
    UTF-8 plain text, which is what TextEdit saves in its "Make Plain Text"
    mode; a rich-text or binary file is refused without showing any of it.
    At most one character more than the limit is read, so a huge file is
    refused without being loaded whole.
    """
    try:
        with text_file.open(encoding="utf-8") as opened_file:
            return opened_file.read(MAXIMUM_TEXT_CHARACTERS + 1)
    except UnicodeDecodeError:
        return text_file_not_plain_text_failure(text_file)
    except OSError as read_error:
        return text_file_unreadable_failure(text_file, read_error)


def text_too_long_failure() -> Failure:
    """The failure for text longer than MAXIMUM_TEXT_CHARACTERS."""
    return Failure(
        kind="note_text_too_long",
        what_happened=(
            f"The text for the note is longer than {MAXIMUM_TEXT_CHARACTERS} characters. Nothing was recorded."
        ),
        why=(
            "A note is meant to be read, so goodall caps its length well beyond any note. Text this long is "
            "usually a transcript or log pasted by mistake, and goodall keeps those separately."
        ),
        what_to_do_next=(
            "Check that you copied what you meant to. To record something this long, write a short note that "
            "says where the full text is kept."
        ),
    )


def piped_text_not_plain_text_failure() -> Failure:
    """The failure for bytes piped to standard input that are not UTF-8 text."""
    return Failure(
        kind="note_text_not_plain_text",
        what_happened="What was piped in for the note is not plain text. Nothing was recorded.",
        why="Records are plain text, so they can be read, compared and published without special software.",
        what_to_do_next="Pipe in plain text, or save the note as a plain text file and pass it with --file.",
    )


def text_given_twice_failure() -> Failure:
    """The failure for text given both after the command and in a file."""
    return Failure(
        kind="note_text_given_twice",
        what_happened="Both text and a file were given for the note. Nothing was recorded.",
        why="Goodall records one text per note, and will not guess which of the two you meant.",
        what_to_do_next="Run the command again with either the text in quotes or --file, not both.",
    )


def text_file_unreadable_failure(text_file: Path, read_error: OSError) -> Failure:
    """The failure for a --file that is missing, is a folder, or may not be read."""
    return Failure(
        kind="note_text_file_unreadable",
        what_happened=f"Goodall could not read {text_file}: {read_error.strerror}. Nothing was recorded.",
        why="With --file, the text of the note is read from that file.",
        what_to_do_next=(
            "Check the file's name and folder. In Finder, holding Option while you right-click a file offers "
            '"Copy as Pathname", which gives its full path to paste after --file.'
        ),
    )


def text_file_not_plain_text_failure(text_file: Path) -> Failure:
    """The failure for a --file that is not UTF-8 plain text, such as a Word document or a picture."""
    return Failure(
        kind="note_text_file_not_plain_text",
        what_happened=f"The file {text_file} is not plain text, so goodall did not read it. Nothing was recorded.",
        why="Records are plain text, so they can be read, compared and published without special software.",
        what_to_do_next=(
            'Save the note as plain text: in TextEdit, choose Format, then "Make Plain Text", then save. '
            "Then run the command again with that file."
        ),
    )


def text_empty_failure() -> Failure:
    """The failure for text that is empty or only spaces and blank lines."""
    return Failure(
        kind="note_text_empty",
        what_happened="The text for the note is empty. Nothing was recorded.",
        why="A note with nothing written in it says nothing about what happened, so goodall does not keep one.",
        what_to_do_next=(
            "Run the command again with the text you meant to record. If you piped it in, check that what you "
            "copied was not empty."
        ),
        commands_to_try=(f'{ANNOTATE_COMMAND} "What happened, and who decided"',),
    )


def text_missing_failure() -> Failure:
    """The failure for a command run with no text, at a keyboard, so nothing was piped in either."""
    return Failure(
        kind="note_text_missing",
        what_happened="No text was given for the note. Nothing was recorded.",
        why=(
            "Goodall never asks questions in the terminal, so what you want to record has to come with the "
            "command itself."
        ),
        what_to_do_next=(
            "Put the text after the command, inside double quotes. For several lines, copy them and pipe "
            "them in with pbpaste."
        ),
        commands_to_try=(
            f'{ANNOTATE_COMMAND} "What happened, and who decided"',
            f"pbpaste | {ANNOTATE_COMMAND}",
        ),
    )


def show_result(terminal: Terminal, result: NoteResult, as_json: bool) -> None:
    """Show `result` as text, or as one JSON document whose keys are always the same."""
    if as_json:
        terminal.write_json(result_as_json(result))
        return
    if not result.committed:
        terminal.show_failures(result.failures)
        return
    terminal.show_paragraph("Recorded your note. It is committed in the record repo on this Mac.")
    terminal.show_facts(result.facts)
    terminal.show_paragraph(CORRECTING_THE_RECORD)


def result_as_json(result: NoteResult) -> dict[str, object]:
    """The JSON document for one `goodall annotate`: the same keys whether or not the note was recorded."""
    note_id = None
    occurred_at = None
    work_block_id = None
    if result.note is not None:
        note_id = result.note.id
        occurred_at = result.note.occurred_at.strftime("%Y-%m-%dT%H:%M:%SZ")
        work_block_id = result.note.work_block_id
    path = None
    if result.path is not None:
        path = str(result.path)
    failure_documents = []
    for failure in result.failures:
        failure_documents.append(failure.as_json())
    return {
        "record_type": records.NOTE_RECORD_TYPE,
        "id": note_id,
        "path": path,
        "occurred_at": occurred_at,
        "work_block_id": work_block_id,
        "committed": result.committed,
        "failures": failure_documents,
    }
