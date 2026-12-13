"""Tests for copying ActivityWatch's data into the log directory when a work block ends (ADR 0016).

The first half runs goodall commands the way a person would, in this
process, with a captured terminal, a clock the test sets, and the fake
runner. The fake runner hands every `curl` to `SimulatedActivityWatch`
(tests/activitywatch_simulation.py), which answers as the real server did in the hand test of 2026-11-26
(Beads issue goodall-fs9.19): the bucket list needs its trailing slash, a
bucket's events must not have one, a raw `+` in a time is refused, and a
range clips the event that crosses its start. It also hands it every
`open -g -a ActivityWatch`, which `goodall start` runs when nothing answers
(goodall.capture.activitywatch_running). The second half pins the pieces of
goodall.capture.activitywatch_copies and goodall.capture.activitywatch_running one at a
time.

Nothing here contacts a real ActivityWatch, and every title, page address,
hostname and identifier is made up.
"""

import io
import json
import os
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from activitywatch_simulation import (
    DEVICE_ID,
    OTHER_ACCOUNTS_DEVICE_ID,
    PORT,
    SYNTHETIC_HOSTNAME,
    SimulatedActivityWatch,
    as_served_json,
)
from goodall.capture import activitywatch_copies, activitywatch_launch_agent, activitywatch_running
from goodall.command_line import cli
from goodall.core.fake_runner import FakeRunner, PretendProgram, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.setup import system_places
from goodall.surfaces import menu_bar_icon

# Text that must never reach goodall's terminal output or the record repo.
SYNTHETIC_WINDOW_TITLE = "SYNTHETIC-TITLE-domain-shortlist.txt"
SYNTHETIC_PAGE_ADDRESS = "https://synthetic.example/private/SYNTHETIC-PAGE"
PRIVATE_TEXTS = [
    SYNTHETIC_HOSTNAME,
    SYNTHETIC_WINDOW_TITLE,
    SYNTHETIC_PAGE_ADDRESS,
    "SYNTHETIC",
    DEVICE_ID,
    OTHER_ACCOUNTS_DEVICE_ID,
]

# Bucket ids are a watcher's name and the Mac's hostname, as ActivityWatch names them.
WINDOW_BUCKET_ID = f"aw-watcher-window_{SYNTHETIC_HOSTNAME}"
AFK_BUCKET_ID = f"aw-watcher-afk_{SYNTHETIC_HOSTNAME}"

BLOCK_START = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
BLOCK_END = BLOCK_START + timedelta(hours=1)


# ---------------------------------------------------------------------------
# Events for the simulated server to hold


def event(event_id: int, started: datetime, seconds: float, data: dict[str, object]) -> dict[str, object]:
    """One event as ActivityWatch's server answers it: an id, a start ending in +00:00, a duration and its data."""
    return {
        "id": event_id,
        "timestamp": started.strftime("%Y-%m-%dT%H:%M:%S.%f+00:00"),
        "duration": seconds,
        "data": data,
    }


def window_event(event_id: int, started: datetime, seconds: float) -> dict[str, object]:
    """A window event with a title and a page address that goodall must copy and never show."""
    return event(
        event_id, started, seconds, {"app": "Safari", "title": SYNTHETIC_WINDOW_TITLE, "url": SYNTHETIC_PAGE_ADDRESS}
    )


def afk_event(event_id: int, started: datetime, seconds: float) -> dict[str, object]:
    return event(event_id, started, seconds, {"status": "not-afk"})


def working_server() -> SimulatedActivityWatch:
    """A server with a window bucket and an AFK bucket holding events from before and inside the work block."""
    server = SimulatedActivityWatch()
    server.add_bucket(
        WINDOW_BUCKET_ID,
        "currentwindow",
        [
            window_event(1, BLOCK_START - timedelta(days=2), 60.0),
            window_event(2, BLOCK_START + timedelta(minutes=10), 300.0),
        ],
    )
    server.add_bucket(AFK_BUCKET_ID, "afkstatus", [afk_event(1, BLOCK_START + timedelta(minutes=1), 3000.0)])
    return server


# ---------------------------------------------------------------------------
# An eval account, and running goodall in it


@dataclass(frozen=True)
class EvalAccount:
    """The folders these tests touch, all inside tmp_path."""

    config_directory: Path
    record_repo: Path
    log_directory: Path

    @property
    def settings_file(self) -> Path:
        return self.config_directory / "local-settings.toml"

    @property
    def copies_folder(self) -> Path:
        return self.log_directory / "activitywatch"


EVAL_CONFIG_TEXT = """\
schema_version = 2
name = "goodall-pilot"
description = "A test eval."
workstreams = ["research"]

[[contributors]]
id = "ada-lovelace"
display_name = "Ada Lovelace"

[[scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]
"""

EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT = EVAL_CONFIG_TEXT.replace(
    'description = "A test eval."\n', 'description = "A test eval."\nactivitywatch = true\n'
)


def git(working_directory: Path, *arguments: str) -> str:
    """Run git for the test's own setup and checks, free of any GIT_ variable the test run inherited."""
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    completed = subprocess.run(
        ["git", *arguments], cwd=working_directory, env=environment, capture_output=True, check=True, text=True
    )
    return completed.stdout


def make_eval_account(
    tmp_path: Path,
    includes_activitywatch: bool = True,
    device_id: str | None = DEVICE_ID,
    account_mode: str | None = None,
) -> EvalAccount:
    """Local settings, a record repo holding the eval config, and a log directory."""
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    record_repo = tmp_path / "records"
    record_repo.mkdir()
    git(record_repo, "init", "--quiet", "--initial-branch=main")
    git(record_repo, "config", "user.name", "Ada Lovelace")
    git(record_repo, "config", "user.email", "ada.lovelace@example.org")
    eval_config_text = EVAL_CONFIG_TEXT
    if includes_activitywatch:
        eval_config_text = EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT
    (record_repo / "eval.toml").write_text(eval_config_text)
    git(record_repo, "add", "eval.toml")
    git(record_repo, "commit", "--quiet", "-m", "Start the record repo")
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    settings_text = (
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    if device_id is not None:
        settings_text += f'activitywatch_port = {PORT}\nactivitywatch_device_id = "{device_id}"\n'
    if account_mode is not None:
        settings_text += f'account_mode = "{account_mode}"\n'
    (config_directory / "local-settings.toml").write_text(settings_text)
    return EvalAccount(config_directory, record_repo, log_directory)


@dataclass(frozen=True)
class GoodallRun:
    """What one run of a goodall command did, as the person who ran it would see it."""

    exit_code: int
    standard_output: str
    standard_error: str
    calls: list[Command] = field(default_factory=list)

    @property
    def everything_printed(self) -> str:
        """Both streams, with each run of spaces and line breaks made one space, for phrase checks."""
        return " ".join((self.standard_output + "\n" + self.standard_error).split())

    def notifications(self) -> list[list[str]]:
        """The title and body each time goodall asked the menu bar icon's helper to show a notification."""
        found = []
        for command in self.calls:
            if command.arguments[0] == str(helper_program()):
                assert command.arguments[1] == "--notify"
                found.append(command.arguments[2:])
        return found


def helper_program() -> Path:
    """The program inside goodall.app, in the test's own Applications folder, that shows a notification."""
    return menu_bar_icon.APPLICATIONS_FOLDER / "goodall.app" / "Contents" / "MacOS" / "goodall-menu-bar-icon"


def install_helper() -> None:
    """Pretend the menu bar icon's helper is installed, so goodall asks it to show notifications."""
    helper_program().parent.mkdir(parents=True)
    helper_program().write_text("")


def make_runner(server: SimulatedActivityWatch | None) -> FakeRunner:
    """A fake runner whose `curl` reaches `server`; with None, any `curl` at all fails the test."""
    runner = FakeRunner()
    runner.answer(["claude", "--version"], standard_output="2.1.274 (Claude Code)\n")
    # goodall start's telemetry receiver, which these tests do not look at.
    runner.answer_background(
        [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"],
        lambda: PretendProgram(ready_line='{"port": 4318}'),
    )
    if server is not None:
        server.script(runner)
    else:
        # With no ActivityWatch at all, asking it to quit finds no program to signal.
        runner.answer_with(
            activitywatch_launch_agent.PKILL, lambda command: ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=1)
        )
    # The helper shows every notification it is asked for. Unless a test
    # installs it, goodall never runs it.
    runner.answer_with(str(helper_program()), lambda command: ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0))
    return runner


