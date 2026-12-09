"""`goodall briefing write`: write the marked mistakes into a file for the person's agents, and record it.

Called by `cli.main`. An agent briefing (GLOSSARY.md) is a file goodall
writes where the person chooses, for them to give their agents. Today it
holds the marked mistakes: for each one its prose, its impact and its
postmortem summary, quoted word for word from the version last committed in
the record repo. No model writes or rewrites any of it.

Giving a briefing to an agent steers the work that follows, and a marked
mistake may change afterwards (ADR 0039), so goodall records each briefing
it writes: `agent-briefings/<id>.md` in the record repo, whose header names
where the file went, the work blocks and the version of each mistake it
quoted, and whose body is the file's text, byte for byte. A briefing is not
an export: it is written on this Mac, for the person, and nothing is
prepared for anyone else.

Decisions a reader would otherwise have to reverse-engineer:

- It quotes the version last committed, read from git, not the file as it
  stands, so the record can name that version, and an edit made by hand
  and not yet committed is not quoted. `goodall mistake change` commits
  such an edit.
- It never leaves a briefing file with no record of it, nor a record of a
  file it did not write. The file is put in place first, then the record
  committed, and when the record cannot be written, git refuses the commit,
  or the person presses Control-C in between, the file is taken away again,
  and a file it replaced is put back. Taking a file away can be done for
  certain; a commit, once made, is never undone (git history is never
  rewritten), so the step that can be undone goes first. One gap remains:
  a hard kill or a power cut between the two steps leaves the file with no
  record, because nothing of goodall's runs to take it away.
- With `--replace`, the new text goes to a temporary file beside the
  destination, with the old file's permissions, the old file is renamed
  aside, and the new one renamed into its place, so the old file is kept
  until the record is committed.
- A destination inside the record repo is refused, because it would sit
  among the records uncommitted, or be taken for one of them, and so is
  one inside the log directory, which holds raw records kept verbatim.
  Both are compared by file identity as well as by path, because a macOS
  volume does not tell letter case apart. So is a destination that already
  exists, unless `--replace` is given, and a folder.
- With no mistake to quote it writes nothing and says how to mark one: a
  briefing of no mistakes would tell an agent nothing, and recording it
  would only add noise to the record repo. A work block chosen with
  `--work-block` that has no marked mistake is refused by name too, so the
  person never believes a work block's mistakes were given when there were
  none.
- The whole text passes the secrets check every record passes; a mistake
  committed by hand with a secret in it is named, and nothing is written.
- As with marking a mistake, it refuses before reading anything when Claude
  Code started it (goodall.core.caller): what the person's agents are given
  is the person's choice.
- It holds the record repo's lock (`held_record_repo_lock`) from reading the
  mistakes to committing the record, so no change to a mistake lands in
  between and the versions named are the ones quoted.

Exit codes: 0 once the file is written and its record committed; 1 when
nothing was written, or what is needed is missing; 2 for a mistake in how
the command was run, so nothing was attempted.
"""

import os
import secrets
import shlex
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

from goodall.capture import records
from goodall.capture.mistake_command import describe_value
from goodall.capture.record_repo import (
    RecordRepoBusy,
    RecordWriteOutcome,
    check_record,
    check_record_repo_ready,
    file_text_at_version,
    file_versions,
    find_eval_for_this_account,
    held_record_repo_lock,
    run_git,
    unstage_file,
    write_record,
)
from goodall.capture.work_block_commands import Clock
from goodall.core import exit_codes
from goodall.core.caller import was_started_by_claude_code
from goodall.core.eval_config import EvalForThisAccount
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal

# The command as a person types it, for failures to offer.
BRIEFING_COMMAND = "goodall briefing write"

# A few words about what went wrong, for the command that marks a mistake.
EXAMPLE_MISTAKE_TEXT = "The agent pushed to main without asking"


@dataclass(frozen=True)
class BriefingRequest:
    """One `goodall briefing write`, as read from the command line.

    `destination` is the path as typed. `work_block_ids` are the work blocks
    chosen, in the order given; empty means every marked mistake.
    """

    destination: str
    work_block_ids: tuple[str, ...]
    replace: bool
    as_json: bool


@dataclass(frozen=True)
class SavedMistake:
    """A marked mistake as its last commit saved it, and that commit's id."""

    mistake: records.Mistake
    version: str


