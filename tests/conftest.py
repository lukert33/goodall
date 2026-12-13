"""Settings shared by every test.

Any test that runs a goodall command could otherwise read the local settings
of whoever is running the tests, because goodall looks in the home folder by
default. Pointing GOODALL_CONFIG_DIR at a fresh empty folder for every test
keeps the developer's real home folder out of reach (AGENTS.md, "Testing").
A test that needs a different location sets or removes the variable itself.

For the same reason every test starts without OP_SERVICE_ACCOUNT_TOKEN: a
developer whose own Mac signs op in with a 1Password service account has
a real token there, which would change what doctor reports and would reach
every program a test runs for real. A test about service accounts sets a
synthetic token itself.

CLAUDE_CONFIG_DIR is pointed at a fresh empty folder for the same reason:
goodall copies transcripts out of Claude Code's projects folder, which is
inside the home folder by default and holds a person's private prompts.
HOME is pointed at a fresh empty folder too, because the sweep also looks
in the default `~/.claude/projects` whatever CLAUDE_CONFIG_DIR says.
Every test also starts without CODEX_HOME, which names Codex's folder as
CLAUDE_CONFIG_DIR names Claude Code's: with it unset, goodall looks only in
`~/.codex` inside the fresh home folder.

The folder goodall looks in for the menu bar icon's helper is pointed at a
fresh empty folder as well. The real one is `/Applications`, shared by the
whole Mac, and a developer who has the helper installed there would
otherwise have every `goodall start` in a test try to start it.

The places the administrator install uses (goodall.setup.system_places) are
pointed at fresh empty folders too: `/Users`, `/Library/LaunchAgents`,
`/Library/Application Support/goodall` and `/usr/local/goodall` are shared
by the whole Mac, and no test may read what a real install put there, let
alone write to it.

Goodall is also told it cannot tell which folder it was installed from.
For real it can (goodall.setup.every_account_install), and in a developer's
checkout the answer is the checkout itself, whose build script no test
may run. A test of the administrator install hands it a made-up clone.

A stub `bd` is first on PATH for every test, so a `bd` that something starts
by accident never reaches the real Beads and never writes `.beads` or `.config`
into a test's home folder (goodall-fyth). The stub logs its arguments, working
directory and the running test, and exits 1. A test that calls `bd` on purpose
through PATH marks itself `@pytest.mark.calls_bd`; any other test that reached
the stub fails at teardown, naming the call. A test that fakes `bd` another
way (its own folder on PATH, or a monkeypatched `seat.run_bd_process`) never
reaches the stub. This file is shared by every seat's tests.
"""

import os
import stat
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from goodall.capture import telemetry_receivers, work_block_commands
from goodall.setup import every_account_install, system_places
from goodall.surfaces import menu_bar_icon


@pytest.fixture(autouse=True)
def isolated_local_settings(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    config_directory = tmp_path_factory.mktemp("isolated-goodall-config")
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(Path(config_directory)))
    monkeypatch.delenv("OP_SERVICE_ACCOUNT_TOKEN", raising=False)


@pytest.fixture(autouse=True)
def isolated_claude_projects_folder(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    claude_config_directory = tmp_path_factory.mktemp("isolated-claude-config")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(Path(claude_config_directory)))