def run_goodall(
    eval_account: EvalAccount,
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
    now: datetime,
    server: SimulatedActivityWatch | None,
) -> GoodallRun:
    """Run a goodall command in this process at the moment `now`, with a captured terminal and the fake runner."""
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(eval_account.config_directory))
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    runner = make_runner(server)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue(), runner.calls)


def files_and_bytes(folder: Path) -> dict[str, bytes]:
    """Every file under `folder`, by its path relative to `folder`, with its exact contents."""
    found = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            found[str(path.relative_to(folder))] = path.read_bytes()
    return found


def only_copy(eval_account: EvalAccount) -> Path:
    """The one copy in `activitywatch/` in the log directory."""
    [copy_folder] = sorted(eval_account.copies_folder.iterdir())
    return copy_folder


def events_file_name(bucket_id: str) -> str:
    return f"events/{bucket_id}.json"


def everything_in_the_record_repo(record_repo: Path) -> str:
    """Every file's text in the record repo and every commit ever made there, message and contents."""
    texts = [git(record_repo, "log", "--all", "--patch", "--format=fuller")]
    for path in sorted(record_repo.rglob("*")):
        if path.is_file() and ".git" not in path.relative_to(record_repo).parts:
            texts.append(path.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(texts)


def assert_nothing_private_in(text: str) -> None:
    for private_text in PRIVATE_TEXTS:
        assert private_text not in text


# ---------------------------------------------------------------------------
# goodall stop


def test_goodall_stop_copies_what_activitywatch_answered_byte_for_byte_into_the_log_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert (start.exit_code, stop.exit_code) == (0, 0), start.standard_error + stop.standard_error
    copy_folder = only_copy(eval_account)
    assert copy_folder.name == "20261116T103000.000000Z"
    # A bucket's first copy holds all of it, events from before the work block included.
    assert files_and_bytes(copy_folder) == {
        "info.json": server.info_bytes(),
        "buckets.json": server.buckets_bytes(),
        events_file_name(WINDOW_BUCKET_ID): as_served_json(server.events_in_range(WINDOW_BUCKET_ID, None, None)),
        events_file_name(AFK_BUCKET_ID): as_served_json(server.events_in_range(AFK_BUCKET_ID, None, None)),
    }
    assert "ActivityWatch copied, 2 buckets" in stop.everything_printed
    assert stop.standard_error == ""


def test_nothing_is_asked_while_the_work_block_runs_and_requests_use_the_shapes_the_hand_test_confirmed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()

    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    # goodall start asks only whether this account's ActivityWatch is running.
    assert server.requests == ["/api/0/info"]
    server.requests.clear()
    run_goodall(eval_account, monkeypatch, ["status"], BLOCK_START + timedelta(minutes=30), server)
    assert server.requests == []
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert server.requests == [
        "/api/0/info",
        "/api/0/buckets/",
        f"/api/0/buckets/{WINDOW_BUCKET_ID}/events",
        f"/api/0/buckets/{AFK_BUCKET_ID}/events",
    ]


def test_the_copy_is_readable_only_by_the_account_and_no_file_name_ends_in_jsonl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    # A umask that would leave new files readable by everyone, as an account's default does.
    previous_umask = os.umask(0o022)
    try:
        run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
        run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)
    finally:
        os.umask(previous_umask)

    for folder_name in ("activitywatch", "activitywatch-sync"):
        checked = 0
        for path in [eval_account.log_directory / folder_name, *(eval_account.log_directory / folder_name).rglob("*")]:
            mode = stat.S_IMODE(path.stat().st_mode)
            if path.is_dir():
                assert mode == 0o700, path
            else:
                assert mode == 0o600, path
            assert not path.name.endswith(".jsonl")
            checked += 1
        assert checked > 1


def test_an_eval_without_activitywatch_asks_nothing_and_makes_no_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path, includes_activitywatch=False)

    # With no server handed to the fake runner, any curl would fail the test.
    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, None)
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, None)
    status = run_goodall(eval_account, monkeypatch, ["status"], BLOCK_END + timedelta(minutes=1), None)

    assert (start.exit_code, stop.exit_code, status.exit_code) == (0, 0, 1)
    assert not eval_account.copies_folder.exists()
    assert not (eval_account.log_directory / "activitywatch-sync").exists()
    assert "ActivityWatch" not in stop.everything_printed


def test_the_second_copy_starts_where_the_first_ended_less_a_small_overlap_with_times_ending_in_z(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)
    second_start = BLOCK_END + timedelta(hours=2)
    second_end = second_start + timedelta(minutes=45)
    server.events[WINDOW_BUCKET_ID].append(window_event(3, second_start + timedelta(minutes=5), 120.0))

    run_goodall(eval_account, monkeypatch, ["start"], second_start, server)
    server.requests.clear()
    stop = run_goodall(eval_account, monkeypatch, ["stop"], second_end, server)

    assert stop.exit_code == 0, stop.standard_error
    # The first copy ended at 10:30:00; ten minutes before it is 10:20:00.
    asked_range = "?start=2026-11-16T10:20:00Z&end=2026-11-16T13:15:00Z"
    assert server.requests == [
        "/api/0/info",
        "/api/0/buckets/",
        f"/api/0/buckets/{WINDOW_BUCKET_ID}/events{asked_range}",
        f"/api/0/buckets/{AFK_BUCKET_ID}/events{asked_range}",
    ]
    first_copy, second_copy = sorted(eval_account.copies_folder.iterdir())
    second_window_events = json.loads((second_copy / events_file_name(WINDOW_BUCKET_ID)).read_bytes())
    assert [copied_event["id"] for copied_event in second_window_events] == [3]
    # The first copy is left as it was.
    assert len(json.loads((first_copy / events_file_name(WINDOW_BUCKET_ID)).read_bytes())) == 2


def test_a_bucket_that_appears_later_is_copied_whole_the_first_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)
    editor_bucket_id = f"aw-watcher-vscode_{SYNTHETIC_HOSTNAME}"
    server.add_bucket(editor_bucket_id, "app.editor.activity", [])
    server.requests.clear()

    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_END + timedelta(hours=1), server)
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END + timedelta(hours=2), server)

    assert server.requests[-1] == f"/api/0/buckets/{editor_bucket_id}/events"
    assert "?start=" in server.requests[-2]


def test_a_bucket_id_with_characters_unsafe_in_an_address_or_a_file_name_is_quoted_in_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = SimulatedActivityWatch()
    awkward_bucket_id = "aw-watcher-window_../Ada's Mac [2]?x=1&y#z"
    server.add_bucket(awkward_bucket_id, "currentwindow", [window_event(1, BLOCK_START, 5.0)])
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert stop.exit_code == 0, stop.standard_error
    quoted = "aw-watcher-window_..%2FAda%27s%20Mac%20%5B2%5D%3Fx%3D1%26y%23z"
    assert server.requests[-1] == f"/api/0/buckets/{quoted}/events"
    assert sorted(path.name for path in (only_copy(eval_account) / "events").iterdir()) == [f"{quoted}.json"]


# ---------------------------------------------------------------------------
# Whose ActivityWatch answered