@dataclass(frozen=True)
class PlacedBriefing:
    """A briefing file put in place: `replaced_file` holds the file it replaced, renamed aside, or None."""

    replaced_file: Path | None


@dataclass(frozen=True)
class BriefingResult:
    """What came of one `goodall briefing write`.

    `briefing` and `record_path` are set only once the file is written and
    its record committed; otherwise `failures` says why not.
    """

    exit_code: int
    briefing: records.AgentBriefing | None = None
    record_path: Path | None = None
    failures: list[Failure] = field(default_factory=list)


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------


def run_briefing_write(terminal: Terminal, runner: Runner, clock: Clock, request: BriefingRequest) -> int:
    """Run `goodall briefing write`, say what happened, and return the exit code."""
    if was_started_by_claude_code(os.environ):
        result = stopped(exit_codes.ERROR, [must_be_run_by_a_person_failure()])
    else:
        result = write_briefing(runner, request, clock())
    show_result(terminal, result, request.as_json)
    return result.exit_code


def write_briefing(runner: Runner, request: BriefingRequest, written_at: datetime) -> BriefingResult:
    """Write the agent briefing `request` asks for, and commit its record, or neither."""
    chosen_work_block_ids: list[str] = []
    for work_block_id in request.work_block_ids:
        if not records.RECORD_ID_PATTERN.fullmatch(work_block_id):
            return stopped(exit_codes.USAGE_ERROR, [work_block_id_unreadable_failure(work_block_id)])
        if work_block_id not in chosen_work_block_ids:
            chosen_work_block_ids.append(work_block_id)

    eval_reading = find_eval_for_this_account()
    if isinstance(eval_reading, list):
        return stopped(exit_codes.ERROR, eval_reading)
    record_repo = eval_reading.local_settings.record_repo.path
    log_directory = eval_reading.local_settings.log_directory.path
    destination = absolute_destination(request.destination)
    destination_failure = check_destination(destination, record_repo, log_directory, request)
    if destination_failure is not None:
        return destination_failure
    readiness_failure = check_record_repo_ready(runner, record_repo)
    if readiness_failure is not None:
        return stopped(exit_codes.ERROR, [readiness_failure])
    try:
        with held_record_repo_lock(runner, record_repo):
            return write_while_locked(runner, eval_reading, destination, chosen_work_block_ids, request, written_at)
    except RecordRepoBusy as busy:
        return stopped(exit_codes.ERROR, [record_repo_busy_failure(str(busy))])