@pytest.fixture(autouse=True)
def not_inside_claude_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test as a person at a terminal, even when Claude Code is running the tests.

    `goodall annotate` refuses when CLAUDECODE=1
    (goodall.core.caller); tests of that refusal set the variable themselves.
    """
    monkeypatch.delenv("CLAUDECODE", raising=False)


@pytest.fixture(autouse=True)
def no_telemetry_content_logging(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test without the variables that make Claude Code log prompts or tool content.

    `goodall doctor` warns when one is set in its environment
    (goodall.setup.claude_code_checks), so one left in a developer's shell
    would change what the doctor tests see; tests of that warning set it.
    """
    for name in ["OTEL_LOG_USER_PROMPTS", "OTEL_LOG_TOOL_DETAILS", "OTEL_LOG_TOOL_CONTENT"]:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def isolated_home_folder(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    home_folder = tmp_path_factory.mktemp("isolated-home")
    monkeypatch.setenv("HOME", str(Path(home_folder)))
    monkeypatch.delenv("CODEX_HOME", raising=False)


@pytest.fixture(autouse=True)
def isolated_temporary_folder(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the pages' newest-form markers (goodall.surfaces.pages) out of the Mac's real temporary folder."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("isolated-temporary")))


@pytest.fixture(autouse=True)
def isolated_applications_folder(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    applications_folder = tmp_path_factory.mktemp("isolated-applications")
    monkeypatch.setattr(menu_bar_icon, "APPLICATIONS_FOLDER", Path(applications_folder))


@pytest.fixture(autouse=True)
def isolated_system_places(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    system_folder = Path(tmp_path_factory.mktemp("isolated-system-places"))
    users_folder = system_folder / "Users"
    launch_agents_folder = system_folder / "Library" / "LaunchAgents"
    paths_folder = system_folder / "etc" / "paths.d"
    users_folder.mkdir()
    launch_agents_folder.mkdir(parents=True)
    paths_folder.mkdir(parents=True)
    monkeypatch.setattr(system_places, "USERS_FOLDER", users_folder)
    monkeypatch.setattr(system_places, "LAUNCH_AGENTS_FOLDER", launch_agents_folder)
    monkeypatch.setattr(system_places, "PATHS_FOLDER", paths_folder)
    monkeypatch.setattr(system_places, "STAGING_FOLDER", system_folder / "Library" / "Application Support" / "goodall")
    monkeypatch.setattr(system_places, "GOODALL_INSTALL_FOLDER", system_folder / "usr" / "local" / "goodall")


@pytest.fixture(autouse=True)
def isolated_homebrew(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point goodall at a made-up place for Homebrew, with nothing there, so a real `brew` is never found or run."""
    homebrew_folder = Path(tmp_path_factory.mktemp("isolated-homebrew"))
    monkeypatch.setattr(system_places, "HOMEBREW_PROGRAMS", [homebrew_folder / "bin" / "brew"])


@pytest.fixture(autouse=True)
def no_known_clone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have goodall find no clone it was installed from, so no test builds or installs from the real checkout."""
    monkeypatch.setattr(every_account_install, "folder_goodall_was_installed_from", lambda: None)


@pytest.fixture(autouse=True)
def receiver_listens_on_any_free_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have `goodall start` ask for any free port, not goodall's fixed one, so no test depends on one port being free.

    The fixed port is what Claude Code's settings name (ADR 0041); a test of
    that sets it back itself.
    """
    monkeypatch.setattr(work_block_commands, "FIXED_TELEMETRY_PORT", telemetry_receivers.ANY_FREE_PORT)


STUB_BD_SCRIPT = """#!/bin/sh
# Logs one line per call and exits 1. Never touches HOME.
printf '%s\\t%s\\t%s\\n' "$*" "$PWD" "$PYTEST_CURRENT_TEST" >> "$GOODALL_STUB_BD_LOG"
exit 1
"""


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "calls_bd: the test starts `bd` through PATH on purpose and may reach the stub")


@pytest.fixture(autouse=True)
def stub_bd(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    stub_folder = Path(tmp_path_factory.mktemp("stub-bd"))
    log_path = stub_folder / "calls.log"
    stub_path = stub_folder / "bd"
    stub_path.write_text(STUB_BD_SCRIPT)
    stub_path.chmod(stub_path.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("GOODALL_STUB_BD_LOG", str(log_path))
    monkeypatch.setenv("PATH", str(stub_folder) + os.pathsep + os.environ.get("PATH", ""))
    yield
    if log_path.exists() and request.node.get_closest_marker("calls_bd") is None:
        pytest.fail(
            "A real `bd` was started through PATH by this test or a thread it left running "
            "(path, working directory, test running at the time):\n"
            + log_path.read_text()
            + "Fake `bd` (monkeypatch seat.run_bd_process), or mark the test @pytest.mark.calls_bd.",
            pytrace=False,
        )
