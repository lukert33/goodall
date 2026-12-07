"""`goodall mistake`: a person marks a mistake, changes it later, and reads or restores its versions.

Called by `cli.main`. A marked mistake is one file in the record repo,
`mistakes/<id>.md`, that the person may change as they learn more about it
(ADR 0037). Every save is a commit, so git keeps each version, and the
first commit always holds the moment it was marked and the person's first
words. Its subcommands:

- `mark`: record a mistake from prose alone, at the busiest moment. Impact,
  who made it, where it was caught and the mistake origin all start as
  unknown, and the work block active now is named, if there is one.
- `change`: set any of those, rewrite the prose, add a postmortem summary,
  trace the mistake to events by their event address (ADR 0026), or mark
  it untraced again. Each change is one commit.
- `versions`: list the commits that saved the file, newest first.
- `restore`: put one earlier version back, as a new commit. Nothing in git
  history is ever rewritten, so the version restored over stays too.
- `show` and `list`: read what is there now.

The functions the subcommands run (`mark_mistake`, `change_mistake`,
`restore_mistake`, `read_mistakes`) are the one way any of this is done, so
the menu bar icon's form and the work block page call them too, and meet
the same checks and commits.

A mistake is the person's own account, so, as with a note, `mark`, `change`
and `restore` refuse before reading anything when Claude Code started them
(goodall.core.caller); reading is allowed. Prose and a postmortem summary
pass the secrets check a note's prose does, and may hold an email address
(ADR 0031), because a marked mistake stays out of exports until redaction.

A file the person edited by hand and did not commit is committed as it is,
as a version of its own, before goodall changes or restores it, so their
edit is never folded silently into goodall's commit; but only when it still
reads as a mistake and passes the secrets check, so a pasted key never
reaches a commit. `change` refuses such a file; `restore` replaces it,
because restoring is the way out of a file broken by hand. The id in a
file's header must be its file name, so a copied file can never be written
over the mistake it was copied from. When git refuses a commit, the file is
put back as it was (`not_committed`), so goodall's own text is never later
mistaken for an edit by hand.

Exit codes: 0 once the change is committed; 1 when it was not, or the
mistake or version is not there; 2 for a mistake in how the command was
run, so nothing was attempted.
"""

import dataclasses
import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from goodall.capture import records
from goodall.capture.annotate_command import MAXIMUM_TEXT_CHARACTERS, work_block_id_at
from goodall.capture.record_repo import (
    FileVersion,
    check_record,
    commit_one_file,
    file_text_at_version,
    file_versions,
    find_eval_for_this_account,
    has_uncommitted_change,
    record_not_written_failure,
    replace_file_text,
    write_record,
)
from goodall.capture.work_block_commands import Clock, describe_moment
from goodall.core import exit_codes
from goodall.core.caller import was_started_by_claude_code
from goodall.core.eval_config import EvalForThisAccount
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal

# The command as a person types it, for failures to offer.
MISTAKE_COMMAND = "goodall mistake"

# The parts of an event address, as `goodall timeline --json` gives them and
# `--origin` takes them. The first two are required (ADR 0026).
ORIGIN_KEYS = ("kept_in", "path", "position", "content_block", "kind")


@dataclass(frozen=True)
class MistakeChanges:
    """What `goodall mistake change` was asked to change; None leaves a value as it is.

    `postmortem_summary` of "" removes the summary. `mistake_origin` replaces
    the whole origin when given; `untraced` empties it.
    """

    text: str | None = None
    postmortem_summary: str | None = None
    impact: str | None = None
    made_by: str | None = None
    caught: str | None = None
    mistake_origin: tuple[records.MistakeOrigin, ...] | None = None
    untraced: bool = False

    def is_empty(self) -> bool:
        return self == MistakeChanges()


@dataclass(frozen=True)
class MistakeRequest:
    """One `goodall mistake` command, as read from the command line.

    `action` is the subcommand. `origins` are the `--origin` values as
    typed, read into event addresses by `read_origins`.
    """

    action: str
    as_json: bool
    mistake_id: str | None = None
    text: str | None = None
    version: str | None = None
    postmortem_summary: str | None = None
    impact: str | None = None
    made_by: str | None = None
    caught: str | None = None
    origins: tuple[str, ...] = ()
    untraced: bool = False


@dataclass(frozen=True)
class MistakeResult:
    """What came of one command about one mistake (mark, change, restore or show).

    `mistake_id` names the mistake asked about, when no mistake was read.
    `committed` is True when the file as it now stands is committed;
    `version` is the commit that saved it. `headline` is the sentence shown
    above the facts on success.
    """

    exit_code: int
    mistake: records.Mistake | None = None
    mistake_id: str | None = None
    path: Path | None = None
    committed: bool = False
    version: str | None = None
    headline: str = ""
    failures: list[Failure] = field(default_factory=list)


