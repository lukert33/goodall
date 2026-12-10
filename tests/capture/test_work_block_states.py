"""What each command that takes a work block's id says about that work block, in every state it can be in.

Five commands take a work block's id: `goodall delete`, `goodall fixblock`,
`goodall timeline`, `goodall summary` and `goodall logs`. Each has to tell
whether the id names a work block whose record is in the record repo
(recorded), one whose record is still waiting in the log directory
(waiting), one whose captured data was deleted (deleted, in the record
repo or still waiting), none at all (missing), or a file goodall cannot
read as a record (unreadable). This table pins what each says, and with
which exit code, for every pair, so the rule that decides the state can be
changed in one place without any message changing unnoticed.

Every case has one more work block beside the one asked about, ended and
recorded, so a command that lists the work blocks it does know has one to
name. Nothing here is running: whether a work block is running comes from
the marker, not from its record, and the commands say so before they read
any record. Every pair is reachable. A deleted work block's record still
waiting in the log directory is one goodall does not write today (`goodall
delete` replaces the record in the record repo), but the commands read
that folder and must say something about one found there.

`goodall delete` runs without --delete-captured-data, so it only says what
it would do, and `goodall summary` waits for edits with no real pauses.

Each case writes the files goodall itself would leave (records rendered by
goodall.capture.records) and runs the command in this process, the way a
person would, with a captured terminal, the fake runner, real git and a
fixed clock. Everything is made up.
"""

import io
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import records, work_blocks
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.surfaces import pages
from work_block_account import CONTRIBUTOR, WORKSTREAM, Account, git, make_account

NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
OTHER_STARTED_AT = datetime(2026, 12, 7, 9, 30, 0, tzinfo=UTC)
ASKED_STARTED_AT = datetime(2026, 12, 7, 14, 0, 0, tzinfo=UTC)
DELETED_AT = datetime(2026, 12, 7, 16, 0, 0, tzinfo=UTC)
MACHINE = records.MachineFacts("example-mac", "26.1", "0.0.1", None)

# The work block every case asks about, and the one beside it.
ASKED_ID = "20261207T140000Z-ada-lovelace-7f3a9c2e"
OTHER_ID = "20261207T093000Z-ada-lovelace-1b2c3d4e"

RECORDED = "recorded"
WAITING = "waiting"
DELETED = "deleted"
DELETED_WHILE_WAITING = "deleted while waiting"
MISSING = "missing"
UNREADABLE = "unreadable"
STATES = (RECORDED, WAITING, DELETED, DELETED_WHILE_WAITING, MISSING, UNREADABLE)


def ended_work_block(started_at: datetime, suffix: str) -> records.WorkBlockRecord:
    return records.build_work_block_record(
        CONTRIBUTOR,
        WORKSTREAM,
        started_at,
        MACHINE,
        ended_at=started_at + timedelta(minutes=30),
        end_state="clean",
        suffix=suffix,
    )


def deleted_work_block() -> records.DeletedWorkBlock:
    return records.build_deleted_work_block(ASKED_ID, CONTRIBUTOR, DELETED_AT, [])


def write_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def set_up_state(account: Account, state: str) -> None:
    """Leave the files goodall would leave for the work block asked about in `state`, beside the other one."""
    other = ended_work_block(OTHER_STARTED_AT, "1b2c3d4e")
    write_file(account.record_repo / records.relative_path_for(other), records.render_record(other))
    asked = ended_work_block(ASKED_STARTED_AT, "7f3a9c2e")
    assert asked.id == ASKED_ID
    in_record_repo = account.record_repo / records.WORK_BLOCKS_FOLDER / f"{ASKED_ID}.json"
    waiting = work_blocks.WorkBlockFiles(account.log_directory).unrecorded_file(ASKED_ID)
    if state == RECORDED:
        write_file(in_record_repo, records.render_record(asked))
    elif state == WAITING:
        write_file(waiting, records.render_record(asked))
    elif state == DELETED:
        write_file(in_record_repo, records.render_record(deleted_work_block()))
    elif state == DELETED_WHILE_WAITING:
        write_file(waiting, records.render_record(deleted_work_block()))
    elif state == UNREADABLE:
        write_file(in_record_repo, '{"record_type": "work_block", "id": "not what goodall wrote"}\n')
    else:
        assert state == MISSING
    git(account.record_repo, "add", "--all")
    git(account.record_repo, "commit", "--quiet", "-m", "Record the work blocks")


