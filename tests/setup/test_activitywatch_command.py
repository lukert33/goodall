"""Tests for `goodall activitywatch add` and `goodall activitywatch remove` (goodall-ayy.25).

Each test sets up an eval account the way `goodall onboard` does, through
`cli.main` with the fake runner, then drives the new commands the way a
person or an agent would. ActivityWatch is the simulation in
tests/activitywatch_simulation.py, keeping its files in the test's own home
folder; every identifier is made up.
"""

import io
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from test_onboard_activitywatch import (
    NOW,
    activitywatch_folder,
    agent_file,
    answers_text,
    client_settings_file,
    git_identity,  # noqa: F401  (a fixture: it gives git a name and email in the temporary home folder)
    port_in,
    run_onboard,
    server_settings_file,
    settings_after,
    this_accounts_activitywatch,
)

from activitywatch_simulation import DEVICE_ID, OTHER_ACCOUNTS_DEVICE_ID, SYNTHETIC_HOSTNAME, SimulatedActivityWatch
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, PretendProgram, ScriptedAnswer
from goodall.core.local_settings import LocalSettings
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.setup import system_places


@dataclass(frozen=True)
class CommandRun:
    exit_code: int
    standard_output: str
    standard_error: str

    @property
    def everything_printed(self) -> str:
        return " ".join((self.standard_output + "\n" + self.standard_error).split())

    @property
    def document(self) -> dict[str, object]:
        loaded = json.loads(self.standard_output)
        assert isinstance(loaded, dict)
        return loaded


def run_goodall(
    arguments: list[str], server: SimulatedActivityWatch | None, runner: FakeRunner | None = None
) -> CommandRun:
    """Run `goodall <arguments>` in this account; with no server, any curl, open or launchctl fails."""
    if runner is None:
        runner = FakeRunner()
    if server is not None:
        server.script(runner)
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: NOW)
    return CommandRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def eval_account_without_activitywatch(tmp_path: Path) -> SimulatedActivityWatch:
    """Onboard an eval account whose eval leaves ActivityWatch out; ActivityWatch is installed and not running."""
    server = this_accounts_activitywatch()
    onboarding = run_onboard(tmp_path, answers_text(tmp_path, includes_activitywatch=False), server)
    assert onboarding.exit_code == exit_codes.SUCCESS, onboarding.everything_printed
    assert not agent_file().exists()
    return server


def record_repo_of(settings: LocalSettings) -> Path:
    return settings.record_repo.path


def git_in(folder: Path, *arguments: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, text=True, check=True)
    return done.stdout


def eval_config_text() -> str:
    return (record_repo_of(settings_after()) / "eval.toml").read_text()


def commit_count() -> int:
    return len(git_in(record_repo_of(settings_after()), "log", "--format=%H").split())


# ---------------------------------------------------------------------------
# goodall activitywatch add