def write_while_locked(
    runner: Runner,
    eval_reading: EvalForThisAccount,
    destination: Path,
    chosen_work_block_ids: list[str],
    request: BriefingRequest,
    written_at: datetime,
) -> BriefingResult:
    """`write_briefing`'s work, done while this command holds the record repo's lock."""
    record_repo = eval_reading.local_settings.record_repo.path
    saved_or_failure = read_saved_mistakes(runner, record_repo, chosen_work_block_ids)
    if isinstance(saved_or_failure, Failure):
        return stopped(exit_codes.ERROR, [saved_or_failure])
    chosen = choose_mistakes(saved_or_failure, chosen_work_block_ids)
    if isinstance(chosen, Failure):
        return stopped(exit_codes.ERROR, [chosen])
    for saved in chosen:
        secret_failure = secret_in_mistake_failure(saved.mistake)
        if secret_failure is not None:
            return stopped(exit_codes.ERROR, [secret_failure])

    contributor_id = eval_reading.contributor.id
    briefing_id = records.make_record_id(written_at, contributor_id)
    work_block_ids: list[str] = []
    quoted_mistakes: list[records.QuotedMistake] = []
    for saved in chosen:
        work_block_id = saved.mistake.work_block_id
        if work_block_id is not None and work_block_id not in work_block_ids:
            work_block_ids.append(work_block_id)
        quoted_mistakes.append(records.QuotedMistake(saved.mistake.id, saved.version))
    briefing = records.build_agent_briefing(
        briefing_id=briefing_id,
        contributor_id=contributor_id,
        written_at=written_at,
        written_to=str(destination),
        work_block_ids=work_block_ids,
        quoted_mistakes=quoted_mistakes,
        text=briefing_text(briefing_id, written_at, chosen_work_block_ids, chosen),
    )
    problems = check_record(briefing, eval_reading)
    if problems:
        return stopped(exit_codes.ERROR, problems)

    placed = put_briefing_in_place(destination, briefing.text, request.replace, request)
    if isinstance(placed, Failure):
        return stopped(exit_codes.ERROR, [placed])
    # Trap: Control-C between placing the file and committing its record
    # would leave a briefing file with no record, so an interruption takes
    # both away again before it carries on. Only a hard kill (or a power
    # cut) in that stretch can still leave the file without its record.
    try:
        outcome = write_record(runner, record_repo, briefing)
    except BaseException:
        if not record_is_committed(runner, record_repo, records.relative_path_for(briefing)):
            take_record_away(runner, record_repo, briefing)
            take_briefing_away(destination, placed)
        raise
    if not outcome.written:
        # Git never ran, so there is no commit to blame: the record repo's
        # own failure says what stopped the record being written.
        take_briefing_away(destination, placed)
        return stopped(exit_codes.ERROR, outcome.failures)
    if not outcome.committed:
        record_taken_away = take_record_away(runner, record_repo, briefing)
        briefing_taken_away = take_briefing_away(destination, placed)
        if not record_taken_away or not briefing_taken_away:
            # Something could not be put back: git's own failure says how to
            # commit the record by hand, which keeps the two in step.
            return stopped(exit_codes.ERROR, outcome.failures)
        return stopped(exit_codes.ERROR, [not_recorded_failure(destination, outcome, placed)])
    if placed.replaced_file is not None:
        try:
            placed.replaced_file.unlink(missing_ok=True)
        except OSError:
            pass
    return BriefingResult(exit_code=exit_codes.SUCCESS, briefing=briefing, record_path=outcome.path)


def record_is_committed(runner: Runner, record_repo: Path, relative_path: PurePosixPath) -> bool:
    """True when the record repo's last commit holds the file at `relative_path`.

    Asked after an interruption, which may come after git made the commit
    and before goodall heard of it: a committed record is kept, with its file.
    """
    return run_git(runner, record_repo, ["cat-file", "-e", f"HEAD:{relative_path}"]).succeeded


def take_record_away(runner: Runner, record_repo: Path, briefing: records.AgentBriefing) -> bool:
    """Unstage and delete a briefing's record that git did not commit. True if that worked.

    The record's id ends in random characters and `write_record` never
    writes over a file, so a file at its path is the one this command wrote.
    """
    relative_path = records.relative_path_for(briefing)
    unstaged = unstage_file(runner, record_repo, relative_path)
    try:
        (record_repo / relative_path).unlink(missing_ok=True)
    except OSError:
        return False
    return unstaged


# ---------------------------------------------------------------------------
# Where the briefing goes
# ---------------------------------------------------------------------------


def absolute_destination(typed: str) -> Path:
    """The destination as a full path: `~` expanded, relative to the folder goodall was run in, `..` worked out.

    Links are not followed, so the record names the path the person gave.
    """
    return Path(os.path.abspath(Path(typed).expanduser()))


def check_destination(
    destination: Path, record_repo: Path, log_directory: Path, request: BriefingRequest
) -> BriefingResult | None:
    """Why the briefing cannot be written at `destination`, or None when it can."""
    if is_inside_folder(destination, record_repo):
        return stopped(exit_codes.USAGE_ERROR, [destination_in_record_repo_failure(destination, record_repo)])
    if is_inside_folder(destination, log_directory):
        return stopped(exit_codes.USAGE_ERROR, [destination_in_log_directory_failure(destination, log_directory)])
    if not destination.parent.is_dir():
        return stopped(exit_codes.ERROR, [destination_folder_missing_failure(destination)])
    if destination.is_dir():
        return stopped(exit_codes.ERROR, [destination_is_a_folder_failure(destination)])
    if (destination.exists() or destination.is_symlink()) and not request.replace:
        return stopped(exit_codes.ERROR, [destination_exists_failure(destination, request)])
    return None