def test_another_accounts_activitywatch_on_the_port_stops_the_copy_and_none_of_its_answer_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.device_id = OTHER_ACCOUNTS_DEVICE_ID
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    server.requests.clear()

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    # The work block is not lost: it is stopped and recorded, with a warning.
    assert stop.exit_code == 0
    assert "Stopped your work block on research" in stop.everything_printed
    assert "WARN" in stop.everything_printed
    assert "reports a different device_id" in stop.everything_printed
    assert "goodall onboard" in stop.everything_printed
    assert "goodall start, stop or status" in stop.everything_printed
    # Only its answer about itself was asked for, and nothing of it stays on disk.
    assert server.requests == ["/api/0/info"]
    assert not eval_account.copies_folder.exists()
    for path in eval_account.log_directory.rglob("*"):
        if path.is_file():
            assert OTHER_ACCOUNTS_DEVICE_ID.encode() not in path.read_bytes(), path


def test_a_recorded_identifier_matches_whatever_case_the_server_answers_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.device_id = DEVICE_ID.upper()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert "ActivityWatch copied, 2 buckets" in stop.everything_printed


def test_local_settings_without_the_port_and_identifier_are_a_warning_that_names_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path, device_id=None)
    # With no server, any curl at all fails the test: without a port there is nothing to ask.
    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, None)

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, None)

    assert (start.exit_code, stop.exit_code) == (0, 0)
    assert "Started a work block on research" in start.everything_printed
    for run in [start, stop]:
        assert "activitywatch_port" in run.everything_printed
        assert "activitywatch_device_id" in run.everything_printed


def test_a_mixed_account_that_never_added_activitywatch_asks_it_nothing_and_copies_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # ADR 0021, amended 2026-12-12: in a mixed account ActivityWatch is part
    # of the record only once goodall activitywatch add has recorded its port
    # and identifier, even when the eval config includes it.
    eval_account = make_eval_account(tmp_path, account_mode="mixed", device_id=None)

    # With no server, any curl at all fails the test.
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, None)
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, None)
    status = run_goodall(eval_account, monkeypatch, ["status"], BLOCK_END + timedelta(minutes=5), None)

    assert stop.exit_code == 0, stop.standard_error
    assert "ActivityWatch" not in stop.everything_printed + status.everything_printed
    assert not eval_account.copies_folder.exists()


def mixed_account_server() -> SimulatedActivityWatch:
    """A person's own ActivityWatch, holding events from before, inside and after the work block."""
    server = SimulatedActivityWatch()
    server.add_bucket(
        WINDOW_BUCKET_ID,
        "currentwindow",
        [
            window_event(1, BLOCK_START - timedelta(days=2), 60.0),
            # Crosses the work block's start: ten minutes before it, ten inside.
            window_event(2, BLOCK_START - timedelta(minutes=10), 1200.0),
            window_event(3, BLOCK_START + timedelta(minutes=30), 300.0),
            # Crosses its end: five minutes inside, five after.
            window_event(4, BLOCK_END - timedelta(minutes=5), 600.0),
            window_event(5, BLOCK_END + timedelta(hours=1), 60.0),
        ],
    )
    server.add_bucket(AFK_BUCKET_ID, "afkstatus", [afk_event(1, BLOCK_START - timedelta(hours=1), 6 * 3600.0)])
    return server


def event_times(events_file: Path) -> list[tuple[int, datetime, datetime]]:
    """Each event in a copied events file as (id, start, end), oldest first."""
    found = []
    for copied in json.loads(events_file.read_text()):
        started = datetime.fromisoformat(copied["timestamp"])
        found.append((copied["id"], started, started + timedelta(seconds=copied["duration"])))
    return sorted(found, key=lambda times: times[1])


def test_in_mixed_account_mode_goodall_stop_copies_only_what_activitywatch_recorded_inside_the_work_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path, account_mode="mixed")
    server = mixed_account_server()

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert (start.exit_code, stop.exit_code) == (0, 0), stop.standard_error
    copy_folder = only_copy(eval_account)
    assert event_times(copy_folder / events_file_name(WINDOW_BUCKET_ID)) == [
        (2, BLOCK_START, BLOCK_START + timedelta(minutes=10)),
        (3, BLOCK_START + timedelta(minutes=30), BLOCK_START + timedelta(minutes=35)),
        (4, BLOCK_END - timedelta(minutes=5), BLOCK_END),
    ]
    assert event_times(copy_folder / events_file_name(AFK_BUCKET_ID)) == [(1, BLOCK_START, BLOCK_END)]
    # Every bucket was asked for the work block's own range, in times ending in Z.
    events_requests = [request for request in server.requests if "/events" in request]
    assert len(events_requests) == 2
    for request in events_requests:
        assert request.endswith("/events?start=2026-11-16T09:30:00Z&end=2026-11-16T10:30:00Z")
    assert "ActivityWatch copied, 2 buckets" in stop.everything_printed
    assert not activitywatch_copies.wanted_file(eval_account.log_directory).exists()


def test_in_mixed_account_mode_goodall_neither_starts_nor_quits_the_persons_activitywatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path, account_mode="mixed")
    server = mixed_account_server()

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert (start.exit_code, stop.exit_code) == (0, 0), stop.standard_error
    assert server.times_opened == 0
    assert server.launchctl_calls == []
    assert server.times_asked_to_quit == 0
    assert server.is_running()
    assert "quit until you record again" not in stop.everything_printed


def test_in_mixed_account_mode_a_start_with_activitywatch_not_running_warns_and_opens_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path, account_mode="mixed")
    server = mixed_account_server()
    server.answering = False
    install_helper()

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    assert start.exit_code == 0, start.standard_error
    assert server.times_opened == 0
    assert server.launchctl_calls == []
    assert "goodall did not start it" in start.everything_printed
    assert "Open ActivityWatch" in start.everything_printed
    assert len(start.notifications()) == 1
    assert_nothing_private_in(start.everything_printed)


def test_in_mixed_account_mode_a_copy_that_fails_at_stop_is_taken_by_the_next_status_for_the_same_work_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path, account_mode="mixed")
    server = mixed_account_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    server.answering = False

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)
    server.answering = True
    status = run_goodall(eval_account, monkeypatch, ["status"], BLOCK_END + timedelta(hours=2), server)

    assert stop.exit_code == 0, stop.standard_error
    assert "WARN" in stop.everything_printed
    assert "Copied ActivityWatch's data" in status.everything_printed
    assert "WARN" not in status.everything_printed
    # Taken two hours late, and still only the work block's own time.
    copy_folder = only_copy(eval_account)
    assert event_times(copy_folder / events_file_name(AFK_BUCKET_ID)) == [(1, BLOCK_START, BLOCK_END)]
    assert [times[0] for times in event_times(copy_folder / events_file_name(WINDOW_BUCKET_ID))] == [2, 3, 4]


def test_goodall_pause_copies_activitywatch_data_as_goodall_stop_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()

    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    pause = run_goodall(eval_account, monkeypatch, ["pause"], BLOCK_END, server)

    assert pause.exit_code == 0, pause.standard_error
    assert "ActivityWatch copied, 2 buckets" in pause.everything_printed
    assert only_copy(eval_account).name == "20261116T103000.000000Z"


# Ending a work block quits ActivityWatch (goodall-ayy.23). Pause, Stop recording and Quit goodall
# in the menu all end one, and the setup page promises that ActivityWatch stops with them. goodall
# takes its copy first, then asks ActivityWatch's launcher to quit as its own menu would; the next
# goodall start starts it again.


def test_goodall_stop_quits_activitywatch_after_copying_what_it_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()

    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    assert server.times_asked_to_quit == 0
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert stop.exit_code == 0, stop.standard_error
    # The copy was taken while it still answered.
    assert "ActivityWatch copied, 2 buckets" in stop.everything_printed
    assert server.times_asked_to_quit == 1
    assert not server.is_running()
    assert "quit until you record again" in stop.everything_printed


