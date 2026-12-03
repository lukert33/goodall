"""Tests for what `goodall onboard` does for ActivityWatch: a port of its own, and its identifier recorded (ADR 0016).

The first half runs `goodall onboard --answers` the way the first sign-in
setup and a person do, through `cli.main`, with the fake runner. Every
`curl` and `open -g -a ActivityWatch` reaches `SimulatedActivityWatch`
(tests/activitywatch_simulation.py), given this account's ActivityWatch
folder inside the test's own home folder: when opened it listens on the
port its own settings file names, or on 5600 when that file says nothing,
and the first answer about itself writes its device_id file there. So a
test that ends with ActivityWatch answering on 5610 proves goodall wrote
the port before ActivityWatch started.

The same tests cover the LaunchAgent onboarding writes so that launchd
starts ActivityWatch at each sign-in and again after a crash
(goodall.capture.activitywatch_launch_agent). The simulation stands in for
launchd too: loading the LaunchAgent starts ActivityWatch, and starting a
second copy next to a running one is counted, because the real second
copy exits at once and launchd would keep starting it again. When
ActivityWatch has to be started to ask for its identifier, goodall loads
the LaunchAgent to do it, so the copy that runs is launchd's.

The second half pins goodall.setup.activitywatch_setup's reading and editing of
ActivityWatch's settings files, one case at a time.

Nothing here contacts a real ActivityWatch or the real home folder (the
conftest fixtures point HOME and goodall's folders at temporary ones), and
every identifier is made up.
"""

import io
import json
import os
import plistlib
import stat
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from activitywatch_simulation import (
    COMMENTED_CLIENT_SETTINGS,
    COMMENTED_SERVER_SETTINGS,
    DEVICE_ID,
    OTHER_ACCOUNTS_DEVICE_ID,
    SimulatedActivityWatch,
)
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.local_settings import LocalSettings, read_local_settings
from goodall.core.terminal import Terminal
from goodall.setup import activitywatch_setup
from goodall.setup.activitywatch_setup import PortSettingState
from goodall.surfaces import menu_bar_icon

GOODALL_PROGRAM = "/Users/ada/.local/bin/goodall"
NOW = datetime(2026, 12, 1, 9, 30, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give git a name and email in the temporary home folder, as in tests/setup/test_onboard.py."""
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    home = Path(os.environ["HOME"])
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    (home / ".gitconfig").write_text("[user]\n\tname = Ada Lovelace\n\temail = ada@example.org\n")


def activitywatch_folder() -> Path:
    """This account's ActivityWatch folder, inside the test's temporary home folder."""
    return Path(os.environ["HOME"]) / "Library" / "Application Support" / "activitywatch"


def server_settings_file() -> Path:
    return activitywatch_folder() / "aw-server" / "aw-server.toml"


def client_settings_file() -> Path:
    return activitywatch_folder() / "aw-client" / "aw-client.toml"


def agent_file() -> Path:
    """The LaunchAgent goodall writes for ActivityWatch, in this account's own LaunchAgents folder."""
    return Path(os.environ["HOME"]) / "Library" / "LaunchAgents" / "io.github.lukert33.goodall.activitywatch.plist"


def activitywatch_own_agent_file() -> Path:
    """The LaunchAgent ActivityWatch's own start-at-login option writes."""
    return Path(os.environ["HOME"]) / "Library" / "LaunchAgents" / "net.activitywatch.aw-qt.plist"


def activitywatch_program() -> Path:
    """ActivityWatch's launcher inside its application, in the test's own Applications folder."""
    return menu_bar_icon.APPLICATIONS_FOLDER / "ActivityWatch.app" / "Contents" / "MacOS" / "aw-qt"


def this_accounts_activitywatch() -> SimulatedActivityWatch:
    """This account's ActivityWatch, installed and not running yet, keeping its files in this account's folder."""
    return SimulatedActivityWatch(port=5600, answering=False, data_folder=activitywatch_folder())


def answers_text(
    tmp_path: Path,
    includes_activitywatch: bool = True,
    account_mode: str = "dedicated",
    activitywatch_section: str = "",
) -> str:
    activitywatch_line = "activitywatch = true" if includes_activitywatch else "activitywatch = false"
    return f"""schema_version = 1
account_mode = "{account_mode}"
eval = "new"

[new_eval]
name = "domain-naming"
description = "Naming a product's domain with AI agents."
workstreams = ["research"]
{activitywatch_line}

[[new_eval.scope]]
repository = "github.com/your-org/domain-naming"
paths = ["**"]

[contributor]
id = "ada-lovelace"
display_name = "Ada Lovelace"
main_workstream = "research"

[folders]
record_repo = "{tmp_path / "evals" / "domain-naming-records"}"
log_directory = "{tmp_path / "evals" / "domain-naming-logs.noindex"}"

[secrets]
manager = "1password"

[claude_code]
goodall_program = "{GOODALL_PROGRAM}"
{activitywatch_section}"""


@dataclass(frozen=True)
class OnboardRun:
    exit_code: int
    standard_output: str
    standard_error: str

    @property
    def everything_printed(self) -> str:
        """Both streams, with each run of spaces and line breaks made one space, for phrase checks."""
        return " ".join((self.standard_output + "\n" + self.standard_error).split())


def run_onboard(
    tmp_path: Path, text: str, server: SimulatedActivityWatch | None, extra_arguments: list[str] | None = None
) -> OnboardRun:
    """Run `goodall onboard --answers` with the answers `text`; with no server, any curl, open or launchctl fails."""
    answers_file = tmp_path / "answers.toml"
    answers_file.write_text(text)
    runner = FakeRunner()
    if server is not None:
        server.script(runner)
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error)
    arguments = ["onboard", "--answers", str(answers_file), *(extra_arguments or [])]
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: NOW)
    return OnboardRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def settings_after() -> LocalSettings:
    settings = read_local_settings()
    assert isinstance(settings, LocalSettings), settings
    return settings