@dataclass(frozen=True)
class VersionsResult:
    """What came of `goodall mistake versions`: the saved versions, newest first."""

    exit_code: int
    mistake_id: str | None
    versions: list[FileVersion] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)


@dataclass(frozen=True)
class ListResult:
    """What came of `goodall mistake list`: every mistake that could be read, and why any could not."""

    exit_code: int
    mistakes: list[records.Mistake] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------


def run_mistake(terminal: Terminal, runner: Runner, clock: Clock, request: MistakeRequest) -> int:
    """Run one `goodall mistake` subcommand, say what happened, and return the exit code."""
    if request.action == "versions":
        versions_result = mistake_versions(runner, request.mistake_id)
        show_versions(terminal, versions_result, request.as_json)
        return versions_result.exit_code
    if request.action == "list":
        list_result = read_mistakes()
        show_list(terminal, list_result, request.as_json)
        return list_result.exit_code

    if request.action != "show" and was_started_by_claude_code(os.environ):
        result = MistakeResult(exit_code=exit_codes.ERROR, failures=[must_be_run_by_a_person_failure()])
    elif request.action == "mark":
        result = mark_from_request(terminal, runner, clock, request)
    elif request.action == "change":
        result = change_from_request(runner, request)
    elif request.action == "restore":
        result = restore_mistake(runner, request.mistake_id or "", request.version or "")
    else:
        result = show_mistake(runner, request.mistake_id or "")
    show_result(terminal, result, request.as_json)
    return result.exit_code


def mark_from_request(terminal: Terminal, runner: Runner, clock: Clock, request: MistakeRequest) -> MistakeResult:
    """Get the prose from the argument or what was piped in, then mark the mistake."""
    text = request.text
    if text is None:
        try:
            text = terminal.read_piped_text(MAXIMUM_TEXT_CHARACTERS)
        except UnicodeDecodeError:
            text = None
    if text is None:
        return stopped(exit_codes.USAGE_ERROR, [text_missing_failure()])
    if text.strip() == "":
        return stopped(exit_codes.USAGE_ERROR, [text_empty_failure()])
    if len(text) > MAXIMUM_TEXT_CHARACTERS:
        return stopped(exit_codes.USAGE_ERROR, [text_too_long_failure()])
    return mark_mistake(runner, text, clock())


def change_from_request(runner: Runner, request: MistakeRequest) -> MistakeResult:
    """Read the changes asked for on the command line, refusing a usage mistake, then make them."""
    origins_or_failure = read_origins(request.origins)
    if isinstance(origins_or_failure, Failure):
        return stopped(exit_codes.USAGE_ERROR, [origins_or_failure])
    mistake_origin: tuple[records.MistakeOrigin, ...] | None = None
    if origins_or_failure:
        mistake_origin = tuple(origins_or_failure)
    if mistake_origin is not None and request.untraced:
        return stopped(exit_codes.USAGE_ERROR, [origin_and_untraced_failure()])
    changes = MistakeChanges(
        text=request.text,
        postmortem_summary=request.postmortem_summary,
        impact=request.impact,
        made_by=request.made_by,
        caught=request.caught,
        mistake_origin=mistake_origin,
        untraced=request.untraced,
    )
    if changes.is_empty():
        return stopped(exit_codes.USAGE_ERROR, [nothing_to_change_failure(request.mistake_id or "")])
    for given_text in [changes.text, changes.postmortem_summary]:
        if given_text is not None and len(given_text) > MAXIMUM_TEXT_CHARACTERS:
            return stopped(exit_codes.USAGE_ERROR, [text_too_long_failure()], request.mistake_id)
    return change_mistake(runner, request.mistake_id or "", changes)


def read_origins(typed_origins: tuple[str, ...]) -> list[records.MistakeOrigin] | Failure:
    """Read each `--origin` as one event address in JSON, or say which one could not be read.

    Each is a JSON object with the keys of ORIGIN_KEYS, as `goodall timeline
    --json` gives an entry's address: `kept_in` and `path` as text, and
    `position`, `content_block` and `kind` when the event has them.
    """
    origins: list[records.MistakeOrigin] = []
    for typed in typed_origins:
        try:
            value = json.loads(typed)
        except json.JSONDecodeError:
            return origin_unreadable_failure()
        if not isinstance(value, dict):
            return origin_unreadable_failure()
        for key in value:
            if key not in ORIGIN_KEYS:
                return origin_unreadable_failure()
        kept_in = value.get("kept_in")
        path = value.get("path")
        kind = value.get("kind")
        if not isinstance(kept_in, str) or not isinstance(path, str):
            return origin_unreadable_failure()
        if kind is not None and not isinstance(kind, str):
            return origin_unreadable_failure()
        numbers: list[int | None] = []
        for key in ["position", "content_block"]:
            number = value.get(key)
            if number is not None and (isinstance(number, bool) or not isinstance(number, int)):
                return origin_unreadable_failure()
            numbers.append(number)
        origins.append(records.MistakeOrigin(kept_in, path, numbers[0], numbers[1], kind))
    return origins