def test_goodall_pause_quits_activitywatch_and_recording_again_starts_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    write_activitywatch_launch_agent()
    server = working_server()

    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    pause = run_goodall(eval_account, monkeypatch, ["pause"], BLOCK_END, server)

    assert pause.exit_code == 0, pause.standard_error
    assert not server.is_running()

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_END + timedelta(minutes=20), server)

    assert start.exit_code == 0, start.standard_error
    assert server.is_running()
    assert server.running_under_launchd
    assert server.competing_copies == 0


def test_an_eval_without_activitywatch_never_asks_it_to_quit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    eval_account = make_eval_account(tmp_path, includes_activitywatch=False)
    server = working_server()

    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert stop.exit_code == 0, stop.standard_error
    assert server.times_asked_to_quit == 0


def test_an_activitywatch_that_is_not_running_at_stop_is_nothing_to_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    # pkill exits with 1 when it found no program to signal.
    server.pkill_exit_code = 1

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert stop.exit_code == 0, stop.standard_error
    assert "activitywatch_not_quit" not in stop.everything_printed
    assert "did not quit" not in stop.everything_printed


def test_an_activitywatch_that_cannot_be_asked_to_quit_is_a_warning_and_the_work_block_still_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    # pkill's exit code for an error of its own.
    server.pkill_exit_code = 3

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert stop.exit_code == 0, stop.standard_error
    assert "ActivityWatch is still running" in stop.everything_printed
    assert "Quit ActivityWatch" in stop.everything_printed


def test_goodall_waits_a_bounded_time_for_activitywatch_to_finish_quitting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A Record work block right after Pause must not find the old copy still on its way out.
    waits: list[float] = []
    monkeypatch.setattr(activitywatch_launch_agent, "wait", waits.append)
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    server.slow_to_quit_checks = 2

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert stop.exit_code == 0, stop.standard_error
    assert len(waits) == 2

    server.slow_to_quit_checks = 1000
    waits.clear()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_END + timedelta(hours=1), server)
    never_quits = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END + timedelta(hours=2), server)

    assert never_quits.exit_code == 0, never_quits.standard_error
    assert len(waits) == activitywatch_launch_agent.QUIT_CHECKS
    assert "ActivityWatch is still running" in never_quits.everything_printed


def test_in_mixed_account_mode_pausing_and_continuing_copies_each_work_block_and_nothing_between_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Pause ends a work block on its own path. The person's ActivityWatch
    # goes on recording through the pause, and none of that time is copied.
    eval_account = make_eval_account(tmp_path, account_mode="mixed")
    server = mixed_account_server()
    continued_at = BLOCK_END + timedelta(minutes=50)
    stopped_at = BLOCK_END + timedelta(minutes=80)

    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    pause = run_goodall(eval_account, monkeypatch, ["pause"], BLOCK_END, server)
    start = run_goodall(eval_account, monkeypatch, ["start"], continued_at, server)
    stop = run_goodall(eval_account, monkeypatch, ["stop"], stopped_at, server)

    assert (pause.exit_code, start.exit_code, stop.exit_code) == (0, 0, 0)
    first_copy, second_copy = sorted(eval_account.copies_folder.iterdir())
    assert event_times(first_copy / events_file_name(AFK_BUCKET_ID)) == [(1, BLOCK_START, BLOCK_END)]
    assert event_times(second_copy / events_file_name(AFK_BUCKET_ID)) == [(1, continued_at, stopped_at)]
    assert server.times_opened == 0
    assert server.times_asked_to_quit == 0


# ---------------------------------------------------------------------------
# A copy that fails is tried again


def test_a_copy_that_fails_at_stop_is_a_warning_and_the_next_status_takes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    # ActivityWatch quits during the work block.
    server.answering = False

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert stop.exit_code == 0
    assert "Stopped your work block on research" in stop.everything_printed
    assert "did not copy ActivityWatch's data" in stop.everything_printed
    assert "Start ActivityWatch in this eval account" in stop.everything_printed
    assert "goodall start, stop or status" in stop.everything_printed
    assert not eval_account.copies_folder.exists()

    server.answering = True
    status = run_goodall(eval_account, monkeypatch, ["status"], BLOCK_END + timedelta(minutes=5), server)

    assert "Copied ActivityWatch's data" in status.everything_printed
    assert "WARN" not in status.everything_printed
    assert only_copy(eval_account).name == "20261116T103500.000000Z"
    # Once taken, it is not asked for again.
    server.requests.clear()
    run_goodall(eval_account, monkeypatch, ["status"], BLOCK_END + timedelta(minutes=6), server)
    assert server.requests == []


def test_a_copy_that_fails_part_way_leaves_nothing_in_activitywatch_and_the_retry_copies_everything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.failing_events_of = AFK_BUCKET_ID
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    assert stop.exit_code == 0
    assert "did not copy ActivityWatch's data" in stop.everything_printed
    assert not eval_account.copies_folder.exists()

    server.failing_events_of = None
    server.requests.clear()
    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_END + timedelta(hours=1), server)

    assert "Copied ActivityWatch's data" in start.everything_printed
    # Nothing was copied before, so both buckets are asked for whole.
    assert server.requests[-2:] == [
        f"/api/0/buckets/{WINDOW_BUCKET_ID}/events",
        f"/api/0/buckets/{AFK_BUCKET_ID}/events",
    ]
    assert sorted(path.name for path in (only_copy(eval_account) / "events").iterdir()) == [
        f"{AFK_BUCKET_ID}.json",
        f"{WINDOW_BUCKET_ID}.json",
    ]


def test_a_work_block_nobody_stopped_has_its_copy_taken_by_the_next_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    # Four hours later, with nothing in between: goodall closes the work block itself.
    status = run_goodall(eval_account, monkeypatch, ["status"], BLOCK_START + timedelta(hours=4), server)

    assert "was left running" in status.everything_printed
    assert "Copied ActivityWatch's data" in status.everything_printed
    assert only_copy(eval_account).name == "20261116T133000.000000Z"


def test_goodall_stop_for_a_work_block_nobody_stopped_takes_one_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    server.requests.clear()

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_START + timedelta(hours=4), server)

    assert stop.exit_code == 0, stop.standard_error
    assert "Copied ActivityWatch's data" in stop.everything_printed
    assert len(list(eval_account.copies_folder.iterdir())) == 1
    assert server.requests.count("/api/0/info") == 1


def test_goodall_stop_with_an_earlier_copy_still_wanted_takes_one_copy_after_the_work_block_has_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    # ActivityWatch is down, and opening it does not bring its server up.
    server.answering = False
    server.comes_up_when_opened = False
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_END + timedelta(hours=1), server)
    server.answering = True

    # A copy is still wanted when stop begins. Stop must not take it before
    # ending the work block and then want another at the very same moment.
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END + timedelta(hours=2), server)

    assert stop.exit_code == 0, stop.standard_error
    assert "WARN" not in stop.everything_printed
    assert "ActivityWatch copied, 2 buckets" in stop.everything_printed
    assert only_copy(eval_account).name == "20261116T123000.000000Z"
    assert server.requests.count("/api/0/info") == 1


def test_status_as_json_carries_a_failed_copy_as_a_warning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    server.answering = False
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    status = run_goodall(eval_account, monkeypatch, ["status", "--json"], BLOCK_END + timedelta(minutes=5), server)

    document = json.loads(status.standard_output)
    assert [warning["kind"] for warning in document["warnings"]] == ["activitywatch_not_copied"]


# ---------------------------------------------------------------------------
# goodall start makes sure this account's ActivityWatch is running


def test_goodall_start_with_this_accounts_activitywatch_answering_opens_nothing_and_says_nothing_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    assert start.exit_code == 0, start.standard_error
    assert server.requests == ["/api/0/info"]
    assert server.times_opened == 0
    assert "ActivityWatch" not in start.everything_printed
    assert start.standard_error == ""