@dataclass(frozen=True)
class GoodallRun:
    exit_code: int
    printed: str


def run_goodall(account: Account, arguments: list[str]) -> GoodallRun:
    """Run one command at NOW; return its exit code and everything it printed, with the test's folders named."""

    def open_page(command: Command) -> ScriptedAnswer:
        return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0)

    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error)
    runner = FakeRunner()
    runner.answer_with("open", open_page)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: NOW)
    printed = " ".join((standard_output.getvalue() + "\n" + standard_error.getvalue()).split())
    printed = printed.replace(str(account.record_repo), "<record repo>")
    printed = printed.replace(str(account.log_directory), "<log directory>")
    return GoodallRun(exit_code, printed)


@pytest.fixture(autouse=True)
def london_time(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Show times in Europe/London, GMT in December, so the pinned text is the same on every machine and in CI."""
    monkeypatch.setenv("TZ", "Europe/London")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture(autouse=True)
def no_real_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    """`goodall summary` listens for edits for up to an hour between looks at Downloads; make each look instant."""
    monkeypatch.setattr(pages, "pause", lambda seconds: None)


COMMANDS: dict[str, list[str]] = {
    "delete": ["delete", ASKED_ID],
    "fixblock": ["fixblock", ASKED_ID, "--workstream", WORKSTREAM],
    "timeline": ["timeline", ASKED_ID],
    "summary": ["summary", ASKED_ID],
    "logs": ["logs", ASKED_ID],
}


@dataclass(frozen=True)
class Expected:
    """What a command prints and returns: `printed` is the whole output, or a part when `whole` is False."""

    exit_code: int
    printed: str
    whole: bool = True


# Where a command goes on to do its work (a recorded or waiting work block), what it prints then
# depends on more than the work block's state, and may hold a fresh random id or a rule version,
# so only the words that show which state it found are pinned. Every refusal is pinned whole.
EXPECTED: dict[tuple[str, str], Expected] = {
    ("delete", RECORDED): Expected(
        exit_codes.SUCCESS,
        (
            "Nothing has been deleted. With --delete-captured-data, goodall deletes what work block "
            f"{ASKED_ID} recorded (on research, from Mon 07 Dec 2026, 14:00 GMT to Mon 07 Dec 2026, 14:30 "
            "GMT)"
        ),
        whole=False,
    ),
    ("delete", WAITING): Expected(
        exit_codes.SUCCESS,
        (
            "Nothing has been deleted. With --delete-captured-data, goodall deletes what work block "
            f"{ASKED_ID} recorded (on research, from Mon 07 Dec 2026, 14:00 GMT to Mon 07 Dec 2026, 14:30 "
            "GMT)"
        ),
        whole=False,
    ),
    ("delete", DELETED): Expected(
        exit_codes.SUCCESS,
        (
            f"What work block {ASKED_ID} captured was already deleted, on Mon 07 Dec 2026, 16:00 GMT. "
            "There is nothing left to delete."
        ),
    ),
    ("delete", DELETED_WHILE_WAITING): Expected(
        exit_codes.SUCCESS,
        (
            f"What work block {ASKED_ID} captured was already deleted, on Mon 07 Dec 2026, 16:00 GMT. "
            "There is nothing left to delete."
        ),
    ),
    ("delete", MISSING): Expected(
        exit_codes.ERROR,
        (
            f"FAIL No work block with the id {ASKED_ID} is in the record repo at <record repo>, or waiting "
            "in the log directory. Nothing was deleted. Why Goodall deletes only what a work block it can "
            "find captured, so it never deletes by guesswork. Next Check the id against the file names in "
            "the work-blocks folder of the record repo."
        ),
    ),
    ("delete", UNREADABLE): Expected(
        exit_codes.ERROR,
        (
            f"FAIL Goodall could not read the work block record <record repo>/work-blocks/{ASKED_ID}.json. "
            "Nothing was deleted. Why Which agent sessions belong to a work block is worked out from when "
            "it started and ended, so goodall deletes nothing it cannot read the times of, rather than "
            "guess. Next Look at the file. If it is in the record repo, git log -p shows how it changed, "
            "and git restore can put back the last committed version. Then run this command again."
        ),
    ),
    ("fixblock", RECORDED): Expected(
        exit_codes.SUCCESS,
        (
            "Recorded that the work block from Mon 07 Dec 2026, 14:00 GMT to Mon 07 Dec 2026, 14:30 GMT "
            "counts towards research; it had been recorded as research."
        ),
        whole=False,
    ),
    ("fixblock", WAITING): Expected(
        exit_codes.ERROR,
        (
            f"FAIL The record of the work block {ASKED_ID} is still waiting on this Mac and has not "
            "reached the record repo yet, so it cannot be fixed yet. Nothing was recorded. Why A fix is "
            "kept beside the work block's record in the record repo. Next First run goodall status, which "
            "writes waiting records into the record repo, then run this command again."
        ),
    ),
    ("fixblock", DELETED): Expected(
        exit_codes.ERROR,
        (
            f"FAIL What work block {ASKED_ID} captured was deleted, on Mon 07 Dec 2026, 16:00 GMT. Nothing "
            "was recorded. Why Its record in the record repo now says only that a work block was deleted, "
            "and no longer counts towards any workstream, so there is nothing for a fix to correct. Next "
            "Nothing needs doing for this work block. To fix another, run goodall status, which lists "
            "each of your work blocks still waiting for its workstream, with the command to run. Try "
            "goodall status"
        ),
    ),
    ("fixblock", DELETED_WHILE_WAITING): Expected(
        exit_codes.ERROR,
        (
            f"FAIL What work block {ASKED_ID} captured was deleted, on Mon 07 Dec 2026, 16:00 GMT. Nothing "
            "was recorded. Why Its record in the record repo now says only that a work block was deleted, "
            "and no longer counts towards any workstream, so there is nothing for a fix to correct. Next "
            "Nothing needs doing for this work block. To fix another, run goodall status, which lists "
            "each of your work blocks still waiting for its workstream, with the command to run. Try "
            "goodall status"
        ),
    ),
    ("fixblock", MISSING): Expected(
        exit_codes.ERROR,
        (
            f"FAIL No work block record with the id {ASKED_ID} is in the record repo at <record repo>. "
            "Nothing was recorded. Why A fix is recorded only for a work block goodall can find, so it "
            "never names one that does not exist. Next Check the id against goodall status, which lists "
            "each of your work blocks still waiting for its workstream. If the work block was recorded on "
            "another Mac, bring this Mac's copy of the record repo up to date first."
        ),
    ),
    ("fixblock", UNREADABLE): Expected(
        exit_codes.ERROR,
        (
            f"FAIL Goodall could not read the work block record <record repo>/work-blocks/{ASKED_ID}.json. "
            "Nothing was recorded. Why A fix is recorded only for a work block goodall can read, so it "
            "never names one by guesswork. Next Look at the file. If it is in the record repo, git log -p "
            "shows how it changed, and git restore can put back the last committed version."
        ),
    ),
    ("timeline", RECORDED): Expected(
        exit_codes.SUCCESS,
        (
            f"Work block {ASKED_ID} Ran Mon 07 Dec 2026, 14:00 GMT to Mon 07 Dec 2026, 14:30 GMT (30 min) "
            "End state clean"
        ),
        whole=False,
    ),
    ("timeline", WAITING): Expected(
        exit_codes.SUCCESS,
        (
            f"Work block {ASKED_ID} Ran Mon 07 Dec 2026, 14:00 GMT to Mon 07 Dec 2026, 14:30 GMT (30 min) "
            "End state clean"
        ),
        whole=False,
    ),
    ("timeline", DELETED): Expected(
        exit_codes.ERROR,
        (
            f"FAIL What work block {ASKED_ID} captured was deleted, on Mon 07 Dec 2026, 16:00 GMT, so "
            "there is nothing of it to show. Why goodall delete deleted its transcripts and telemetry, "
            "and its record in the record repo now says only that a work block was deleted, and when. The "
            "timeline is built from those, so it no longer holds the work block. Next Nothing needs "
            "doing. To see another work block, give its id, or leave the id out to see the last one that "
            f"ended. Try goodall timeline {OTHER_ID}"
        ),
    ),
    ("timeline", DELETED_WHILE_WAITING): Expected(
        exit_codes.ERROR,
        (
            f"FAIL What work block {ASKED_ID} captured was deleted, on Mon 07 Dec 2026, 16:00 GMT, so "
            "there is nothing of it to show. Why goodall delete deleted its transcripts and telemetry, "
            "and its record in the record repo now says only that a work block was deleted, and when. The "
            "timeline is built from those, so it no longer holds the work block. Next Nothing needs "
            "doing. To see another work block, give its id, or leave the id out to see the last one that "
            f"ended. Try goodall timeline {OTHER_ID}"
        ),
    ),
    ("timeline", MISSING): Expected(
        exit_codes.ERROR,
        (
            "FAIL The id given is not the id of the running work block or of an ended one in the "
            "timeline. Why A work block's id is shown by goodall stop and goodall timeline, and is the "
            "name of its file in the record repo's work-blocks folder. Next Use one of the latest: "
            f"{OTHER_ID}; or leave the id out to see the last one. If the work block ended a moment ago, "
            f"run goodall timeline --rebuild first. Try goodall timeline {OTHER_ID}"
        ),
    ),
    ("timeline", UNREADABLE): Expected(
        exit_codes.ERROR,
        (
            f"FAIL Goodall could not read the work block record <record repo>/work-blocks/{ASKED_ID}.json, so "
            "there is nothing to show. Why The timeline is built from the work blocks' records, and a record "
            "goodall cannot read is left out. Next Look at the file. If it is in the record repo, git log -p "
            "shows how it changed, and git restore can put back the last committed version. Then build the "
            f"timeline again with goodall timeline --rebuild. Try goodall timeline --rebuild {ASKED_ID}"
        ),
    ),
    ("summary", RECORDED): Expected(
        exit_codes.SUCCESS,
        f"It lists the latest 2 work blocks that have ended and shows {ASKED_ID} first.",
        whole=False,
    ),
    ("summary", WAITING): Expected(
        exit_codes.SUCCESS,
        f"It lists the latest 2 work blocks that have ended and shows {ASKED_ID} first.",
        whole=False,
    ),
    ("summary", DELETED): Expected(
        exit_codes.ERROR,
        (
            f"FAIL What work block {ASKED_ID} captured was deleted, so there is nothing of it to show and "
            "no page was written. Why goodall delete removed its transcripts and telemetry, and the page "
            "is read from them. Next Nothing needs doing. Leave the id out to see the latest work block "
            "that ended. Try goodall summary"
        ),
    ),
    ("summary", DELETED_WHILE_WAITING): Expected(
        exit_codes.ERROR,
        (
            f"FAIL What work block {ASKED_ID} captured was deleted, so there is nothing of it to show and "
            "no page was written. Why goodall delete removed its transcripts and telemetry, and the page "
            "is read from them. Next Nothing needs doing. Leave the id out to see the latest work block "
            "that ended. Try goodall summary"
        ),
    ),
    ("summary", MISSING): Expected(
        exit_codes.ERROR,
        (
            "FAIL The id given is not one of the latest 1 work block that have ended, so no page was "
            "written. Why A work block's id is shown by goodall stop and goodall timeline, and is the "
            "name of its file in the record repo's work-blocks folder. The page lists only the latest "
            f"work blocks. Next Use one of the latest: {OTHER_ID}; or leave the id out to see the newest. "
            f"Try goodall summary {OTHER_ID}"
        ),
    ),
    ("summary", UNREADABLE): Expected(
        exit_codes.ERROR,
        (
            f"FAIL Goodall could not read the work block record <record repo>/work-blocks/{ASKED_ID}.json, so "
            "no page was written. Why The page lists the work blocks in the timeline, which is built from "
            "their records, and a record goodall cannot read is left out. Next Look at the file. If it is in "
            "the record repo, git log -p shows how it changed, and git restore can put back the last "
            f"committed version. Then run goodall summary again. Try goodall summary {ASKED_ID}"
        ),
    ),
    ("logs", RECORDED): Expected(
        exit_codes.SUCCESS,
        (
            f"Work block {ASKED_ID} State ended Contributor ada-lovelace Workstream research Started Mon "
            "07 Dec 2026, 14:00 GMT Ended Mon 07 Dec 2026, 14:30 GMT"
        ),
        whole=False,
    ),
    ("logs", WAITING): Expected(
        exit_codes.SUCCESS,
        (
            f"Work block {ASKED_ID} State waiting: ended, and its record is still in the log directory, "
            "for goodall status to record Contributor ada-lovelace Workstream research Started Mon 07 Dec "
            "2026, 14:00 GMT Ended Mon 07 Dec 2026, 14:30 GMT"
        ),
        whole=False,
    ),
    ("logs", DELETED): Expected(
        exit_codes.SUCCESS,
        (
            "Eval garden-pilot Record repo <record repo> Log directory <log directory> Work block "
            f"{ASKED_ID} State deleted Mon 07 Dec 2026, 16:00 GMT, with goodall delete Notes 0 Mistakes 0 "
            f"Record <record repo>/work-blocks/{ASKED_ID}.json Work block fixes: none Notes: none "
            "Mistakes: none Raw records in the log directory, with line counts (their contents are not "
            "shown): none"
        ),
    ),
    ("logs", DELETED_WHILE_WAITING): Expected(
        exit_codes.SUCCESS,
        (
            "Eval garden-pilot Record repo <record repo> Log directory <log directory> Work block "
            f"{ASKED_ID} State deleted Mon 07 Dec 2026, 16:00 GMT, with goodall delete Notes 0 Mistakes 0 "
            "Record <log directory>/work-blocks/unrecorded/"
            f"{ASKED_ID}.json Work block fixes: none Notes: none "
            "Mistakes: none Raw records in the log directory, with line counts (their contents are not "
            "shown): none"
        ),
    ),
    ("logs", MISSING): Expected(
        exit_codes.ERROR,
        (
            f"FAIL No work block in this eval has the id {ASKED_ID}. Why goodall logs looks in the record "
            "repo's work-blocks folder, and in the log directory for a work block still running or a "
            "record still waiting. Next List the work blocks, copy the id of the one you mean, and run "
            "goodall logs with it. Try goodall logs"
        ),
    ),
    ("logs", UNREADABLE): Expected(
        exit_codes.ERROR,
        (
            f"FAIL No work block in this eval has the id {ASKED_ID}. Why goodall logs looks in the record "
            "repo's work-blocks folder, and in the log directory for a work block still running or a "
            "record still waiting. Next List the work blocks, copy the id of the one you mean, and run "
            "goodall logs with it. Try goodall logs WARN The file <record "
            f"repo>/work-blocks/{ASKED_ID}.json cannot be read as a goodall record, so it is left out. Why "
            "Goodall reads each record in the shape it wrote it; a file edited by hand, or cut short, may "
            "not be. Next Look at the file. If it is in the record repo, git log -p shows how it changed, "
            "and git restore can put back the last committed version. If it cannot be mended, tell the "
            "researcher who runs the eval."
        ),
    ),
}


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("command", list(COMMANDS))
def test_each_command_says_what_state_the_work_block_is_in(
    command: str, state: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = make_account(tmp_path, monkeypatch)
    set_up_state(account, state)

    run = run_goodall(account, COMMANDS[command])

    expected = EXPECTED[(command, state)]
    assert run.exit_code == expected.exit_code, run.printed
    if expected.whole:
        assert run.printed == expected.printed
    else:
        assert expected.printed in run.printed