# ---------------------------------------------------------------------------
# What the subcommands do, for every caller
# ---------------------------------------------------------------------------


def mark_mistake(runner: Runner, text: str, marked_at: datetime) -> MistakeResult:
    """Mark a mistake from the person's prose, name the work block active at `marked_at`, and commit it."""
    eval_reading = find_eval_for_this_account()
    if isinstance(eval_reading, list):
        return stopped(exit_codes.ERROR, eval_reading)
    mistake = records.build_mistake(
        contributor_id=eval_reading.contributor.id,
        marked_at=marked_at,
        text=text,
        work_block_id=work_block_id_at(eval_reading, marked_at, marked_at),
    )
    problems = check_record(mistake, eval_reading)
    if problems:
        return stopped(exit_codes.ERROR, problems)
    record_repo = eval_reading.local_settings.record_repo.path
    outcome = write_record(runner, record_repo, mistake)
    if not outcome.committed:
        return MistakeResult(exit_code=exit_codes.ERROR, path=outcome.path, failures=outcome.failures)
    return committed_result(
        runner,
        record_repo,
        mistake,
        outcome.path,
        "Marked the mistake. It is committed in the record repo on this Mac.",
    )


def change_mistake(runner: Runner, mistake_id: str, changes: MistakeChanges) -> MistakeResult:
    """Apply `changes` to the mistake `mistake_id` and commit the file, after saving any edit made by hand."""
    found = find_mistake(runner, mistake_id, refuse_unreadable=True)
    if isinstance(found, MistakeResult):
        return found
    eval_reading, mistake, current_text = found
    assert mistake is not None
    changed = apply_changes(mistake, changes)
    problems = check_record(changed, eval_reading)
    if problems:
        return stopped(exit_codes.ERROR, problems, mistake_id)
    record_repo = eval_reading.local_settings.record_repo.path
    relative_path = mistake_relative_path(mistake_id)
    path = record_repo / relative_path
    new_text = records.render_record(changed)
    if new_text == current_text:
        return committed_result(runner, record_repo, changed, path, "The mistake already said that. Nothing changed.")
    outcome = replace_file_text(runner, record_repo, relative_path, new_text, change_message(changed, "Change mistake"))
    if not outcome.committed:
        return not_committed(outcome.written, path, current_text, outcome.failures, mistake_id)
    return committed_result(
        runner, record_repo, changed, path, "Changed the mistake. The change is committed in the record repo."
    )


def apply_changes(mistake: records.Mistake, changes: MistakeChanges) -> records.Mistake:
    """`mistake` with each value `changes` gives put in its place."""
    changed = mistake
    if changes.text is not None:
        changed = dataclasses.replace(changed, text=changes.text.replace("\r\n", "\n").strip("\n"))
    if changes.postmortem_summary is not None:
        summary: str | None = changes.postmortem_summary.replace("\r\n", "\n").strip("\n")
        if summary == "":
            summary = None
        changed = dataclasses.replace(changed, postmortem_summary=summary)
    if changes.impact is not None:
        changed = dataclasses.replace(changed, impact=changes.impact)
    if changes.made_by is not None:
        changed = dataclasses.replace(changed, made_by=changes.made_by)
    if changes.caught is not None:
        changed = dataclasses.replace(changed, caught=changes.caught)
    if changes.mistake_origin is not None:
        changed = dataclasses.replace(changed, mistake_origin=changes.mistake_origin)
    if changes.untraced:
        changed = dataclasses.replace(changed, mistake_origin=())
    return changed