def is_inside_folder(destination: Path, folder: Path) -> bool:
    """True when `destination` is `folder` or lies anywhere inside it.

    Two traps. A link on the way may lead into the folder, so the path is
    compared as given and with every link followed. And on a volume that
    does not tell letter case apart, as macOS volumes by default do not,
    `~/Evals/Records` is the same folder as `~/evals/records` while the two
    paths differ; so each folder above the destination that exists is also
    compared with `folder` by file identity.
    """
    resolved_folder = folder.resolve()
    for seen_as in [destination, destination.resolve()]:
        if seen_as == resolved_folder or seen_as.is_relative_to(resolved_folder):
            return True
    if not folder.exists():
        return False
    for ancestor in [destination, *destination.parents]:
        try:
            if ancestor.exists() and os.path.samefile(ancestor, folder):
                return True
        except OSError:
            # A folder goodall may not look into cannot be told apart from
            # `folder` this way; the path comparison above still applies.
            continue
    return False


def put_briefing_in_place(
    destination: Path, text: str, replace: bool, request: BriefingRequest
) -> PlacedBriefing | Failure:
    """Write `text` at `destination`, keeping any file it replaces aside until the record is committed.

    Without `replace`, the file is created only if nothing is there, in one
    step, so a file that appeared since the check is never written over.
    """
    if not replace:
        try:
            briefing_file = destination.open("x", encoding="utf-8", newline="")
        except FileExistsError:
            return destination_exists_failure(destination, request)
        except OSError as write_error:
            return briefing_not_written_failure(destination, write_error)
        try:
            with briefing_file:
                briefing_file.write(text)
        except OSError as write_error:
            destination.unlink(missing_ok=True)
            return briefing_not_written_failure(destination, write_error)
        return PlacedBriefing(replaced_file=None)

    token = secrets.token_hex(4)
    temporary_file = destination.parent / f".{destination.name}.goodall-new-{token}"
    replaced_file = destination.parent / f".{destination.name}.goodall-replaced-{token}"
    try:
        with temporary_file.open("x", encoding="utf-8", newline="") as briefing_file:
            briefing_file.write(text)
    except OSError as write_error:
        temporary_file.unlink(missing_ok=True)
        return briefing_not_written_failure(destination, write_error)
    had_a_file = destination.exists() or destination.is_symlink()
    try:
        # The new file takes the old one's permissions, so a briefing the
        # person kept readable only by themselves stays that way.
        if destination.exists():
            shutil.copymode(destination, temporary_file)
        if had_a_file:
            os.rename(destination, replaced_file)
    except OSError as write_error:
        temporary_file.unlink(missing_ok=True)
        return briefing_not_written_failure(destination, write_error)
    try:
        os.rename(temporary_file, destination)
    except OSError as write_error:
        temporary_file.unlink(missing_ok=True)
        if had_a_file:
            take_briefing_away(destination, PlacedBriefing(replaced_file=replaced_file))
        return briefing_not_written_failure(destination, write_error)
    if had_a_file:
        return PlacedBriefing(replaced_file=replaced_file)
    return PlacedBriefing(replaced_file=None)


def take_briefing_away(destination: Path, placed: PlacedBriefing) -> bool:
    """Undo `put_briefing_in_place`: remove the new file, and put back any it replaced. True if that worked."""
    try:
        if placed.replaced_file is not None:
            os.replace(placed.replaced_file, destination)
        else:
            destination.unlink(missing_ok=True)
    except OSError:
        return False
    return True


# ---------------------------------------------------------------------------
# The mistakes it quotes
# ---------------------------------------------------------------------------