def test_goodall_start_opens_activitywatch_when_nothing_answers_then_starts_the_work_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.answering = False

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    assert start.exit_code == 0, start.standard_error
    assert server.times_opened == 1
    assert "ActivityWatch was not running, so goodall started it." in start.everything_printed
    assert "Started a work block on research" in start.everything_printed
    assert "WARN" not in start.everything_printed
    # It was asked once before opening, which nothing answered, and once after.
    assert len(server.curl_arguments) == 2
    assert server.requests == ["/api/0/info"]


def test_after_opening_activitywatch_goodall_waits_a_bounded_time_for_it_to_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.answering = False

    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    asked_before, asked_after = server.curl_arguments
    # The first question is a single try: nothing answering is the usual reason to open it.
    assert "--retry" not in asked_before
    # The second is retried by curl itself while the connection is refused, for a bounded time.
    assert "--retry-connrefused" in asked_after
    retry_seconds = int(asked_after[asked_after.index("--retry-max-time") + 1])
    assert 5 <= retry_seconds <= 30


def write_activitywatch_launch_agent() -> None:
    """Put goodall's LaunchAgent for ActivityWatch in this account's LaunchAgents folder, as onboarding writes it."""
    launch_agents_folder = Path(os.environ["HOME"]) / "Library" / "LaunchAgents"
    agent_file = launch_agents_folder / "io.github.lukert33.goodall.activitywatch.plist"
    agent_file.parent.mkdir(parents=True, exist_ok=True)
    agent_file.write_text(system_places.activitywatch_agent_text())


def test_goodall_start_loads_the_launch_agent_onboarding_wrote_to_start_activitywatch_under_launchd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    write_activitywatch_launch_agent()
    server = working_server()
    server.answering = False

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    assert start.exit_code == 0, start.standard_error
    assert "ActivityWatch was not running, so goodall started it." in start.everything_printed
    # launchd's copy, so a crash from now on is restarted.
    assert server.agent_loaded
    assert server.running_under_launchd
    assert server.times_opened == 0
    assert server.competing_copies == 0


def test_after_activitywatch_is_quit_goodall_start_has_launchd_start_it_again_rather_than_open_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    write_activitywatch_launch_agent()
    server = working_server()
    server.answering = False
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)
    # Quit ActivityWatch exits with 0, so launchd leaves it quit.
    server.quit()
    server.launchctl_calls.clear()

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_END + timedelta(hours=1), server)

    assert start.exit_code == 0, start.standard_error
    assert [arguments[1] for arguments in server.launchctl_calls] == ["kickstart"]
    assert server.running_under_launchd
    assert server.times_opened == 0
    assert server.competing_copies == 0


def test_with_activitywatch_already_starting_goodall_start_starts_no_second_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Just after sign-in: launchd has started ActivityWatch, and its server is not answering yet.
    eval_account = make_eval_account(tmp_path)
    write_activitywatch_launch_agent()
    server = working_server()
    server.answering = False
    server.agent_loaded = True
    server.running_under_launchd = True

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    assert start.exit_code == 0, start.standard_error
    assert server.launchctl_calls == []
    assert server.times_opened == 0
    assert server.competing_copies == 0
    # It waited for it, a bounded time, as after opening it.
    assert "--retry-connrefused" in server.curl_arguments[-1]


def test_when_activitywatch_is_not_installed_start_warns_with_a_next_step_and_still_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.answering = False
    server.installed = False

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    status = run_goodall(eval_account, monkeypatch, ["status"], BLOCK_START + timedelta(minutes=1), server)

    assert start.exit_code == 0, start.standard_error
    assert "Started a work block on research" in start.everything_printed
    assert "WARN" in start.everything_printed
    assert "ActivityWatch is not recording" in start.everything_printed
    assert "could not open ActivityWatch" in start.everything_printed
    assert "Unable to find application named 'ActivityWatch'" in start.everything_printed
    assert "Applications" in start.everything_printed
    assert "goodall start" in start.everything_printed
    assert status.exit_code == 0
    assert "Workstream research" in status.everything_printed


def test_when_activitywatch_opens_but_never_answers_start_warns_and_still_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.answering = False
    server.comes_up_when_opened = False

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    assert start.exit_code == 0, start.standard_error
    assert server.times_opened == 1
    assert "Started a work block on research" in start.everything_printed
    assert "ActivityWatch is not recording" in start.everything_printed
    assert "goodall opened ActivityWatch, but it did not answer" in start.everything_printed
    assert "ActivityWatch was not running, so goodall started it." not in start.everything_printed


def test_another_accounts_activitywatch_at_start_is_a_warning_and_nothing_is_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.device_id = OTHER_ACCOUNTS_DEVICE_ID

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    assert start.exit_code == 0, start.standard_error
    assert server.times_opened == 0
    assert server.requests == ["/api/0/info"]
    assert "Started a work block on research" in start.everything_printed
    assert "ActivityWatch is not recording" in start.everything_printed
    assert "reports a different device_id" in start.everything_printed
    assert_nothing_private_in(start.standard_output + start.standard_error)


def test_goodall_start_with_a_work_block_already_active_starts_activitywatch_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    # ActivityWatch quits during the work block.
    server.answering = False

    again = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START + timedelta(minutes=20), server)

    assert again.exit_code == 0, again.standard_error
    assert "already active" in again.everything_printed
    assert server.times_opened == 1
    assert "ActivityWatch was not running, so goodall started it." in again.everything_printed


def test_goodall_start_opens_activitywatch_before_taking_a_copy_that_is_still_wanted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    server.answering = False
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server)

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_END + timedelta(hours=1), server)

    # Opened first, so the copy the stop could not take is taken now, with no warning.
    assert start.exit_code == 0, start.standard_error
    assert server.times_opened == 1
    assert "Copied ActivityWatch's data" in start.everything_printed
    assert "WARN" not in start.everything_printed


# A notification, because a start from the menu bar icon shows no warning (ADR 0021, 2026-12-01)


def test_a_start_that_leaves_activitywatch_not_recording_shows_one_notification_naming_the_workstream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_helper()
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.answering = False
    server.installed = False

    # Typed or chosen from the menu bar icon: goodall cannot tell them apart, and both show it.
    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    assert start.exit_code == 0, start.standard_error
    assert start.notifications() == [
        ["ActivityWatch is not recording", "On research. Run goodall start in Terminal for details."]
    ]
    assert "could not show a notification" not in start.everything_printed


@pytest.mark.parametrize("running", ["answering", "started by goodall"])
def test_a_start_that_finds_or_starts_activitywatch_shows_no_notification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, running: str
) -> None:
    install_helper()
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    if running == "started by goodall":
        server.answering = False

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    assert start.exit_code == 0, start.standard_error
    assert start.notifications() == []


def test_a_start_inside_an_active_work_block_names_that_work_blocks_workstream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_helper()
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)
    server.answering = False
    server.comes_up_when_opened = False

    again = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START + timedelta(minutes=20), server)

    assert again.notifications() == [
        ["ActivityWatch is not recording", "On research. Run goodall start in Terminal for details."]
    ]


def test_a_background_start_shows_that_recording_started_and_then_that_activitywatch_is_not_recording(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_helper()
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.device_id = OTHER_ACCOUNTS_DEVICE_ID

    start = run_goodall(eval_account, monkeypatch, ["start", "--background", "sign-in"], BLOCK_START, server)

    assert start.exit_code == 0, start.standard_error
    assert start.notifications() == [
        ["Recording started", "On research, because you signed in."],
        ["ActivityWatch is not recording", "On research. Run goodall start in Terminal for details."],
    ]
    assert_nothing_private_in(" ".join(" ".join(shown) for shown in start.notifications()))


def test_a_notification_that_could_not_be_shown_is_a_warning_naming_activitywatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No helper installed: the warning about ActivityWatch is still printed, and so is why no notification came.
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    server.answering = False
    server.installed = False

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server)

    assert start.exit_code == 0
    assert "ActivityWatch is not recording" in start.everything_printed
    assert (
        "could not show a notification that ActivityWatch is not recording: the menu bar icon is not installed"
        in start.everything_printed
    )