def restore_mistake(runner: Runner, mistake_id: str, version: str) -> MistakeResult:
    """Put the version `version` of a mistake back, word for word, as a new commit.

    `version` may be a commit id shortened to seven characters or more, as
    long as it names one commit that saved this mistake. Restoring is the
    way out of a file broken by hand, so it works when the file as it now
    stands cannot be read; that broken text is replaced, not committed.
    """
    found = find_mistake(runner, mistake_id, refuse_unreadable=False)
    if isinstance(found, MistakeResult):
        return found
    eval_reading, _, current_text = found
    record_repo = eval_reading.local_settings.record_repo.path
    relative_path = mistake_relative_path(mistake_id)
    matching_versions: list[FileVersion] = []
    if len(version) >= 7:
        for saved_version in file_versions(runner, record_repo, relative_path):
            if saved_version.version.startswith(version.lower()):
                matching_versions.append(saved_version)
    if len(matching_versions) != 1:
        return stopped(exit_codes.ERROR, [version_not_found_failure(mistake_id)], mistake_id)
    full_version = matching_versions[0].version
    old_text = file_text_at_version(runner, record_repo, full_version, relative_path)
    if old_text is None:
        return stopped(exit_codes.ERROR, [version_not_found_failure(mistake_id)], mistake_id)
    parsed = records.parse_mistake(old_text)
    if parsed.record is None or parsed.problems or parsed.record.id != mistake_id:
        return stopped(exit_codes.ERROR, [version_unreadable_failure(mistake_id, full_version)], mistake_id)
    problems = check_record(parsed.record, eval_reading)
    if problems:
        return stopped(exit_codes.ERROR, problems, mistake_id)
    path = record_repo / relative_path
    if old_text == current_text:
        return committed_result(
            runner, record_repo, parsed.record, path, "The mistake already reads as that version. Nothing changed."
        )
    latest_version = file_versions(runner, record_repo, relative_path)[0].version
    if old_text == file_text_at_version(runner, record_repo, latest_version, relative_path):
        # The last commit already holds this text, so only an uncommitted
        # edit stands in the way, and there is nothing new to commit.
        try:
            path.write_text(old_text, encoding="utf-8")
        except OSError as write_error:
            return stopped(exit_codes.ERROR, [record_not_written_failure(path, write_error)], mistake_id)
        return committed_result(
            runner,
            record_repo,
            parsed.record,
            path,
            f"Restored the mistake to version {full_version[:12]}, which is also its last saved version.",
        )
    message = change_message(parsed.record, f"Restore mistake {{id}} to version {full_version[:12]}")
    outcome = replace_file_text(runner, record_repo, relative_path, old_text, message)
    if not outcome.committed:
        return not_committed(outcome.written, path, current_text, outcome.failures, mistake_id)
    return committed_result(
        runner,
        record_repo,
        parsed.record,
        path,
        f"Restored the mistake to version {full_version[:12]}. The restore is committed in the record repo.",
    )


def show_mistake(runner: Runner, mistake_id: str) -> MistakeResult:
    """Read one mistake as it now stands, saying whether that is committed."""
    eval_reading = find_eval_for_this_account()
    if isinstance(eval_reading, list):
        return stopped(exit_codes.ERROR, eval_reading)
    record_repo = eval_reading.local_settings.record_repo.path
    read = read_mistake_file(record_repo, mistake_id)
    if isinstance(read, Failure):
        return stopped(exit_codes.ERROR, [read], mistake_id)
    path = record_repo / mistake_relative_path(mistake_id)
    return committed_result(runner, record_repo, read, path, "")


def mistake_versions(runner: Runner, mistake_id: str | None) -> VersionsResult:
    """List the commits that saved the mistake `mistake_id`, newest first."""
    mistake_id = mistake_id or ""
    eval_reading = find_eval_for_this_account()
    if isinstance(eval_reading, list):
        return VersionsResult(exit_code=exit_codes.ERROR, mistake_id=mistake_id, failures=eval_reading)
    if not records.RECORD_ID_PATTERN.fullmatch(mistake_id):
        return VersionsResult(exit_codes.ERROR, mistake_id, failures=[mistake_not_found_failure(mistake_id)])
    record_repo = eval_reading.local_settings.record_repo.path
    versions = file_versions(runner, record_repo, mistake_relative_path(mistake_id))
    if not versions:
        return VersionsResult(exit_codes.ERROR, mistake_id, failures=[mistake_not_found_failure(mistake_id)])
    return VersionsResult(exit_code=exit_codes.SUCCESS, mistake_id=mistake_id, versions=versions)


def read_mistakes() -> ListResult:
    """Every marked mistake in this account's record repo, oldest first, and a failure for each unreadable file."""
    eval_reading = find_eval_for_this_account()
    if isinstance(eval_reading, list):
        return ListResult(exit_code=exit_codes.ERROR, failures=eval_reading)
    record_repo = eval_reading.local_settings.record_repo.path
    mistakes: list[records.Mistake] = []
    failures: list[Failure] = []
    for mistake_file in sorted((record_repo / records.MISTAKES_FOLDER).glob("*.md")):
        # A file not named by a record id, such as a README, is not a mistake.
        if not records.RECORD_ID_PATTERN.fullmatch(mistake_file.stem):
            continue
        read = read_mistake_file(record_repo, mistake_file.stem)
        if isinstance(read, Failure):
            failures.append(read)
        else:
            mistakes.append(read)
    return ListResult(exit_code=exit_codes.SUCCESS, mistakes=mistakes, failures=failures)