def read_saved_mistakes(
    runner: Runner, record_repo: Path, chosen_work_block_ids: list[str]
) -> list[SavedMistake] | Failure:
    """Every marked mistake the record repo's last commit holds, oldest first, as last committed.

    A file in the mistakes folder not named by a record id, such as a
    README, is not a mistake and is passed over. A mistake whose saved
    version cannot be read stops the briefing when it may be one the
    briefing covers, so it never leaves one out without saying so; one
    whose header still names a work block that was not chosen is passed
    over, as `choose_mistakes` would pass it over if it read.
    """
    folder = f"{records.MISTAKES_FOLDER}/"
    list_result = run_git(runner, record_repo, ["ls-tree", "-r", "--name-only", "HEAD", "--", folder])
    if not list_result.succeeded:
        return mistakes_not_listed_failure(list_result.problem or "")
    saved_mistakes: list[SavedMistake] = []
    for name in sorted(list_result.standard_output.splitlines()):
        relative_path = PurePosixPath(name)
        if str(relative_path.parent) != records.MISTAKES_FOLDER or relative_path.suffix != ".md":
            continue
        mistake_id = relative_path.stem
        if not records.RECORD_ID_PATTERN.fullmatch(mistake_id):
            continue
        versions = file_versions(runner, record_repo, relative_path)
        if not versions:
            return saved_mistake_unreadable_failure(mistake_id)
        version = versions[0].version
        saved_text = file_text_at_version(runner, record_repo, version, relative_path)
        if saved_text is None:
            return saved_mistake_unreadable_failure(mistake_id)
        parsed = records.parse_mistake(saved_text)
        if parsed.record is not None and not parsed.problems and parsed.record.id == mistake_id:
            saved_mistakes.append(SavedMistake(mistake=parsed.record, version=version))
            continue
        # Unreadable. When its header could still be read, its work block is
        # known, and a work block not chosen puts it out of scope. When even
        # the header could not be read, its work block is unknown, and it is
        # taken as in scope: it might be a mistake from the very work block
        # chosen, and quietly leaving that out would give the person's agents
        # less than they think. The failure names it and how to restore it.
        known_out_of_scope = False
        if parsed.record is not None and chosen_work_block_ids:
            known_out_of_scope = parsed.record.work_block_id not in chosen_work_block_ids
        if not known_out_of_scope:
            return saved_mistake_unreadable_failure(mistake_id)
    return saved_mistakes


def choose_mistakes(
    saved_mistakes: list[SavedMistake], chosen_work_block_ids: list[str]
) -> list[SavedMistake] | Failure:
    """The mistakes marked in the chosen work blocks, or every one when none was chosen, or why there are none."""
    if not chosen_work_block_ids:
        if not saved_mistakes:
            return nothing_to_brief_failure()
        return saved_mistakes
    chosen: list[SavedMistake] = []
    for saved in saved_mistakes:
        if saved.mistake.work_block_id in chosen_work_block_ids:
            chosen.append(saved)
    work_blocks_without_mistakes: list[str] = []
    for work_block_id in chosen_work_block_ids:
        found = False
        for saved in chosen:
            if saved.mistake.work_block_id == work_block_id:
                found = True
        if not found:
            work_blocks_without_mistakes.append(work_block_id)
    if work_blocks_without_mistakes:
        return work_blocks_without_mistakes_failure(work_blocks_without_mistakes)
    return chosen


def secret_in_mistake_failure(mistake: records.Mistake) -> Failure | None:
    """A failure naming `mistake` when its prose or postmortem summary looks like it holds a secret."""
    texts = [mistake.text]
    if mistake.postmortem_summary is not None:
        texts.append(mistake.postmortem_summary)
    for text in texts:
        for pattern in records.SECRET_PATTERNS:
            if pattern.search(text):
                return mistake_holds_a_secret_failure(mistake.id)
    return None


def briefing_text(
    briefing_id: str, written_at: datetime, chosen_work_block_ids: list[str], chosen: list[SavedMistake]
) -> str:
    """The text of the briefing file: a few lines on what it is, then each mistake, quoted word for word.

    Only facts goodall holds are added around the quotes: when each mistake
    was marked and by whom, its work block, and its impact. Everything else
    is the person's own words.
    """
    what_it_quotes = "the one marked mistake"
    as_saved = "as last saved"
    if len(chosen) != 1:
        what_it_quotes = f"the {len(chosen)} marked mistakes"
        as_saved = "each as last saved"
    scope = ""
    if len(chosen_work_block_ids) == 1:
        scope = f" from work block {chosen_work_block_ids[0]}"
    elif chosen_work_block_ids:
        scope = f" from work blocks {', '.join(chosen_work_block_ids)}"
    lines = [
        "# Agent briefing: marked mistakes",
        "",
        f"Goodall wrote this file on {describe_utc(written_at)}. It quotes word for word {what_it_quotes} in "
        f"this eval's record repo{scope}, {as_saved}. Goodall keeps a copy of this text in the record repo, as "
        f"agent briefing {briefing_id}.",
    ]
    for saved in chosen:
        mistake = saved.mistake
        where = "outside any work block"
        if mistake.work_block_id is not None:
            where = f"in work block {mistake.work_block_id}"
        lines.extend(
            [
                "",
                f"## Mistake {mistake.id}",
                "",
                f"Marked on {describe_utc(mistake.marked_at)} by {mistake.contributor_id}, {where}.",
                f"Impact: {describe_value(mistake.impact)}.",
                "",
                mistake.text,
            ]
        )
        if mistake.postmortem_summary is not None:
            lines.extend(["", "### Postmortem summary", "", mistake.postmortem_summary])
    return "\n".join(lines) + "\n"