# ---------------------------------------------------------------------------
# What must never be shown or recorded


def test_titles_addresses_the_hostname_and_identifiers_never_reach_the_terminal_or_the_record_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    server = working_server()
    printed = []

    # A copy that works, one stopped by another account's identifier, one whose events fail, and status as JSON.
    printed.append(run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START, server))
    printed.append(run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END, server))
    server.device_id = OTHER_ACCOUNTS_DEVICE_ID
    printed.append(run_goodall(eval_account, monkeypatch, ["start"], BLOCK_END + timedelta(hours=1), server))
    printed.append(run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END + timedelta(hours=2), server))
    server.device_id = DEVICE_ID
    # goodall stop quit ActivityWatch; the person opens it again, so the copy still wanted can be asked for.
    server.start()
    server.failing_events_of = WINDOW_BUCKET_ID
    printed.append(run_goodall(eval_account, monkeypatch, ["status"], BLOCK_END + timedelta(hours=3), server))
    printed.append(run_goodall(eval_account, monkeypatch, ["status", "--json"], BLOCK_END + timedelta(hours=4), server))
    server.failing_events_of = None
    printed.append(run_goodall(eval_account, monkeypatch, ["status"], BLOCK_END + timedelta(hours=5), server))

    # The private text did reach the log directory, which is where it belongs.
    copied = b"".join(files_and_bytes(eval_account.copies_folder).values())
    assert SYNTHETIC_WINDOW_TITLE.encode() in copied
    assert SYNTHETIC_PAGE_ADDRESS.encode() in copied
    assert len(list(eval_account.copies_folder.iterdir())) == 2
    for run in printed:
        assert_nothing_private_in(run.standard_output)
        assert_nothing_private_in(run.standard_error)
    assert_nothing_private_in(everything_in_the_record_repo(eval_account.record_repo))
    assert "work-blocks" in everything_in_the_record_repo(eval_account.record_repo)


# ---------------------------------------------------------------------------
# The pieces of goodall.capture.activitywatch_copies


@pytest.fixture
def log_directory(tmp_path: Path) -> Path:
    folder = tmp_path / "logs"
    folder.mkdir()
    return folder


NOW = datetime(2026, 11, 16, 10, 30, 0, 250000, tzinfo=UTC)


def take_copy(
    log_directory: Path, server: SimulatedActivityWatch, now: datetime = NOW
) -> activitywatch_copies.CopyResult:
    """Ask for a copy and take it, as goodall does when a work block has ended."""
    activitywatch_copies.note_copy_wanted(log_directory, now)
    return activitywatch_copies.copy_if_wanted(
        make_runner(server), log_directory, PORT, DEVICE_ID, log_directory / "local-settings.toml", now
    )


def test_with_no_copy_wanted_nothing_is_asked_and_no_folder_is_made(log_directory: Path) -> None:
    result = activitywatch_copies.copy_if_wanted(
        make_runner(None), log_directory, PORT, DEVICE_ID, log_directory / "local-settings.toml", NOW
    )

    assert (result.copied, result.problem) == (False, None)
    assert list(log_directory.iterdir()) == []


def test_a_copy_leaves_a_note_of_what_was_asked_outside_the_activitywatch_folder(log_directory: Path) -> None:
    server = working_server()
    take_copy(log_directory, server)
    later = NOW + timedelta(hours=2)

    result = take_copy(log_directory, server, later)

    assert (result.copied, result.bucket_count, result.problem) == (True, 2, None)
    notes_folder = log_directory / "activitywatch-sync" / "copies"
    first_note, second_note = sorted(notes_folder.iterdir())
    assert json.loads(first_note.read_text()) == {
        "schema_version": 2,
        "copied_at": "2026-11-16T10:30:00Z",
        "device_id": DEVICE_ID,
        "folder": "activitywatch/20261116T103000.250000Z",
        "overlap_seconds": 600,
        "buckets": [
            {"id": WINDOW_BUCKET_ID, "file": events_file_name(WINDOW_BUCKET_ID), "start_at": None, "end_at": None},
            {"id": AFK_BUCKET_ID, "file": events_file_name(AFK_BUCKET_ID), "start_at": None, "end_at": None},
        ],
    }
    assert json.loads(second_note.read_text())["buckets"][0] == {
        "id": WINDOW_BUCKET_ID,
        "file": events_file_name(WINDOW_BUCKET_ID),
        "start_at": "2026-11-16T10:20:00Z",
        "end_at": "2026-11-16T12:30:00Z",
    }
    # Goodall's own notes are kept out of the raw copies.
    assert sorted(path.name for path in (log_directory / "activitywatch").rglob("*") if path.is_file()) == sorted(
        ["info.json", "buckets.json", f"{WINDOW_BUCKET_ID}.json", f"{AFK_BUCKET_ID}.json"] * 2
    )
    assert not activitywatch_copies.copy_is_wanted(log_directory)


def test_the_note_that_a_copy_is_wanted_says_when_in_a_key_ending_in_at(log_directory: Path) -> None:
    activitywatch_copies.note_copy_wanted(log_directory, NOW)

    wanted = json.loads((log_directory / "activitywatch-sync" / "copy-wanted.json").read_text())

    assert wanted == {"wanted_at": "2026-11-16T10:30:00Z"}


def write_version_1_note(log_directory: Path, copied_at: str) -> Path:
    """Leave a note as goodall wrote them before version 2, which named the asked range `start` and `end`."""
    notes_folder = log_directory / "activitywatch-sync" / "copies"
    notes_folder.mkdir(parents=True)
    note = {
        "schema_version": 1,
        "copied_at": copied_at,
        "device_id": DEVICE_ID,
        "folder": "activitywatch/20261116T080000.000000Z",
        "overlap_seconds": 600,
        "buckets": [
            {"id": WINDOW_BUCKET_ID, "file": events_file_name(WINDOW_BUCKET_ID), "start": None, "end": None},
        ],
    }
    note_file = notes_folder / "20261116T080000.000000Z.json"
    note_file.write_text(json.dumps(note, indent=2) + "\n")
    return note_file


def test_a_version_1_note_is_still_read_and_left_as_it_was_written(log_directory: Path) -> None:
    note_file = write_version_1_note(log_directory, "2026-11-16T08:00:00Z")
    version_1_bytes = note_file.read_bytes()
    server = working_server()

    result = take_copy(log_directory, server)

    assert result.copied
    # The version 1 note says the window bucket was last copied at 08:00, so this copy starts ten minutes before.
    window_range = "?start=2026-11-16T07:50:00Z&end=2026-11-16T10:30:00Z"
    assert f"/api/0/buckets/{WINDOW_BUCKET_ID}/events{window_range}" in server.requests
    assert f"/api/0/buckets/{AFK_BUCKET_ID}/events" in server.requests
    assert note_file.read_bytes() == version_1_bytes


def test_upgrading_a_version_1_note_renames_the_asked_range_to_start_at_and_end_at() -> None:
    version_1 = {
        "schema_version": 1,
        "copied_at": "2026-11-16T10:30:00Z",
        "device_id": DEVICE_ID,
        "folder": "activitywatch/20261116T103000.250000Z",
        "overlap_seconds": 600,
        "buckets": [{"id": WINDOW_BUCKET_ID, "file": "events/w.json", "start": "2026-11-16T10:20:00Z", "end": None}],
    }

    upgraded = activitywatch_copies.upgrade_note(version_1)

    assert upgraded == {
        "schema_version": 2,
        "copied_at": "2026-11-16T10:30:00Z",
        "device_id": DEVICE_ID,
        "folder": "activitywatch/20261116T103000.250000Z",
        "overlap_seconds": 600,
        "buckets": [
            {"id": WINDOW_BUCKET_ID, "file": "events/w.json", "start_at": "2026-11-16T10:20:00Z", "end_at": None}
        ],
    }