# ---------------------------------------------------------------------------
# Finding and reading a mistake's file
# ---------------------------------------------------------------------------


def mistake_relative_path(mistake_id: str) -> PurePosixPath:
    """Where the mistake `mistake_id` is kept, inside the record repo."""
    return PurePosixPath(records.MISTAKES_FOLDER) / f"{mistake_id}.md"


def find_mistake(
    runner: Runner, mistake_id: str, refuse_unreadable: bool
) -> tuple[EvalForThisAccount, records.Mistake | None, str] | MistakeResult:
    """Find this account's eval and the mistake `mistake_id`, committing any edit made to it by hand.

    Returns the eval, the mistake and the file's text as it now stands, or
    the result to report instead. A hand edit is committed as a version of
    its own only when it reads as a mistake and passes the checks every
    mistake does, so a secret pasted into the file never reaches a commit.
    With `refuse_unreadable` False (for `restore`), a file that cannot be
    read, or whose hand edit fails those checks, gives a mistake of None and
    is left uncommitted, to be replaced.
    """
    eval_reading = find_eval_for_this_account()
    if isinstance(eval_reading, list):
        return stopped(exit_codes.ERROR, eval_reading, mistake_id)
    record_repo = eval_reading.local_settings.record_repo.path
    relative_path = mistake_relative_path(mistake_id)
    current_text = read_mistake_text(record_repo, mistake_id)
    if current_text is None:
        return stopped(exit_codes.ERROR, [mistake_not_found_failure(mistake_id)], mistake_id)
    read = read_mistake_file(record_repo, mistake_id)
    if isinstance(read, Failure):
        if refuse_unreadable:
            return stopped(exit_codes.ERROR, [read], mistake_id)
        return eval_reading, None, current_text
    if has_uncommitted_change(runner, record_repo, relative_path):
        problems = check_record(read, eval_reading)
        if problems and refuse_unreadable:
            return stopped(exit_codes.ERROR, problems, mistake_id)
        if problems:
            return eval_reading, None, current_text
        outcome = commit_one_file(
            runner, record_repo, relative_path, change_message(read, "Record a change made by hand to mistake")
        )
        if not outcome.committed:
            return MistakeResult(
                exit_code=exit_codes.ERROR, mistake_id=mistake_id, path=outcome.path, failures=outcome.failures
            )
    return eval_reading, read, current_text


def read_mistake_text(record_repo: Path, mistake_id: str) -> str | None:
    """The text of the mistake `mistake_id`'s file as it now stands, or None when there is none to read.

    The id is checked first, so a typed id can never name a file outside
    the `mistakes` folder.
    """
    if not records.RECORD_ID_PATTERN.fullmatch(mistake_id):
        return None
    try:
        return (record_repo / mistake_relative_path(mistake_id)).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def read_mistake_file(record_repo: Path, mistake_id: str) -> records.Mistake | Failure:
    """Read and parse the mistake `mistake_id` from the record repo, or say why it cannot be.

    The id in the file's header must be its file name: goodall writes a
    mistake back to the file its id names, so a file copied and edited by
    hand would otherwise be written over another mistake.
    """
    text = read_mistake_text(record_repo, mistake_id)
    if text is None:
        return mistake_not_found_failure(mistake_id)
    path = record_repo / mistake_relative_path(mistake_id)
    parsed = records.parse_mistake(text)
    messages = []
    for problem in parsed.problems:
        messages.append(problem.message)
    if parsed.record is not None and parsed.record.id != mistake_id:
        messages.append(f"The id in its header is not {mistake_id}, its file name; make them the same.")
    if parsed.record is None or messages:
        return mistake_unreadable_failure(mistake_id, path, " ".join(messages))
    return parsed.record