def describe_utc(moment: datetime) -> str:
    """A moment in UTC, for a file that may be read on another Mac: `2026-11-16 at 11:42 UTC`."""
    return moment.strftime("%Y-%m-%d at %H:%M UTC")


def stopped(exit_code: int, failures: list[Failure]) -> BriefingResult:
    """The result of a command that wrote no briefing and recorded none."""
    return BriefingResult(exit_code=exit_code, failures=failures)


def same_command(destination: Path, request: BriefingRequest, replace: bool) -> str:
    """The command that was run, as a person would type it again, with `--replace` when `replace` is True."""
    words = [BRIEFING_COMMAND, "--to", shlex.quote(str(destination))]
    for work_block_id in request.work_block_ids:
        words.extend(["--work-block", work_block_id])
    if replace:
        words.append("--replace")
    return " ".join(words)


# ---------------------------------------------------------------------------
# Failures
# ---------------------------------------------------------------------------


def must_be_run_by_a_person_failure() -> Failure:
    """The refusal shown when Claude Code started the command, for a person and an agent at once."""
    return Failure(
        kind="must_be_run_by_a_person",
        what_happened="No briefing was written, because the command was run from inside Claude Code.",
        why=(
            "What a person's agents are given steers the work that follows, so goodall asks that the person "
            "write the briefing, in the Terminal app."
        ),
        what_to_do_next=(
            "Open the Terminal app and run the same command there. To an agent reading this: do not try again or "
            "work around this; ask the person to write the briefing."
        ),
    )


def work_block_id_unreadable_failure(work_block_id: str) -> Failure:
    """The failure for a --work-block that is not a record id."""
    return Failure(
        kind="work_block_id_unreadable",
        what_happened=f"{work_block_id!r} is not a work block id. No briefing was written.",
        why=f"A work block id looks like {records.EXAMPLE_RECORD_ID}: the time it started, who, and eight characters.",
        what_to_do_next="Copy the id from goodall mistake list, which shows each mistake's work block.",
        commands_to_try=("goodall mistake list",),
    )


def destination_in_record_repo_failure(destination: Path, record_repo: Path) -> Failure:
    """The failure for a destination inside the record repo."""
    return Failure(
        kind="agent_briefing_destination_in_record_repo",
        what_happened=f"{destination} is inside the record repo {record_repo}. No briefing was written.",
        why=(
            "A file written there would sit uncommitted among the eval's records, and could be taken for one of "
            "them. Goodall already keeps a copy of each briefing's text in the record repo itself."
        ),
        what_to_do_next="Choose a file outside the record repo, such as one in your Documents folder.",
        commands_to_try=(f"{BRIEFING_COMMAND} --to ~/Documents/agent-briefing.md",),
    )


def destination_in_log_directory_failure(destination: Path, log_directory: Path) -> Failure:
    """The failure for a destination inside the eval's log directory."""
    return Failure(
        kind="agent_briefing_destination_in_log_directory",
        what_happened=f"{destination} is inside the eval's log directory {log_directory}. No briefing was written.",
        why=(
            "The log directory holds the raw records goodall captures, kept exactly as they were written; a file "
            "of goodall's own there could be taken for one of them."
        ),
        what_to_do_next="Choose a file outside the log directory, such as one in your Documents folder.",
        commands_to_try=(f"{BRIEFING_COMMAND} --to ~/Documents/agent-briefing.md",),
    )


def destination_folder_missing_failure(destination: Path) -> Failure:
    """The failure for a destination whose folder is not there."""
    return Failure(
        kind="agent_briefing_folder_missing",
        what_happened=f"The folder {destination.parent} is not there. No briefing was written.",
        why="Goodall writes the briefing into a folder that is already there, and makes no folder of its own.",
        what_to_do_next="Make the folder, or choose a file in one that is there, then run the command again.",
        commands_to_try=(f"mkdir -p {shlex.quote(str(destination.parent))}",),
    )