def test_a_note_from_a_newer_goodall_is_passed_over() -> None:
    assert activitywatch_copies.upgrade_note({"schema_version": 3, "copied_at": "2026-11-16T10:30:00Z"}) is None


def test_a_new_identifier_recorded_through_onboarding_starts_from_the_beginning(log_directory: Path) -> None:
    server = working_server()
    take_copy(log_directory, server)
    new_device_id = "99999999-aaaa-4bbb-8ccc-dddddddddddd"
    server.device_id = new_device_id
    server.requests.clear()
    activitywatch_copies.note_copy_wanted(log_directory, NOW)

    # Bucket ids are the same on every account's server, so only the identifier says the earlier copy was another's.
    result = activitywatch_copies.copy_if_wanted(
        make_runner(server),
        log_directory,
        PORT,
        new_device_id,
        log_directory / "local-settings.toml",
        NOW + timedelta(hours=1),
    )

    assert result.copied
    assert server.requests[-2:] == [
        f"/api/0/buckets/{WINDOW_BUCKET_ID}/events",
        f"/api/0/buckets/{AFK_BUCKET_ID}/events",
    ]


def test_an_events_answer_that_is_not_a_list_is_refused_and_not_kept(log_directory: Path) -> None:
    server = working_server()

    def curl_with_an_error_page(command: Command) -> ScriptedAnswer:
        answer = server.curl(command)
        if "/events" in command.arguments[-1]:
            Path(command.arguments[command.arguments.index("--output") + 1]).write_bytes(b"<html>not events</html>")
        return answer

    runner = make_runner(None)
    runner.answer_with("curl", curl_with_an_error_page)
    activitywatch_copies.note_copy_wanted(log_directory, NOW)

    result = activitywatch_copies.copy_if_wanted(
        runner, log_directory, PORT, DEVICE_ID, log_directory / "local-settings.toml", NOW
    )

    assert not result.copied
    assert result.problem is not None
    assert result.problem.kind == "activitywatch_answer_unfamiliar"
    assert not (log_directory / "activitywatch").exists()
    assert activitywatch_copies.copy_is_wanted(log_directory)


def test_the_simulated_server_refuses_the_request_shapes_the_real_one_refused_in_the_hand_test() -> None:
    """So the tests above, which pass against it, show that goodall asks in the shapes that work."""
    server = working_server()
    assert server.answer_for("/api/0/buckets") == 308
    assert server.answer_for(f"/api/0/buckets/{WINDOW_BUCKET_ID}/events/") == 404
    assert server.answer_for(f"/api/0/buckets/{WINDOW_BUCKET_ID}/events?start=2026-11-16T10:20:00+00:00") == 400


def test_curl_missing_is_a_problem_with_a_next_step(log_directory: Path) -> None:
    runner = make_runner(None)
    runner.answer_with("curl", lambda command: ScriptedAnswer(CommandOutcome.NOT_FOUND))
    activitywatch_copies.note_copy_wanted(log_directory, NOW)

    result = activitywatch_copies.copy_if_wanted(
        runner, log_directory, PORT, DEVICE_ID, log_directory / "local-settings.toml", NOW
    )

    assert result.problem is not None
    assert result.problem.kind == "activitywatch_curl_unavailable"


def test_a_second_copy_at_the_same_moment_does_not_replace_the_first(log_directory: Path) -> None:
    server = working_server()
    take_copy(log_directory, server)
    before = files_and_bytes(log_directory / "activitywatch")

    result = take_copy(log_directory, server)

    assert not result.copied
    assert result.problem is not None
    assert files_and_bytes(log_directory / "activitywatch") == before
    assert activitywatch_copies.copy_is_wanted(log_directory)


def test_what_a_killed_copy_left_half_done_is_cleared_before_the_next(log_directory: Path) -> None:
    in_progress = log_directory / "activitywatch-sync" / "copy-in-progress" / "events"
    in_progress.mkdir(parents=True)
    (in_progress / "left-behind.json").write_bytes(b"[")
    server = working_server()

    result = take_copy(log_directory, server)

    assert result.copied
    [copy_folder] = (log_directory / "activitywatch").iterdir()
    assert not (copy_folder / "events" / "left-behind.json").exists()
    assert not (log_directory / "activitywatch-sync" / "copy-in-progress").exists()


# ---------------------------------------------------------------------------
# The pieces of goodall.capture.activitywatch_running


def check_running(runner: FakeRunner, tmp_path: Path) -> activitywatch_running.RunningCheck:
    """Make sure ActivityWatch runs, as goodall start does, with the port and identifier the tests record."""
    return activitywatch_running.make_sure_it_runs(runner, PORT, DEVICE_ID, tmp_path / "local-settings.toml")


@pytest.mark.parametrize(
    ("curl_answer", "expected_kind"),
    [
        (ScriptedAnswer(CommandOutcome.NOT_FOUND), "activitywatch_curl_unavailable"),
        (ScriptedAnswer(CommandOutcome.TIMED_OUT), "activitywatch_not_answering"),
        # curl's code for an error status under --fail: something answers on the port, and it is not this.
        (ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=22), "activitywatch_not_answering"),
        (
            ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0, standard_output="<html>"),
            "activitywatch_answer_unfamiliar",
        ),
        (
            ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0, standard_output='{"hostname": "x"}'),
            "activitywatch_answer_unfamiliar",
        ),
    ],
)
def test_activitywatch_is_opened_only_when_nothing_is_listening_on_its_port(
    tmp_path: Path, curl_answer: ScriptedAnswer, expected_kind: str
) -> None:
    # No `open` is scripted, so opening ActivityWatch would fail the test.
    runner = FakeRunner()
    runner.answer_with("curl", lambda command: curl_answer)

    check = check_running(runner, tmp_path)

    assert not check.started
    assert check.problem is not None
    assert check.problem.kind == expected_kind
    assert len(runner.calls) == 1


def test_the_wait_after_opening_is_bounded_by_the_runner_too(tmp_path: Path) -> None:
    server = working_server()
    server.answering = False
    runner = make_runner(server)

    check = check_running(runner, tmp_path)

    assert check.started
    assert check.problem is None
    asked_after = runner.calls[-1]
    retry_seconds = int(asked_after.arguments[asked_after.arguments.index("--retry-max-time") + 1])
    max_seconds = int(asked_after.arguments[asked_after.arguments.index("--max-time") + 1])
    # The runner waits for curl's last try to finish, and no longer than that and a little.
    assert retry_seconds + max_seconds < asked_after.timeout_seconds <= retry_seconds + max_seconds + 5


def test_opening_activitywatch_never_takes_the_keyboard(tmp_path: Path) -> None:
    server = working_server()
    server.answering = False
    runner = make_runner(server)

    check_running(runner, tmp_path)

    [open_command] = [command for command in runner.calls if command.arguments[0] == "open"]
    # -g: macOS starts it without bringing it to the front.
    assert open_command.arguments == ["open", "-g", "-a", "ActivityWatch"]


# ---------------------------------------------------------------------------
# Copies of one work block (mixed account mode)


def work_block_time(name: str, started: datetime, ended: datetime) -> activitywatch_copies.WorkBlockTime:
    return activitywatch_copies.WorkBlockTime(name, started, ended)