def not_committed(
    written: bool, path: Path, previous_text: str, failures: list[Failure], mistake_id: str
) -> MistakeResult:
    """The result when git would not commit a change: the file is put back as it was, so nothing changed unseen.

    Without this, the next change would find goodall's own uncommitted text
    and commit it as if the person had made it by hand.
    """
    if written:
        try:
            path.write_text(previous_text, encoding="utf-8")
        except OSError:
            return MistakeResult(exit_code=exit_codes.ERROR, mistake_id=mistake_id, path=path, failures=failures)
    what_happened = "Git did not commit the change, so goodall put the mistake back as it was."
    if failures:
        what_happened = f"{what_happened} {failures[0].what_happened}"
    failure = Failure(
        kind="mistake_change_not_committed",
        what_happened=what_happened,
        why=(
            "Every change to a marked mistake is kept as a commit. Your own git settings, such as a hook or commit "
            "signing, can refuse one; goodall does not get around them."
        ),
        what_to_do_next="Fix what git complained about, then run the same command again.",
    )
    return MistakeResult(exit_code=exit_codes.ERROR, mistake_id=mistake_id, path=path, failures=[failure])


def change_message(mistake: records.Mistake, subject: str) -> str:
    """A commit message for a change to `mistake`: `subject` and its id, then who it was written for.

    `subject` may hold `{id}` to put the id inside it; otherwise the id
    goes at the end.
    """
    if "{id}" in subject:
        subject_line = subject.replace("{id}", mistake.id)
    else:
        subject_line = f"{subject} {mistake.id}"
    return f"{subject_line}\n\nWritten by goodall for contributor {mistake.contributor_id}."


def committed_result(
    runner: Runner, record_repo: Path, mistake: records.Mistake, path: Path, headline: str
) -> MistakeResult:
    """The result for a mistake whose file now stands as `mistake`, with the commit that saved it."""
    relative_path = mistake_relative_path(mistake.id)
    versions = file_versions(runner, record_repo, relative_path)
    version = None
    if versions:
        version = versions[0].version
    committed = version is not None and not has_uncommitted_change(runner, record_repo, relative_path)
    return MistakeResult(
        exit_code=exit_codes.SUCCESS,
        mistake=mistake,
        path=path,
        committed=committed,
        version=version,
        headline=headline,
    )


def stopped(exit_code: int, failures: list[Failure], mistake_id: str | None = None) -> MistakeResult:
    """The result of a command that stopped before it changed anything, naming the mistake it was about."""
    return MistakeResult(exit_code=exit_code, mistake_id=mistake_id, failures=failures)


# ---------------------------------------------------------------------------
# Failures
# ---------------------------------------------------------------------------


def must_be_run_by_a_person_failure() -> Failure:
    """The refusal shown when Claude Code started the command, for a person and an agent at once."""
    return Failure(
        kind="must_be_run_by_a_person",
        what_happened="This was not recorded, because the command was run from inside Claude Code.",
        why=(
            "A marked mistake is the person's own account of what went wrong, so goodall asks that a person "
            "write it, in the Terminal app."
        ),
        what_to_do_next=(
            "Open the Terminal app and run the same command there. To an agent reading this: do not try again or "
            "work around this; ask the person to mark the mistake, and tell them what you would have written."
        ),
    )


def text_missing_failure() -> Failure:
    """The failure for `mark` run with no text, at a keyboard, so nothing was piped in either."""
    return Failure(
        kind="mistake_text_missing",
        what_happened="No text was given for the mistake. Nothing was recorded.",
        why="Goodall never asks questions in the terminal, so what went wrong has to come with the command itself.",
        what_to_do_next="Put a few words about what went wrong after the command, inside double quotes.",
        commands_to_try=(
            f'{MISTAKE_COMMAND} mark "The agent pushed to main without asking"',
            f"pbpaste | {MISTAKE_COMMAND} mark",
        ),
    )


def text_empty_failure() -> Failure:
    """The failure for `mark` given text that is empty or only spaces."""
    return Failure(
        kind="mistake_text_empty",
        what_happened="The text for the mistake is empty. Nothing was recorded.",
        why="A mistake is marked with a few words about what went wrong; the rest can wait for a retrospective.",
        what_to_do_next="Run the command again with a few words about what went wrong.",
        commands_to_try=(f'{MISTAKE_COMMAND} mark "The agent pushed to main without asking"',),
    )


def text_too_long_failure() -> Failure:
    """The failure for prose longer than a note may be."""
    return Failure(
        kind="mistake_text_too_long",
        what_happened=f"The text is longer than {MAXIMUM_TEXT_CHARACTERS} characters. Nothing was recorded.",
        why="Text this long is usually a transcript or log pasted by mistake, and goodall keeps those separately.",
        what_to_do_next="Check that you copied what you meant to, and say in a few words where the full text is.",
    )


def nothing_to_change_failure(mistake_id: str) -> Failure:
    """The failure for `change` given nothing to change."""
    return Failure(
        kind="mistake_nothing_to_change",
        what_happened="Nothing was given to change. The mistake was left as it was.",
        why="goodall mistake change sets only what it is given.",
        what_to_do_next="Give what to change: run goodall mistake change --help for each value it can set.",
        commands_to_try=(f"{MISTAKE_COMMAND} change {mistake_id or records.EXAMPLE_RECORD_ID} --impact quick_fix",),
    )