def test_add_gives_an_eval_without_activitywatch_its_port_agent_and_identifier(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert "activitywatch = true" in eval_config_text()
    assert "activitywatch = false" not in eval_config_text()
    # The choice is committed on its own, and eval.toml is clean afterwards.
    repo = record_repo_of(settings_after())
    assert git_in(repo, "status", "--porcelain").strip() == ""
    assert "ActivityWatch" in git_in(repo, "log", "-1", "--format=%s")
    assert port_in(server_settings_file()) == "5610"
    assert port_in(client_settings_file()) == "5610"
    assert agent_file().exists()
    assert server.port == 5610
    assert server.competing_copies == 0
    settings = settings_after()
    assert settings.activitywatch_port == 5610
    assert settings.activitywatch_device_id == DEVICE_ID
    assert "WARN" not in run.everything_printed
    assert DEVICE_ID not in run.standard_output + run.standard_error


def test_add_with_json_reports_each_change_by_a_stable_id(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)

    run = run_goodall(["activitywatch", "add", "--json"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    document = run.document
    assert document["action"] == "add"
    assert document["outcome"] == "applied"
    changes = document["changes"]
    assert isinstance(changes, list)
    done_ids = [change["id"] for change in changes if change["done"]]
    assert "eval_config" in done_ids
    assert "record_repo_commit" in done_ids
    assert "activitywatch_launch_agent" in done_ids
    assert "activitywatch_identifier" in done_ids
    assert document["failures"] == []
    assert DEVICE_ID not in run.standard_output


def test_add_again_changes_nothing_and_commits_nothing(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    run_goodall(["activitywatch", "add"], server)
    commits_before = commit_count()
    agent_text = agent_file().read_bytes()

    again = run_goodall(["activitywatch", "add", "--json"], server)

    assert again.exit_code == exit_codes.SUCCESS, again.everything_printed
    assert again.document["outcome"] == "nothing_to_change"
    assert commit_count() == commits_before
    assert agent_file().read_bytes() == agent_text
    assert server.times_started_by_launchd == 1


def test_add_puts_the_line_in_an_eval_config_that_has_none(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    config_file = record_repo_of(settings_after()) / "eval.toml"
    without_line = config_file.read_text().replace("activitywatch = false\n", "")
    assert "activitywatch" not in without_line
    config_file.write_text(without_line)
    git_in(config_file.parent, "commit", "--quiet", "-am", "Leave out the activitywatch line")

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert eval_config_text().count("activitywatch = true") == 1
    # Only that line was added.
    assert eval_config_text().replace("activitywatch = true\n", "") == without_line


def test_add_installs_activitywatch_with_homebrew_when_it_is_missing(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    server.set_installed(False)
    brew = system_places.HOMEBREW_PROGRAMS[0]
    brew.parent.mkdir(parents=True)
    brew.write_text("#!/bin/sh\n")
    brew.chmod(0o755)
    brew_commands: list[list[str]] = []

    def pretend_brew(command: Command) -> ScriptedAnswer:
        brew_commands.append(command.arguments)
        server.set_installed(True)
        return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)

    runner = FakeRunner()
    runner.answer_with(str(brew), pretend_brew)

    run = run_goodall(["activitywatch", "add"], server, runner)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert brew_commands == [[str(brew), "install", "--cask", "activitywatch"]]
    assert agent_file().exists()
    assert settings_after().activitywatch_device_id == DEVICE_ID


def test_add_without_activitywatch_or_homebrew_records_the_choice_and_says_how_to_finish(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    server.set_installed(False)

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert "activitywatch = true" in eval_config_text()
    assert "WARN" in run.everything_printed
    assert "goodall activitywatch add again" in run.everything_printed
    assert settings_after().activitywatch_device_id is None

    server.set_installed(True)
    finished = run_goodall(["activitywatch", "add"], server)

    assert finished.exit_code == exit_codes.SUCCESS, finished.everything_printed
    assert settings_after().activitywatch_device_id == DEVICE_ID
    assert agent_file().exists()


# ---------------------------------------------------------------------------
# goodall activitywatch add in a mixed account (ADR 0021, amended 2026-12-12)

# Two work blocks, with time between them that is not the eval's.
FIRST_BLOCK_START = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
FIRST_BLOCK_END = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)
SECOND_BLOCK_START = datetime(2026, 11, 21, 14, 0, tzinfo=UTC)
SECOND_BLOCK_END = datetime(2026, 11, 21, 15, 0, tzinfo=UTC)

WINDOW_BUCKET_ID = f"aw-watcher-window_{SYNTHETIC_HOSTNAME}"
AFK_BUCKET_ID = f"aw-watcher-afk_{SYNTHETIC_HOSTNAME}"

# A window title from outside every work block, which must never reach the eval's records.
OUTSIDE_TITLE = "SYNTHETIC-OUTSIDE-personal-letter.txt"
INSIDE_TITLE = "SYNTHETIC-INSIDE-domain-shortlist.txt"


def served_event(event_id: int, started: datetime, seconds: float, data: dict[str, object]) -> dict[str, object]:
    return {
        "id": event_id,
        "timestamp": started.strftime("%Y-%m-%dT%H:%M:%S.%f+00:00"),
        "duration": seconds,
        "data": data,
    }


def mixed_account(tmp_path: Path) -> SimulatedActivityWatch:
    """Onboard a mixed account whose eval leaves ActivityWatch out, with the person's own ActivityWatch running.

    Their ActivityWatch is as a person who installed it themselves has it:
    on its default port, started by them, holding what it recorded all day,
    inside work blocks and outside them.
    """
    server = this_accounts_activitywatch()
    onboarding = run_onboard(
        tmp_path, answers_text(tmp_path, includes_activitywatch=False, account_mode="mixed"), server
    )
    assert onboarding.exit_code == exit_codes.SUCCESS, onboarding.everything_printed
    server.start()
    assert server.port == 5600
    server.add_bucket(
        WINDOW_BUCKET_ID,
        "currentwindow",
        [
            served_event(1, FIRST_BLOCK_START - timedelta(hours=2), 600.0, {"app": "Mail", "title": OUTSIDE_TITLE}),
            # Crosses the first work block's start: half an hour before it, half an hour inside.
            served_event(2, FIRST_BLOCK_START - timedelta(minutes=30), 3600.0, {"app": "Safari", "title": "a"}),
            served_event(3, FIRST_BLOCK_START + timedelta(minutes=40), 300.0, {"app": "Notes", "title": INSIDE_TITLE}),
            served_event(4, FIRST_BLOCK_END + timedelta(hours=3), 900.0, {"app": "Mail", "title": OUTSIDE_TITLE}),
            served_event(5, SECOND_BLOCK_START + timedelta(minutes=5), 120.0, {"app": "Notes", "title": INSIDE_TITLE}),
            served_event(6, SECOND_BLOCK_END + timedelta(minutes=5), 60.0, {"app": "Mail", "title": OUTSIDE_TITLE}),
        ],
    )
    server.add_bucket(
        AFK_BUCKET_ID,
        "afkstatus",
        # At the keyboard from before the first work block until after the second.
        [served_event(1, FIRST_BLOCK_START - timedelta(hours=3), 40 * 3600.0, {"status": "not-afk"})],
    )
    return server


def run_goodall_at(arguments: list[str], now: datetime, server: SimulatedActivityWatch) -> CommandRun:
    """Run `goodall <arguments>` at the moment `now`, with what `goodall start` runs besides ActivityWatch answered."""
    runner = FakeRunner()
    runner.answer(["claude", "--version"], standard_output="2.1.274 (Claude Code)\n")
    runner.answer_background(
        [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"],
        lambda: PretendProgram(ready_line='{"port": 4318}'),
    )
    server.script(runner)
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return CommandRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def record_work_block(server: SimulatedActivityWatch, started: datetime, ended: datetime) -> None:
    start = run_goodall_at(["start"], started, server)
    assert start.exit_code == exit_codes.SUCCESS, start.everything_printed
    stop = run_goodall_at(["stop"], ended, server)
    assert stop.exit_code == exit_codes.SUCCESS, stop.everything_printed


def copies_folder() -> Path:
    return settings_after().log_directory.path / "activitywatch"


def copied_events(bucket_id: str) -> list[dict[str, object]]:
    """Every event of one bucket in every copy in the log directory."""
    found: list[dict[str, object]] = []
    for copy_folder in sorted(copies_folder().iterdir()):
        events_file = copy_folder / "events" / f"{bucket_id}.json"
        found.extend(json.loads(events_file.read_text()))
    return found


def everything_in_the_log_directory() -> str:
    texts = []
    for path in sorted(settings_after().log_directory.path.rglob("*")):
        if path.is_file():
            texts.append(path.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(texts)


def assert_inside_a_work_block(event: dict[str, object]) -> None:
    started = datetime.fromisoformat(str(event["timestamp"]))
    duration = event["duration"]
    assert isinstance(duration, int | float)
    ended = started + timedelta(seconds=duration)
    for block_start, block_end in [(FIRST_BLOCK_START, FIRST_BLOCK_END), (SECOND_BLOCK_START, SECOND_BLOCK_END)]:
        if block_start <= started and ended <= block_end:
            return
    raise AssertionError(f"an event from {started} to {ended} is outside every work block")


def test_add_in_a_mixed_account_includes_activitywatch_and_fills_in_earlier_work_blocks(tmp_path: Path) -> None:
    server = mixed_account(tmp_path)
    record_work_block(server, FIRST_BLOCK_START, FIRST_BLOCK_END)
    record_work_block(server, SECOND_BLOCK_START, SECOND_BLOCK_END)
    # Before ActivityWatch is added, nothing of it is asked or copied.
    assert not copies_folder().exists()
    requests_before = len(server.requests)

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert len(server.requests) > requests_before
    assert "activitywatch = true" in eval_config_text()
    repo = record_repo_of(settings_after())
    assert git_in(repo, "status", "--porcelain").strip() == ""
    settings = settings_after()
    assert settings.account_mode == "mixed"
    # The account's own ActivityWatch, as it is: its default port, and its identifier.
    assert settings.activitywatch_port == 5600
    assert settings.activitywatch_device_id == DEVICE_ID
    # Nothing of the person's ActivityWatch is changed, started or stopped.
    assert not agent_file().exists()
    assert port_in(server_settings_file()) is None
    assert server.times_opened == 0
    assert server.launchctl_calls == []
    assert server.times_asked_to_quit == 0
    assert server.is_running()
    # One copy for each earlier work block, each holding only what fell inside it.
    assert len(sorted(copies_folder().iterdir())) == 2
    window_events = copied_events(WINDOW_BUCKET_ID)
    assert sorted(int(str(window_event["id"])) for window_event in window_events) == [2, 3, 5]
    for copied_event in [*window_events, *copied_events(AFK_BUCKET_ID)]:
        assert_inside_a_work_block(copied_event)
    assert OUTSIDE_TITLE not in everything_in_the_log_directory()
    assert INSIDE_TITLE in everything_in_the_log_directory()
    assert "2 earlier work blocks" in run.everything_printed
    assert "WARN" not in run.everything_printed
    for private_text in [DEVICE_ID, SYNTHETIC_HOSTNAME, INSIDE_TITLE, OUTSIDE_TITLE]:
        assert private_text not in run.standard_output + run.standard_error


def test_add_again_in_a_mixed_account_changes_nothing_and_copies_nothing(tmp_path: Path) -> None:
    server = mixed_account(tmp_path)
    record_work_block(server, FIRST_BLOCK_START, FIRST_BLOCK_END)
    first = run_goodall(["activitywatch", "add"], server)
    assert first.exit_code == exit_codes.SUCCESS, first.everything_printed
    commits_before = commit_count()
    copies_before = sorted(path.name for path in copies_folder().iterdir())

    again = run_goodall(["activitywatch", "add"], server)

    assert again.exit_code == exit_codes.SUCCESS, again.everything_printed
    assert "Nothing to change" in again.everything_printed
    assert commit_count() == commits_before
    assert sorted(path.name for path in copies_folder().iterdir()) == copies_before


def test_add_with_json_in_a_mixed_account_says_how_many_work_blocks_it_filled_in(tmp_path: Path) -> None:
    server = mixed_account(tmp_path)
    record_work_block(server, FIRST_BLOCK_START, FIRST_BLOCK_END)
    record_work_block(server, SECOND_BLOCK_START, SECOND_BLOCK_END)

    run = run_goodall(["activitywatch", "add", "--json"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert run.document["outcome"] == "applied"
    assert run.document["work_blocks_filled_in"] == 2
    again = run_goodall(["activitywatch", "add", "--json"], server)
    assert again.document["outcome"] == "nothing_to_change"
    assert again.document["work_blocks_filled_in"] == 0


def test_add_in_a_mixed_account_whose_activitywatch_is_not_running_changes_nothing_and_starts_nothing(
    tmp_path: Path,
) -> None:
    server = mixed_account(tmp_path)
    server.quit()
    commits_before = commit_count()

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.ERROR
    assert "Open ActivityWatch" in run.everything_printed
    assert "goodall activitywatch add" in run.everything_printed
    assert "activitywatch = false" in eval_config_text()
    assert commit_count() == commits_before
    assert settings_after().activitywatch_port is None
    assert server.times_opened == 0
    assert server.launchctl_calls == []
    assert not agent_file().exists()


def test_add_in_a_mixed_account_refuses_another_accounts_activitywatch_on_the_port(tmp_path: Path) -> None:
    server = mixed_account(tmp_path)
    # This account's own ActivityWatch wrote its identifier file when it first ran. Now another account's
    # ActivityWatch answers on the port instead, as when that account signed in first.
    server.write_device_id_file()
    server.device_id = OTHER_ACCOUNTS_DEVICE_ID

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.ERROR
    assert "activitywatch = false" in eval_config_text()
    assert settings_after().activitywatch_device_id is None
    assert not copies_folder().exists()
    assert OTHER_ACCOUNTS_DEVICE_ID not in run.standard_output + run.standard_error


def test_after_add_a_work_block_in_a_mixed_account_is_copied_clipped_and_activitywatch_is_left_running(
    tmp_path: Path,
) -> None:
    server = mixed_account(tmp_path)
    added = run_goodall(["activitywatch", "add"], server)
    assert added.exit_code == exit_codes.SUCCESS, added.everything_printed
    assert not copies_folder().exists()

    record_work_block(server, FIRST_BLOCK_START, FIRST_BLOCK_END)

    assert len(sorted(copies_folder().iterdir())) == 1
    assert sorted(int(str(window_event["id"])) for window_event in copied_events(WINDOW_BUCKET_ID)) == [2, 3]
    for copied_event in [*copied_events(WINDOW_BUCKET_ID), *copied_events(AFK_BUCKET_ID)]:
        assert_inside_a_work_block(copied_event)
    assert OUTSIDE_TITLE not in everything_in_the_log_directory()
    # goodall neither started nor quit the person's own ActivityWatch.
    assert server.times_opened == 0
    assert server.times_asked_to_quit == 0
    assert server.launchctl_calls == []
    assert server.is_running()


def test_remove_in_a_mixed_account_leaves_the_persons_activitywatch_running(tmp_path: Path) -> None:
    server = mixed_account(tmp_path)
    added = run_goodall(["activitywatch", "add"], server)
    assert added.exit_code == exit_codes.SUCCESS, added.everything_printed

    run = run_goodall(["activitywatch", "remove"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert "activitywatch = false" in eval_config_text()
    assert server.times_asked_to_quit == 0
    assert server.is_running()


def test_remove_in_a_mixed_account_does_not_claim_the_persons_activitywatch_is_running(tmp_path: Path) -> None:
    # Goodall never looks at whether it runs when it removes it, so the closing words must not say it does.
    server = mixed_account(tmp_path)
    run_goodall(["activitywatch", "add"], server)

    run = run_goodall(["activitywatch", "remove"], server)

    assert "left running" not in run.everything_printed
    assert "is left as it was" in run.everything_printed


def test_add_refuses_when_eval_toml_has_uncommitted_changes(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    config_file = record_repo_of(settings_after()) / "eval.toml"
    config_file.write_text(config_file.read_text() + "\n# a note I have not committed\n")

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.ERROR
    assert "commit your changes to eval.toml" in run.everything_printed
    assert "activitywatch = false" in eval_config_text()
    assert not agent_file().exists()
    assert not port_in_exists()


def port_in_exists() -> bool:
    return server_settings_file().exists() and port_in(server_settings_file()) is not None


def test_add_before_setup_says_to_run_onboard(tmp_path: Path) -> None:
    run = run_goodall(["activitywatch", "add"], None)

    assert run.exit_code == exit_codes.ERROR
    assert "goodall onboard" in run.everything_printed


# ---------------------------------------------------------------------------
# goodall activitywatch remove


def eval_account_with_activitywatch(tmp_path: Path) -> SimulatedActivityWatch:
    server = eval_account_without_activitywatch(tmp_path)
    added = run_goodall(["activitywatch", "add"], server)
    assert added.exit_code == exit_codes.SUCCESS, added.everything_printed
    assert server.is_running()
    return server


def test_remove_stops_activitywatch_takes_it_out_of_the_config_and_keeps_its_data(tmp_path: Path) -> None:
    server = eval_account_with_activitywatch(tmp_path)
    data_before = {}
    for path in sorted(activitywatch_folder().rglob("*")):
        if path.is_file():
            data_before[path] = path.read_bytes()
    assert data_before

    run = run_goodall(["activitywatch", "remove"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert not server.is_running()
    assert not agent_file().exists()
    assert not server.agent_loaded
    assert "activitywatch = false" in eval_config_text()
    repo = record_repo_of(settings_after())
    assert git_in(repo, "status", "--porcelain").strip() == ""
    # Invariant 2: nothing ActivityWatch recorded or configured is touched.
    for path, content in data_before.items():
        assert path.read_bytes() == content
    assert "keeps" in run.everything_printed


def test_remove_again_changes_nothing(tmp_path: Path) -> None:
    server = eval_account_with_activitywatch(tmp_path)
    run_goodall(["activitywatch", "remove"], server)
    commits_before = commit_count()
    quits_before = server.times_asked_to_quit

    again = run_goodall(["activitywatch", "remove", "--json"], server)

    assert again.exit_code == exit_codes.SUCCESS, again.everything_printed
    assert again.document["outcome"] == "nothing_to_change"
    assert commit_count() == commits_before
    assert server.times_asked_to_quit == quits_before


def test_remove_then_add_brings_it_back_on_the_same_port(tmp_path: Path) -> None:
    server = eval_account_with_activitywatch(tmp_path)
    run_goodall(["activitywatch", "remove"], server)

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert "activitywatch = true" in eval_config_text()
    assert agent_file().exists()
    assert server.is_running()
    assert server.port == 5610
    assert os.path.exists(server_settings_file())


def test_remove_in_an_eval_that_never_had_activitywatch_changes_nothing(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    commits_before = commit_count()

    run = run_goodall(["activitywatch", "remove", "--json"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert run.document["outcome"] == "nothing_to_change"
    assert commit_count() == commits_before
    assert server.times_asked_to_quit == 0


def test_remove_that_cannot_quit_activitywatch_stops_before_changing_the_config(tmp_path: Path) -> None:
    server = eval_account_with_activitywatch(tmp_path)
    server.pkill_exit_code = 2

    run = run_goodall(["activitywatch", "remove"], server)

    assert run.exit_code == exit_codes.ERROR
    assert "activitywatch = true" in eval_config_text()
    assert agent_file().exists()
    assert "goodall activitywatch remove again" in run.everything_printed