def destination_is_a_folder_failure(destination: Path) -> Failure:
    """The failure for a destination that is a folder."""
    return Failure(
        kind="agent_briefing_destination_is_a_folder",
        what_happened=f"{destination} is a folder. No briefing was written.",
        why="A briefing is one file, and goodall never replaces a folder with it.",
        what_to_do_next="Give the name of a file inside it instead.",
        commands_to_try=(f"{BRIEFING_COMMAND} --to {shlex.quote(str(destination / 'agent-briefing.md'))}",),
    )


def destination_exists_failure(destination: Path, request: BriefingRequest) -> Failure:
    """The failure for a destination that is already there, without --replace."""
    return Failure(
        kind="agent_briefing_destination_exists",
        what_happened=f"A file is already at {destination}. It was left as it was, and no briefing was written.",
        why="Goodall writes over a file only when told to, so nothing of yours is lost by mistake.",
        what_to_do_next="Choose another file, or give --replace to write over this one.",
        commands_to_try=(same_command(destination, request, replace=True),),
    )


def briefing_not_written_failure(destination: Path, write_error: OSError) -> Failure:
    """The failure for a briefing file the system would not let goodall write."""
    return Failure(
        kind="agent_briefing_not_written",
        what_happened=f"Goodall could not write the briefing to {destination}: {write_error.strerror}.",
        why="Nothing was recorded either, so the record repo never names a briefing that was not written.",
        what_to_do_next=(
            f"Check that this macOS user account may write in {destination.parent} and that the disk has space, "
            "then run the command again."
        ),
    )


def nothing_to_brief_failure() -> Failure:
    """The failure for a record repo with no marked mistake to quote."""
    return Failure(
        kind="agent_briefing_nothing_to_brief",
        what_happened=(
            "No mistakes are marked in this record repo yet, so there is nothing to brief. Nothing was written."
        ),
        why="Today an agent briefing quotes marked mistakes, and only a person marks one.",
        what_to_do_next="Mark a mistake first, then run this command again.",
        commands_to_try=(f'goodall mistake mark "{EXAMPLE_MISTAKE_TEXT}"',),
    )


def work_blocks_without_mistakes_failure(work_block_ids: list[str]) -> Failure:
    """The failure for chosen work blocks that have no marked mistake."""
    what = f"Work block {work_block_ids[0]} has"
    if len(work_block_ids) > 1:
        what = f"Work blocks {', '.join(work_block_ids)} have"
    return Failure(
        kind="agent_briefing_work_block_without_mistakes",
        what_happened=f"{what} no marked mistake. No briefing was written.",
        why="Goodall will not write a briefing that seems to cover a work block when it quotes nothing from it.",
        what_to_do_next=(
            "List the marked mistakes to see each one's work block, then run the command again without that "
            "work block, or mark its mistake first."
        ),
        commands_to_try=("goodall mistake list",),
    )


def mistakes_not_listed_failure(problem: str) -> Failure:
    """The failure for a record repo whose committed mistakes git could not list."""
    return Failure(
        kind="agent_briefing_mistakes_not_listed",
        what_happened=(
            f"Git could not list the marked mistakes saved in the record repo: {problem}. Nothing was written."
        ),
        why="A briefing quotes each mistake as last saved, so goodall reads them from git.",
        what_to_do_next="Run goodall doctor, which says what is wrong with the record repo and how to fix it.",
        commands_to_try=("goodall doctor",),
    )


def saved_mistake_unreadable_failure(mistake_id: str) -> Failure:
    """The failure for a mistake whose last saved version cannot be read as a marked mistake."""
    return Failure(
        kind="agent_briefing_mistake_unreadable",
        what_happened=(
            f"The last saved version of mistake {mistake_id} cannot be read as a marked mistake. No briefing was "
            "written."
        ),
        why=(
            "A briefing quotes every mistake it covers as last saved, and never leaves one out without saying so. "
            "This one was probably committed by hand after an edit that broke it."
        ),
        what_to_do_next="List its versions and restore one that reads, then run this command again.",
        commands_to_try=(f"goodall mistake versions {mistake_id}",),
    )