def port_in(settings_file: Path) -> object:
    """The port under [server] in one of ActivityWatch's settings files, or None when it sets none."""
    return tomllib.loads(settings_file.read_text()).get("server", {}).get("port")


# ---------------------------------------------------------------------------
# goodall onboard, the way first sign-in setup runs it


def test_a_fresh_eval_account_ends_onboarding_with_activitywatch_on_its_own_port_and_its_identifier_recorded(
    tmp_path: Path,
) -> None:
    server = this_accounts_activitywatch()

    run = run_onboard(tmp_path, answers_text(tmp_path), server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    # Written before ActivityWatch ever started, so it came up on its own port and never on 5600.
    assert port_in(server_settings_file()) == "5610"
    assert port_in(client_settings_file()) == "5610"
    # Loading goodall's LaunchAgent started it, so there was nothing left to open.
    assert server.times_started_by_launchd == 1
    assert server.times_opened == 0
    assert server.competing_copies == 0
    assert server.port == 5610
    settings = settings_after()
    assert settings.activitywatch_port == 5610
    assert settings.activitywatch_device_id == DEVICE_ID
    assert "WARN" not in run.everything_printed
    # The identifier is never shown.
    assert DEVICE_ID not in run.standard_output + run.standard_error


def test_the_plan_shows_each_activitywatch_change_before_it_is_made(tmp_path: Path) -> None:
    server = this_accounts_activitywatch()

    run = run_onboard(tmp_path, answers_text(tmp_path), server)

    printed = run.everything_printed
    done_position = printed.index("Done.")
    assert printed.index(str(server_settings_file())) < done_position
    assert printed.index(str(client_settings_file())) < done_position
    assert printed.index('port = "5610"') < done_position
    assert printed.index("open -g -a ActivityWatch") < done_position
    assert printed.index("activitywatch_device_id") < done_position
    assert printed.index(str(agent_file())) < done_position
    assert printed.index("launchctl bootstrap") < done_position


def test_running_onboarding_again_with_the_same_answers_changes_nothing_and_asks_nothing(tmp_path: Path) -> None:
    server = this_accounts_activitywatch()
    run_onboard(tmp_path, answers_text(tmp_path), server)
    server_text = server_settings_file().read_bytes()
    client_text = client_settings_file().read_bytes()
    settings_text = settings_after().settings_file.read_bytes()
    agent_text = agent_file().read_bytes()
    asked_before = len(server.curl_arguments)

    again = run_onboard(tmp_path, answers_text(tmp_path), server)

    assert again.exit_code == exit_codes.SUCCESS, again.everything_printed
    assert "Nothing to change" in again.everything_printed
    assert server_settings_file().read_bytes() == server_text
    assert client_settings_file().read_bytes() == client_text
    assert settings_after().settings_file.read_bytes() == settings_text
    assert agent_file().read_bytes() == agent_text
    assert len(server.curl_arguments) == asked_before
    assert server.times_started_by_launchd == 1
    assert server.times_opened == 0


def test_settings_files_activitywatch_wrote_itself_have_only_their_port_line_changed(tmp_path: Path) -> None:
    server_settings_file().parent.mkdir(parents=True)
    server_settings_file().write_text(COMMENTED_SERVER_SETTINGS)
    client_settings_file().parent.mkdir(parents=True)
    client_settings_file().write_text(COMMENTED_CLIENT_SETTINGS)
    server = this_accounts_activitywatch()

    run = run_onboard(tmp_path, answers_text(tmp_path), server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert server_settings_file().read_text() == COMMENTED_SERVER_SETTINGS.replace(
        '[server]\n#host = "localhost"\n#port = "5600"\n', '[server]\n#host = "localhost"\nport = "5610"\n'
    )
    assert client_settings_file().read_text() == COMMENTED_CLIENT_SETTINGS.replace('#port = "5600"', 'port = "5610"')
    assert settings_after().activitywatch_device_id == DEVICE_ID


def test_the_answers_port_is_the_one_set_and_recorded(tmp_path: Path) -> None:
    server = this_accounts_activitywatch()
    text = answers_text(tmp_path, activitywatch_section="\n[activitywatch]\nport = 5620\n")

    run = run_onboard(tmp_path, text, server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert port_in(server_settings_file()) == "5620"
    assert port_in(client_settings_file()) == "5620"
    assert settings_after().activitywatch_port == 5620
    assert settings_after().activitywatch_device_id == DEVICE_ID


def test_a_settings_file_already_on_another_port_is_left_alone_with_a_warning_and_nothing_is_asked(
    tmp_path: Path,
) -> None:
    server_settings_file().parent.mkdir(parents=True)
    on_another_port = COMMENTED_SERVER_SETTINGS.replace('#port = "5600"', 'port = "5630"', 1)
    server_settings_file().write_text(on_another_port)
    server = this_accounts_activitywatch()

    run = run_onboard(tmp_path, answers_text(tmp_path), server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert server_settings_file().read_text() == on_another_port
    # Changing only the watchers' file would send their data where no server listens.
    assert not client_settings_file().exists()
    assert server.curl_arguments == []
    assert server.times_opened == 0
    # Nothing starts it at sign-in on a port goodall did not choose.
    assert not agent_file().exists()
    assert server.launchctl_calls == []
    settings = settings_after()
    assert settings.activitywatch_port is None
    assert settings.activitywatch_device_id is None
    printed = run.everything_printed
    assert "WARN" in printed
    assert str(server_settings_file()) in printed
    assert "5630" in printed
    assert "goodall onboard again" in printed


def install_activitywatch_program() -> None:
    activitywatch_program().parent.mkdir(parents=True)
    activitywatch_program().write_text("")


def test_mixed_account_mode_touches_nothing_of_activitywatch(tmp_path: Path) -> None:
    install_activitywatch_program()

    run = run_onboard(tmp_path, answers_text(tmp_path, account_mode="mixed"), server=None)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert not activitywatch_folder().exists()
    assert not agent_file().exists()
    assert "ActivityWatch" not in run.everything_printed


def test_an_eval_without_activitywatch_touches_nothing_of_it(tmp_path: Path) -> None:
    install_activitywatch_program()

    run = run_onboard(tmp_path, answers_text(tmp_path, includes_activitywatch=False), server=None)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert not activitywatch_folder().exists()
    assert not agent_file().exists()
    assert "ActivityWatch" not in run.everything_printed


def test_plan_only_shows_the_activitywatch_changes_and_makes_and_asks_nothing(tmp_path: Path) -> None:
    server = this_accounts_activitywatch()

    run = run_onboard(tmp_path, answers_text(tmp_path), server, extra_arguments=["--plan"])

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert not activitywatch_folder().exists()
    assert not agent_file().exists()
    assert str(server_settings_file()) in run.everything_printed
    assert str(agent_file()) in run.everything_printed
    assert server.curl_arguments == []
    assert server.launchctl_calls == []


def test_when_activitywatch_is_not_installed_onboarding_succeeds_with_a_warning_and_a_later_run_records_it(
    tmp_path: Path,
) -> None:
    server = this_accounts_activitywatch()
    server.set_installed(False)

    run = run_onboard(tmp_path, answers_text(tmp_path), server, extra_arguments=["--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    document = json.loads(run.standard_output)
    assert document["outcome"] == "applied"
    warning_kinds = [warning["kind"] for warning in document["warnings"]]
    assert warning_kinds == ["activitywatch_application_missing", "activitywatch_setup_not_opened"]
    warning = document["warnings"][1]
    assert "Unable to find application named 'ActivityWatch'" in warning["what_happened"]
    assert "goodall onboard" in warning["what_to_do_next"]
    # launchd would try and fail to start a program that is not there, so no LaunchAgent is written yet.
    assert not agent_file().exists()
    assert server.launchctl_calls == []
    identifier_change = [change for change in document["changes"] if change["id"] == "activitywatch_identifier"]
    assert identifier_change[0]["done"] is False
    # The port is in ActivityWatch's own settings already, so once installed it starts there.
    assert port_in(server_settings_file()) == "5610"
    settings = settings_after()
    assert settings.activitywatch_port is None
    assert settings.activitywatch_device_id is None

    server.set_installed(True)
    again = run_onboard(tmp_path, answers_text(tmp_path), server)

    assert again.exit_code == exit_codes.SUCCESS, again.everything_printed
    assert settings_after().activitywatch_device_id == DEVICE_ID
    assert settings_after().activitywatch_port == 5610
    assert agent_file().exists()
    assert server.agent_loaded


def test_when_activitywatch_opens_but_never_answers_onboarding_succeeds_with_a_warning(tmp_path: Path) -> None:
    server = this_accounts_activitywatch()
    server.comes_up_when_opened = False

    run = run_onboard(tmp_path, answers_text(tmp_path), server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    # launchd started it; goodall waited for it rather than open a second copy.
    assert server.times_started_by_launchd == 1
    assert server.times_opened == 0
    assert server.competing_copies == 0
    printed = run.everything_printed
    assert "WARN" in printed
    assert "did not answer" in printed
    assert "quit it from its menu-bar icon" in printed
    assert settings_after().activitywatch_device_id is None


def test_another_accounts_activitywatch_on_the_port_is_not_recorded_and_nothing_is_opened(tmp_path: Path) -> None:
    # Another account's ActivityWatch already answers on 5610; its files are in that account's own folder.
    server = SimulatedActivityWatch(port=5610, device_id=OTHER_ACCOUNTS_DEVICE_ID)

    run = run_onboard(tmp_path, answers_text(tmp_path), server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert server.times_opened == 0
    # Something answers on the port, so nothing is started: this account's copy would join that one.
    assert server.launchctl_calls == []
    settings = settings_after()
    assert settings.activitywatch_port is None
    assert settings.activitywatch_device_id is None
    printed = run.everything_printed
    assert "another macOS user account" in printed
    assert OTHER_ACCOUNTS_DEVICE_ID not in run.standard_output + run.standard_error


def test_this_accounts_activitywatch_already_running_on_its_port_is_recorded_without_opening_it(
    tmp_path: Path,
) -> None:
    server_settings_file().parent.mkdir(parents=True)
    server_settings_file().write_text('[server]\nport = "5610"\n')
    client_settings_file().parent.mkdir(parents=True)
    client_settings_file().write_text('[server]\nport = "5610"\n')
    server = SimulatedActivityWatch(port=5610, data_folder=activitywatch_folder())

    run = run_onboard(tmp_path, answers_text(tmp_path), server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert server.times_opened == 0
    assert settings_after().activitywatch_device_id == DEVICE_ID
    # Already running, started some other way: loading the LaunchAgent now would start a second copy,
    # so launchd loads it at the next sign-in.
    assert server.competing_copies == 0
    assert not server.agent_loaded
    assert agent_file().exists()
    assert server.launchctl_calls == []
    assert "WARN" not in run.everything_printed


def test_an_identifier_in_the_answers_that_this_accounts_activitywatch_does_not_report_is_not_replaced(
    tmp_path: Path,
) -> None:
    server = this_accounts_activitywatch()
    text = answers_text(
        tmp_path, activitywatch_section=f'\n[activitywatch]\ndevice_id = "{OTHER_ACCOUNTS_DEVICE_ID}"\n'
    )

    run = run_onboard(tmp_path, text, server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert "WARN" in run.everything_printed
    settings = settings_after()
    assert settings.activitywatch_device_id == OTHER_ACCOUNTS_DEVICE_ID
    assert settings.activitywatch_port is None


# ---------------------------------------------------------------------------
# The LaunchAgent that starts ActivityWatch at sign-in and again after a crash


def test_onboarding_writes_a_launch_agent_that_restarts_activitywatch_after_a_crash_but_not_after_quit(
    tmp_path: Path,
) -> None:
    server = this_accounts_activitywatch()

    run = run_onboard(tmp_path, answers_text(tmp_path), server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    agent = plistlib.loads(agent_file().read_bytes())
    assert agent["Label"] == "io.github.lukert33.goodall.activitywatch"
    assert agent["ProgramArguments"] == [str(activitywatch_program())]
    assert agent["RunAtLoad"] is True
    # Restarted when it ends with an error, as a crash does; not when Quit ActivityWatch ends it with 0.
    assert agent["KeepAlive"] == {"SuccessfulExit": False}
    # launchd refuses an agent other accounts could change.
    assert stat.S_IMODE(agent_file().stat().st_mode) == 0o644
    assert server.agent_loaded


def test_activitywatch_started_by_its_launch_agent_comes_up_on_its_own_port(tmp_path: Path) -> None:
    server = this_accounts_activitywatch()

    run_onboard(tmp_path, answers_text(tmp_path), server)

    # The settings files were written before launchd first started it.
    assert server.running_under_launchd
    assert server.port == 5610


def test_activitywatchs_own_start_at_login_is_left_alone_with_a_warning_saying_to_turn_it_off(tmp_path: Path) -> None:
    activitywatch_own_agent_file().parent.mkdir(parents=True)
    own_agent_text = plistlib.dumps({"Label": "net.activitywatch.aw-qt", "RunAtLoad": True, "KeepAlive": False})
    activitywatch_own_agent_file().write_bytes(own_agent_text)
    server = this_accounts_activitywatch()

    run = run_onboard(tmp_path, answers_text(tmp_path), server, extra_arguments=["--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert activitywatch_own_agent_file().read_bytes() == own_agent_text
    document = json.loads(run.standard_output)
    warnings = [warning for warning in document["warnings"] if warning["kind"] == "activitywatch_own_start_at_login"]
    assert len(warnings) == 1
    assert str(activitywatch_own_agent_file()) in warnings[0]["what_happened"]
    assert "start at login" in warnings[0]["what_to_do_next"].lower()
    assert agent_file().exists()


def test_a_launch_agent_from_an_earlier_goodall_is_written_again_and_takes_effect_at_the_next_sign_in(
    tmp_path: Path,
) -> None:
    server = this_accounts_activitywatch()
    run_onboard(tmp_path, answers_text(tmp_path), server)
    agent_file().write_bytes(plistlib.dumps({"Label": "io.github.lukert33.goodall.activitywatch", "RunAtLoad": True}))
    calls_before = len(server.launchctl_calls)

    again = run_onboard(tmp_path, answers_text(tmp_path), server)

    assert again.exit_code == exit_codes.SUCCESS, again.everything_printed
    assert plistlib.loads(agent_file().read_bytes())["KeepAlive"] == {"SuccessfulExit": False}
    # Reloading now would stop the ActivityWatch that is recording; launchd reads the file again at sign-in.
    assert len(server.launchctl_calls) == calls_before
    assert "next sign-in" in again.everything_printed


# ---------------------------------------------------------------------------
# Reading and editing one of ActivityWatch's settings files


def test_a_missing_settings_file_is_written_with_only_the_port(tmp_path: Path) -> None:
    setting = activitywatch_setup.read_port_setting(tmp_path / "aw-server.toml", 5610)

    assert setting.state == PortSettingState.MISSING
    assert setting.new_text is not None
    assert tomllib.loads(setting.new_text) == {"server": {"port": "5610"}}


def test_the_commented_default_port_line_under_server_is_the_one_replaced(tmp_path: Path) -> None:
    settings_file = tmp_path / "aw-server.toml"
    settings_file.write_text(COMMENTED_SERVER_SETTINGS)

    setting = activitywatch_setup.read_port_setting(settings_file, 5610)

    assert setting.state == PortSettingState.NOT_SET
    assert setting.new_text is not None
    old_lines = COMMENTED_SERVER_SETTINGS.split("\n")
    new_lines = setting.new_text.split("\n")
    changed = [(old, new) for old, new in zip(old_lines, new_lines, strict=True) if old != new]
    assert changed == [('#port = "5600"', 'port = "5610"')]


def test_a_server_table_with_no_port_line_gets_one_right_below_its_header(tmp_path: Path) -> None:
    settings_file = tmp_path / "aw-client.toml"
    settings_file.write_text('[server]\nhostname = "127.0.0.1"\n\n[client]\ncommit_interval = 10\n')

    setting = activitywatch_setup.read_port_setting(settings_file, 5610)

    assert setting.new_text == '[server]\nport = "5610"\nhostname = "127.0.0.1"\n\n[client]\ncommit_interval = 10\n'


def test_a_file_with_no_server_table_gets_one_at_its_end(tmp_path: Path) -> None:
    settings_file = tmp_path / "aw-client.toml"
    settings_file.write_text("[client]\ncommit_interval = 10")

    setting = activitywatch_setup.read_port_setting(settings_file, 5610)

    assert setting.new_text == '[client]\ncommit_interval = 10\n\n[server]\nport = "5610"\n'


def test_the_port_line_of_another_table_is_never_touched(tmp_path: Path) -> None:
    settings_file = tmp_path / "aw-server.toml"
    settings_file.write_text('[server-testing]\n#port = "5666"\n\n[server.custom_static]\n#port = "1"\n\n[server]\n')

    setting = activitywatch_setup.read_port_setting(settings_file, 5610)

    assert setting.new_text == (
        '[server-testing]\n#port = "5666"\n\n[server.custom_static]\n#port = "1"\n\n[server]\nport = "5610"\n'
    )


def test_windows_line_endings_are_kept(tmp_path: Path) -> None:
    settings_file = tmp_path / "aw-server.toml"
    settings_file.write_bytes(b'[server]\r\n#port = "5600"\r\n')

    setting = activitywatch_setup.read_port_setting(settings_file, 5610)

    assert setting.new_text == '[server]\r\nport = "5610"\r\n'


@pytest.mark.parametrize("port_line", ['port = "5610"', "port = 5610"])
def test_a_file_already_on_the_port_is_unchanged_whether_quoted_or_not(tmp_path: Path, port_line: str) -> None:
    settings_file = tmp_path / "aw-server.toml"
    settings_file.write_text(f"[server]\n{port_line}\n")

    setting = activitywatch_setup.read_port_setting(settings_file, 5610)

    assert setting.state == PortSettingState.SAME
    assert setting.new_text is None


def test_a_file_on_another_port_is_reported_with_that_port_and_no_new_text(tmp_path: Path) -> None:
    settings_file = tmp_path / "aw-server.toml"
    settings_file.write_text('[server]\nport = "5600"\n')

    setting = activitywatch_setup.read_port_setting(settings_file, 5610)

    assert setting.state == PortSettingState.OTHER_PORT
    assert setting.port_set == "5600"
    assert setting.new_text is None


@pytest.mark.parametrize(
    "text",
    [
        "[server\nport = 1\n",  # not TOML
        'server = { host = "localhost" }\n',  # a server table goodall cannot add a line to
        '[server]\n#port = "5600"\n"port" = "5620"\n',  # set, in a way goodall reads
    ],
)
def test_a_file_goodall_cannot_read_or_change_on_one_line_is_left_alone(tmp_path: Path, text: str) -> None:
    settings_file = tmp_path / "aw-server.toml"
    settings_file.write_text(text)

    setting = activitywatch_setup.read_port_setting(settings_file, 5610)

    assert setting.state in [PortSettingState.UNREADABLE, PortSettingState.OTHER_PORT]
    assert setting.new_text is None