def copy_work_blocks(
    log_directory: Path,
    server: SimulatedActivityWatch,
    ended_work_blocks: list[activitywatch_copies.WorkBlockTime],
    now: datetime = NOW,
) -> activitywatch_copies.WorkBlockCopies:
    return activitywatch_copies.copy_work_blocks(
        make_runner(server),
        log_directory,
        PORT,
        DEVICE_ID,
        log_directory / "local-settings.toml",
        now,
        ended_work_blocks,
    )


FIRST_WORK_BLOCK = "20261116T093000Z-ada-lovelace-7f3a9c2e"
SECOND_WORK_BLOCK = "20261116T120000Z-ada-lovelace-1b2c3d4e"


def test_each_work_block_without_a_copy_gets_one_holding_only_its_own_time(log_directory: Path) -> None:
    server = mixed_account_server()
    second_start = BLOCK_END + timedelta(hours=1, minutes=30)
    second_end = second_start + timedelta(minutes=30)

    result = copy_work_blocks(
        log_directory,
        server,
        [
            work_block_time(FIRST_WORK_BLOCK, BLOCK_START, BLOCK_END),
            work_block_time(SECOND_WORK_BLOCK, second_start, second_end),
        ],
    )

    assert (result.copied_count, result.bucket_count, result.problem) == (2, 2, None)
    first_copy, second_copy = sorted((log_directory / "activitywatch").iterdir())
    assert [times[0] for times in event_times(first_copy / events_file_name(WINDOW_BUCKET_ID))] == [2, 3, 4]
    assert event_times(second_copy / events_file_name(WINDOW_BUCKET_ID)) == []
    assert event_times(second_copy / events_file_name(AFK_BUCKET_ID)) == [(1, second_start, second_end)]
    # Each copy has the layout every copy has, so the timeline reads it as it reads any other.
    assert sorted(path.name for path in first_copy.iterdir()) == ["buckets.json", "events", "info.json"]


def test_a_work_block_copy_leaves_a_note_named_after_the_work_block(log_directory: Path) -> None:
    server = mixed_account_server()

    copy_work_blocks(log_directory, server, [work_block_time(FIRST_WORK_BLOCK, BLOCK_START, BLOCK_END)])

    note_file = log_directory / "activitywatch-sync" / "work-block-copies" / f"{FIRST_WORK_BLOCK}.json"
    assert json.loads(note_file.read_text()) == {
        "schema_version": 1,
        "work_block_id": FIRST_WORK_BLOCK,
        "started_at": "2026-11-16T09:30:00Z",
        "ended_at": "2026-11-16T10:30:00Z",
        "copied_at": "2026-11-16T10:30:00Z",
        "device_id": DEVICE_ID,
        "folder": "activitywatch/20261116T103000.250000Z",
        "buckets": [
            {
                "id": WINDOW_BUCKET_ID,
                "file": events_file_name(WINDOW_BUCKET_ID),
                "start_at": "2026-11-16T09:30:00Z",
                "end_at": "2026-11-16T10:30:00Z",
            },
            {
                "id": AFK_BUCKET_ID,
                "file": events_file_name(AFK_BUCKET_ID),
                "start_at": "2026-11-16T09:30:00Z",
                "end_at": "2026-11-16T10:30:00Z",
            },
        ],
    }
    assert stat.S_IMODE(note_file.stat().st_mode) == 0o600
    # The whole-account copies' notes are a folder of their own, and this is not one of them.
    assert not (log_directory / "activitywatch-sync" / "copies").exists()
    assert activitywatch_copies.work_block_is_copied(log_directory, FIRST_WORK_BLOCK)


def test_a_work_block_that_has_its_copy_is_passed_over_and_asks_nothing(log_directory: Path) -> None:
    server = mixed_account_server()
    ended_work_blocks = [work_block_time(FIRST_WORK_BLOCK, BLOCK_START, BLOCK_END)]
    copy_work_blocks(log_directory, server, ended_work_blocks)
    requests_before = len(server.requests)

    again = copy_work_blocks(log_directory, server, ended_work_blocks, NOW + timedelta(hours=1))

    assert (again.copied_count, again.problem) == (0, None)
    assert len(server.requests) == requests_before
    assert len(list((log_directory / "activitywatch").iterdir())) == 1


def test_work_block_copies_that_stop_part_way_keep_those_made_and_the_next_run_makes_the_rest(
    log_directory: Path,
) -> None:
    server = mixed_account_server()
    activitywatch_copies.note_copy_wanted(log_directory, NOW)
    ended_work_blocks = [work_block_time(FIRST_WORK_BLOCK, BLOCK_START, BLOCK_END)]
    first = copy_work_blocks(log_directory, server, ended_work_blocks)
    ended_work_blocks.append(
        work_block_time(SECOND_WORK_BLOCK, BLOCK_END + timedelta(hours=2), BLOCK_END + timedelta(hours=3))
    )
    activitywatch_copies.note_copy_wanted(log_directory, NOW)
    server.failing_events_of = AFK_BUCKET_ID

    stopped = copy_work_blocks(log_directory, server, ended_work_blocks, NOW + timedelta(hours=4))

    assert (first.copied_count, stopped.copied_count) == (1, 0)
    assert stopped.problem is not None
    assert activitywatch_copies.copy_is_wanted(log_directory)
    assert len(list((log_directory / "activitywatch").iterdir())) == 1
    assert not (log_directory / "activitywatch-sync" / "copy-in-progress").exists()

    server.failing_events_of = None
    finished = copy_work_blocks(log_directory, server, ended_work_blocks, NOW + timedelta(hours=5))

    assert (finished.copied_count, finished.problem) == (1, None)
    assert not activitywatch_copies.copy_is_wanted(log_directory)
    assert len(list((log_directory / "activitywatch").iterdir())) == 2


def test_another_accounts_activitywatch_stops_a_work_block_copy_and_none_of_its_answer_is_kept(
    log_directory: Path,
) -> None:
    server = mixed_account_server()
    server.device_id = OTHER_ACCOUNTS_DEVICE_ID

    result = copy_work_blocks(log_directory, server, [work_block_time(FIRST_WORK_BLOCK, BLOCK_START, BLOCK_END)])

    assert result.copied_count == 0
    assert result.problem is not None
    assert result.problem.kind == "activitywatch_device_id_changed"
    assert not (log_directory / "activitywatch").exists()
    assert not activitywatch_copies.work_block_is_copied(log_directory, FIRST_WORK_BLOCK)


def test_a_whole_account_copy_does_not_count_a_work_block_copy_as_where_it_last_ended(log_directory: Path) -> None:
    # An account switched from mixed to dedicated: the work block copies hold only work blocks' time, so the
    # first whole-account copy still asks for everything.
    server = mixed_account_server()
    copy_work_blocks(log_directory, server, [work_block_time(FIRST_WORK_BLOCK, BLOCK_START, BLOCK_END)])
    server.requests.clear()

    take_copy(log_directory, server, NOW + timedelta(hours=1))

    events_requests = [request for request in server.requests if "/events" in request]
    assert len(events_requests) == 2
    for request in events_requests:
        assert "?" not in request


def test_in_mixed_account_mode_start_only_checks_that_activitywatch_answers(tmp_path: Path) -> None:
    server = mixed_account_server()
    server.answering = False

    check = activitywatch_running.check_it_answers(make_runner(server), PORT, DEVICE_ID, tmp_path / "settings.toml")

    assert check.started is False
    assert check.problem is not None
    assert check.problem.kind == "activitywatch_not_running"
    assert server.times_opened == 0
    server.answering = True
    assert (
        activitywatch_running.check_it_answers(make_runner(server), PORT, DEVICE_ID, tmp_path / "settings.toml")
        == activitywatch_running.RunningCheck()
    )
    server.device_id = OTHER_ACCOUNTS_DEVICE_ID
    other = activitywatch_running.check_it_answers(make_runner(server), PORT, DEVICE_ID, tmp_path / "settings.toml")
    assert other.problem is not None
    assert other.problem.kind == "activitywatch_device_id_changed"