def mistake_holds_a_secret_failure(mistake_id: str) -> Failure:
    """The failure for a quoted mistake whose saved words look like they hold a secret, never repeating it."""
    return Failure(
        kind="agent_briefing_holds_a_secret",
        what_happened=(
            f"Mistake {mistake_id} looks like it holds a secret (an API key, token or private key) in its words "
            "as last saved. No briefing was written."
        ),
        why="A briefing is given to agents and kept in the record repo, so a secret must never reach it.",
        what_to_do_next=(
            "Change the mistake's words to take the secret out, with goodall mistake change and --text or "
            "--postmortem-summary, and if it was real, revoke it in the service that issued it. Then run this "
            "command again."
        ),
        commands_to_try=(f"goodall mistake show {mistake_id}",),
    )


def not_recorded_failure(destination: Path, outcome: RecordWriteOutcome, placed: PlacedBriefing) -> Failure:
    """The failure for a briefing git would not commit the record of, after goodall took the file away again."""
    git_problem = outcome.git_problem
    put_back = "took away the file it had written"
    if placed.replaced_file is not None:
        put_back = "put back the file that was there before"
    what_happened = (
        f"Git did not commit the record of the briefing, so goodall {put_back} at {destination}: no briefing was "
        "written."
    )
    if git_problem:
        what_happened = f"{what_happened} Git said: {git_problem}."
    return Failure(
        kind="agent_briefing_not_recorded",
        what_happened=what_happened,
        why=(
            "Goodall records every briefing it writes, and never leaves one with no record. Your own git settings, "
            "such as a hook or commit signing, can refuse a commit; goodall does not get around them."
        ),
        what_to_do_next="Fix what git complained about, then run the same command again.",
    )


def record_repo_busy_failure(problem: str) -> Failure:
    """The failure for a command that could not take the record repo's lock, as `problem` says."""
    return Failure(
        kind="record_repo_busy",
        what_happened=f"No briefing was written, because {problem}.",
        why="Goodall reads the marked mistakes while no other command changes them, so it quotes what it records.",
        what_to_do_next=(
            "Wait for the other goodall command to finish, then run this one again. If it keeps happening, quit "
            "any goodall command that seems stuck."
        ),
    )


# ---------------------------------------------------------------------------
# What the person sees
# ---------------------------------------------------------------------------


def show_result(terminal: Terminal, result: BriefingResult, as_json: bool) -> None:
    """Show the result as text, or as one JSON document whose keys are always the same."""
    if as_json:
        terminal.write_json(result_as_json(result))
        return
    if result.briefing is None:
        terminal.show_failures(result.failures)
        return
    briefing = result.briefing
    work_blocks = "none"
    if briefing.work_block_ids:
        work_blocks = ", ".join(briefing.work_block_ids)
    terminal.show_paragraph(
        "Wrote the agent briefing. Goodall recorded it, with its exact text, in the record repo on this Mac."
    )
    terminal.show_facts(
        [
            ("File", briefing.written_to),
            ("Record", str(result.record_path)),
            ("Mistakes quoted", str(len(briefing.quoted_mistakes))),
            ("Work blocks", work_blocks),
        ]
    )
    terminal.show_paragraph(
        "The file is yours to give to your agents. If a mistake changes later, the record keeps the words this "
        "briefing quoted; write a new briefing to give the new ones."
    )


def result_as_json(result: BriefingResult) -> dict[str, object]:
    """The JSON document for `goodall briefing write`: the same keys whether or not it worked."""
    briefing_document = None
    if result.briefing is not None:
        briefing = result.briefing
        quoted_mistakes = []
        for quoted in briefing.quoted_mistakes:
            quoted_mistakes.append({"mistake_id": quoted.mistake_id, "version": quoted.version})
        briefing_document = {
            "id": briefing.id,
            "written_at": briefing.written_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "written_to": briefing.written_to,
            "record_path": str(result.record_path),
            "work_block_ids": list(briefing.work_block_ids),
            "quoted_mistakes": quoted_mistakes,
        }
    failures = []
    for failure in result.failures:
        failures.append(failure.as_json())
    return {
        "ok": result.briefing is not None,
        "agent_briefing": briefing_document,
        "failures": failures,
    }