def origin_unreadable_failure() -> Failure:
    """The failure for an --origin that is not an event address in JSON."""
    return Failure(
        kind="mistake_origin_unreadable",
        what_happened="An --origin given is not an event address goodall can read. The mistake was left as it was.",
        why=(
            "A mistake origin points at events by their event address, which stays the same when the timeline is "
            "rebuilt: a JSON object with kept_in and path as text, and position, content_block and kind when the "
            "event has them."
        ),
        what_to_do_next=(
            "Copy those keys for the event from goodall timeline --json, and give each event as its own --origin, "
            "in single quotes."
        ),
    )


def origin_and_untraced_failure() -> Failure:
    """The failure for --origin and --untraced given together."""
    return Failure(
        kind="mistake_origin_and_untraced",
        what_happened="Both --origin and --untraced were given. The mistake was left as it was.",
        why="--origin says where the mistake was made, and --untraced says that is not known; goodall will not guess.",
        what_to_do_next="Run the command again with one of them.",
    )


def mistake_not_found_failure(mistake_id: str) -> Failure:
    """The failure for an id that names no marked mistake in this record repo."""
    return Failure(
        kind="mistake_not_found",
        what_happened=f"No marked mistake has the id {mistake_id or '(none given)'} in this record repo.",
        why="Each marked mistake is a file in the mistakes folder of the record repo, named by its id.",
        what_to_do_next="List the marked mistakes to find its id, then run the command again with it.",
        commands_to_try=(f"{MISTAKE_COMMAND} list",),
    )


def mistake_unreadable_failure(mistake_id: str, path: Path, problems: str) -> Failure:
    """The failure for a mistake's file that cannot be read as a mistake, usually after an edit by hand."""
    return Failure(
        kind="mistake_unreadable",
        what_happened=f"The file {path} cannot be read as a marked mistake. {problems}",
        why="Goodall changes a marked mistake only when it can read every part of it, so nothing is lost.",
        what_to_do_next=(
            "Correct the file as the message above says, or put an earlier version back: list them, then restore one."
        ),
        commands_to_try=(f"{MISTAKE_COMMAND} versions {mistake_id}",),
    )


def version_not_found_failure(mistake_id: str) -> Failure:
    """The failure for a version that is not one commit that saved this mistake."""
    return Failure(
        kind="mistake_version_not_found",
        what_happened="That version is not one of this mistake's saved versions. The mistake was left as it was.",
        why=(
            "A version is the id of a commit that saved this mistake's file. At least its first seven characters "
            "are needed, enough to name one commit."
        ),
        what_to_do_next="List this mistake's versions and copy the one to restore.",
        commands_to_try=(f"{MISTAKE_COMMAND} versions {mistake_id}",),
    )


def version_unreadable_failure(mistake_id: str, version: str) -> Failure:
    """The failure for a saved version that cannot be read as this mistake."""
    return Failure(
        kind="mistake_version_unreadable",
        what_happened=(
            f"Version {version[:12]} of the mistake cannot be read as a marked mistake, so goodall did not restore "
            "it. The mistake was left as it was."
        ),
        why="It was probably saved after an edit by hand that broke the file.",
        what_to_do_next="Choose another version to restore.",
        commands_to_try=(f"{MISTAKE_COMMAND} versions {mistake_id}",),
    )


# ---------------------------------------------------------------------------
# What the person sees
# ---------------------------------------------------------------------------


def describe_value(value: str) -> str:
    """A judgment's value for a person: `costly_fix` is shown as `costly fix`."""
    return value.replace("_", " ")


def mistake_facts(mistake: records.Mistake) -> list[tuple[str, str]]:
    """The labeled facts shown for one mistake."""
    origin = "untraced"
    if mistake.mistake_origin:
        origin = f"traced to {len(mistake.mistake_origin)} event(s)"
    return [
        ("Id", mistake.id),
        ("Marked", describe_moment(mistake.marked_at)),
        ("Work block", mistake.work_block_id or "none"),
        ("Impact", describe_value(mistake.impact)),
        ("Made by", describe_value(mistake.made_by)),
        ("Caught", describe_value(mistake.caught)),
        ("Origin", origin),
    ]


def show_result(terminal: Terminal, result: MistakeResult, as_json: bool) -> None:
    """Show a result about one mistake as text, or as one JSON document whose keys are always the same."""
    if as_json:
        terminal.write_json(result_as_json(result))
        return
    if result.mistake is None:
        terminal.show_failures(result.failures)
        return
    if result.headline:
        terminal.show_paragraph(result.headline)
    facts = mistake_facts(result.mistake)
    if result.path is not None:
        facts.insert(1, ("File", str(result.path)))
    terminal.show_facts(facts)
    terminal.show_paragraph(result.mistake.text)
    if result.mistake.postmortem_summary is not None:
        terminal.show_paragraph(f"Postmortem summary: {result.mistake.postmortem_summary}")
    terminal.show_failures(result.failures)


def show_versions(terminal: Terminal, result: VersionsResult, as_json: bool) -> None:
    """Show a mistake's versions as rows, newest first, or as one JSON document."""
    if as_json:
        terminal.write_json(versions_as_json(result))
        return
    if not result.versions:
        terminal.show_failures(result.failures)
        return
    rows = []
    for position, version in enumerate(result.versions):
        description = version.description
        if position == len(result.versions) - 1:
            description = f"{description} (first version)"
        rows.append([version.version[:12], describe_moment(version.committed_at), description])
    terminal.show_rows(["Version", "Saved", "What changed"], rows)
    # A whole command for the first version, never a <version> placeholder:
    # pasted as it stands, < would read a file in the shell.
    first_version = result.versions[-1].version[:12]
    terminal.show_paragraph("To put a version back, restore it by its version. For the first version:")
    terminal.show_commands((f"{MISTAKE_COMMAND} restore {result.mistake_id} {first_version}",))


def show_list(terminal: Terminal, result: ListResult, as_json: bool) -> None:
    """Show every marked mistake, oldest first, or as one JSON document."""
    if as_json:
        terminal.write_json(list_as_json(result))
        return
    if not result.mistakes and not result.failures:
        terminal.show_paragraph("No mistakes are marked in this record repo yet.")
    for mistake in result.mistakes:
        terminal.show_facts(mistake_facts(mistake))
        terminal.show_paragraph(mistake.text.split("\n")[0])
    if result.exit_code == exit_codes.SUCCESS:
        terminal.show_warnings(result.failures)
    else:
        terminal.show_failures(result.failures)


def mistake_as_json(mistake: records.Mistake) -> dict[str, object]:
    """One mistake as JSON: every field, and the origin as a list of event addresses."""
    origins = []
    for origin in mistake.mistake_origin:
        origins.append(
            {
                "kept_in": origin.kept_in,
                "path": origin.path,
                "position": origin.position,
                "content_block": origin.content_block,
                "kind": origin.kind,
            }
        )
    return {
        "id": mistake.id,
        "contributor_id": mistake.contributor_id,
        "marked_at": mistake.marked_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "work_block_id": mistake.work_block_id,
        "impact": mistake.impact,
        "made_by": mistake.made_by,
        "caught": mistake.caught,
        "mistake_origin": origins,
        "text": mistake.text,
        "postmortem_summary": mistake.postmortem_summary,
    }


def failures_as_json(failures: list[Failure]) -> list[dict[str, object]]:
    """Each failure as JSON."""
    documents = []
    for failure in failures:
        documents.append(failure.as_json())
    return documents


def result_as_json(result: MistakeResult) -> dict[str, object]:
    """The JSON document for mark, change, restore or show: the same keys whether or not it worked."""
    mistake_document = None
    mistake_id = result.mistake_id
    if result.mistake is not None:
        mistake_document = mistake_as_json(result.mistake)
        mistake_id = result.mistake.id
    path = None
    if result.path is not None:
        path = str(result.path)
    return {
        "record_type": records.MISTAKE_RECORD_TYPE,
        "id": mistake_id,
        "path": path,
        "committed": result.committed,
        "version": result.version,
        "mistake": mistake_document,
        "failures": failures_as_json(result.failures),
    }


def versions_as_json(result: VersionsResult) -> dict[str, object]:
    """The JSON document for `goodall mistake versions`."""
    versions = []
    for position, version in enumerate(result.versions):
        versions.append(
            {
                "version": version.version,
                "committed_at": version.committed_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "description": version.description,
                "first": position == len(result.versions) - 1,
            }
        )
    return {
        "record_type": records.MISTAKE_RECORD_TYPE,
        "id": result.mistake_id,
        "versions": versions,
        "failures": failures_as_json(result.failures),
    }


def list_as_json(result: ListResult) -> dict[str, object]:
    """The JSON document for `goodall mistake list`."""
    mistakes = []
    for mistake in result.mistakes:
        mistakes.append(mistake_as_json(mistake))
    return {
        "record_type": records.MISTAKE_RECORD_TYPE,
        "mistakes": mistakes,
        "failures": failures_as_json(result.failures),
    }
