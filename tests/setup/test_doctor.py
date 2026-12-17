"""Outside-in tests for `goodall doctor`, driven through `cli.main`.

Each test runs goodall the way a contributor or an agent would, hands it a
captured terminal, and checks only what they would observe: the exit code,
the screen, the JSON document and the files on disk.

The whole-screen tests (`EXPECTED_HEALTHY_SCREEN` and
`EXPECTED_SETTINGS_MISSING_SCREEN`) are a contract: a future replacement of
the terminal module would have to produce the same screens at the fixed width
with color off.
"""

import fcntl
import io
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import telemetry_capture, work_blocks
from goodall.capture.claude_telemetry_settings import telemetry_environment
from goodall.capture.hook_commands import antigravity_hook_command, claude_code_hook_command
from goodall.capture.in_process_telemetry_receiver import InProcessTelemetryReceiver
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import (
    FakeBackgroundPrograms,
    FakeRunner,
    PretendProgram,
    ScriptedAnswer,
    SimulatedProgram,
)
from goodall.core.runner import BackgroundProgram, CommandOutcome, OutputMode, environment_for
from goodall.core.terminal import CheckResult, CheckStatus, Terminal
from goodall.setup import program_checks, secrets_manager, system_places
from goodall.setup.doctor import closing_line

# The command the account check runs, by its full path (see goodall.setup.program_checks).
ACCOUNT_GROUPS_COMMAND = ["/usr/bin/id", "-Gn"]

# The command that asks Spotlight for every file it knows inside a folder,
# by its full path (see goodall.setup.settings_checks). The folder differs in
# every test, so tests build the command with this function. It asks about
# kMDItemDisplayName, which only Spotlight's index answers: a query on
# kMDItemFSName is answered from the folder itself when the folder is not
# indexed, so it listed every file in a correct `.noindex` folder and found
# nothing in an indexed one (goodall-5300, docs/setup/spotlight-exclusion-findings.md).
SPOTLIGHT_QUERY = "kMDItemDisplayName == '*'"


def spotlight_command(folder: Path) -> list[str]:
    return ["/usr/bin/mdfind", "-onlyin", str(folder), SPOTLIGHT_QUERY]


# The groups a standard macOS user account belongs to.
STANDARD_ACCOUNT_GROUPS = "staff everyone localaccounts _appserverusr com.apple.sharepoint.group.1\n"

# The command that asks 1Password's op whether it is signed in. Its exit code
# is the whole answer; what it prints (the account's email address) is
# discarded (see goodall.setup.secrets_manager).
OP_WHOAMI = ["op", "whoami"]

# The commands that list 1Password's vaults, and the items in the one vault
# the env file refers to. Their answers hold names and ids, never a secret
# value (see goodall.setup.secrets_manager).
OP_VAULT_LIST = ["op", "vault", "list", "--format", "json"]
EVAL_VAULT_ID = "q2rv4ffgbye6f3nnzcfwh3ab4m"
OP_ITEM_LIST_EVAL = ["op", "item", "list", "--vault", EVAL_VAULT_ID, "--format", "json"]

# Shaped like op's answers: more keys than goodall uses, including
# additional_information, which for a login item is its username. None of it
# may ever be shown.
VAULT_LIST_ANSWER = json.dumps(
    [
        {"id": EVAL_VAULT_ID, "name": "Eval", "content_version": 12},
        {"id": "x7lmhq5hmp3bt5fgz2vqzd4z3e", "name": "Private", "content_version": 40},
    ]
)
ITEM_LIST_ANSWER = json.dumps(
    [
        {
            "id": "i3cdwwrnsdxk2eqbjvtbdrhs2y",
            "title": "anthropic-engineering",
            "category": "API_CREDENTIAL",
            "vault": {"id": EVAL_VAULT_ID, "name": "Eval"},
            "additional_information": "researcher-only-detail-0001",
        },
        {
            "id": "pd4yoyf7rnx2y4gu7lccc6yvfq",
            "title": "Anthropic Research",
            "category": "API_CREDENTIAL",
            "vault": {"id": EVAL_VAULT_ID, "name": "Eval"},
        },
        {
            "id": "ux7zkl4i5d3wvnjsn5n2l2ebt4",
            "title": "anthropic-admin",
            "category": "API_CREDENTIAL",
            "vault": {"id": EVAL_VAULT_ID, "name": "Eval"},
        },
    ]
)


# The goodall the healthy account's Claude Code hooks run. It exists on no
# machine: the fake runner answers for it (see goodall.setup.claude_code_checks).
HOOK_GOODALL = "/nonexistent-goodall-test/bin/goodall"
GOODALL_VERSION = [HOOK_GOODALL, "--version"]

# A value that must never be shown, in a part of Claude Code's settings
# goodall has no business reading.
SYNTHETIC_SETTINGS_KEY = "sk-ant-api03-SETTINGSsettingsSETTINGS"


def claude_code_settings(goodall_program: str = HOOK_GOODALL) -> dict[str, object]:
    """Claude Code user settings as docs/capture/claude-code-hooks.md shows them, beside ones goodall never reads."""
    hooks: dict[str, object] = {}
    for event in ["UserPromptSubmit", "PostToolUse", "Stop", "SessionEnd", "SessionStart"]:
        command = {"type": "command", "command": claude_code_hook_command(goodall_program, event)}
        matcher_group: dict[str, object] = {"hooks": [command]}
        if event == "PostToolUse":
            matcher_group["matcher"] = "*"
        hooks[event] = [matcher_group]
    env = {"ANTHROPIC_API_KEY": SYNTHETIC_SETTINGS_KEY, **telemetry_environment()}
    return {"env": env, "model": "opus", "hooks": hooks}


def bare_claude_code_settings(goodall_program: str) -> dict[str, object]:
    """Claude Code settings whose goodall hooks are in the older bare form, `<goodall> hook <event>`."""
    settings = claude_code_settings(goodall_program)
    hooks = settings["hooks"]
    assert isinstance(hooks, dict)
    for event, matcher_groups in hooks.items():
        matcher_groups[0]["hooks"] = [{"type": "command", "command": f"{goodall_program} hook {event}"}]
    return settings


def antigravity_hooks(goodall_program: str = HOOK_GOODALL) -> dict[str, object]:
    """Antigravity's hooks file as docs/capture/antigravity-hooks.md shows it, beside an entry of someone else's."""
    entry: dict[str, object] = {}
    for event in ["PreInvocation", "SessionStart", "PostToolUse", "Stop"]:
        command = {"type": "command", "command": antigravity_hook_command(goodall_program, event)}
        if event == "PostToolUse":
            entry[event] = [{"matcher": "*", "hooks": [command]}]
        else:
            entry[event] = [command]
    linter = {"PostToolUse": [{"matcher": "run_command", "hooks": [{"command": "./lint.sh"}]}]}
    return {"my-linter-hook": linter, "goodall": entry}


def healthy_runner() -> FakeRunner:
    """A fake runner for a Mac where every program is installed and the account is a standard one.

    git is real (FakeRunner's default), so the record repo check asks real
    git about a real folder.
    """
    runner = FakeRunner(installed_programs=["git", "op"])
    runner.answer(ACCOUNT_GROUPS_COMMAND, standard_output=STANDARD_ACCOUNT_GROUPS)
    runner.answer(OP_WHOAMI)
    runner.answer(OP_VAULT_LIST, standard_output=VAULT_LIST_ANSWER)
    runner.answer(OP_ITEM_LIST_EVAL, standard_output=ITEM_LIST_ANSWER)
    # Spotlight lists nothing inside any folder, unless a test says otherwise.
    runner.answer_with("/usr/bin/mdfind", lambda command: ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0))
    runner.answer(GOODALL_VERSION)
    # For a test whose hooks name goodall without its full path.
    runner.answer(["goodall", "--version"])
    return runner


def run_goodall(arguments: list[str], runner: FakeRunner | None = None) -> tuple[int, str, str]:
    """Run goodall with a captured terminal; return the exit code, standard output and standard error.

    Without a `runner`, goodall gets `healthy_runner()`.
    """
    if runner is None:
        runner = healthy_runner()
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner)
    return exit_code, standard_output.getvalue(), standard_error.getvalue()


VALID_EVAL_CONFIG_TEXT = """\
schema_version = 2
name = "goodall-pilot"
description = "Building a SaaS product to first recurring revenue with AI."
workstreams = ["engineering", "research", "go-to-market"]

[[contributors]]
id = "ada-lovelace"
display_name = "Ada Lovelace"

[[scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]
"""


# The agreed shape of an env file (goodall-xes.3): a comment, a blank line,
# a quoted reference with a section, and unquoted references.
VALID_ENV_FILE_TEXT = """\
# Secret references for this eval account. Values are never secrets.

ANTHROPIC_API_KEY_ENGINEERING="op://Eval/anthropic-engineering/credential"
ANTHROPIC_API_KEY_RESEARCH='op://Eval/anthropic research/API keys/credential'
ANTHROPIC_ADMIN_KEY=op://Eval/anthropic-admin/credential
"""

# The agreed starting content of a shared env file (goodall-yjt.9).
VALID_SHARED_ENV_FILE_TEXT = """\
# Non-secret settings for every contributor's launched programs.
CLAUDE_CODE_ENABLE_TELEMETRY=1
OTEL_LOGS_EXPORTER=otlp
OTEL_METRICS_EXPORTER=otlp
OTEL_EXPORTER_OTLP_PROTOCOL=http/json
"""


@dataclass
class EvalAccount:
    """A pretend eval account inside tmp_path, with every file goodall doctor reads."""

    home_folder: Path
    config_directory: Path
    record_repo: Path
    log_directory: Path

    @property
    def claude_config_directory(self) -> Path:
        return self.home_folder / ".claude"

    @property
    def claude_settings_file(self) -> Path:
        return self.claude_config_directory / "settings.json"

    @property
    def antigravity_hooks_file(self) -> Path:
        return self.home_folder / ".gemini" / "config" / "hooks.json"

    def write_claude_settings(self, settings: dict[str, object]) -> None:
        self.claude_settings_file.write_text(json.dumps(settings, indent=2) + "\n")

    @property
    def settings_file(self) -> Path:
        return self.config_directory / "local-settings.toml"

    @property
    def eval_config_file(self) -> Path:
        return self.record_repo / "eval.toml"

    @property
    def env_file(self) -> Path:
        return self.config_directory / ".env"

    @property
    def shared_env_file(self) -> Path:
        return self.record_repo / ".env.shared"

    def settings_text(self, main_workstream: str = "research") -> str:
        return (
            "schema_version = 1\n"
            'contributor = "ada-lovelace"\n'
            f'main_workstream = "{main_workstream}"\n'
            'record_repo = "~/evals/goodall-pilot-records"\n'
            f'log_directory = "{self.log_directory}"\n'
            'secrets_manager = "1password"\n'
        )


@pytest.fixture
def healthy_account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> EvalAccount:
    """An eval account where every check passes."""
    home_folder = tmp_path / "home"
    account = EvalAccount(
        home_folder=home_folder,
        config_directory=home_folder / "goodall-config",
        record_repo=home_folder / "evals" / "goodall-pilot-records",
        log_directory=tmp_path / "EvalLogs" / "goodall-pilot",
    )
    for folder in [account.config_directory, account.record_repo, account.log_directory]:
        folder.mkdir(parents=True)
    account.claude_config_directory.mkdir()
    account.write_claude_settings(claude_code_settings())
    account.antigravity_hooks_file.parent.mkdir(parents=True)
    account.antigravity_hooks_file.write_text(json.dumps(antigravity_hooks()))
    account.settings_file.write_text(account.settings_text())
    account.eval_config_file.write_text(VALID_EVAL_CONFIG_TEXT)
    account.env_file.write_text(VALID_ENV_FILE_TEXT)
    # Readable by this account alone, as an env file should be.
    account.env_file.chmod(0o600)
    account.shared_env_file.write_text(VALID_SHARED_ENV_FILE_TEXT)
    # The record repo is a real git repository, because real git checks it.
    # It has no remote: goodall keeps it on this Mac (ADR 0023).
    subprocess.run(["git", "init", "--quiet", str(account.record_repo)], check=True, capture_output=True)
    # The daily update check's LaunchAgent, which onboarding writes, and the
    # answer it found two hours ago (goodall-oxkk.5).
    monkeypatch.setenv("HOME", str(home_folder))
    update_check_agent = system_places.update_check_agent_file()
    update_check_agent.parent.mkdir(parents=True)
    update_check_agent.write_text(system_places.update_check_agent_text(HOOK_GOODALL))
    checked_at = datetime.now(UTC) - timedelta(hours=2, seconds=30)
    (account.config_directory / "update-check.json").write_text(
        json.dumps({"schema_version": 1, "checked_at": checked_at.isoformat(), "newest_version": "0.1.0"})
    )
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(account.config_directory))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(account.claude_config_directory))
    # Doctor must not depend on, or write to, the folder it is run from.
    monkeypatch.chdir(tmp_path)
    return account


EXPECTED_HEALTHY_SCREEN = """\
Settings
  pass        Local settings are found
  pass        Local settings are valid
  pass        The record repo folder exists
  pass        The log directory can be written to
  pass        Spotlight does not list files in the log directory
  pass        The eval config is found and valid
  pass        This eval account's contributor is in the roster
  pass        The main workstream is one of the eval's workstreams
  pass        ActivityWatch's port and identifier are recorded, if the eval
              includes it

Tools
  pass        git is installed
  pass        The secrets manager's command is installed

Eval account
  pass        This macOS user account is a standard account, not an
              administrator

Record repo
  pass        The record repo folder is a git repository
  pass        The record repo stays on this Mac

Secrets
  pass        The env file holds only secret references
  pass        Only this macOS user account can read the env file
  pass        The shared env file holds no secrets
  pass        No variable is set in both the env file and the shared env file
  pass        The secrets manager is signed in
  pass        Each secret reference points at an item that exists
  unverified  Each secret reference names a field that exists
              Goodall checked that each item exists, but not the field each
              reference names, because 1Password cannot tell goodall whether a
              field exists without also handing over the field's value, the
              secret itself, so goodall does not ask. Not checked:
              ANTHROPIC_API_KEY_ENGINEERING (line 3), ANTHROPIC_API_KEY_RESEARCH
              (line 4), ANTHROPIC_ADMIN_KEY (line 5). If a field name is wrong,
              it will show up the first time a program is launched with that
              secret.
              Next: Nothing, if you copied each reference with Copy Secret
              Reference in 1Password and have not renamed the field since.
              Otherwise, copy each one that way and paste it over its value in
              the env file.

Claude Code
  pass        Claude Code's user settings run goodall's hooks
  pass        The goodall that the hooks run starts
  pass        Goodall's hooks are not turned off
  pass        Claude Code's user settings send telemetry to goodall's receiver
  pass        Claude Code's telemetry leaves out prompt text and tool content

Antigravity
  pass        Antigravity runs goodall's hooks

Telemetry
  pass        The telemetry receiver is running for the active work block
              No work block is active, so there is no receiver to check. Running
              goodall start begins a work block and its receiver.

ActivityWatch
  pass        ActivityWatch answers and is this eval account's copy
              This eval does not include ActivityWatch, so there is nothing to
              check.

  pass        ActivityWatch has a window bucket and an AFK bucket
  pass        ActivityWatch's AFK bucket was updated in the last 10 minutes
  pass        No ActivityWatch browser watcher is installed
  pass        ActivityWatch is started at sign-in, and again after a crash, by
              goodall's LaunchAgent alone

Updates
  pass        Goodall looks for a newer version once a day
              Goodall last looked for a newer version 2 hours ago.

First sign-in
  pass        goodall is installed for every account, and only root can change
              it
              No first sign-in setup is installed on this Mac, so there is
              nothing to check: this account was set up by hand, or the
              administrator install has not been run.

  pass        The first-run script and the staged answers file are owned by
              root, and no other account can change them
              No first sign-in setup is installed on this Mac, so there is
              nothing to check: this account was set up by hand, or the
              administrator install has not been run.

  pass        The LaunchAgents are in place and run the first-run script and the
              menu bar icon
              No first sign-in setup is installed on this Mac, so there is
              nothing to check: this account was set up by hand, or the
              administrator install has not been run.

  pass        goodall is on every account's PATH, by a file in /etc/paths.d that
              only root can change
              No first sign-in setup is installed on this Mac, so there is
              nothing to check: this account was set up by hand, or the
              administrator install has not been run.

All checks passed. One thing goodall cannot check without reading a secret.
37 passed, 0 warned, 0 failed, 0 skipped, 1 unverified
"""


def test_healthy_setup_passes_every_check_and_exits_0(healthy_account: EvalAccount) -> None:
    exit_code, standard_output, standard_error = run_goodall(["doctor"])

    assert standard_output == EXPECTED_HEALTHY_SCREEN
    assert standard_error == ""
    assert exit_code == exit_codes.SUCCESS


# A folder that exists on no machine, so the path in the message, and with it
# the line breaks, are the same everywhere. Goodall only tries to open a file
# inside it, which fails; nothing is created there.
MISSING_CONFIG_DIRECTORY = "/nonexistent-goodall-test/goodall-config"

EXPECTED_SETTINGS_MISSING_SCREEN = """\
Settings
  FAIL        Local settings are found
              No local settings were found. Goodall looked for
              /nonexistent-goodall-test/goodall-config/local-settings.toml, in
              the folder that GOODALL_CONFIG_DIR names.
              Next: Run goodall onboard, or unset GOODALL_CONFIG_DIR if your
              local settings are in your home folder. Its setup page asks
              whether to create an eval account from here, which needs an
              administrator account, to set up the account you are signed in to,
              or to try goodall out in an account you also use for other things.

Tools
  pass        git is installed

Eval account
  pass        This macOS user account is a standard account, not an
              administrator

First sign-in
  pass        goodall is installed for every account, and only root can change
              it
              No first sign-in setup is installed on this Mac, so there is
              nothing to check: this account was set up by hand, or the
              administrator install has not been run.

  pass        The first-run script and the staged answers file are owned by
              root, and no other account can change them
              No first sign-in setup is installed on this Mac, so there is
              nothing to check: this account was set up by hand, or the
              administrator install has not been run.

  pass        The LaunchAgents are in place and run the first-run script and the
              menu bar icon
              No first sign-in setup is installed on this Mac, so there is
              nothing to check: this account was set up by hand, or the
              administrator install has not been run.

  pass        goodall is on every account's PATH, by a file in /etc/paths.d that
              only root can change
              No first sign-in setup is installed on this Mac, so there is
              nothing to check: this account was set up by hand, or the
              administrator install has not been run.

  skip        31 checks, waiting for: Local settings are found

6 passed, 0 warned, 1 failed, 31 skipped, 0 unverified
"""


@pytest.fixture
def settings_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOODALL_CONFIG_DIR", MISSING_CONFIG_DIRECTORY)
    monkeypatch.chdir(tmp_path)


def test_missing_local_settings_is_one_failure_and_every_other_check_waits_for_it(settings_missing: None) -> None:
    exit_code, standard_output, standard_error = run_goodall(["doctor"])

    assert standard_output == EXPECTED_SETTINGS_MISSING_SCREEN
    assert standard_error == ""
    assert exit_code == exit_codes.ERROR


def doctor_json(runner: FakeRunner | None = None) -> tuple[int, dict[str, object]]:
    """Run `goodall doctor --json`; return the exit code and the parsed document.

    Without a `runner`, goodall gets `healthy_runner()`.
    """
    exit_code, standard_output, standard_error = run_goodall(["doctor", "--json"], runner)
    assert standard_error == ""
    # json.loads rejects trailing text, so this also proves standard output
    # holds exactly one document.
    return exit_code, json.loads(standard_output)


def statuses(document: dict[str, object]) -> dict[str, str]:
    """Map each check's id to its status, from a `goodall doctor --json` document."""
    checks = document["checks"]
    assert isinstance(checks, list)
    statuses_by_id = {}
    for check in checks:
        statuses_by_id[check["id"]] = check["status"]
    return statuses_by_id


ALL_CHECK_IDS = [
    "settings.local_settings_found",
    "settings.local_settings_valid",
    "settings.record_repo_found",
    "settings.log_directory_reachable",
    "settings.log_directory_not_in_spotlight",
    "settings.eval_config_valid",
    "settings.contributor_in_roster",
    "settings.main_workstream_known",
    "settings.activitywatch_settings_recorded",
    "tools.git_installed",
    "eval_account.standard_account",
    "record_repo.is_git_repository",
    "record_repo.stays_on_this_mac",
    "secrets.env_file_holds_only_references",
    # Shown under "Tools", but run once the env file is read, because the
    # secrets manager is needed only when the env file refers to a secret.
    "tools.secrets_manager_installed",
    "secrets.env_file_private",
    "secrets.shared_env_file_holds_no_secrets",
    "secrets.no_variable_in_both_env_files",
    "secrets.secrets_manager_signed_in",
    "secrets.referenced_items_exist",
    "secrets.referenced_fields_exist",
    "claude_code.hooks_installed",
    "claude_code.hooks_run_goodall",
    "claude_code.hooks_are_on",
    "claude_code.telemetry_points_at_receiver",
    "claude_code.telemetry_leaves_out_content",
    "antigravity.hooks_installed",
    "telemetry.receiver_running",
    "activitywatch.server_is_this_accounts",
    "activitywatch.window_and_afk_buckets_exist",
    "activitywatch.afk_bucket_is_recent",
    "activitywatch.no_browser_watcher",
    "activitywatch.started_at_sign_in",
    "updates.daily_check",
    "first_sign_in.goodall_for_every_account",
    "first_sign_in.staged_files_protected",
    "first_sign_in.launch_agents_in_place",
    "first_sign_in.goodall_on_every_path",
]


def test_healthy_setup_as_json_gives_the_same_results(healthy_account: EvalAccount) -> None:
    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    assert document["schema_version"] == 2
    assert document["summary"] == {"passed": 37, "warned": 0, "failed": 0, "skipped": 0, "unverified": 1}
    checks = document["checks"]
    assert isinstance(checks, list)
    assert checks[0] == {
        "id": "settings.local_settings_found",
        "group": "Settings",
        "status": "pass",
        "summary": "Local settings are found",
        "detail": None,
        "next_step": None,
        "waiting_for_check_id": None,
        "note": None,
        "failures": [],
    }
    assert list(statuses(document)) == ALL_CHECK_IDS
    # The report shows each check's summary; the JSON carries the same one.
    # Joined into one line, because a long summary wraps in the report.
    healthy_report_text = " ".join(EXPECTED_HEALTHY_SCREEN.split())
    for check in checks:
        assert check["summary"] in healthy_report_text


def test_missing_local_settings_as_json_names_what_each_skip_waited_for(settings_missing: None) -> None:
    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert document["summary"] == {"passed": 6, "warned": 0, "failed": 1, "skipped": 31, "unverified": 0}
    checks = document["checks"]
    assert isinstance(checks, list)
    failed_check = checks[0]
    assert failed_check["status"] == "fail"
    assert [failure["kind"] for failure in failed_check["failures"]] == ["local_settings_missing"]
    assert "goodall onboard" in failed_check["next_step"]
    assert MISSING_CONFIG_DIRECTORY in failed_check["detail"]
    # Every check that needs to know this account's eval waits for local
    # settings; the checks that do not (git, the account) still run.
    for check in checks[1:]:
        if check["id"] in ["tools.git_installed", "eval_account.standard_account"] or check["id"].startswith(
            "first_sign_in."
        ):
            assert check["status"] == "pass"
            continue
        assert check["status"] == "skip"
        assert check["waiting_for_check_id"] == "settings.local_settings_found"
        assert check["failures"] == []


def test_invalid_local_settings_fail_once_and_name_every_problem(healthy_account: EvalAccount) -> None:
    healthy_account.settings_file.write_text(
        healthy_account.settings_text().replace('contributor = "ada-lovelace"\n', "") + 'favorite_color = "green"\n'
    )

    exit_code, standard_output, _ = run_goodall(["doctor"])

    assert exit_code == exit_codes.ERROR
    assert "  pass        Local settings are found\n" in standard_output
    assert "  FAIL        Local settings are valid\n" in standard_output
    # Both problems are shown, each with its own next step.
    assert "have no contributor" in standard_output
    assert "favorite_color" in standard_output
    assert standard_output.count("        Next: ") == 2
    assert "  skip        28 checks, waiting for: Local settings are valid\n" in standard_output
    assert standard_output.endswith("9 passed, 0 warned, 1 failed, 28 skipped, 0 unverified\n")


def test_relative_settings_folder_override_fails_the_found_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOODALL_CONFIG_DIR", "relative/goodall-config")
    monkeypatch.chdir(tmp_path)

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert statuses(document)["settings.local_settings_found"] == "fail"


@pytest.mark.parametrize("extra_arguments", [[], ["--json"]])
def test_relative_settings_folder_override_is_never_repeated_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra_arguments: list[str]
) -> None:
    # The value may be a key pasted into the wrong variable (ADR 0006).
    monkeypatch.setenv("GOODALL_CONFIG_DIR", "sk-ant-api03-SYNTHETICsyntheticSYNTHETIC")
    monkeypatch.chdir(tmp_path)

    exit_code, standard_output, standard_error = run_goodall(["doctor", *extra_arguments])

    assert exit_code == exit_codes.ERROR
    assert "SYNTHETIC" not in standard_output + standard_error
    message = " ".join((standard_output + standard_error).split())
    assert "full path starting with /" in message
    assert "for example /Users/you/goodall-config" in message


def test_missing_record_repo_skips_the_eval_config_but_still_checks_the_log_directory(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.settings_file.write_text(
        healthy_account.settings_text().replace("~/evals/goodall-pilot-records", "~/evals/not-cloned-yet")
    )

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert statuses(document) == {
        "settings.local_settings_found": "pass",
        "settings.local_settings_valid": "pass",
        "settings.record_repo_found": "fail",
        "settings.log_directory_reachable": "pass",
        "settings.log_directory_not_in_spotlight": "pass",
        "settings.eval_config_valid": "skip",
        "settings.contributor_in_roster": "skip",
        "settings.main_workstream_known": "skip",
        "settings.activitywatch_settings_recorded": "skip",
        "tools.git_installed": "pass",
        "tools.secrets_manager_installed": "pass",
        "eval_account.standard_account": "pass",
        "record_repo.is_git_repository": "skip",
        "record_repo.stays_on_this_mac": "skip",
        "secrets.env_file_holds_only_references": "pass",
        "secrets.env_file_private": "pass",
        "secrets.shared_env_file_holds_no_secrets": "skip",
        "secrets.no_variable_in_both_env_files": "skip",
        "secrets.secrets_manager_signed_in": "pass",
        "secrets.referenced_items_exist": "pass",
        "secrets.referenced_fields_exist": "unverified",
        "claude_code.hooks_installed": "pass",
        "claude_code.hooks_run_goodall": "pass",
        "claude_code.hooks_are_on": "pass",
        "claude_code.telemetry_points_at_receiver": "pass",
        "claude_code.telemetry_leaves_out_content": "pass",
        "antigravity.hooks_installed": "pass",
        # The receiver writes to the log directory, not the record repo.
        "telemetry.receiver_running": "pass",
        "activitywatch.server_is_this_accounts": "skip",
        "activitywatch.window_and_afk_buckets_exist": "skip",
        "activitywatch.afk_bucket_is_recent": "skip",
        "activitywatch.no_browser_watcher": "skip",
        "activitywatch.started_at_sign_in": "skip",
        "updates.daily_check": "pass",
        # Shared by the whole Mac, so they wait for nothing in this account.
        "first_sign_in.goodall_for_every_account": "pass",
        "first_sign_in.staged_files_protected": "pass",
        "first_sign_in.launch_agents_in_place": "pass",
        "first_sign_in.goodall_on_every_path": "pass",
    }
    checks = document["checks"]
    assert isinstance(checks, list)
    # The checks two steps away name the record repo, the real cause, not
    # the eval config check they depend on directly.
    for check in checks:
        if check["status"] == "skip":
            assert check["waiting_for_check_id"] == "settings.record_repo_found"


def test_a_log_directory_whose_files_spotlight_can_find_warns_to_rename_it_and_changes_nothing(
    healthy_account: EvalAccount, tmp_path: Path
) -> None:
    runner = healthy_runner()
    found_file = healthy_account.log_directory / "activitywatch" / "events.json"
    runner.answer(spotlight_command(healthy_account.log_directory), standard_output=f"{found_file}\n")
    files_before = sorted(tmp_path.rglob("*"))

    exit_code, standard_output, _ = run_goodall(["doctor"], runner)

    assert exit_code == exit_codes.SUCCESS
    assert "  warn        Spotlight does not list files in the log directory\n" in standard_output
    # The file Spotlight named is somewhere in the log directory; its path is never shown.
    assert str(found_file) not in standard_output
    assert sorted(tmp_path.rglob("*")) == files_before

    json_exit_code, document = doctor_json(runner)
    assert json_exit_code == exit_code
    assert statuses(document)["settings.log_directory_not_in_spotlight"] == "warn"
    next_step = check_next_step(document, "settings.log_directory_not_in_spotlight")
    assert f"{healthy_account.log_directory}.noindex" in next_step
    assert str(healthy_account.settings_file) in next_step


def check_next_step(document: dict[str, object], check_id: str) -> str:
    """The next step one check gives in a `goodall doctor --json` document."""
    next_step = check_document(document, check_id)["next_step"]
    assert isinstance(next_step, str)
    return next_step


def test_a_log_directory_that_already_ends_in_noindex_but_is_listed_points_to_spotlights_privacy_list(
    healthy_account: EvalAccount,
) -> None:
    noindex_directory = healthy_account.log_directory.with_name("goodall-pilot.noindex")
    healthy_account.log_directory.rename(noindex_directory)
    healthy_account.settings_file.write_text(
        healthy_account.settings_text().replace(str(healthy_account.log_directory), str(noindex_directory))
    )
    runner = healthy_runner()
    runner.answer(spotlight_command(noindex_directory), standard_output=f"{noindex_directory}/events.json\n")

    exit_code, document = doctor_json(runner)

    assert exit_code == exit_codes.SUCCESS
    next_step = " ".join(check_next_step(document, "settings.log_directory_not_in_spotlight").split())
    assert "Search Privacy" in next_step
    assert "Rename" not in next_step


def test_a_log_directory_spotlight_lists_nothing_in_passes(healthy_account: EvalAccount) -> None:
    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    assert statuses(document)["settings.log_directory_not_in_spotlight"] == "pass"


@pytest.mark.parametrize("how_it_failed", ["missing", "timed_out", "failed"])
def test_a_spotlight_that_cannot_be_asked_is_unverified_with_a_way_to_look_by_hand(
    healthy_account: EvalAccount, how_it_failed: str
) -> None:
    runner = healthy_runner()
    command = spotlight_command(healthy_account.log_directory)
    if how_it_failed == "missing":
        runner.answer_not_found(command)
    elif how_it_failed == "timed_out":
        runner.answer_timed_out(command)
    else:
        runner.answer(command, exit_code=1, standard_error="mdfind: query failed")

    exit_code, document = doctor_json(runner)

    # Not knowing is neither a pass nor a failure.
    assert exit_code == exit_codes.SUCCESS
    assert statuses(document)["settings.log_directory_not_in_spotlight"] == "unverified"
    assert "search for a word" in " ".join(check_next_step(document, "settings.log_directory_not_in_spotlight").split())


def test_a_log_directory_that_does_not_exist_is_not_asked_about_in_spotlight(healthy_account: EvalAccount) -> None:
    healthy_account.log_directory.rmdir()
    runner = healthy_runner()

    exit_code, document = doctor_json(runner)

    assert statuses(document)["settings.log_directory_not_in_spotlight"] == "pass"
    for command in runner.calls:
        assert command.arguments[0] != "/usr/bin/mdfind"


def test_the_spotlight_question_is_a_read_only_query_of_the_log_directory_alone(
    healthy_account: EvalAccount,
) -> None:
    runner = healthy_runner()

    run_goodall(["doctor"], runner)

    spotlight_commands = [command for command in runner.calls if command.arguments[0] == "/usr/bin/mdfind"]
    assert [command.arguments for command in spotlight_commands] == [spotlight_command(healthy_account.log_directory)]


def test_the_spotlight_question_never_asks_about_file_names_which_mdfind_answers_without_the_index(
    healthy_account: EvalAccount,
) -> None:
    runner = healthy_runner()

    run_goodall(["doctor"], runner)

    for command in runner.calls:
        if command.arguments[0] == "/usr/bin/mdfind":
            assert "kMDItemFSName" not in command.arguments[-1]


def test_unreachable_log_directory_is_a_warning_with_a_next_step_and_exits_0(healthy_account: EvalAccount) -> None:
    # An unplugged drive: goodall is not recording, but nothing is broken.
    healthy_account.settings_file.write_text(
        healthy_account.settings_text().replace(str(healthy_account.log_directory), "/Volumes/NotPluggedIn/goodall")
    )

    exit_code, standard_output, _ = run_goodall(["doctor"])

    assert exit_code == exit_codes.SUCCESS
    assert "  warn        The log directory can be written to\n              Not recording:" in standard_output
    assert "        Next: If the log directory is on an external drive, connect it." in standard_output
    assert standard_output.endswith("36 passed, 1 warned, 0 failed, 0 skipped, 1 unverified\n")

    json_exit_code, document = doctor_json()
    assert json_exit_code == exit_code
    assert statuses(document)["settings.log_directory_reachable"] == "warn"


def test_broken_eval_config_skips_the_two_cross_checks(healthy_account: EvalAccount) -> None:
    healthy_account.eval_config_file.write_text(VALID_EVAL_CONFIG_TEXT.replace('name = "goodall-pilot"\n', ""))

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert statuses(document)["settings.eval_config_valid"] == "fail"
    assert statuses(document)["settings.contributor_in_roster"] == "skip"
    assert statuses(document)["settings.main_workstream_known"] == "skip"


def test_contributor_and_main_workstream_are_reported_as_separate_checks(healthy_account: EvalAccount) -> None:
    healthy_account.eval_config_file.write_text(
        VALID_EVAL_CONFIG_TEXT.replace('id = "ada-lovelace"', 'id = "grace-hopper"')
    )
    healthy_account.settings_file.write_text(healthy_account.settings_text(main_workstream="sales"))

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert document["summary"] == {"passed": 35, "warned": 0, "failed": 2, "skipped": 0, "unverified": 1}
    checks = document["checks"]
    assert isinstance(checks, list)
    assert [failure["kind"] for failure in checks[6]["failures"]] == ["contributor_not_in_roster"]
    assert [failure["kind"] for failure in checks[7]["failures"]] == ["main_workstream_unknown"]


@pytest.mark.parametrize(
    "break_setup",
    [
        "remove local settings",
        "break local settings",
        "remove record repo",
        "unplug log directory",
        "break eval config",
        "unknown contributor",
        "paste a key into the env file",
        "let other accounts read the env file",
        "put a secret in the shared env file",
        "remove the shared env file",
        "set a variable in both env files",
        "refer to an item that does not exist",
        "remove Claude Code's settings",
        "leave a hook out",
        "name goodall without its path in the hooks",
        "include ActivityWatch without recording its port",
    ],
)
def test_every_failure_and_warning_has_a_next_step_and_exit_codes_agree(
    healthy_account: EvalAccount, break_setup: str
) -> None:
    if break_setup == "remove local settings":
        healthy_account.settings_file.unlink()
    elif break_setup == "break local settings":
        healthy_account.settings_file.write_text("schema_version = = 1\n")
    elif break_setup == "remove record repo":
        shutil.rmtree(healthy_account.record_repo)
    elif break_setup == "unplug log directory":
        healthy_account.log_directory.rmdir()
    elif break_setup == "break eval config":
        healthy_account.eval_config_file.write_text("schema_version = 1\n")
    elif break_setup == "paste a key into the env file":
        healthy_account.env_file.write_text("ANTHROPIC_API_KEY=sk-ant-api03-not-a-reference\nnot a line\n")
    elif break_setup == "let other accounts read the env file":
        healthy_account.env_file.chmod(0o644)
    elif break_setup == "put a secret in the shared env file":
        healthy_account.shared_env_file.write_text(
            "GITHUB_TOKEN=abc\nID=op://Eval/item/field\nX=AKIA0123456789ABCDEFGH\n"
        )
    elif break_setup == "remove the shared env file":
        healthy_account.shared_env_file.unlink()
    elif break_setup == "set a variable in both env files":
        healthy_account.shared_env_file.write_text("DEFAULT_MODEL=opus\n")
        healthy_account.env_file.write_text("DEFAULT_MODEL=op://Eval/item/field\n")
    elif break_setup == "refer to an item that does not exist":
        healthy_account.env_file.write_text("ANTHROPIC_API_KEY=op://Eval/nothing-here/credential\n")
    elif break_setup == "remove Claude Code's settings":
        healthy_account.claude_settings_file.unlink()
    elif break_setup == "leave a hook out":
        settings = claude_code_settings()
        hooks = settings["hooks"]
        assert isinstance(hooks, dict)
        del hooks["SessionStart"]
        healthy_account.write_claude_settings(settings)
    elif break_setup == "name goodall without its path in the hooks":
        healthy_account.write_claude_settings(claude_code_settings(goodall_program="goodall"))
    elif break_setup == "include ActivityWatch without recording its port":
        healthy_account.eval_config_file.write_text(EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT)
    else:
        healthy_account.eval_config_file.write_text(VALID_EVAL_CONFIG_TEXT.replace("ada-lovelace", "grace-hopper"))

    text_exit_code, standard_output, _ = run_goodall(["doctor"])
    json_exit_code, document = doctor_json()

    assert text_exit_code == json_exit_code
    checks = document["checks"]
    assert isinstance(checks, list)
    for check in checks:
        if check["status"] in ["fail", "warn", "unverified"]:
            assert check["next_step"], f"{check['id']} has no next step"
            assert check["failures"] != []
            # The text report shows the start of the same next step.
            assert "Next: " + check["next_step"].split(" ")[0] in standard_output
        else:
            assert check["next_step"] is None
        if check["status"] == "skip":
            assert check["waiting_for_check_id"] in ALL_CHECK_IDS
        else:
            assert check["waiting_for_check_id"] is None


def snapshot_of_every_file(folder: Path) -> dict[Path, tuple[int, int, bytes | None]]:
    """Record every file and folder under `folder`: its permissions, modification time and contents.

    Comparing two snapshots shows whether anything was created, deleted,
    changed or even touched in between.
    """
    snapshot: dict[Path, tuple[int, int, bytes | None]] = {}
    for path in sorted(folder.rglob("*")):
        path_status = path.stat()
        contents = path.read_bytes() if path.is_file() else None
        snapshot[path] = (path_status.st_mode, path_status.st_mtime_ns, contents)
    return snapshot


def test_doctor_changes_nothing_on_a_healthy_setup(healthy_account: EvalAccount, tmp_path: Path) -> None:
    before = snapshot_of_every_file(tmp_path)

    run_goodall(["doctor"])
    run_goodall(["doctor", "--json"])

    assert snapshot_of_every_file(tmp_path) == before


def test_doctor_changes_nothing_on_a_broken_setup(healthy_account: EvalAccount, tmp_path: Path) -> None:
    # Every kind of problem at once: a missing log directory (goodall must
    # not create it), a contributor missing from the roster, and a main
    # workstream the eval does not have (goodall must not "fix" either file).
    healthy_account.log_directory.rmdir()
    healthy_account.eval_config_file.write_text(VALID_EVAL_CONFIG_TEXT.replace("ada-lovelace", "grace-hopper"))
    healthy_account.settings_file.write_text(healthy_account.settings_text(main_workstream="sales"))
    # And both env files broken, with an env file other accounts can read
    # (goodall must not chmod it).
    healthy_account.env_file.write_text(f"ANTHROPIC_API_KEY={PASTED_KEY}\n")
    healthy_account.env_file.chmod(0o644)
    healthy_account.shared_env_file.write_text("GITHUB_TOKEN=abc\n")
    before = snapshot_of_every_file(tmp_path)

    exit_code, _, _ = run_goodall(["doctor"])
    run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    assert snapshot_of_every_file(tmp_path) == before
    assert not healthy_account.log_directory.exists()


def test_doctor_changes_nothing_when_local_settings_are_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))
    monkeypatch.chdir(tmp_path)
    before = snapshot_of_every_file(tmp_path)

    run_goodall(["doctor"])
    run_goodall(["doctor", "--json"])

    assert snapshot_of_every_file(tmp_path) == before


def check_document(document: dict[str, object], check_id: str) -> dict[str, object]:
    """The one check with this id from a `goodall doctor --json` document."""
    checks = document["checks"]
    assert isinstance(checks, list)
    for check in checks:
        if check["id"] == check_id:
            assert isinstance(check, dict)
            return check
    raise AssertionError(f"No check {check_id} in the document.")


def test_missing_git_is_one_failure_and_the_record_repo_check_waits_for_it(healthy_account: EvalAccount) -> None:
    runner = healthy_runner()
    runner.installed_programs.remove("git")

    exit_code, standard_output, _ = run_goodall(["doctor", "--json"], runner)

    assert exit_code == exit_codes.ERROR
    document = json.loads(standard_output)
    assert document["summary"] == {"passed": 34, "warned": 0, "failed": 1, "skipped": 2, "unverified": 1}
    git_check = check_document(document, "tools.git_installed")
    assert git_check["status"] == "fail"
    assert isinstance(git_check["next_step"], str)
    assert "xcode-select --install" in git_check["next_step"]
    assert check_document(document, "record_repo.is_git_repository")["waiting_for_check_id"] == "tools.git_installed"


def test_missing_op_fails_the_secrets_manager_check_naming_1password(healthy_account: EvalAccount) -> None:
    runner = healthy_runner()
    runner.installed_programs.remove("op")

    exit_code, standard_output, _ = run_goodall(["doctor", "--json"], runner)

    assert exit_code == exit_codes.ERROR
    document = json.loads(standard_output)
    assert document["summary"] == {"passed": 34, "warned": 0, "failed": 1, "skipped": 3, "unverified": 0}
    secrets_manager_check = check_document(document, "tools.secrets_manager_installed")
    assert secrets_manager_check["status"] == "fail"
    assert isinstance(secrets_manager_check["detail"], str)
    assert "op, 1Password's command-line tool," in secrets_manager_check["detail"]
    assert isinstance(secrets_manager_check["next_step"], str)
    assert "https://developer.1password.com/docs/cli/get-started/" in secrets_manager_check["next_step"]


@pytest.mark.parametrize(
    ("program", "check_id"),
    [("git", "tools.git_installed"), ("op", "tools.secrets_manager_installed")],
)
def test_every_missing_program_says_in_the_same_words_that_an_administrator_account_installs_it(
    healthy_account: EvalAccount, program: str, check_id: str
) -> None:
    runner = healthy_runner()
    runner.installed_programs.remove(program)

    _, standard_output, _ = run_goodall(["doctor", "--json"], runner)

    next_step = check_document(json.loads(standard_output), check_id)["next_step"]
    assert isinstance(next_step, str)
    assert (
        f"{program} has to be installed from an administrator macOS user account on this Mac, "
        "not from this eval account. That is usually whoever set up this Mac, or the researcher who runs the eval."
    ) in next_step
    assert "Then run goodall doctor again in this eval account." in next_step


def test_every_program_goodall_requires_gets_the_administrator_sentence() -> None:
    # A program added to program_checks later must not slip past the test above.
    required_programs = [program_checks.GIT, *secrets_manager.SECRETS_MANAGER_PROGRAMS.values()]
    for program in required_programs:
        failure = program_checks.program_missing_failure(program)
        assert program_checks.install_by_administrator(program.name) in failure.what_to_do_next


@pytest.mark.parametrize("env_file_text", [None, "# No secrets in this eval.\n"])
def test_an_eval_with_no_secret_references_passes_doctor_without_op_installed(
    healthy_account: EvalAccount, env_file_text: str | None
) -> None:
    # ADR 0006: a secrets manager is required only when a secret exists.
    if env_file_text is None:
        healthy_account.env_file.unlink()
    else:
        healthy_account.env_file.write_text(env_file_text)
    runner = healthy_runner()
    runner.installed_programs.remove("op")

    exit_code, document = doctor_json(runner)

    assert exit_code == exit_codes.SUCCESS
    secrets_manager_check = check_document(document, "tools.secrets_manager_installed")
    assert secrets_manager_check["status"] == "pass"
    assert secrets_manager_check["note"] == ("This eval uses no secret references, so no secrets manager is needed.")


# The groups of an administrator on macOS: the same as a standard account's,
# plus admin and the groups that come with it.
ADMINISTRATOR_ACCOUNT_GROUPS = "staff everyone localaccounts _appserverusr admin _appserveradm _lpadmin\n"


def test_an_administrator_account_fails_with_why_a_standard_account_is_required(healthy_account: EvalAccount) -> None:
    runner = healthy_runner()
    runner.answer(ACCOUNT_GROUPS_COMMAND, standard_output=ADMINISTRATOR_ACCOUNT_GROUPS)

    exit_code, standard_output, _ = run_goodall(["doctor"], runner)

    assert exit_code == exit_codes.ERROR
    assert "  FAIL        This macOS user account is a standard account, not an\n" in standard_output
    # Joined into one line, so a phrase that wraps still matches.
    report_text = " ".join(standard_output.split())
    assert "is an administrator (it is in the admin group)" in report_text
    # The reason, so a researcher does not wave it away as fussiness.
    assert "which cannot install software for the whole Mac or change its system settings" in report_text
    # It says what the account's rights are, and predicts nothing about what an agent will do or reach.
    assert "safe to hand to an agent" not in report_text
    assert "cannot reach other accounts' files" not in report_text
    assert standard_output.endswith("36 passed, 0 warned, 1 failed, 0 skipped, 1 unverified\n")


def test_an_administrator_account_with_no_setup_is_pointed_at_onboard_to_create_a_standard_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(tmp_path / "no-settings-here"))
    runner = healthy_runner()
    runner.answer(ACCOUNT_GROUPS_COMMAND, standard_output=ADMINISTRATOR_ACCOUNT_GROUPS)

    _, standard_output, _ = run_goodall(["doctor"], runner)

    report_text = " ".join(standard_output.split())
    assert "goodall onboard" in report_text.split("is an administrator")[1]
    assert "Create it for me" in report_text
    assert "create a new standard account for this eval" not in report_text


@pytest.mark.parametrize(
    ("groups", "expected_status"),
    [
        # Linux has no admin group; an account that can become root is in
        # sudo (Debian, Ubuntu) or wheel (Fedora, and root on macOS).
        ("ada adm cdrom sudo dip plugdev\n", "fail"),
        ("ada wheel\n", "fail"),
        ("ada docker users\n", "pass"),
    ],
)
def test_the_account_check_also_recognizes_administrators_on_linux(
    healthy_account: EvalAccount, groups: str, expected_status: str
) -> None:
    runner = healthy_runner()
    runner.answer(ACCOUNT_GROUPS_COMMAND, standard_output=groups)

    _, standard_output, _ = run_goodall(["doctor", "--json"], runner)

    document = json.loads(standard_output)
    assert check_document(document, "eval_account.standard_account")["status"] == expected_status


# Mixed account mode (ADR 0021): the account is one the person also uses for
# other things, so the eval account's rules are advice there, not a requirement.
MIXED_ACCOUNT_MODE_LINE = 'account_mode = "mixed"\n'


def test_in_mixed_account_mode_an_administrator_account_is_a_warning_that_recommends_an_eval_account(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.settings_file.write_text(healthy_account.settings_text() + MIXED_ACCOUNT_MODE_LINE)
    runner = healthy_runner()
    runner.answer(ACCOUNT_GROUPS_COMMAND, standard_output=ADMINISTRATOR_ACCOUNT_GROUPS)

    exit_code, standard_output, _ = run_goodall(["doctor"], runner)

    assert exit_code == exit_codes.SUCCESS
    assert "  warn        This macOS user account is a standard account, not an\n" in standard_output
    report_text = " ".join(standard_output.split())
    assert "is an administrator (it is in the admin group)" in report_text
    assert "mixed account mode" in report_text
    assert "An eval account is the recommended setup" in report_text
    assert standard_output.endswith("36 passed, 1 warned, 0 failed, 0 skipped, 1 unverified\n")


def test_in_mixed_account_mode_a_standard_account_passes(healthy_account: EvalAccount) -> None:
    healthy_account.settings_file.write_text(healthy_account.settings_text() + MIXED_ACCOUNT_MODE_LINE)

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    assert statuses(document)["eval_account.standard_account"] == "pass"


def test_in_mixed_account_mode_an_account_check_that_cannot_tell_is_a_warning_too(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.settings_file.write_text(healthy_account.settings_text() + MIXED_ACCOUNT_MODE_LINE)
    runner = healthy_runner()
    runner.answer(ACCOUNT_GROUPS_COMMAND, exit_code=1, standard_error="id: cannot find name\n")

    exit_code, document = doctor_json(runner)

    assert exit_code == exit_codes.SUCCESS
    assert statuses(document)["eval_account.standard_account"] == "warn"


def test_an_administrator_account_still_fails_when_local_settings_cannot_say_the_mode(
    healthy_account: EvalAccount,
) -> None:
    # Dedicated account mode is the safe assumption, as it is for the prompt gate.
    healthy_account.settings_file.write_text(healthy_account.settings_text() + 'account_mode = "mixd"\n')
    runner = healthy_runner()
    runner.answer(ACCOUNT_GROUPS_COMMAND, standard_output=ADMINISTRATOR_ACCOUNT_GROUPS)

    _, document = doctor_json(runner)

    assert statuses(document)["eval_account.standard_account"] == "fail"


def test_a_record_repo_folder_that_is_not_a_git_repository_fails(healthy_account: EvalAccount) -> None:
    # Real git, asked about a real folder that holds the eval config but
    # was never made a repository (copied instead of cloned, say).
    shutil.rmtree(healthy_account.record_repo / ".git")

    exit_code, standard_output, _ = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    document = json.loads(standard_output)
    assert document["summary"] == {"passed": 35, "warned": 0, "failed": 1, "skipped": 1, "unverified": 1}
    git_repository_check = check_document(document, "record_repo.is_git_repository")
    assert git_repository_check["status"] == "fail"
    assert isinstance(git_repository_check["detail"], str)
    assert "~/evals/goodall-pilot-records is not a git repository" in git_repository_check["detail"]
    # git's own words, so an unusual cause (such as a folder owned by
    # another account) is not hidden behind goodall's summary.
    assert "not a git repository" in git_repository_check["detail"].split("git said: ")[1]
    assert isinstance(git_repository_check["next_step"], str)
    assert "git clone" in git_repository_check["next_step"]


def test_a_record_repo_folder_inside_another_repository_fails(healthy_account: EvalAccount) -> None:
    # The home folder is a repository (some people keep theirs in git), and
    # the record repo folder is only a folder inside it. Records committed
    # there would go to the wrong repository.
    shutil.rmtree(healthy_account.record_repo / ".git")
    subprocess.run(["git", "init", "--quiet", str(healthy_account.home_folder)], check=True, capture_output=True)

    exit_code, standard_output, _ = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    git_repository_check = check_document(json.loads(standard_output), "record_repo.is_git_repository")
    assert git_repository_check["status"] == "fail"
    assert isinstance(git_repository_check["detail"], str)
    assert "is inside the git repository" in git_repository_check["detail"]
    assert healthy_account.home_folder.name in git_repository_check["detail"]


def test_a_record_repo_check_whose_git_never_finishes_says_so(healthy_account: EvalAccount) -> None:
    runner = healthy_runner()
    # git is scripted here rather than real, so it can be made to hang.
    runner.real_programs.remove("git")
    runner.answer_timed_out(["git", "rev-parse", "--show-toplevel"])

    _, standard_output, _ = run_goodall(["doctor", "--json"], runner)

    git_repository_check = check_document(json.loads(standard_output), "record_repo.is_git_repository")
    assert git_repository_check["status"] == "fail"
    assert isinstance(git_repository_check["detail"], str)
    assert "could not ask git" in git_repository_check["detail"]
    assert "`git rev-parse --show-toplevel` timed out after 10 seconds" in git_repository_check["detail"]


def test_a_command_the_fake_runner_was_not_told_about_fails_the_test_and_names_it(
    healthy_account: EvalAccount,
) -> None:
    # Every program is installed, but the account check's command was
    # never scripted: the test must fail loudly rather than run it.
    runner = FakeRunner(installed_programs=["git", "op"])
    runner.answer_with("/usr/bin/mdfind", lambda command: ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0))

    with pytest.raises(AssertionError, match="`/usr/bin/id -Gn`"):
        run_goodall(["doctor"], runner)


def test_an_account_check_that_never_finishes_is_reported_as_timed_out_and_doctor_still_completes(
    healthy_account: EvalAccount,
) -> None:
    runner = healthy_runner()
    runner.answer_timed_out(ACCOUNT_GROUPS_COMMAND)

    exit_code, standard_output, _ = run_goodall(["doctor", "--json"], runner)

    assert exit_code == exit_codes.ERROR
    document = json.loads(standard_output)
    # Not being able to ask is a failure, never a pass: an unanswered
    # question must not read as "standard account".
    account_check = check_document(document, "eval_account.standard_account")
    assert account_check["status"] == "fail"
    assert isinstance(account_check["detail"], str)
    assert "`/usr/bin/id -Gn` timed out after 10 seconds" in account_check["detail"]
    # Every other check still ran.
    assert document["summary"] == {"passed": 36, "warned": 0, "failed": 1, "skipped": 0, "unverified": 1}


# A recognisable fake key. If any part of it shows up in goodall's output,
# a real pasted key would have too.
PASTED_KEY = "sk-ant-api03-RECOGNISABLEFAKEVALUE-0123456789abcdef"


def test_a_raw_key_pasted_into_the_env_file_fails_names_the_line_and_is_never_shown(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.env_file.write_text(VALID_ENV_FILE_TEXT + f'ANTHROPIC_API_KEY_GTM="{PASTED_KEY}"\n')

    exit_code, standard_output, standard_error = run_goodall(["doctor"])
    json_exit_code, json_output, json_error = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    assert json_exit_code == exit_codes.ERROR
    for printed in [standard_output, standard_error, json_output, json_error]:
        assert "RECOGNISABLEFAKEVALUE" not in printed
    assert "  FAIL        The env file holds only secret references\n" in standard_output
    report_text = " ".join(standard_output.split())
    assert "ANTHROPIC_API_KEY_GTM, on line 6 of" in report_text
    assert "paste the secret reference" in report_text
    assert "change the key" in report_text
    assert failure_kinds(json.loads(json_output), "secrets.env_file_holds_only_references") == [
        "env_file_value_not_a_reference"
    ]


# A synthetic base64 token. Base64 is letters and digits, so a pasted token
# reads as a variable name, and its = padding as the = after the name.
PASTED_BASE64_TOKEN = "SYNTHETICsyntheticSYNTHETIC0123456789x9"


@pytest.mark.parametrize("padding", ["=", "=="])
def test_a_pasted_base64_token_is_never_shown_and_neither_env_file_passes_it(
    healthy_account: EvalAccount, padding: str
) -> None:
    pasted_line = f"{PASTED_BASE64_TOKEN}{padding}\n"
    healthy_account.env_file.write_text(VALID_ENV_FILE_TEXT + pasted_line)
    healthy_account.shared_env_file.write_text(VALID_SHARED_ENV_FILE_TEXT + pasted_line)

    exit_code, standard_output, standard_error = run_goodall(["doctor"])
    _, json_output, json_error = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    for printed in [standard_output, standard_error, json_output, json_error]:
        assert "SYNTHETICsynthetic" not in printed
    document = json.loads(json_output)
    assert statuses(document)["secrets.env_file_holds_only_references"] == "fail"
    assert statuses(document)["secrets.shared_env_file_holds_no_secrets"] != "pass"
    env_file_check = check_document(document, "secrets.env_file_holds_only_references")
    assert isinstance(env_file_check["detail"], str)
    assert "line 6" in " ".join(env_file_check["detail"].split()).lower()


def failure_kinds(document: dict[str, object], check_id: str) -> list[str]:
    """The kind of each failure of one check in a `goodall doctor --json` document."""
    failures = check_document(document, check_id)["failures"]
    assert isinstance(failures, list)
    kinds = []
    for failure in failures:
        kinds.append(failure["kind"])
    return kinds


def test_a_missing_env_file_passes_with_a_note_because_an_eval_may_use_no_secrets(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.env_file.unlink()

    exit_code, standard_output, _ = run_goodall(["doctor"])
    json_exit_code, json_output, _ = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.SUCCESS
    assert json_exit_code == exit_codes.SUCCESS
    report_text = " ".join(standard_output.split())
    assert "pass The env file holds only secret references There is no env file at " in report_text
    assert "That is fine if this eval uses no secrets." in report_text
    env_file_check = check_document(json.loads(json_output), "secrets.env_file_holds_only_references")
    assert env_file_check["status"] == "pass"
    assert isinstance(env_file_check["note"], str)
    assert str(healthy_account.env_file) in env_file_check["note"]


def test_a_line_in_the_env_file_that_is_not_name_equals_value_is_reported_with_its_line_number(
    healthy_account: EvalAccount,
) -> None:
    # A key pasted on a line of its own, with no name: still never shown.
    healthy_account.env_file.write_text(VALID_ENV_FILE_TEXT + f"{PASTED_KEY}\n")

    exit_code, standard_output, standard_error = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    assert "RECOGNISABLEFAKEVALUE" not in standard_output + standard_error
    document = json.loads(standard_output)
    assert failure_kinds(document, "secrets.env_file_holds_only_references") == ["env_file_line_unreadable"]
    detail = check_document(document, "secrets.env_file_holds_only_references")["detail"]
    assert isinstance(detail, str)
    assert detail.startswith("Line 6 of the env file at ")
    assert "is not in the form NAME=value" in detail


def empty_value_report(account: EvalAccount, file_name: str) -> str:
    """Append a line with an empty value (a synthetic token name) to a file; return the doctor report, flattened."""
    env_file = getattr(account, file_name)
    env_file.write_text(env_file.read_text() + "SYNTHETICsyntheticSYNTHETIC0123456789x9=\n")
    exit_code, standard_output, standard_error = run_goodall(["doctor", "--json"])
    assert exit_code == exit_codes.ERROR
    assert "SYNTHETICsynthetic" not in standard_output + standard_error
    return " ".join(standard_output.replace("\\n", " ").split())


def test_an_empty_value_in_the_env_file_says_to_give_a_secret_reference_or_delete_the_line(
    healthy_account: EvalAccount,
) -> None:
    report = empty_value_report(healthy_account, "env_file")

    assert "give the variable a secret reference, or delete the line" in report
    assert "placeholder" not in report
    assert "short word" not in report


def test_an_empty_value_in_the_shared_env_file_says_any_short_word_will_do_for_a_placeholder(
    healthy_account: EvalAccount,
) -> None:
    report = empty_value_report(healthy_account, "shared_env_file")

    assert "give the variable a value" in report
    assert "if it is only a placeholder, any short word will do, such as foo" in report


def test_an_unreadable_env_file_fails_saying_why(healthy_account: EvalAccount) -> None:
    healthy_account.env_file.unlink()
    healthy_account.env_file.mkdir()

    exit_code, standard_output, _ = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    document = json.loads(standard_output)
    assert failure_kinds(document, "secrets.env_file_holds_only_references") == ["env_file_unreadable"]


# Any permission for the group or for everyone else counts: read, write or
# run. 0o644 is what a new file on macOS usually gets.
@pytest.mark.parametrize("permissions", [0o644, 0o640, 0o604, 0o620, 0o602, 0o610, 0o601, 0o700])
def test_an_env_file_other_accounts_can_reach_fails_with_the_one_command_that_fixes_it(
    healthy_account: EvalAccount, permissions: int
) -> None:
    healthy_account.env_file.chmod(permissions)

    exit_code, standard_output, _ = run_goodall(["doctor"])
    json_exit_code, document = doctor_json()

    if permissions == 0o700:
        # Only the owner's own bits are set, so no other account can reach it.
        assert exit_code == json_exit_code == exit_codes.SUCCESS
        assert check_document(document, "secrets.env_file_private")["status"] == "pass"
        return
    assert exit_code == json_exit_code == exit_codes.ERROR
    assert "  FAIL        Only this macOS user account can read the env file\n" in standard_output
    private_check = check_document(document, "secrets.env_file_private")
    assert private_check["status"] == "fail"
    assert failure_kinds(document, "secrets.env_file_private") == ["env_file_readable_by_others"]
    assert private_check["next_step"] == (
        f"Run chmod 600 {healthy_account.env_file} in Terminal, then run goodall doctor again."
    )
    # The one sentence on why is in what the report shows, not only in --json.
    report_text = " ".join(standard_output.split())
    assert "it names the vaults and items this eval's secrets are kept in" in report_text


def test_the_command_to_fix_the_env_file_s_permissions_quotes_a_path_with_a_space(
    healthy_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    spaced_config_directory = healthy_account.home_folder / "goodall config"
    healthy_account.config_directory.rename(spaced_config_directory)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(spaced_config_directory))
    (spaced_config_directory / ".env").chmod(0o644)

    _, document = doctor_json()

    # One complete command a person can paste: the path is quoted, so the
    # space does not split it in two.
    assert check_document(document, "secrets.env_file_private")["next_step"] == (
        f"Run chmod 600 '{spaced_config_directory / '.env'}' in Terminal, then run goodall doctor again."
    )


def test_the_permissions_check_passes_when_there_is_no_env_file(healthy_account: EvalAccount) -> None:
    healthy_account.env_file.unlink()

    _, standard_output, _ = run_goodall(["doctor", "--json"])

    assert check_document(json.loads(standard_output), "secrets.env_file_private")["status"] == "pass"


def test_a_secret_looking_name_in_the_shared_env_file_fails_saying_to_move_it_to_the_env_file(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.shared_env_file.write_text(
        VALID_SHARED_ENV_FILE_TEXT + f"OPENAI_API_KEY={PASTED_KEY}\ngithub_token=abc\nNOT_A_SECRET_KEYBOARD=uk\n"
    )

    exit_code, standard_output, standard_error = run_goodall(["doctor"])
    _, json_output, _ = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    for printed in [standard_output, standard_error, json_output]:
        assert "RECOGNISABLEFAKEVALUE" not in printed
    assert "  FAIL        The shared env file holds no secrets\n" in standard_output
    document = json.loads(json_output)
    # The key is reported for its format, the most certain reason; the
    # other variable for its name.
    assert failure_kinds(document, "secrets.shared_env_file_holds_no_secrets") == [
        "shared_env_file_value_is_a_key",
        "shared_env_file_secret_name",
    ]
    shared_check = check_document(document, "secrets.shared_env_file_holds_no_secrets")
    assert isinstance(shared_check["detail"], str)
    assert "OPENAI_API_KEY, on line 6" in shared_check["detail"]
    assert "github_token, on line 7" in shared_check["detail"]
    assert "NOT_A_SECRET_KEYBOARD" not in shared_check["detail"]
    assert isinstance(shared_check["next_step"], str)
    assert "move this to the env file as a reference" in shared_check["next_step"]


def test_a_missing_shared_env_file_is_a_warning_with_a_next_step(healthy_account: EvalAccount) -> None:
    healthy_account.shared_env_file.unlink()

    exit_code, standard_output, _ = run_goodall(["doctor"])

    assert exit_code == exit_codes.SUCCESS
    assert "  warn        The shared env file holds no secrets\n" in standard_output
    report_text = " ".join(standard_output.split())
    assert f"There is no shared env file at {healthy_account.shared_env_file}." in report_text
    # The record repo has no remote (ADR 0023), so pulling cannot bring the
    # file in: the next step is to add it there.
    assert "git pull" not in report_text
    assert f"Next: Add a {healthy_account.shared_env_file.name} file to the record repo" in report_text


def test_a_missing_shared_env_file_passes_when_the_eval_uses_no_secrets(healthy_account: EvalAccount) -> None:
    # An eval with no env file uses no secrets, so nothing needs the shared
    # env file either (goodall-1j8).
    healthy_account.env_file.unlink()
    healthy_account.shared_env_file.unlink()

    exit_code, standard_output, _ = run_goodall(["doctor"])

    assert exit_code == exit_codes.SUCCESS
    assert "  pass        The shared env file holds no secrets\n" in standard_output
    assert "  warn        The shared env file holds no secrets" not in standard_output


def test_a_secret_reference_inside_a_shared_env_file_value_fails_like_one_on_its_own(
    healthy_account: EvalAccount,
) -> None:
    # The same rule as the eval config's: a reference anywhere in a value counts.
    healthy_account.shared_env_file.write_text(
        VALID_SHARED_ENV_FILE_TEXT + 'OTEL_EXPORTER_OTLP_HEADERS="Authorization=op://RECOGNISABLEVAULT/otel/x"\n'
    )

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert failure_kinds(document, "secrets.shared_env_file_holds_no_secrets") == ["shared_env_file_secret_reference"]


def test_a_secret_reference_in_the_shared_env_file_fails_because_it_would_not_be_resolved(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.shared_env_file.write_text(
        VALID_SHARED_ENV_FILE_TEXT + 'OTEL_EXPORTER_OTLP_HEADERS="op://RECOGNISABLEVAULT/otel/credential"\n'
    )

    exit_code, standard_output, standard_error = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    assert "RECOGNISABLEVAULT" not in standard_output + standard_error
    document = json.loads(standard_output)
    assert failure_kinds(document, "secrets.shared_env_file_holds_no_secrets") == ["shared_env_file_secret_reference"]
    next_step = check_document(document, "secrets.shared_env_file_holds_no_secrets")["next_step"]
    assert isinstance(next_step, str)
    assert "move this to the env file as a reference" in next_step


# Synthetic values in each recognized key format (goodall.core.quoting.KEY_FORMATS),
# with the issuer the failure names. Each is built from two pieces, so a
# secret scanner reading this file does not mistake it for a leaked key.
KEYS_IN_RECOGNISED_FORMATS = {
    "Anthropic": "sk-" + "ant-api03-SYNTHETICsyntheticSYNTHETIC",
    "OpenAI project": "sk-" + "proj-SYNTHETICsyntheticSYNTHETIC0123",
    "OpenAI": "sk-" + "SYNTHETICsyntheticSYNTHETICsynthetic0123",
    "GitHub classic": "ghp_" + "SYNTHETICsyntheticSYNTHETICsynthetic",
    "GitHub OAuth": "gho_" + "SYNTHETICsyntheticSYNTHETICsynthetic",
    "GitHub user-to-server": "ghu_" + "SYNTHETICsyntheticSYNTHETICsynthetic",
    "GitHub server-to-server": "ghs_" + "SYNTHETICsyntheticSYNTHETICsynthetic",
    "GitHub refresh": "ghr_" + "SYNTHETICsyntheticSYNTHETICsynthetic",
    "GitHub fine-grained": "github_pat_" + "SYNTHETICsynthetic_SYNTHETICsynthetic",
    "AWS access key id": "AKIA" + "SYNTHETIC0000000",
    "AWS temporary access key id": "ASIA" + "SYNTHETIC0000000",
    "Slack bot": "xoxb-" + "0000000000-SYNTHETICsynthetic",
    "Slack user": "xoxp-" + "0000000000-SYNTHETICsynthetic",
    "Slack app": "xoxa-" + "0000000000-SYNTHETICsynthetic",
    "Google": "AIza" + "SyntheticSYNTHETICsyntheticSYNTHETI",
    "1Password service account": "ops_" + "SYNTHETICsynthetic" * 3,
    "PEM private key": "-----BEGIN " + "PRIVATE KEY-----SYNTHETIC",
    "PEM RSA private key": "-----BEGIN " + "RSA PRIVATE KEY-----SYNTHETIC",
    "JSON Web Token": "eyJ" + "SYNTHETICsynthetic.eyJSYNTHETICsynthetic.SYNTHETICsynthetic",
}


@pytest.mark.parametrize("key_format", list(KEYS_IN_RECOGNISED_FORMATS))
def test_a_value_in_a_recognized_key_format_in_the_shared_env_file_fails_without_showing_it(
    healthy_account: EvalAccount, key_format: str
) -> None:
    key = KEYS_IN_RECOGNISED_FORMATS[key_format]
    # Quoted, because a PEM header holds spaces. The name says nothing about
    # a secret, so only the value's format can catch it.
    healthy_account.shared_env_file.write_text(VALID_SHARED_ENV_FILE_TEXT + f'DEPLOY_SETTING="{key}"\n')

    exit_code, standard_output, standard_error = run_goodall(["doctor"])
    json_exit_code, json_output, json_error = run_goodall(["doctor", "--json"])

    assert exit_code == json_exit_code == exit_codes.ERROR
    for printed in [standard_output, standard_error, json_output, json_error]:
        assert "SYNTHETIC" not in printed
    assert "  FAIL        The shared env file holds no secrets\n" in standard_output
    document = json.loads(json_output)
    assert failure_kinds(document, "secrets.shared_env_file_holds_no_secrets") == ["shared_env_file_value_is_a_key"]
    shared_check = check_document(document, "secrets.shared_env_file_holds_no_secrets")
    assert isinstance(shared_check["detail"], str)
    assert "The value of DEPLOY_SETTING, on line 6 of the shared env file" in shared_check["detail"]
    next_step = shared_check["next_step"]
    assert isinstance(next_step, str)
    assert "Delete line 6 of" in next_step
    assert "If the shared env file was ever committed or pushed, treat the key as exposed" in next_step
    assert "A secret belongs in 1Password, with a secret reference to it in the env file at" in next_step


def test_a_key_under_a_name_that_could_be_a_secret_is_reported_by_its_line_alone(
    healthy_account: EvalAccount,
) -> None:
    key = KEYS_IN_RECOGNISED_FORMATS["GitHub classic"]
    healthy_account.shared_env_file.write_text(VALID_SHARED_ENV_FILE_TEXT + f"{PASTED_BASE64_TOKEN}={key}\n")

    exit_code, standard_output, _ = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    assert "SYNTHETIC" not in standard_output
    document = json.loads(standard_output)
    assert failure_kinds(document, "secrets.shared_env_file_holds_no_secrets") == ["shared_env_file_value_is_a_key"]
    detail = check_document(document, "secrets.shared_env_file_holds_no_secrets")["detail"]
    assert isinstance(detail, str)
    assert "the variable whose name goodall does not show, on line 6" in detail


def test_a_key_pasted_as_a_name_in_the_shared_env_file_fails_by_its_line_number(healthy_account: EvalAccount) -> None:
    # A key with no dash in its format reads as a variable name.
    key = KEYS_IN_RECOGNISED_FORMATS["AWS access key id"]
    healthy_account.shared_env_file.write_text(VALID_SHARED_ENV_FILE_TEXT + f"{key}=x\n")

    exit_code, standard_output, _ = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    assert "SYNTHETIC" not in standard_output
    document = json.loads(standard_output)
    assert failure_kinds(document, "secrets.shared_env_file_holds_no_secrets") == ["shared_env_file_name_is_a_key"]
    detail = check_document(document, "secrets.shared_env_file_holds_no_secrets")["detail"]
    assert isinstance(detail, str)
    assert detail.startswith("Line 6 of the shared env file at ")


@pytest.mark.parametrize(
    "value",
    [
        # A UUID, a 40-character git commit id and a short word: long
        # identifiers and ordinary settings, not keys.
        "123e4567-e89b-12d3-a456-426614174000",
        "9fceb02d0ae598e95dc970b74767f19372d61af8",
        "otlp",
    ],
)
def test_identifiers_and_ordinary_words_in_the_shared_env_file_do_not_fail(
    healthy_account: EvalAccount, value: str
) -> None:
    healthy_account.shared_env_file.write_text(VALID_SHARED_ENV_FILE_TEXT + f"SOME_SETTING={value}\n")

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    assert check_document(document, "secrets.shared_env_file_holds_no_secrets")["status"] in ["pass", "warn"]


@pytest.mark.parametrize(
    "line",
    [
        'OTEL_EXPORTER_OTLP_HEADERS="Authorization=Bearer RECOGNISABLEFAKEVALUE0123456789abcdef"',
        "AWS_ID=AKIARECOGNISABLEFAKEVALUE7",
        # A long identifier is shaped like a token too, which is why an
        # anonymous token shape only warns.
        "BUILD_COMMIT=9fceb02d0ae598e95dc970b74767f19372d61af8",
    ],
)
def test_a_value_in_the_shared_env_file_that_looks_like_a_random_token_is_a_warning(
    healthy_account: EvalAccount, line: str
) -> None:
    healthy_account.shared_env_file.write_text(VALID_SHARED_ENV_FILE_TEXT + line + "\n")

    exit_code, standard_output, standard_error = run_goodall(["doctor", "--json"])

    # Only a guess, so it warns rather than blocking: no list of safe
    # variables exists to tell a token from a long identifier.
    assert exit_code == exit_codes.SUCCESS
    assert "RECOGNISABLEFAKEVALUE" not in standard_output + standard_error
    document = json.loads(standard_output)
    assert check_document(document, "secrets.shared_env_file_holds_no_secrets")["status"] == "warn"
    assert failure_kinds(document, "secrets.shared_env_file_holds_no_secrets") == ["shared_env_file_value_looks_secret"]


@pytest.mark.parametrize(
    "line",
    [
        "OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318",
        "OTEL_RESOURCE_ATTRIBUTES=service.name=goodall-pilot,deployment.environment=eval-2026",
        "COLLECTOR_HOST=otel-collector-01.internal.example.com",
        'GREETING="a sentence with ordinary words in it"',
    ],
)
def test_ordinary_values_in_the_shared_env_file_pass(healthy_account: EvalAccount, line: str) -> None:
    healthy_account.shared_env_file.write_text(VALID_SHARED_ENV_FILE_TEXT + line + "\n")

    _, standard_output, _ = run_goodall(["doctor", "--json"])

    document = json.loads(standard_output)
    assert check_document(document, "secrets.shared_env_file_holds_no_secrets")["status"] == "pass"


def test_a_variable_in_both_env_files_fails_naming_it(healthy_account: EvalAccount) -> None:
    healthy_account.env_file.write_text(VALID_ENV_FILE_TEXT + 'OTEL_LOGS_EXPORTER="op://Eval/otel/exporter"\n')

    exit_code, standard_output, _ = run_goodall(["doctor", "--json"])

    assert exit_code == exit_codes.ERROR
    document = json.loads(standard_output)
    both_check = check_document(document, "secrets.no_variable_in_both_env_files")
    assert both_check["status"] == "fail"
    assert failure_kinds(document, "secrets.no_variable_in_both_env_files") == ["variable_in_both_env_files"]
    assert isinstance(both_check["detail"], str)
    assert "OTEL_LOGS_EXPORTER is set on line 6 of the env file" in both_check["detail"]
    assert "and on line 3 of the shared env file" in both_check["detail"]


def test_the_check_for_a_variable_in_both_files_waits_for_a_broken_env_file(healthy_account: EvalAccount) -> None:
    healthy_account.env_file.write_text(f"OTEL_LOGS_EXPORTER={PASTED_KEY}\n")

    _, standard_output, _ = run_goodall(["doctor", "--json"])

    both_check = check_document(json.loads(standard_output), "secrets.no_variable_in_both_env_files")
    assert both_check["status"] == "skip"
    assert both_check["waiting_for_check_id"] == "secrets.env_file_holds_only_references"


def test_a_signed_out_secrets_manager_is_one_failure_with_the_sign_in_step(healthy_account: EvalAccount) -> None:
    runner = healthy_runner()
    runner.answer(OP_WHOAMI, exit_code=1, standard_error="[ERROR] account is not signed in\n")

    exit_code, standard_output, _ = run_goodall(["doctor"], runner)

    assert exit_code == exit_codes.ERROR
    assert "  FAIL        The secrets manager is signed in\n" in standard_output
    report_text = " ".join(standard_output.split())
    assert "1Password is not signed in for this macOS user account: `op whoami` exited with code 1." in report_text
    assert "Next: Open the 1Password app and unlock it." in report_text
    assert "op signin" in report_text
    # What op printed was discarded unread, so it cannot be repeated.
    assert "account is not signed in" not in report_text


def test_a_secrets_manager_that_never_answers_fails_within_its_timeout(healthy_account: EvalAccount) -> None:
    runner = healthy_runner()
    runner.answer_timed_out(OP_WHOAMI)

    exit_code, document = doctor_json(runner)

    assert exit_code == exit_codes.ERROR
    signed_in_check = check_document(document, "secrets.secrets_manager_signed_in")
    assert signed_in_check["status"] == "fail"
    assert failure_kinds(document, "secrets.secrets_manager_signed_in") == ["secrets_manager_did_not_answer"]
    assert isinstance(signed_in_check["detail"], str)
    assert "`op whoami` timed out after 10 seconds" in signed_in_check["detail"]


def test_an_env_file_with_no_references_does_not_ask_the_secrets_manager_anything(
    healthy_account: EvalAccount,
) -> None:
    # An eval with no secrets needs no secrets manager (ADR 0006), so a
    # signed-out one must not fail it.
    healthy_account.env_file.unlink()
    runner = healthy_runner()
    runner.answer(OP_WHOAMI, exit_code=1)

    exit_code, document = doctor_json(runner)

    assert exit_code == exit_codes.SUCCESS
    signed_in_check = check_document(document, "secrets.secrets_manager_signed_in")
    assert signed_in_check["status"] == "pass"
    assert signed_in_check["note"] == (
        "The env file refers to no secrets, so goodall did not ask 1Password whether it is signed in."
    )
    for command in runner.calls:
        assert command.arguments[0] != "op"


def test_a_reference_to_an_item_that_does_not_exist_fails_naming_the_variable_and_line_but_not_the_reference(
    healthy_account: EvalAccount,
) -> None:
    missing_reference = "op://Eval/anthropic-gtm-renamed/credential"
    healthy_account.env_file.write_text(VALID_ENV_FILE_TEXT + f"ANTHROPIC_API_KEY_GTM={missing_reference}\n")

    exit_code, standard_output, _ = run_goodall(["doctor"])
    json_exit_code, document = doctor_json()

    assert exit_code == json_exit_code == exit_codes.ERROR
    assert "  FAIL        Each secret reference points at an item that exists\n" in standard_output
    report_text = " ".join(standard_output.split())
    assert "ANTHROPIC_API_KEY_GTM, on line 6 of the env file" in report_text
    assert failure_kinds(document, "secrets.referenced_items_exist") == ["secret_reference_item_missing"]
    # A reference names a vault and an item, so neither the reference nor
    # its parts are shown; nor is anything op said about the items it has.
    everything_shown = standard_output + json.dumps(document)
    for not_to_be_shown in [missing_reference, "anthropic-gtm-renamed", "op://", EVAL_VAULT_ID, "researcher-only"]:
        assert not_to_be_shown not in everything_shown


def test_references_whose_items_could_not_be_listed_in_time_are_unverified_not_passed_or_failed(
    healthy_account: EvalAccount,
) -> None:
    runner = healthy_runner()
    runner.answer_timed_out(OP_ITEM_LIST_EVAL)

    exit_code, standard_output, _ = run_goodall(["doctor"], runner)
    json_exit_code, document = doctor_json(runner)

    # Not knowing is not a failure, so doctor still exits 0, but the report
    # says plainly that these were not checked.
    assert exit_code == json_exit_code == exit_codes.SUCCESS
    assert "  unverified  Each secret reference points at an item that exists\n" in standard_output
    items_check = check_document(document, "secrets.referenced_items_exist")
    assert items_check["status"] == "unverified"
    assert failure_kinds(document, "secrets.referenced_items_exist") == ["secret_reference_not_verified"] * 3
    report_text = " ".join(standard_output.split())
    assert "ANTHROPIC_API_KEY_ENGINEERING (line 3)" in report_text
    assert "ANTHROPIC_ADMIN_KEY (line 5)" in report_text
    assert "`op item list` did not answer within 10 seconds" in report_text
    assert EVAL_VAULT_ID not in standard_output + json.dumps(document)


def test_a_reference_whose_name_two_items_share_is_unverified_and_says_to_use_the_item_id(
    healthy_account: EvalAccount,
) -> None:
    runner = healthy_runner()
    items = json.loads(ITEM_LIST_ANSWER)
    items.append({"id": "zz7zkl4i5d3wvnjsn5n2l2ebt4", "title": "Anthropic-Admin", "vault": {"id": EVAL_VAULT_ID}})
    runner.answer(OP_ITEM_LIST_EVAL, standard_output=json.dumps(items))

    _, document = doctor_json(runner)

    items_check = check_document(document, "secrets.referenced_items_exist")
    assert items_check["status"] == "unverified"
    assert isinstance(items_check["detail"], str)
    assert "ANTHROPIC_ADMIN_KEY (line 5)" in items_check["detail"]
    assert "more than one item in its vault has the name the reference uses" in items_check["detail"]
    assert isinstance(items_check["next_step"], str)
    assert "item's id" in items_check["next_step"]


def test_the_field_a_reference_names_is_reported_unverified_because_checking_it_would_read_the_secret(
    healthy_account: EvalAccount,
) -> None:
    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    field_check = check_document(document, "secrets.referenced_fields_exist")
    assert field_check["status"] == "unverified"
    assert failure_kinds(document, "secrets.referenced_fields_exist") == ["secret_reference_field_not_verified"]
    assert isinstance(field_check["detail"], str)
    for variable in [
        "ANTHROPIC_API_KEY_ENGINEERING (line 3)",
        "ANTHROPIC_API_KEY_RESEARCH (line 4)",
        "ANTHROPIC_ADMIN_KEY (line 5)",
    ]:
        assert variable in field_check["detail"]
    assert "credential" not in json.dumps(field_check)
    # The items themselves were checked, and do exist.
    assert check_document(document, "secrets.referenced_items_exist")["status"] == "pass"


def test_a_report_whose_only_unverified_check_needs_a_secret_reads_as_healthy(healthy_account: EvalAccount) -> None:
    exit_code, standard_output, _ = run_goodall(["doctor"])
    json_exit_code, document = doctor_json()

    assert exit_code == json_exit_code == exit_codes.SUCCESS
    last_lines = standard_output.splitlines()[-2:]
    assert last_lines == [
        "All checks passed. One thing goodall cannot check without reading a secret.",
        "37 passed, 0 warned, 0 failed, 0 skipped, 1 unverified",
    ]
    # The check itself keeps its status and says when a wrong field shows up.
    assert "  unverified  Each secret reference names a field that exists\n" in standard_output
    report_text = " ".join(standard_output.split())
    assert "If a field name is wrong, it will show up the first time a program is launched with that secret." in (
        report_text
    )
    # --json is unchanged: the count is still there, and nothing calls it a pass.
    assert document["summary"] == {"passed": 37, "warned": 0, "failed": 0, "skipped": 0, "unverified": 1}
    assert check_document(document, "secrets.referenced_fields_exist")["status"] == "unverified"


def test_a_report_with_something_unverified_for_another_reason_says_so_without_blaming_a_secret(
    healthy_account: EvalAccount,
) -> None:
    runner = healthy_runner()
    runner.answer_timed_out(OP_ITEM_LIST_EVAL)

    exit_code, standard_output, _ = run_goodall(["doctor"], runner)

    assert exit_code == exit_codes.SUCCESS
    assert standard_output.splitlines()[-2] == (
        "All checks passed. 2 things goodall could not check are marked unverified."
    )


def test_a_report_with_a_warning_has_no_all_passed_line(healthy_account: EvalAccount) -> None:
    healthy_account.shared_env_file.unlink()

    exit_code, standard_output, _ = run_goodall(["doctor"])

    assert exit_code == exit_codes.SUCCESS
    assert "All checks passed" not in standard_output
    assert standard_output.splitlines()[-1] == "36 passed, 1 warned, 0 failed, 0 skipped, 1 unverified"


def test_an_env_file_with_no_references_has_no_field_to_leave_unverified(healthy_account: EvalAccount) -> None:
    healthy_account.env_file.write_text("# No secrets in this eval.\n")

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    assert check_document(document, "secrets.referenced_fields_exist")["status"] == "pass"
    summary = document["summary"]
    assert isinstance(summary, dict)
    assert summary["unverified"] == 0


def test_signed_out_skips_the_item_and_field_checks_naming_the_sign_in_check(healthy_account: EvalAccount) -> None:
    runner = healthy_runner()
    runner.answer(OP_WHOAMI, exit_code=1)

    exit_code, document = doctor_json(runner)

    assert exit_code == exit_codes.ERROR
    for check_id in ["secrets.referenced_items_exist", "secrets.referenced_fields_exist"]:
        check = check_document(document, check_id)
        assert check["status"] == "skip"
        assert check["waiting_for_check_id"] == "secrets.secrets_manager_signed_in"
    # Only the sign-in question was asked.
    op_commands = []
    for command in runner.calls:
        if command.arguments[0] == "op":
            op_commands.append(command.arguments)
    assert op_commands == [OP_WHOAMI]


def test_a_reference_to_a_vault_this_account_cannot_see_fails_naming_the_variable(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.env_file.write_text(VALID_ENV_FILE_TEXT + "ANTHROPIC_API_KEY_GTM=op://Sales/anthropic/credential\n")

    exit_code, standard_output, _ = run_goodall(["doctor"])
    _, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert failure_kinds(document, "secrets.referenced_items_exist") == ["secret_reference_vault_missing"]
    report_text = " ".join(standard_output.split())
    assert "ANTHROPIC_API_KEY_GTM, on line 6 of the env file" in report_text
    assert "names a vault this 1Password account cannot see" in report_text
    assert "Sales" not in standard_output + json.dumps(document)


def test_an_answer_from_op_that_goodall_cannot_read_leaves_every_reference_unverified(
    healthy_account: EvalAccount,
) -> None:
    runner = healthy_runner()
    runner.answer(OP_VAULT_LIST, standard_output="Eval  q2rv4ffgbye6f3nnzcfwh3ab4m\n")

    exit_code, document = doctor_json(runner)

    assert exit_code == exit_codes.SUCCESS
    assert check_document(document, "secrets.referenced_items_exist")["status"] == "unverified"
    assert failure_kinds(document, "secrets.referenced_items_exist") == ["secret_reference_not_verified"] * 3
    detail = check_document(document, "secrets.referenced_items_exist")["detail"]
    assert isinstance(detail, str)
    assert "goodall could not read the answer `op vault list` gave" in detail


# A synthetic 1Password service account token. A real one starts ops_ and
# runs to hundreds of characters; this one is built from pieces so a secret
# scanner does not mistake it for a leak. If any part of it shows up in
# goodall's output, a real token would have too.
SYNTHETIC_SERVICE_ACCOUNT_TOKEN = "ops_" + "SYNTHETICserviceACCOUNT" * 4


@pytest.fixture
def service_account_token(monkeypatch: pytest.MonkeyPatch) -> str:
    """Sign op in the unattended way: with a service account token in the environment."""
    monkeypatch.setenv("OP_SERVICE_ACCOUNT_TOKEN", SYNTHETIC_SERVICE_ACCOUNT_TOKEN)
    return SYNTHETIC_SERVICE_ACCOUNT_TOKEN


def test_a_service_account_token_in_the_environment_reaches_every_op_command(
    healthy_account: EvalAccount, service_account_token: str
) -> None:
    runner = healthy_runner()

    exit_code, _, _ = run_goodall(["doctor"], runner)

    assert exit_code == exit_codes.SUCCESS
    op_commands = []
    for command in runner.calls:
        if command.arguments[0] == "op":
            op_commands.append(command)
    assert len(op_commands) == 3
    for command in op_commands:
        # The environment the real runner would give the command: nothing
        # strips the token, and nothing sets an OP_ variable over it.
        assert environment_for(command)["OP_SERVICE_ACCOUNT_TOKEN"] == service_account_token
        for name in command.extra_environment:
            assert not name.startswith("OP_")


def test_a_passing_sign_in_with_a_service_account_carries_a_note_about_the_token(
    healthy_account: EvalAccount, service_account_token: str
) -> None:
    exit_code, standard_output, _ = run_goodall(["doctor"])
    json_exit_code, document = doctor_json()

    assert exit_code == json_exit_code == exit_codes.SUCCESS
    signed_in_check = check_document(document, "secrets.secrets_manager_signed_in")
    assert signed_in_check["status"] == "pass"
    assert signed_in_check["note"] == (
        "Signed in with a 1Password service account, using the token in OP_SERVICE_ACCOUNT_TOKEN. That token is "
        "itself a secret, kept in the environment rather than in 1Password, so set it only for this eval account "
        "and never write it into a file."
    )
    assert "pass        The secrets manager is signed in\n              Signed in with a 1Password" in standard_output


def test_a_passing_sign_in_through_the_app_has_no_note(healthy_account: EvalAccount) -> None:
    _, document = doctor_json()

    assert check_document(document, "secrets.secrets_manager_signed_in")["note"] is None


def test_a_refused_service_account_token_says_so_and_does_not_send_the_person_to_the_app(
    healthy_account: EvalAccount, service_account_token: str
) -> None:
    runner = healthy_runner()
    runner.answer(OP_WHOAMI, exit_code=1)

    exit_code, standard_output, _ = run_goodall(["doctor"], runner)
    _, document = doctor_json(runner)

    assert exit_code == exit_codes.ERROR
    assert failure_kinds(document, "secrets.secrets_manager_signed_in") == ["secrets_manager_service_account_refused"]
    signed_in_check = check_document(document, "secrets.secrets_manager_signed_in")
    assert signed_in_check["detail"] == (
        "Goodall found a 1Password service account token in OP_SERVICE_ACCOUNT_TOKEN, and 1Password refused it: "
        "`op whoami` exited with code 1."
    )
    next_step = signed_in_check["next_step"]
    assert isinstance(next_step, str)
    assert next_step.startswith("The token may be wrong, expired, or without access to this eval's vault.")
    assert "1Password app" not in next_step
    assert "op signin" not in next_step
    assert "Next: The token may be wrong" in standard_output


def test_a_service_account_sign_in_that_never_answers_does_not_send_the_person_to_the_app(
    healthy_account: EvalAccount, service_account_token: str
) -> None:
    runner = healthy_runner()
    runner.answer_timed_out(OP_WHOAMI)

    _, document = doctor_json(runner)

    assert failure_kinds(document, "secrets.secrets_manager_signed_in") == ["secrets_manager_did_not_answer"]
    signed_in_check = check_document(document, "secrets.secrets_manager_signed_in")
    for text in [signed_in_check["detail"], signed_in_check["next_step"]]:
        assert isinstance(text, str)
        assert "1Password app" not in text
        assert "approve" not in text
    assert "service account token in OP_SERVICE_ACCOUNT_TOKEN" in str(signed_in_check["next_step"])


def test_signing_in_through_the_app_mentions_a_service_account_for_an_unattended_mac(
    healthy_account: EvalAccount,
) -> None:
    runner = healthy_runner()
    runner.answer(OP_WHOAMI, exit_code=1)

    _, document = doctor_json(runner)

    assert failure_kinds(document, "secrets.secrets_manager_signed_in") == ["secrets_manager_signed_out"]
    next_step = check_document(document, "secrets.secrets_manager_signed_in")["next_step"]
    assert isinstance(next_step, str)
    assert next_step.startswith("Open the 1Password app and unlock it.")
    assert (
        "On a Mac that runs unattended, a 1Password service account can sign op in instead: set its token in "
        "OP_SERVICE_ACCOUNT_TOKEN for this eval account only, never in a file."
    ) in next_step


@pytest.mark.parametrize(
    "scenario",
    ["healthy", "refused", "refused, echoing the token", "no answer", "listing fails, echoing the token", "op missing"],
)
def test_a_service_account_token_never_appears_in_anything_doctor_says(
    healthy_account: EvalAccount, service_account_token: str, scenario: str
) -> None:
    runner = healthy_runner()
    echo = f"[ERROR] invalid token {service_account_token}\n"
    if scenario == "refused":
        runner.answer(OP_WHOAMI, exit_code=1)
    elif scenario == "refused, echoing the token":
        runner.answer(OP_WHOAMI, exit_code=1, standard_output=echo, standard_error=echo)
    elif scenario == "no answer":
        runner.answer_timed_out(OP_WHOAMI)
    elif scenario == "listing fails, echoing the token":
        runner.answer(OP_VAULT_LIST, exit_code=1, standard_output=echo, standard_error=echo)
    elif scenario == "op missing":
        runner.installed_programs.remove("op")

    _, text_output, text_error = run_goodall(["doctor"], runner)
    _, json_output, json_error = run_goodall(["doctor", "--json"], runner)

    for printed in [text_output, text_error, json_output, json_error]:
        assert "SYNTHETICservice" not in printed


@pytest.mark.parametrize(
    ("file_name", "check_id", "kind"),
    [
        ("env_file", "secrets.env_file_holds_only_references", "env_file_sets_service_account_token"),
        ("shared_env_file", "secrets.shared_env_file_holds_no_secrets", "shared_env_file_sets_service_account_token"),
    ],
)
@pytest.mark.parametrize(
    "value", [SYNTHETIC_SERVICE_ACCOUNT_TOKEN, "op://Eval/service-account/credential"], ids=["token", "reference"]
)
def test_an_env_file_line_setting_the_service_account_token_fails_with_its_own_message(
    healthy_account: EvalAccount, file_name: str, check_id: str, kind: str, value: str
) -> None:
    env_file = getattr(healthy_account, file_name)
    env_file.write_text(env_file.read_text() + f"OP_SERVICE_ACCOUNT_TOKEN={value}\n")

    exit_code, standard_output, standard_error = run_goodall(["doctor"])
    json_exit_code, json_output, json_error = run_goodall(["doctor", "--json"])

    assert exit_code == json_exit_code == exit_codes.ERROR
    for printed in [standard_output, standard_error, json_output, json_error]:
        assert "SYNTHETICservice" not in printed
        assert "service-account/credential" not in printed
    document = json.loads(json_output)
    # Even a reference fails: op needs this token before it can resolve any.
    assert failure_kinds(document, check_id) == [kind]
    check = check_document(document, check_id)
    assert isinstance(check["detail"], str)
    assert "sets OP_SERVICE_ACCOUNT_TOKEN" in check["detail"]
    assert "can never be a secret reference" in check["detail"]
    assert isinstance(check["next_step"], str)
    assert "treat it as exposed" in check["next_step"]
    assert "never in a file" in check["next_step"]


# The only secrets manager commands whose output goodall may read, by the
# first three words: listings documented to name vaults and items and never
# to give a field's value. Every other secrets manager command must discard
# its output. `op item get`, `op read`, `op inject` and `op run` give values
# and must never be run by goodall doctor at all.
VALUE_FREE_OP_COMMANDS = [["op", "vault", "list"], ["op", "item", "list"]]
OP_COMMANDS_THAT_GIVE_VALUES = [["op", "item", "get"], ["op", "read"], ["op", "inject"], ["op", "run"]]


@pytest.mark.parametrize(
    "scenario",
    ["healthy", "signed out", "no answer", "item listing times out", "missing item", "no references"],
)
def test_every_secrets_manager_command_discards_its_output_or_is_a_value_free_listing(
    healthy_account: EvalAccount, scenario: str
) -> None:
    runner = healthy_runner()
    if scenario == "signed out":
        runner.answer(OP_WHOAMI, exit_code=1)
    elif scenario == "no answer":
        runner.answer_timed_out(OP_WHOAMI)
    elif scenario == "item listing times out":
        runner.answer_timed_out(OP_ITEM_LIST_EVAL)
    elif scenario == "missing item":
        healthy_account.env_file.write_text(VALID_ENV_FILE_TEXT + "X_KEY=op://Eval/nothing-here/credential\n")
    elif scenario == "no references":
        healthy_account.env_file.unlink()

    run_goodall(["doctor"], runner)
    run_goodall(["doctor", "--json"], runner)

    for command in runner.calls:
        if command.arguments[0] != "op":
            continue
        for value_giving_command in OP_COMMANDS_THAT_GIVE_VALUES:
            assert command.arguments[: len(value_giving_command)] != value_giving_command
        if command.output == OutputMode.DISCARD:
            continue
        assert command.arguments[:3] in VALUE_FREE_OP_COMMANDS, f"`{command.as_typed}` kept its output"


# Setups that make doctor report failures, warnings or unverified checks
# whose words come from every module that builds them, including the
# folder, local settings and eval config failures `goodall status` shares.
REPORTED_SETUPS = {
    "healthy": ("settings", "", ""),
    "record repo missing": ("settings", "~/evals/goodall-pilot-records", "~/evals/not-cloned-yet"),
    "log directory missing": ("settings", "LOG_DIRECTORY", "/Volumes/NotPluggedIn/goodall"),
    "settings too new": ("settings", "schema_version = 1", "schema_version = 99"),
    "eval config too new": ("eval_config", "schema_version = 2", "schema_version = 99"),
    "raw value in the env file": ("env", "end", "ANTHROPIC_API_KEY_GTM=not-a-reference\n"),
    "secret name in the shared env file": ("shared_env", "end", "OPENAI_API_KEY=x\n"),
    "token in the shared env file": ("shared_env", "end", f"SOME_SETTING={PASTED_BASE64_TOKEN}\n"),
    "variable in both env files": ("shared_env", "end", "ANTHROPIC_ADMIN_KEY=x\n"),
}


@pytest.mark.parametrize("setup", list(REPORTED_SETUPS))
def test_doctor_s_words_cite_no_decision_records_and_name_no_other_command_to_rerun(
    healthy_account: EvalAccount, setup: str
) -> None:
    # A researcher has not read goodall's ADRs, and a next step reused from
    # goodall status must not send someone running doctor to a different command.
    file_name, replace_from, replace_to = REPORTED_SETUPS[setup]
    if replace_from != "":
        put_secret_in_place(healthy_account, file_name, replace_from, replace_to)

    _, standard_output, standard_error = run_goodall(["doctor"])
    _, json_output, _ = run_goodall(["doctor", "--json"])

    for printed in [standard_output, standard_error, json_output]:
        assert "ADR" not in printed
        assert "goodall status" not in printed


# Every place in the files doctor reads where a person could paste a key by
# mistake. Each case is: the synthetic secret, which file it goes in, the
# text to replace in that file's valid form ("" puts the new text at the
# start of the file, and "end" at its end), and what to put there. No case
# may ever print its secret. `goodall status` has the same test for the two
# files it reads (tests/capture/test_status.py).
SYNTHETIC_KEY = "sk-ant-api03-SYNTHETICsyntheticSYNTHETIC"
SYNTHETIC_HEX_TOKEN = "0123456789abcdef0123456789abcdef"
VALID_REFERENCE = "op://Eval/anthropic-admin/credential"

SECRET_POSITIONS = {
    "settings unknown key": (SYNTHETIC_KEY, "settings", "", f'{SYNTHETIC_KEY} = "x"\n'),
    "settings table declared twice": (SYNTHETIC_KEY, "settings", "end", f"[{SYNTHETIC_KEY}]\n[{SYNTHETIC_KEY}]\n"),
    "settings secrets_manager": (SYNTHETIC_KEY, "settings", '"1password"', f'"{SYNTHETIC_KEY}"'),
    "settings record_repo": (SYNTHETIC_KEY, "settings", '"~/evals/goodall-pilot-records"', f'"{SYNTHETIC_KEY}"'),
    "settings log_directory with a null character": (
        SYNTHETIC_KEY,
        "settings",
        "LOG_DIRECTORY",
        f"/{SYNTHETIC_KEY}\\u0000",
    ),
    "settings contributor shaped like a name": (
        SYNTHETIC_HEX_TOKEN,
        "settings",
        '"ada-lovelace"',
        f'"{SYNTHETIC_HEX_TOKEN}"',
    ),
    "eval config unknown key": (SYNTHETIC_KEY, "eval_config", "", f'{SYNTHETIC_KEY} = "x"\n'),
    "eval config key holding a reference": (
        SYNTHETIC_KEY,
        "eval_config",
        "[[scope]]",
        f'[extra]\n{SYNTHETIC_KEY} = "op://Eval/item/field"\n\n[[scope]]',
    ),
    "eval config unknown blocks": (
        SYNTHETIC_KEY,
        "eval_config",
        "[[scope]]",
        f'[[{SYNTHETIC_KEY}]]\nnote = "x@example.com"\n\n[[scope]]',
    ),
    "env file value": (SYNTHETIC_KEY, "env", "end", f'ANTHROPIC_API_KEY_GTM="{SYNTHETIC_KEY}"\n'),
    "env file line on its own": (SYNTHETIC_KEY, "env", "end", f"{SYNTHETIC_KEY}\n"),
    "env file base64 token": (PASTED_BASE64_TOKEN, "env", "end", f"{PASTED_BASE64_TOKEN}==\n"),
    "env file token name with a reference": (
        PASTED_BASE64_TOKEN,
        "env",
        "end",
        f"{PASTED_BASE64_TOKEN}={VALID_REFERENCE}\n",
    ),
    "shared env file base64 token": (PASTED_BASE64_TOKEN, "shared_env", "end", f"{PASTED_BASE64_TOKEN}==\n"),
    "shared env file value": (SYNTHETIC_KEY, "shared_env", "end", f"SOME_SETTING={SYNTHETIC_KEY}\n"),
    "shared env file secret name": (SYNTHETIC_KEY, "shared_env", "end", f"OPENAI_API_KEY={SYNTHETIC_KEY}\n"),
}


def put_secret_in_place(account: EvalAccount, file_name: str, replace_from: str, replace_to: str) -> None:
    """Put a pasted secret in one place in one of the healthy account's files."""
    files = {
        "settings": account.settings_file,
        "eval_config": account.eval_config_file,
        "env": account.env_file,
        "shared_env": account.shared_env_file,
    }
    file = files[file_name]
    valid_text = file.read_text()
    # The log directory's path differs in every test, so a case names it
    # with this placeholder.
    if replace_from == "LOG_DIRECTORY":
        replace_from = str(account.log_directory)
    if replace_from == "":
        broken_text = replace_to + valid_text
    elif replace_from == "end":
        broken_text = valid_text + replace_to
    else:
        assert replace_from in valid_text, f"{replace_from!r} is not in {file}"
        broken_text = valid_text.replace(replace_from, replace_to, 1)
    file.write_text(broken_text)


@pytest.mark.parametrize("position", list(SECRET_POSITIONS))
def test_a_secret_pasted_anywhere_doctor_reads_is_never_shown(healthy_account: EvalAccount, position: str) -> None:
    secret, file_name, replace_from, replace_to = SECRET_POSITIONS[position]
    put_secret_in_place(healthy_account, file_name, replace_from, replace_to)

    _, text_output, text_error = run_goodall(["doctor"])
    _, json_output, json_error = run_goodall(["doctor", "--json"])

    for printed in [text_output, text_error, json_output, json_error]:
        assert secret not in printed
    # Something is always reported about the place: a failure, a warning,
    # or (for a long name holding a well-formed reference) the unverified
    # field check that lists every variable.
    summary = json.loads(json_output)["summary"]
    assert summary["failed"] + summary["warned"] + summary["unverified"] > 0


# Unit tests for the line above the counts (goodall.setup.doctor.closing_line).


def result_with_status(check_id: str, status: CheckStatus) -> CheckResult:
    """A check result with only the parts the closing line looks at."""
    return CheckResult(id=check_id, group="Secrets", status=status, summary="A check")


FIELDS_UNVERIFIED = result_with_status("secrets.referenced_fields_exist", CheckStatus.UNVERIFIED)
ITEMS_UNVERIFIED = result_with_status("secrets.referenced_items_exist", CheckStatus.UNVERIFIED)
PASSED = result_with_status("tools.git_installed", CheckStatus.PASS)


@pytest.mark.parametrize(
    ("results", "expected_line"),
    [
        ([PASSED, FIELDS_UNVERIFIED], "All checks passed. One thing goodall cannot check without reading a secret."),
        ([PASSED, ITEMS_UNVERIFIED], "All checks passed. One thing goodall could not check is marked unverified."),
        (
            [PASSED, ITEMS_UNVERIFIED, FIELDS_UNVERIFIED],
            "All checks passed. 2 things goodall could not check are marked unverified.",
        ),
        # Every check passed, or something needs attention: the counts say it all.
        ([PASSED], None),
        ([PASSED, FIELDS_UNVERIFIED, result_with_status("tools.git_installed", CheckStatus.WARN)], None),
        ([FIELDS_UNVERIFIED, result_with_status("tools.git_installed", CheckStatus.FAIL)], None),
    ],
)
def test_the_closing_line_reads_as_healthy_only_when_nothing_but_unverified_checks_remain(
    results: list[CheckResult], expected_line: str | None
) -> None:
    assert closing_line(results) == expected_line


# The record repo stays on this Mac: goodall never pushes it, and doctor
# says so when someone has added a remote by hand (ADR 0023).


def git_in_record_repo(account: EvalAccount, arguments: list[str]) -> None:
    """Run real git in the healthy account's record repo, to set up its remotes for a test."""
    subprocess.run(["git", "-C", str(account.record_repo), *arguments], check=True, capture_output=True)


def test_doctor_passes_on_a_mac_without_gh_and_never_runs_it(healthy_account: EvalAccount) -> None:
    runner = healthy_runner()
    assert "gh" not in runner.installed_programs

    exit_code, document = doctor_json(runner)

    assert exit_code == exit_codes.SUCCESS
    assert document["summary"] == {"passed": 37, "warned": 0, "failed": 0, "skipped": 0, "unverified": 1}
    for command in runner.calls:
        assert Path(command.arguments[0]).name != "gh"


def test_a_record_repo_with_no_remote_passes_without_a_note(healthy_account: EvalAccount) -> None:
    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    stays_check = check_document(document, "record_repo.stays_on_this_mac")
    assert stays_check["status"] == "pass"
    assert stays_check["note"] is None


def test_a_record_repo_with_a_remote_set_by_hand_says_goodall_never_pushes_to_it_and_nothing_needs_doing(
    healthy_account: EvalAccount,
) -> None:
    git_in_record_repo(healthy_account, ["remote", "add", "origin", "https://example.org/records.git"])
    git_in_record_repo(healthy_account, ["remote", "add", "backup", "/Volumes/Backup/records.git"])

    exit_code, standard_output, _ = run_goodall(["doctor"])

    assert exit_code == exit_codes.SUCCESS
    report = " ".join(standard_output.split())
    assert "pass The record repo stays on this Mac" in report
    assert (
        "The record repo has remotes added by hand (backup, origin). Goodall commits records here and never "
        "pushes them, so nothing reaches a remote unless you push it yourself. Nothing needs doing."
    ) in report


SYNTHETIC_GITHUB_TOKEN = "ghp_SYNTHETICsyntheticSYNTHETIC0123456789"


def test_a_remote_address_holding_a_token_is_never_shown(healthy_account: EvalAccount) -> None:
    address = f"https://x-access-token:{SYNTHETIC_GITHUB_TOKEN}@github.com/your-org/goodall-pilot-records.git"
    git_in_record_repo(healthy_account, ["remote", "add", "origin", address])

    _, standard_output, standard_error = run_goodall(["doctor"])
    _, json_output, _ = run_goodall(["doctor", "--json"])

    for printed in [standard_output, standard_error, json_output]:
        assert SYNTHETIC_GITHUB_TOKEN not in printed
        assert "github.com/your-org/goodall-pilot-records" not in printed


def test_doctor_lists_the_remotes_and_changes_none_of_them(healthy_account: EvalAccount) -> None:
    git_in_record_repo(healthy_account, ["remote", "add", "origin", "https://example.org/records.git"])
    runner = healthy_runner()

    run_goodall(["doctor"], runner)

    remote_commands = []
    for command in runner.calls:
        for word in ["remote", "push", "fetch"]:
            if word in command.arguments:
                remote_commands.append(command.arguments)
    assert remote_commands == [["git", "remote"]]


def test_with_the_network_down_doctor_waits_at_most_30_seconds_on_programs_that_use_it(
    healthy_account: EvalAccount,
) -> None:
    # Every program that talks to the network never answers, so each one
    # runs until its own timeout: the sum is the longest doctor can wait.
    runner = healthy_runner()
    for arguments in [OP_WHOAMI, OP_VAULT_LIST, OP_ITEM_LIST_EVAL]:
        runner.answer_timed_out(arguments)

    run_goodall(["doctor"], runner)

    total_seconds = 0.0
    for command in runner.calls:
        if command.arguments[0] == "op":
            total_seconds += command.timeout_seconds
    assert total_seconds <= 30


# Claude Code's hooks: installed in its user settings, and running a goodall
# that starts (goodall.setup.claude_code_checks).


def test_settings_that_send_telemetry_to_goodalls_receiver_pass_that_check(healthy_account: EvalAccount) -> None:
    _, document = doctor_json()

    assert check_document(document, "claude_code.telemetry_points_at_receiver")["status"] == "pass"


def test_settings_with_no_telemetry_environment_warn_that_every_work_blocks_telemetry_will_be_missing(
    healthy_account: EvalAccount,
) -> None:
    settings = claude_code_settings()
    settings["env"] = {"ANTHROPIC_API_KEY": SYNTHETIC_SETTINGS_KEY}
    healthy_account.write_claude_settings(settings)

    exit_code, standard_output, _ = run_goodall(["doctor"])
    _, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    check = check_document(document, "claude_code.telemetry_points_at_receiver")
    assert check["status"] == "warn"
    detail = check["detail"]
    assert isinstance(detail, str)
    assert "CLAUDE_CODE_ENABLE_TELEMETRY" in detail
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" in detail
    assert isinstance(check["next_step"], str)
    assert "goodall onboard" in check["next_step"]
    assert SYNTHETIC_SETTINGS_KEY not in standard_output + json.dumps(document)


def test_an_endpoint_that_names_another_port_warns_without_showing_its_value(healthy_account: EvalAccount) -> None:
    settings = claude_code_settings()
    env = settings["env"]
    assert isinstance(env, dict)
    env["OTEL_EXPORTER_OTLP_ENDPOINT"] = "http://127.0.0.1:1"
    healthy_account.write_claude_settings(settings)

    _, document = doctor_json()

    check = check_document(document, "claude_code.telemetry_points_at_receiver")
    assert check["status"] == "warn"
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" in str(check["detail"])
    assert "127.0.0.1:1" not in json.dumps(document)


# Claude Code's telemetry keeps prompt text and tool content out unless a
# person turns them on; goodall never does, and doctor warns when one is on.

CONTENT_CHECK = "claude_code.telemetry_leaves_out_content"


def test_telemetry_that_leaves_out_prompts_and_tool_content_passes_that_check(healthy_account: EvalAccount) -> None:
    _, document = doctor_json()

    assert check_document(document, CONTENT_CHECK)["status"] == "pass"


def test_prompt_logging_turned_on_in_claude_codes_settings_warns_that_goodall_would_keep_prompt_text(
    healthy_account: EvalAccount,
) -> None:
    settings = claude_code_settings()
    env = settings["env"]
    assert isinstance(env, dict)
    env["OTEL_LOG_USER_PROMPTS"] = "1"
    healthy_account.write_claude_settings(settings)

    exit_code, standard_output, _ = run_goodall(["doctor"])
    _, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    check = check_document(document, CONTENT_CHECK)
    assert check["status"] == "warn"
    assert failure_kinds(document, CONTENT_CHECK) == ["claude_code_telemetry_logs_content"]
    detail = str(check["detail"])
    assert "OTEL_LOG_USER_PROMPTS" in detail
    assert "prompt text" in detail
    assert "verbatim" in detail
    next_step = str(check["next_step"])
    assert "OTEL_LOG_USER_PROMPTS" in next_step
    assert str(healthy_account.claude_settings_file) in next_step
    assert SYNTHETIC_SETTINGS_KEY not in standard_output + json.dumps(document)


def test_tool_content_logging_turned_on_in_doctors_environment_warns_and_says_to_unset_it(
    healthy_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OTEL_LOG_TOOL_CONTENT", "true")
    monkeypatch.setenv("OTEL_LOG_TOOL_DETAILS", "TRUE")

    _, document = doctor_json()

    check = check_document(document, CONTENT_CHECK)
    assert check["status"] == "warn"
    detail = str(check["detail"])
    assert "OTEL_LOG_TOOL_DETAILS" in detail
    assert "OTEL_LOG_TOOL_CONTENT" in detail
    assert "environment" in detail
    assert "unset OTEL_LOG_TOOL_DETAILS OTEL_LOG_TOOL_CONTENT" in str(check["next_step"])


def test_content_logging_set_to_a_false_value_passes(
    healthy_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = claude_code_settings()
    env = settings["env"]
    assert isinstance(env, dict)
    env["OTEL_LOG_USER_PROMPTS"] = "0"
    env["OTEL_LOG_TOOL_DETAILS"] = "false"
    healthy_account.write_claude_settings(settings)
    monkeypatch.setenv("OTEL_LOG_TOOL_CONTENT", "")

    _, document = doctor_json()

    assert check_document(document, CONTENT_CHECK)["status"] == "pass"


def hooks_of(settings: dict[str, object]) -> dict[str, list[dict[str, object]]]:
    """The `hooks` table of Claude Code settings made by `claude_code_settings`, to change in a test."""
    hooks = settings["hooks"]
    assert isinstance(hooks, dict)
    return hooks


def test_missing_claude_code_settings_fail_saying_how_to_add_the_hooks_and_skip_the_goodall_check(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.claude_settings_file.unlink()

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    hooks_check = check_document(document, "claude_code.hooks_installed")
    assert hooks_check["status"] == "fail"
    assert failure_kinds(document, "claude_code.hooks_installed") == ["claude_code_settings_missing"]
    assert isinstance(hooks_check["detail"], str)
    assert str(healthy_account.claude_settings_file) in hooks_check["detail"]
    assert isinstance(hooks_check["next_step"], str)
    assert "docs/capture/claude-code-hooks.md" in hooks_check["next_step"]
    goodall_check = check_document(document, "claude_code.hooks_run_goodall")
    assert goodall_check["status"] == "skip"
    assert goodall_check["waiting_for_check_id"] == "claude_code.hooks_installed"


def test_claude_code_settings_that_are_not_json_fail_by_line_number_without_showing_the_line(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.claude_settings_file.write_text(
        f'{{\n  "env": {{"ANTHROPIC_API_KEY": {SYNTHETIC_SETTINGS_KEY}}}\n}}\n'
    )

    exit_code, standard_output, _ = run_goodall(["doctor"])
    _, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert failure_kinds(document, "claude_code.hooks_installed") == ["claude_code_settings_not_json"]
    detail = check_document(document, "claude_code.hooks_installed")["detail"]
    assert isinstance(detail, str)
    assert "line 2" in detail
    assert SYNTHETIC_SETTINGS_KEY not in standard_output + json.dumps(document)


@pytest.mark.parametrize("missing_event", ["UserPromptSubmit", "Stop"])
def test_a_missing_hook_fails_naming_its_event(healthy_account: EvalAccount, missing_event: str) -> None:
    settings = claude_code_settings()
    del hooks_of(settings)[missing_event]
    healthy_account.write_claude_settings(settings)

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert failure_kinds(document, "claude_code.hooks_installed") == ["claude_code_hooks_missing"]
    detail = check_document(document, "claude_code.hooks_installed")["detail"]
    assert isinstance(detail, str)
    assert missing_event in detail


def test_a_hook_that_names_another_event_does_not_count_for_its_own(healthy_account: EvalAccount) -> None:
    # Goodall trusts the event on the command line over Claude Code's, so
    # this Stop hook would record every reply's end as a tool call.
    settings = claude_code_settings()
    hooks_of(settings)["Stop"] = [{"hooks": [{"type": "command", "command": f"{HOOK_GOODALL} hook PostToolUse"}]}]
    healthy_account.write_claude_settings(settings)

    _, document = doctor_json()

    assert check_document(document, "claude_code.hooks_installed")["status"] == "fail"
    detail = check_document(document, "claude_code.hooks_installed")["detail"]
    assert isinstance(detail, str)
    assert "Stop" in detail


def test_a_goodall_hook_beside_other_hooks_on_the_same_event_still_counts(healthy_account: EvalAccount) -> None:
    settings = claude_code_settings()
    hooks_of(settings)["Stop"].insert(
        0, {"hooks": [{"type": "command", "command": "afplay /System/Sounds/Glass.aiff"}]}
    )
    healthy_account.write_claude_settings(settings)

    _, document = doctor_json()

    assert check_document(document, "claude_code.hooks_installed")["status"] == "pass"


def test_settings_that_turn_every_hook_off_fail(healthy_account: EvalAccount) -> None:
    settings = claude_code_settings()
    settings["disableAllHooks"] = True
    healthy_account.write_claude_settings(settings)

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert failure_kinds(document, "claude_code.hooks_installed") == ["claude_code_hooks_disabled"]
    next_step = check_document(document, "claude_code.hooks_installed")["next_step"]
    assert isinstance(next_step, str)
    assert "disableAllHooks" in next_step


def test_a_hook_that_does_not_name_its_event_works_but_warns(healthy_account: EvalAccount) -> None:
    # A bare `goodall hook` takes the event from what Claude Code sends,
    # so it works until that cannot be read (docs/capture/claude-code-hooks.md).
    settings = claude_code_settings()
    bare_hook = claude_code_hook_command(HOOK_GOODALL, "UserPromptSubmit").removesuffix(" UserPromptSubmit")
    hooks_of(settings)["UserPromptSubmit"] = [{"hooks": [{"type": "command", "command": bare_hook}]}]
    healthy_account.write_claude_settings(settings)

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    hooks_check = check_document(document, "claude_code.hooks_installed")
    assert hooks_check["status"] == "warn"
    assert failure_kinds(document, "claude_code.hooks_installed") == ["claude_code_hook_without_event"]
    assert isinstance(hooks_check["detail"], str)
    assert "UserPromptSubmit" in hooks_check["detail"]
    assert check_document(document, "claude_code.hooks_run_goodall")["status"] == "pass"


def test_a_hook_that_names_goodall_without_its_full_path_warns_and_is_still_tried(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.write_claude_settings(bare_claude_code_settings("goodall"))
    runner = healthy_runner()
    runner.answer(["goodall", "--version"])

    exit_code, document = doctor_json(runner)

    assert exit_code == exit_codes.SUCCESS
    assert failure_kinds(document, "claude_code.hooks_installed") == [
        "claude_code_hook_not_fail_open",
        "claude_code_hook_not_full_path",
    ]
    next_step = check_document(document, "claude_code.hooks_installed")["next_step"]
    assert isinstance(next_step, str)
    assert "command -v goodall" in next_step
    assert check_document(document, "claude_code.hooks_run_goodall")["status"] == "pass"


def test_a_hook_path_starting_with_a_tilde_is_a_full_path(healthy_account: EvalAccount) -> None:
    # Claude Code runs a bare hook command through a shell, which expands ~.
    healthy_account.write_claude_settings(bare_claude_code_settings("~/.local/bin/goodall"))
    runner = healthy_runner()
    runner.answer([str(healthy_account.home_folder / ".local/bin/goodall"), "--version"])

    _, document = doctor_json(runner)

    assert failure_kinds(document, "claude_code.hooks_installed") == ["claude_code_hook_not_fail_open"]
    assert check_document(document, "claude_code.hooks_run_goodall")["status"] == "pass"


def test_a_fail_open_hook_naming_goodall_by_a_tilde_path_fails_because_it_never_runs_goodall(
    healthy_account: EvalAccount,
) -> None:
    # The script tests the program as written, inside quotes, where ~ is
    # never expanded, so the hook would let every prompt through unrecorded.
    healthy_account.write_claude_settings(claude_code_settings(goodall_program="~/.local/bin/goodall"))

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert failure_kinds(document, "claude_code.hooks_installed") == ["claude_code_hook_never_runs_goodall"]


@pytest.mark.parametrize("how_it_breaks", ["not found", "exits 1", "never finishes"])
def test_a_goodall_in_the_hooks_that_does_not_start_fails_naming_the_events_not_the_path(
    healthy_account: EvalAccount, how_it_breaks: str
) -> None:
    runner = healthy_runner()
    if how_it_breaks == "not found":
        runner.answer_not_found(GOODALL_VERSION)
    elif how_it_breaks == "exits 1":
        runner.answer(GOODALL_VERSION, exit_code=1, standard_error="ModuleNotFoundError: No module named 'goodall'\n")
    else:
        runner.answer_timed_out(GOODALL_VERSION)

    exit_code, standard_output, _ = run_goodall(["doctor"], runner)
    _, document = doctor_json(runner)

    assert exit_code == exit_codes.ERROR
    goodall_check = check_document(document, "claude_code.hooks_run_goodall")
    assert goodall_check["status"] == "fail"
    assert failure_kinds(document, "claude_code.hooks_run_goodall") == ["hook_goodall_does_not_start"]
    assert isinstance(goodall_check["detail"], str)
    assert "UserPromptSubmit" in goodall_check["detail"]
    assert isinstance(goodall_check["next_step"], str)
    assert "command -v goodall" in goodall_check["next_step"]
    # Claude Code's desktop app was seen blocking every prompt when a hook's
    # goodall was gone (goodall-kbl1), so the old claim that it lets them
    # through is not made.
    assert "lets a prompt through" not in goodall_check["detail"]
    assert "record nothing" in goodall_check["detail"]
    assert HOOK_GOODALL not in standard_output + json.dumps(document)
    assert "ModuleNotFoundError" not in standard_output + json.dumps(document)


def test_each_goodall_the_hooks_name_is_started_once_quietly_and_briefly(healthy_account: EvalAccount) -> None:
    other_goodall = "/nonexistent-goodall-test/other/goodall"
    settings = claude_code_settings()
    hooks_of(settings)["Stop"] = [{"hooks": [{"type": "command", "command": f"{other_goodall} hook Stop"}]}]
    healthy_account.write_claude_settings(settings)
    runner = healthy_runner()
    runner.answer([other_goodall, "--version"])

    run_goodall(["doctor"], runner)

    goodall_calls = []
    for command in runner.calls:
        if command.arguments[-1] == "--version":
            goodall_calls.append(command)
    assert [command.arguments for command in goodall_calls] == [GOODALL_VERSION, [other_goodall, "--version"]]
    for command in goodall_calls:
        assert command.output == OutputMode.DISCARD
        assert command.timeout_seconds <= 5


def test_hooks_only_in_a_project_s_settings_do_not_count(healthy_account: EvalAccount, tmp_path: Path) -> None:
    # A project's hooks gate Claude Code only inside that project's folder.
    healthy_account.claude_settings_file.unlink()
    project_settings = tmp_path / ".claude" / "settings.json"
    project_settings.parent.mkdir()
    project_settings.write_text(json.dumps(claude_code_settings()))

    _, document = doctor_json()

    assert failure_kinds(document, "claude_code.hooks_installed") == ["claude_code_settings_missing"]


@pytest.mark.parametrize("shape", ["hooks not a table", "event not a list", "command not text", "settings a list"])
def test_hooks_in_a_shape_claude_code_would_not_run_fail_without_crashing(
    healthy_account: EvalAccount, shape: str
) -> None:
    settings: object = claude_code_settings()
    assert isinstance(settings, dict)
    if shape == "hooks not a table":
        settings["hooks"] = ["UserPromptSubmit"]
    elif shape == "event not a list":
        hooks_of(settings)["UserPromptSubmit"] = "goodall hook UserPromptSubmit"  # type: ignore[assignment]
    elif shape == "command not text":
        hooks_of(settings)["UserPromptSubmit"] = [{"hooks": [{"type": "command", "command": 7}]}]
    else:
        settings = [settings]
    healthy_account.claude_settings_file.write_text(json.dumps(settings))

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert check_document(document, "claude_code.hooks_installed")["status"] == "fail"


def test_no_value_from_claude_code_s_settings_is_ever_shown(healthy_account: EvalAccount) -> None:
    # A goodall path that holds a token, and that does not start, so it
    # would be the first thing a careless message quoted.
    secret_path = f"/nonexistent-goodall-test/{SYNTHETIC_SETTINGS_KEY}/goodall"
    healthy_account.write_claude_settings(claude_code_settings(goodall_program=secret_path))
    runner = healthy_runner()
    runner.answer_not_found([secret_path, "--version"])

    _, standard_output, standard_error = run_goodall(["doctor"], runner)
    _, json_output, _ = run_goodall(["doctor", "--json"], runner)

    for printed in [standard_output, standard_error, json_output]:
        assert SYNTHETIC_SETTINGS_KEY not in printed


# ActivityWatch (ADR 0016). When the eval config includes it, local settings
# must hold the eval account's ActivityWatch port and the identifier its
# server reported. Whether ActivityWatch answers is a later check
# (goodall-ayy.6); this one reads the two files only. The identifier is
# synthetic.
EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT = VALID_EVAL_CONFIG_TEXT.replace(
    "schema_version = 2\n", "schema_version = 2\nactivitywatch = true\n"
)
ACTIVITYWATCH_PORT_LINE = "activitywatch_port = 5610\n"
ACTIVITYWATCH_DEVICE_ID_LINE = 'activitywatch_device_id = "8d3f2c1e-4b5a-4c6d-9e7f-0a1b2c3d4e5f"\n'
ACTIVITYWATCH_CHECK = "settings.activitywatch_settings_recorded"


def test_an_eval_with_activitywatch_and_both_settings_recorded_passes(healthy_account: EvalAccount) -> None:
    healthy_account.eval_config_file.write_text(EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT)
    healthy_account.settings_file.write_text(
        healthy_account.settings_text() + ACTIVITYWATCH_PORT_LINE + ACTIVITYWATCH_DEVICE_ID_LINE
    )

    exit_code, document = doctor_json(activitywatch_runner())

    assert exit_code == exit_codes.SUCCESS
    assert statuses(document)[ACTIVITYWATCH_CHECK] == "pass"


def test_an_eval_with_activitywatch_fails_doctor_naming_each_missing_setting_and_how_to_find_it(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.eval_config_file.write_text(EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT)

    exit_code, standard_output, _ = run_goodall(["doctor"])
    json_exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert json_exit_code == exit_codes.ERROR
    assert statuses(document)[ACTIVITYWATCH_CHECK] == "fail"
    assert failure_kinds(document, ACTIVITYWATCH_CHECK) == ["activitywatch_settings_missing"]
    report = " ".join(standard_output.split())
    assert "activitywatch_port" in report
    assert "activitywatch_device_id" in report
    assert "/api/0/info" in report
    assert str(healthy_account.settings_file) in report


def test_an_eval_with_activitywatch_names_only_the_setting_that_is_missing(healthy_account: EvalAccount) -> None:
    healthy_account.eval_config_file.write_text(EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT)
    healthy_account.settings_file.write_text(healthy_account.settings_text() + ACTIVITYWATCH_PORT_LINE)

    _, document = doctor_json()

    failures = check_document(document, ACTIVITYWATCH_CHECK)["failures"]
    assert isinstance(failures, list)
    assert "activitywatch_device_id" in failures[0]["what_happened"]
    assert "activitywatch_port" not in failures[0]["what_happened"]


def test_activitywatch_settings_in_an_eval_without_activitywatch_are_ignored(healthy_account: EvalAccount) -> None:
    # A contributor whose eval stops using ActivityWatch, or who set it up
    # early, is not asked to edit a file for a setting that has no effect.
    healthy_account.settings_file.write_text(
        healthy_account.settings_text() + ACTIVITYWATCH_PORT_LINE + ACTIVITYWATCH_DEVICE_ID_LINE
    )

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    assert statuses(document)[ACTIVITYWATCH_CHECK] == "pass"


def test_in_mixed_account_mode_doctor_says_how_to_add_activitywatch_and_asks_it_nothing_until_it_is_added(
    healthy_account: EvalAccount,
) -> None:
    # ADR 0021, amended 2026-12-12: in a mixed account ActivityWatch is part
    # of the record once goodall activitywatch add has recorded its port and
    # identifier. The eval config includes it here and local settings hold
    # neither, as after onboarding; that is not a failure.
    healthy_account.eval_config_file.write_text(EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT)
    healthy_account.settings_file.write_text(healthy_account.settings_text() + 'account_mode = "mixed"\n')

    # healthy_runner() knows no curl, so asking ActivityWatch anything fails the test.
    exit_code, standard_output, _ = run_goodall(["doctor"])
    _, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    assert statuses(document)[ACTIVITYWATCH_CHECK] == "pass"
    for check_id in statuses(document):
        if check_id.startswith("activitywatch."):
            assert statuses(document)[check_id] == "pass", check_id
    report = " ".join(standard_output.split())
    assert "it has not been added in this account" in report
    assert "goodall activitywatch add" in report
    assert "This eval does not include ActivityWatch" not in report


def test_a_broken_eval_config_skips_the_activitywatch_settings_check(healthy_account: EvalAccount) -> None:
    healthy_account.eval_config_file.write_text("schema_version = 1\n")

    _, document = doctor_json()

    assert statuses(document)[ACTIVITYWATCH_CHECK] == "skip"


def test_the_default_activitywatch_port_fails_the_local_settings_check_with_the_reason(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.eval_config_file.write_text(EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT)
    healthy_account.settings_file.write_text(
        healthy_account.settings_text() + "activitywatch_port = 5600\n" + ACTIVITYWATCH_DEVICE_ID_LINE
    )

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert failure_kinds(document, "settings.local_settings_valid") == ["local_settings_activitywatch_default_port"]
    failures = check_document(document, "settings.local_settings_valid")["failures"]
    assert isinstance(failures, list)
    assert "every macOS user account" in failures[0]["why"]
    assert "such as 5610" in failures[0]["what_to_do_next"]


def test_an_activitywatch_identifier_pasted_in_the_wrong_shape_is_never_shown(healthy_account: EvalAccount) -> None:
    pasted_secret = "sk-ant-api03-SYNTHETICsyntheticSYNTHETIC"
    healthy_account.settings_file.write_text(
        healthy_account.settings_text() + ACTIVITYWATCH_PORT_LINE + f'activitywatch_device_id = "{pasted_secret}"\n'
    )

    _, standard_output, standard_error = run_goodall(["doctor"])
    _, json_output, json_error = run_goodall(["doctor", "--json"])

    for printed in [standard_output, standard_error, json_output, json_error]:
        assert "SYNTHETICsynthetic" not in printed


# ---------------------------------------------------------------------------
# The telemetry receiver of the active work block
# ---------------------------------------------------------------------------

RECEIVER_CHECK = "telemetry.receiver_running"

# The command `goodall start` runs the receiver with (goodall.capture.telemetry_receivers).
RECEIVER_COMMAND_START = [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"]


@pytest.fixture
def background_programs() -> Iterator[FakeBackgroundPrograms]:
    """The simulated background programs of one test, every one stopped when it ends."""
    programs = FakeBackgroundPrograms()
    yield programs
    programs.stop_all()


def runner_with(background_programs: FakeBackgroundPrograms) -> FakeRunner:
    """A healthy runner that sees the same simulated receivers as every other runner in the test."""
    runner = healthy_runner()
    runner.background = background_programs
    return runner


def start_work_block(
    background_programs: FakeBackgroundPrograms,
    make_receiver: Callable[[], SimulatedProgram] = InProcessTelemetryReceiver,
) -> None:
    """Run `goodall start`, as the contributor would, with `make_receiver` in place of the real receiver."""
    runner = runner_with(background_programs)
    runner.answer_background(RECEIVER_COMMAND_START, make_receiver)
    runner.answer_not_found(["claude", "--version"])
    exit_code, _, standard_error = run_goodall(["start"], runner)
    assert exit_code == exit_codes.SUCCESS, standard_error


def only_receiver(background_programs: FakeBackgroundPrograms) -> SimulatedProgram:
    [receiver] = background_programs.started.values()
    return receiver


def active_work_block_id(account: EvalAccount) -> str:
    marker = work_blocks.read_marker(account.log_directory)
    assert isinstance(marker, work_blocks.RunningWorkBlock)
    return marker.id


def test_with_no_work_block_active_the_receiver_check_passes_with_a_notice(healthy_account: EvalAccount) -> None:
    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    receiver_check = check_document(document, RECEIVER_CHECK)
    assert receiver_check["status"] == "pass"
    assert receiver_check["group"] == "Telemetry"
    assert receiver_check["note"] == (
        "No work block is active, so there is no receiver to check. Running goodall start begins a work block and its "
        "receiver."
    )


def test_the_running_receiver_of_the_active_work_block_passes(
    healthy_account: EvalAccount, background_programs: FakeBackgroundPrograms
) -> None:
    start_work_block(background_programs)

    exit_code, standard_output, _ = run_goodall(["doctor"], runner_with(background_programs))
    json_exit_code, document = doctor_json(runner_with(background_programs))

    assert exit_code == exit_codes.SUCCESS
    assert json_exit_code == exit_codes.SUCCESS
    assert "pass        The telemetry receiver is running for the active work block\n" in standard_output
    receiver_check = check_document(document, RECEIVER_CHECK)
    assert receiver_check["status"] == "pass"
    assert receiver_check["note"] is None
    assert receiver_check["failures"] == []


def test_a_receiver_that_stopped_warns_like_status_saying_goodall_start_starts_it_again(
    healthy_account: EvalAccount, background_programs: FakeBackgroundPrograms
) -> None:
    start_work_block(background_programs)
    receiver = only_receiver(background_programs)
    assert isinstance(receiver, InProcessTelemetryReceiver)
    receiver.crash()

    exit_code, standard_output, _ = run_goodall(["doctor"], runner_with(background_programs))
    json_exit_code, document = doctor_json(runner_with(background_programs))

    assert exit_code == exit_codes.SUCCESS
    assert json_exit_code == exit_codes.SUCCESS
    assert "warn        The telemetry receiver is running for the active work block" in standard_output
    receiver_check = check_document(document, RECEIVER_CHECK)
    assert receiver_check["status"] == "warn"
    assert failure_kinds(document, RECEIVER_CHECK) == ["telemetry_receiver_not_running"]
    assert isinstance(receiver_check["next_step"], str)
    assert receiver_check["next_step"].startswith("Run goodall start")
    failures = receiver_check["failures"]
    assert isinstance(failures, list)
    assert failures[0]["commands_to_try"] == ["goodall start"]


def test_an_active_work_block_whose_receiver_never_started_warns(
    healthy_account: EvalAccount, background_programs: FakeBackgroundPrograms
) -> None:
    # A port another program had, say: goodall start began the work block
    # and warned that the receiver did not start, so no receiver is recorded.
    start_work_block(background_programs, lambda: PretendProgram(exit_code=1, standard_error="port taken\n"))

    exit_code, document = doctor_json(runner_with(background_programs))

    assert exit_code == exit_codes.SUCCESS
    assert failure_kinds(document, RECEIVER_CHECK) == ["telemetry_receiver_not_running"]


def test_a_recorded_process_id_now_held_by_another_program_warns_as_not_goodall_s_receiver(
    healthy_account: EvalAccount, background_programs: FakeBackgroundPrograms
) -> None:
    start_work_block(background_programs)
    work_block_id = active_work_block_id(healthy_account)
    receiver_record = telemetry_capture.receiver_record_for(healthy_account.log_directory, work_block_id)
    assert receiver_record is not None
    # The receiver ended and its process id went to another program, here
    # the test itself: same id, a different start time.
    stranger = BackgroundProgram(os.getpid(), "Thu Jan  1 00:00:00 1970", ("python",))
    telemetry_capture.save_receiver_record(
        healthy_account.log_directory,
        telemetry_capture.ReceiverRecord(
            work_block_id, receiver_record.port, receiver_record.started_at, stranger.as_json()
        ),
    )

    exit_code, document = doctor_json(runner_with(background_programs))

    assert exit_code == exit_codes.SUCCESS
    assert failure_kinds(document, RECEIVER_CHECK) == ["telemetry_receiver_not_ours"]
    receiver_check = check_document(document, RECEIVER_CHECK)
    assert isinstance(receiver_check["next_step"], str)
    assert receiver_check["next_step"].startswith("Run goodall start")


def test_a_running_receiver_that_does_not_hold_its_receipt_log_warns(
    healthy_account: EvalAccount, background_programs: FakeBackgroundPrograms
) -> None:
    # The recorded process is running, but it is not writing this work
    # block's receipt log: its telemetry folder was moved away while it ran.
    start_work_block(background_programs)
    work_block_id = active_work_block_id(healthy_account)
    telemetry_directory = telemetry_capture.TelemetryFiles(
        healthy_account.log_directory, work_block_id
    ).telemetry_directory
    telemetry_directory.rename(telemetry_directory.with_name("moved-away"))
    telemetry_capture.make_telemetry_directory(healthy_account.log_directory, work_block_id)

    exit_code, document = doctor_json(runner_with(background_programs))

    assert exit_code == exit_codes.SUCCESS
    assert failure_kinds(document, RECEIVER_CHECK) == ["telemetry_receiver_not_writing"]
    receiver_check = check_document(document, RECEIVER_CHECK)
    assert isinstance(receiver_check["next_step"], str)
    assert "goodall stop" in receiver_check["next_step"]


@pytest.mark.parametrize("receiver_state", ["running", "stopped"])
def test_doctor_changes_nothing_and_notes_nothing_while_a_work_block_is_active(
    healthy_account: EvalAccount, background_programs: FakeBackgroundPrograms, tmp_path: Path, receiver_state: str
) -> None:
    start_work_block(background_programs)
    if receiver_state == "stopped":
        receiver = only_receiver(background_programs)
        assert isinstance(receiver, InProcessTelemetryReceiver)
        receiver.crash()
    work_block_id = active_work_block_id(healthy_account)
    before = snapshot_of_every_file(tmp_path)

    run_goodall(["doctor"], runner_with(background_programs))
    run_goodall(["doctor", "--json"], runner_with(background_programs))

    assert snapshot_of_every_file(tmp_path) == before
    # The hook and goodall status note a receiver found down; doctor does not.
    assert not telemetry_capture.receiver_was_noted_down(healthy_account.log_directory, work_block_id)
    # Nor does it start or stop anything.
    assert only_receiver(background_programs).is_running() == (receiver_state == "running")


def test_doctor_tries_the_receipt_log_lock_only_while_the_recorded_receiver_runs(
    healthy_account: EvalAccount, background_programs: FakeBackgroundPrograms, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A receiver starting again takes the lock without waiting, so doctor
    # holding it even for a moment could stop it from starting. While the
    # recorded receiver runs it already holds the lock, so trying it takes
    # nothing; once it has stopped, doctor must not try at all.
    start_work_block(background_programs)
    receiver = only_receiver(background_programs)
    assert isinstance(receiver, InProcessTelemetryReceiver)
    receiver.crash()
    lock_attempts: list[int] = []
    real_flock = fcntl.flock

    def counting_flock(file_descriptor: int, operation: int) -> None:
        lock_attempts.append(operation)
        real_flock(file_descriptor, operation)

    monkeypatch.setattr(fcntl, "flock", counting_flock)

    doctor_json(runner_with(background_programs))

    assert lock_attempts == []


# The ActivityWatch checks (ADR 0016, goodall-ayy.6). Goodall asks the
# eval account's ActivityWatch with credential-free `curl` requests through
# the runner, and the fake runner scripts the answers. The answers are
# synthetic and shaped as ActivityWatch's source says its servers answer
# (not recorded from a running copy): /info holds a device_id; /buckets is
# an object keyed by bucket id; a bucket's events come newest first. The
# window titles, page addresses, hostnames and identifiers below are
# synthetic and must never be printed.
ACTIVITYWATCH_ORIGIN = "http://127.0.0.1:5610"
ACTIVITYWATCH_DEVICE_ID = "8d3f2c1e-4b5a-4c6d-9e7f-0a1b2c3d4e5f"
ACTIVITYWATCH_OTHER_DEVICE_ID = "11111111-2222-4333-8444-555555555555"
SYNTHETIC_WINDOW_TITLE = "SYNTHETIC-TITLE-quarterly-numbers.xlsx"
SYNTHETIC_PAGE_ADDRESS = "https://synthetic.example/private/SYNTHETIC-PAGE"
SYNTHETIC_HOSTNAME = "synthetic-hostname-7"
WINDOW_BUCKET_ID = f"aw-watcher-window_{SYNTHETIC_HOSTNAME}"
AFK_BUCKET_ID = f"aw-watcher-afk_{SYNTHETIC_HOSTNAME}"
BROWSER_BUCKET_ID = f"aw-watcher-web-chrome_{SYNTHETIC_HOSTNAME}"
ACTIVITYWATCH_NOW = datetime(2026, 11, 18, 12, 0, 0, tzinfo=UTC)

SERVER_CHECK = "activitywatch.server_is_this_accounts"
BUCKETS_CHECK = "activitywatch.window_and_afk_buckets_exist"
RECENT_CHECK = "activitywatch.afk_bucket_is_recent"
BROWSER_CHECK = "activitywatch.no_browser_watcher"
STARTED_AT_SIGN_IN_CHECK = "activitywatch.started_at_sign_in"
# The checks that ask ActivityWatch; STARTED_AT_SIGN_IN_CHECK only reads files, and waits for none of them.
ALL_ACTIVITYWATCH_CHECKS = [SERVER_CHECK, BUCKETS_CHECK, RECENT_CHECK, BROWSER_CHECK]


def curl_command(path: str) -> list[str]:
    """The exact `curl` goodall runs to ask ActivityWatch's local server for `path`."""
    return [
        "curl",
        "--disable",
        "--silent",
        "--fail",
        "--noproxy",
        "*",
        "--max-time",
        "3",
        f"{ACTIVITYWATCH_ORIGIN}{path}",
    ]


def bucket_description(bucket_id: str, bucket_type: str) -> dict[str, object]:
    """One bucket as ActivityWatch lists it, with a hostname goodall must never show."""
    return {
        "id": bucket_id,
        "created": "2026-11-01T08:00:00+00:00",
        "name": None,
        "type": bucket_type,
        "client": "synthetic-watcher",
        "hostname": SYNTHETIC_HOSTNAME,
        "data": {},
    }


def afk_event(ended_ago: timedelta) -> dict[str, object]:
    """The newest event of an AFK bucket: it lasted 30 seconds and ended `ended_ago` before now."""
    started = ACTIVITYWATCH_NOW - ended_ago - timedelta(seconds=30)
    return {"id": 99, "timestamp": started.isoformat(), "duration": 30.0, "data": {"status": "not-afk"}}


def activitywatch_runner(
    device_id: str = ACTIVITYWATCH_DEVICE_ID,
    bucket_types: tuple[str, ...] = ("currentwindow", "afkstatus"),
    afk_events: list[dict[str, object]] | None = None,
) -> FakeRunner:
    """A healthy fake runner that also answers for an ActivityWatch that has buckets of `bucket_types`."""
    if afk_events is None:
        afk_events = [afk_event(timedelta(seconds=20))]
    runner = healthy_runner()
    info = {"hostname": SYNTHETIC_HOSTNAME, "device_id": device_id, "version": "v0.14.3"}
    runner.answer(curl_command("/api/0/info"), standard_output=json.dumps(info))
    bucket_ids = {"currentwindow": WINDOW_BUCKET_ID, "afkstatus": AFK_BUCKET_ID, "web.tab.current": BROWSER_BUCKET_ID}
    buckets: dict[str, object] = {}
    for bucket_type in bucket_types:
        buckets[bucket_ids[bucket_type]] = bucket_description(bucket_ids[bucket_type], bucket_type)
    runner.answer(curl_command("/api/0/buckets/"), standard_output=json.dumps(buckets))
    afk_events_path = f"/api/0/buckets/{AFK_BUCKET_ID}/events?limit=1"
    runner.answer(curl_command(afk_events_path), standard_output=json.dumps(afk_events))
    # A window event whose title and page address must never reach doctor.
    window_event = {
        "timestamp": "2026-11-18T11:59:00+00:00",
        "duration": 5.0,
        "data": {"app": "Safari", "title": SYNTHETIC_WINDOW_TITLE, "url": SYNTHETIC_PAGE_ADDRESS},
    }
    window_events_path = f"/api/0/buckets/{WINDOW_BUCKET_ID}/events?limit=1"
    runner.answer(curl_command(window_events_path), standard_output=json.dumps([window_event]))
    return runner


def activitywatch_agent_file(account: EvalAccount) -> Path:
    """goodall's LaunchAgent for ActivityWatch, in the account's own LaunchAgents folder."""
    return account.home_folder / "Library" / "LaunchAgents" / "io.github.lukert33.goodall.activitywatch.plist"


def activitywatch_own_agent_file(account: EvalAccount) -> Path:
    """The LaunchAgent ActivityWatch's own start-at-login option writes."""
    return account.home_folder / "Library" / "LaunchAgents" / "net.activitywatch.aw-qt.plist"


def include_activitywatch(account: EvalAccount) -> None:
    """Make the eval include ActivityWatch, with the port and identifier this account recorded and its LaunchAgent."""
    account.eval_config_file.write_text(EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT)
    account.settings_file.write_text(account.settings_text() + ACTIVITYWATCH_PORT_LINE + ACTIVITYWATCH_DEVICE_ID_LINE)
    agent_file = activitywatch_agent_file(account)
    agent_file.parent.mkdir(parents=True, exist_ok=True)
    agent_file.write_text(system_places.activitywatch_agent_text())


def run_doctor_at_noon(runner: FakeRunner) -> tuple[int, str, dict[str, object]]:
    """Run doctor twice with the clock fixed at ACTIVITYWATCH_NOW: return the exit code, the report and the JSON."""
    outputs = []
    for arguments in (["doctor"], ["doctor", "--json"]):
        standard_output = io.StringIO()
        standard_error = io.StringIO()
        terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
        exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: ACTIVITYWATCH_NOW)
        assert standard_error.getvalue() == ""
        outputs.append((exit_code, standard_output.getvalue()))
    assert outputs[0][0] == outputs[1][0]
    return outputs[0][0], outputs[0][1], json.loads(outputs[1][1])


def activitywatch_statuses(document: dict[str, object]) -> list[str]:
    """The status of each ActivityWatch check, in order."""
    found = []
    for check_id in ALL_ACTIVITYWATCH_CHECKS:
        found.append(statuses(document)[check_id])
    return found


def test_an_eval_without_activitywatch_passes_its_checks_with_a_note_and_never_asks_it_anything(
    healthy_account: EvalAccount,
) -> None:
    runner = healthy_runner()

    exit_code, report, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.SUCCESS
    assert activitywatch_statuses(document) == ["pass", "pass", "pass", "pass"]
    assert statuses(document)[STARTED_AT_SIGN_IN_CHECK] == "pass"
    assert "This eval does not include ActivityWatch" in " ".join(report.split())
    for command in runner.calls:
        assert command.arguments[0] != "curl"


def test_a_healthy_activitywatch_passes_every_check(healthy_account: EvalAccount) -> None:
    include_activitywatch(healthy_account)

    exit_code, _, document = run_doctor_at_noon(activitywatch_runner())

    assert exit_code == exit_codes.SUCCESS
    assert activitywatch_statuses(document) == ["pass", "pass", "pass", "pass"]
    assert statuses(document)[STARTED_AT_SIGN_IN_CHECK] == "pass"
    assert document["summary"] == {"passed": 37, "warned": 0, "failed": 0, "skipped": 0, "unverified": 1}


def test_a_missing_activitywatch_launch_agent_is_a_warning_with_a_next_step(healthy_account: EvalAccount) -> None:
    include_activitywatch(healthy_account)
    activitywatch_agent_file(healthy_account).unlink()

    exit_code, report, document = run_doctor_at_noon(activitywatch_runner())

    assert exit_code == exit_codes.SUCCESS
    assert statuses(document)[STARTED_AT_SIGN_IN_CHECK] == "warn"
    assert failure_kinds(document, STARTED_AT_SIGN_IN_CHECK) == ["activitywatch_launch_agent_missing"]
    message = " ".join(report.split())
    assert str(activitywatch_agent_file(healthy_account)) in message
    assert "goodall onboard again" in message


def test_activitywatchs_own_start_at_login_beside_goodalls_launch_agent_is_a_warning_and_left_alone(
    healthy_account: EvalAccount,
) -> None:
    include_activitywatch(healthy_account)
    own_agent_file = activitywatch_own_agent_file(healthy_account)
    own_agent_file.write_text("ActivityWatch's own LaunchAgent\n")
    agents_before = sorted(own_agent_file.parent.iterdir())
    runner = activitywatch_runner()

    exit_code, report, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.SUCCESS
    assert failure_kinds(document, STARTED_AT_SIGN_IN_CHECK) == ["activitywatch_own_start_at_login"]
    assert "Start at login" in " ".join(report.split())
    # Doctor changes nothing: ActivityWatch's file stays, and nothing was asked of launchd.
    assert own_agent_file.read_text() == "ActivityWatch's own LaunchAgent\n"
    assert sorted(own_agent_file.parent.iterdir()) == agents_before
    for command in runner.calls:
        assert command.arguments[0] not in ["/bin/launchctl", "/usr/bin/pgrep"]


def include_activitywatch_in_a_mixed_account(account: EvalAccount) -> None:
    """As `goodall activitywatch add` leaves a mixed account: the config, the port and identifier, no LaunchAgent."""
    account.eval_config_file.write_text(EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT)
    account.settings_file.write_text(
        account.settings_text() + MIXED_ACCOUNT_MODE_LINE + ACTIVITYWATCH_PORT_LINE + ACTIVITYWATCH_DEVICE_ID_LINE
    )


def test_in_mixed_account_mode_an_added_activitywatch_is_asked_as_in_a_dedicated_account(
    healthy_account: EvalAccount,
) -> None:
    include_activitywatch_in_a_mixed_account(healthy_account)
    runner = activitywatch_runner()

    _, report, document = run_doctor_at_noon(runner)

    assert activitywatch_statuses(document) == ["pass", "pass", "pass", "pass"]
    asked = [command.arguments[-1] for command in runner.calls if command.arguments[0] == "curl"]
    assert any(address.endswith("/api/0/info") for address in asked)
    assert any(address.endswith("/api/0/buckets/") for address in asked)
    assert "has not been added" not in " ".join(report.split())


def test_in_mixed_account_mode_an_added_activitywatch_that_does_not_answer_fails(
    healthy_account: EvalAccount,
) -> None:
    # Goodall copies a work block's time from whatever answers there, so nothing answering is nothing recorded.
    include_activitywatch_in_a_mixed_account(healthy_account)
    runner = healthy_runner()
    runner.answer(curl_command("/api/0/info"), exit_code=7)

    exit_code, _, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.ERROR
    assert statuses(document)[SERVER_CHECK] == "fail"


def test_in_mixed_account_mode_another_accounts_activitywatch_on_the_port_fails(
    healthy_account: EvalAccount,
) -> None:
    include_activitywatch_in_a_mixed_account(healthy_account)

    exit_code, _, document = run_doctor_at_noon(activitywatch_runner(device_id=ACTIVITYWATCH_OTHER_DEVICE_ID))

    assert exit_code == exit_codes.ERROR
    assert statuses(document)[SERVER_CHECK] == "fail"


def test_in_mixed_account_mode_no_activitywatch_launch_agent_is_expected(healthy_account: EvalAccount) -> None:
    # Goodall never starts ActivityWatch in a mixed account, so it writes no LaunchAgent there, and
    # ActivityWatch's own start-at-login option is the person's to use.
    include_activitywatch_in_a_mixed_account(healthy_account)
    own_agent_file = activitywatch_own_agent_file(healthy_account)
    own_agent_file.parent.mkdir(parents=True, exist_ok=True)
    own_agent_file.write_text("ActivityWatch's own LaunchAgent\n")

    _, report, document = run_doctor_at_noon(activitywatch_runner())

    assert statuses(document)[STARTED_AT_SIGN_IN_CHECK] == "pass"
    assert "goodall never starts ActivityWatch" in " ".join(report.split())


def test_in_mixed_account_mode_a_browser_watcher_is_the_persons_own_and_no_warning(
    healthy_account: EvalAccount,
) -> None:
    # ADR 0016's reason against the browser extension is that it cannot be given an eval account's port.
    # A person's own ActivityWatch is on the port the extension uses.
    include_activitywatch_in_a_mixed_account(healthy_account)
    runner = activitywatch_runner(bucket_types=("currentwindow", "afkstatus", "web.tab.current"))

    exit_code, _, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.SUCCESS
    assert statuses(document)[BROWSER_CHECK] == "pass"


def test_activitywatch_is_asked_only_through_credential_free_local_reads_that_skip_proxies(
    healthy_account: EvalAccount,
) -> None:
    include_activitywatch(healthy_account)
    runner = activitywatch_runner()

    run_doctor_at_noon(runner)

    curl_calls = []
    for command in runner.calls:
        if command.arguments[0] == "curl":
            curl_calls.append(command)
    assert len(curl_calls) >= 3
    for command in curl_calls:
        assert command.arguments[-1].startswith("http://127.0.0.1:5610/api/0/")
        # curl reads ~/.curlrc, which could add credentials or an output
        # file, unless --disable is its very first argument.
        assert command.arguments[1] == "--disable"
        assert "--show-error" not in command.arguments
        assert "--noproxy" in command.arguments
        assert command.timeout_seconds <= 5
        assert command.extra_environment == {}
        for write_or_credential_option in ["-X", "--request", "-d", "--data", "-H", "--header", "-u", "--user"]:
            assert write_or_credential_option not in command.arguments


def test_an_activitywatch_that_does_not_answer_fails_with_a_next_step_and_skips_the_rest(
    healthy_account: EvalAccount,
) -> None:
    include_activitywatch(healthy_account)
    runner = activitywatch_runner()
    runner.answer(curl_command("/api/0/info"), exit_code=7, standard_error="curl: (7) Failed to connect")

    exit_code, report, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.ERROR
    assert activitywatch_statuses(document) == ["fail", "skip", "skip", "skip"]
    assert failure_kinds(document, SERVER_CHECK) == ["activitywatch_not_answering"]
    message = " ".join(report.split())
    assert "Start ActivityWatch" in message
    assert str(healthy_account.settings_file) in message
    assert "activitywatch_port" in message
    assert check_document(document, BUCKETS_CHECK)["waiting_for_check_id"] == SERVER_CHECK


def test_an_activitywatch_that_times_out_fails_like_one_that_does_not_answer(healthy_account: EvalAccount) -> None:
    include_activitywatch(healthy_account)
    runner = activitywatch_runner()
    runner.answer_timed_out(curl_command("/api/0/info"))

    _, _, document = run_doctor_at_noon(runner)

    assert failure_kinds(document, SERVER_CHECK) == ["activitywatch_not_answering"]


def test_a_mac_without_curl_fails_the_activitywatch_check_saying_so(healthy_account: EvalAccount) -> None:
    include_activitywatch(healthy_account)
    runner = activitywatch_runner()
    runner.answer_not_found(curl_command("/api/0/info"))

    _, _, document = run_doctor_at_noon(runner)

    assert failure_kinds(document, SERVER_CHECK) == ["activitywatch_curl_unavailable"]


def test_something_else_answering_on_the_port_fails_without_showing_what_it_said(
    healthy_account: EvalAccount,
) -> None:
    include_activitywatch(healthy_account)
    runner = activitywatch_runner()
    runner.answer(curl_command("/api/0/info"), standard_output="<html>SYNTHETIC-OTHER-SERVER</html>")

    exit_code, report, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.ERROR
    assert failure_kinds(document, SERVER_CHECK) == ["activitywatch_answer_unfamiliar"]
    assert "SYNTHETIC-OTHER-SERVER" not in report + json.dumps(document)


def test_a_different_device_identifier_fails_and_says_how_to_record_the_new_one_without_showing_either(
    healthy_account: EvalAccount,
) -> None:
    include_activitywatch(healthy_account)
    runner = activitywatch_runner(device_id=ACTIVITYWATCH_OTHER_DEVICE_ID)

    exit_code, report, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.ERROR
    assert activitywatch_statuses(document) == ["fail", "skip", "skip", "skip"]
    assert failure_kinds(document, SERVER_CHECK) == ["activitywatch_device_id_changed"]
    message = " ".join(report.split())
    assert "Python and Rust" in message
    assert "data folder" in message
    assert "goodall onboard" in message
    printed = report + json.dumps(document)
    assert ACTIVITYWATCH_DEVICE_ID not in printed
    assert ACTIVITYWATCH_OTHER_DEVICE_ID not in printed


@pytest.mark.parametrize("missing_type", ["currentwindow", "afkstatus"])
def test_a_missing_window_or_afk_bucket_fails_and_says_which(healthy_account: EvalAccount, missing_type: str) -> None:
    include_activitywatch(healthy_account)
    present_types = tuple({"currentwindow", "afkstatus"} - {missing_type})
    runner = activitywatch_runner(bucket_types=present_types)

    exit_code, report, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.ERROR
    assert statuses(document)[BUCKETS_CHECK] == "fail"
    assert statuses(document)[RECENT_CHECK] == "skip"
    assert failure_kinds(document, BUCKETS_CHECK) == ["activitywatch_buckets_missing"]
    expected_word = "window" if missing_type == "currentwindow" else "AFK"
    assert expected_word in " ".join(report.split())


def test_an_afk_bucket_that_stopped_updating_is_a_warning_with_a_next_step(healthy_account: EvalAccount) -> None:
    include_activitywatch(healthy_account)
    runner = activitywatch_runner(afk_events=[afk_event(timedelta(minutes=11))])

    exit_code, report, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.SUCCESS
    assert activitywatch_statuses(document) == ["pass", "pass", "warn", "pass"]
    assert failure_kinds(document, RECENT_CHECK) == ["activitywatch_afk_bucket_stale"]
    assert "10 minutes" in " ".join(report.split())


def test_an_old_afk_bucket_listed_before_a_fresh_one_does_not_cause_a_stale_warning(
    healthy_account: EvalAccount,
) -> None:
    # A renamed Mac has an old and a new AFK bucket, because bucket ids
    # carry the hostname. Only the latest end time counts.
    include_activitywatch(healthy_account)
    old_afk_bucket_id = "aw-watcher-afk_synthetic-old-hostname"
    runner = activitywatch_runner()
    all_buckets = {
        old_afk_bucket_id: bucket_description(old_afk_bucket_id, "afkstatus"),
        WINDOW_BUCKET_ID: bucket_description(WINDOW_BUCKET_ID, "currentwindow"),
        AFK_BUCKET_ID: bucket_description(AFK_BUCKET_ID, "afkstatus"),
    }
    runner.answer(curl_command("/api/0/buckets/"), standard_output=json.dumps(all_buckets))
    stale_events = [afk_event(timedelta(days=30))]
    runner.answer(
        curl_command(f"/api/0/buckets/{old_afk_bucket_id}/events?limit=1"), standard_output=json.dumps(stale_events)
    )

    exit_code, report, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.SUCCESS
    assert statuses(document)[RECENT_CHECK] == "pass"
    assert "synthetic-old-hostname" not in report + json.dumps(document)


def test_every_afk_bucket_stale_is_still_a_warning(healthy_account: EvalAccount) -> None:
    include_activitywatch(healthy_account)
    old_afk_bucket_id = "aw-watcher-afk_synthetic-old-hostname"
    runner = activitywatch_runner(afk_events=[afk_event(timedelta(hours=2))])
    all_buckets = {
        old_afk_bucket_id: bucket_description(old_afk_bucket_id, "afkstatus"),
        WINDOW_BUCKET_ID: bucket_description(WINDOW_BUCKET_ID, "currentwindow"),
        AFK_BUCKET_ID: bucket_description(AFK_BUCKET_ID, "afkstatus"),
    }
    runner.answer(curl_command("/api/0/buckets/"), standard_output=json.dumps(all_buckets))
    stale_events = [afk_event(timedelta(days=30))]
    runner.answer(
        curl_command(f"/api/0/buckets/{old_afk_bucket_id}/events?limit=1"), standard_output=json.dumps(stale_events)
    )

    _, _, document = run_doctor_at_noon(runner)

    assert statuses(document)[RECENT_CHECK] == "warn"


def test_an_afk_bucket_whose_newest_event_ended_just_inside_the_limit_passes(healthy_account: EvalAccount) -> None:
    include_activitywatch(healthy_account)
    runner = activitywatch_runner(afk_events=[afk_event(timedelta(minutes=9, seconds=30))])

    _, _, document = run_doctor_at_noon(runner)

    assert statuses(document)[RECENT_CHECK] == "pass"


def test_an_afk_bucket_with_no_events_is_a_warning(healthy_account: EvalAccount) -> None:
    include_activitywatch(healthy_account)

    _, _, document = run_doctor_at_noon(activitywatch_runner(afk_events=[]))

    assert statuses(document)[RECENT_CHECK] == "warn"
    assert failure_kinds(document, RECENT_CHECK) == ["activitywatch_afk_bucket_stale"]


def test_an_afk_event_goodall_cannot_read_is_a_warning_that_shows_nothing_from_it(
    healthy_account: EvalAccount,
) -> None:
    include_activitywatch(healthy_account)
    odd_event = {"timestamp": "SYNTHETIC-NOT-A-TIME", "duration": 1.0, "data": {}}

    _, report, document = run_doctor_at_noon(activitywatch_runner(afk_events=[odd_event]))

    assert statuses(document)[RECENT_CHECK] == "warn"
    assert "SYNTHETIC-NOT-A-TIME" not in report + json.dumps(document)


def test_a_browser_watcher_bucket_is_a_warning_that_says_not_to_install_the_extension(
    healthy_account: EvalAccount,
) -> None:
    include_activitywatch(healthy_account)
    runner = activitywatch_runner(bucket_types=("currentwindow", "afkstatus", "web.tab.current"))

    exit_code, report, document = run_doctor_at_noon(runner)

    assert exit_code == exit_codes.SUCCESS
    assert activitywatch_statuses(document) == ["pass", "pass", "pass", "warn"]
    assert failure_kinds(document, BROWSER_CHECK) == ["activitywatch_browser_watcher_found"]
    message = " ".join(report.split())
    assert "ADR 0016" in message
    assert "extension" in message


def test_activitywatch_titles_pages_hostnames_and_identifiers_never_reach_doctors_text_or_json(
    healthy_account: EvalAccount,
) -> None:
    include_activitywatch(healthy_account)
    # Two runs, so a message of every kind is built: an identifier mismatch,
    # and then stale AFK data beside a browser watcher.
    mismatched = activitywatch_runner(device_id=ACTIVITYWATCH_OTHER_DEVICE_ID)
    stale_with_browser = activitywatch_runner(
        bucket_types=("currentwindow", "afkstatus", "web.tab.current"),
        afk_events=[afk_event(timedelta(hours=3))],
    )
    for runner in (mismatched, stale_with_browser):
        _, report, document = run_doctor_at_noon(runner)
        printed = report + json.dumps(document)
        for private_text in [
            SYNTHETIC_WINDOW_TITLE,
            SYNTHETIC_PAGE_ADDRESS,
            SYNTHETIC_HOSTNAME,
            ACTIVITYWATCH_DEVICE_ID,
            ACTIVITYWATCH_OTHER_DEVICE_ID,
        ]:
            assert private_text not in printed


def test_the_activitywatch_checks_wait_for_the_port_and_identifier_to_be_recorded(healthy_account: EvalAccount) -> None:
    healthy_account.eval_config_file.write_text(EVAL_CONFIG_WITH_ACTIVITYWATCH_TEXT)

    exit_code, _, document = run_doctor_at_noon(healthy_runner())

    assert exit_code == exit_codes.ERROR
    assert statuses(document)[ACTIVITYWATCH_CHECK] == "fail"
    assert activitywatch_statuses(document) == ["skip", "skip", "skip", "skip"]
    assert check_document(document, SERVER_CHECK)["waiting_for_check_id"] == ACTIVITYWATCH_CHECK


# ---------------------------------------------------------------------------
# Antigravity's hooks (goodall.setup.antigravity_checks)


def test_a_missing_antigravity_hooks_file_warns_that_antigravity_prompts_would_go_through_ungated(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.antigravity_hooks_file.unlink()

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    assert check_document(document, "antigravity.hooks_installed")["status"] == "warn"
    assert failure_kinds(document, "antigravity.hooks_installed") == ["antigravity_hooks_missing"]
    next_step = check_document(document, "antigravity.hooks_installed")["next_step"]
    assert isinstance(next_step, str)
    assert "goodall onboard" in next_step


def test_an_antigravity_hook_missing_for_one_event_warns_naming_it(healthy_account: EvalAccount) -> None:
    hooks = antigravity_hooks()
    entry = hooks["goodall"]
    assert isinstance(entry, dict)
    del entry["PreInvocation"]
    healthy_account.antigravity_hooks_file.write_text(json.dumps(hooks))

    _, document = doctor_json()

    detail = check_document(document, "antigravity.hooks_installed")["detail"]
    assert isinstance(detail, str)
    assert "PreInvocation" in detail
    assert "SessionStart" not in detail


def test_antigravity_hooks_turned_off_warn(healthy_account: EvalAccount) -> None:
    hooks = antigravity_hooks()
    entry = hooks["goodall"]
    assert isinstance(entry, dict)
    entry["enabled"] = False
    healthy_account.antigravity_hooks_file.write_text(json.dumps(hooks))

    _, document = doctor_json()

    assert failure_kinds(document, "antigravity.hooks_installed") == ["antigravity_hooks_turned_off"]


def test_an_antigravity_hooks_file_that_is_not_json_warns_by_line_number_without_showing_it(
    healthy_account: EvalAccount,
) -> None:
    healthy_account.antigravity_hooks_file.write_text(f'{{\n  "secret": {SYNTHETIC_SETTINGS_KEY}\n}}\n')

    _, document = doctor_json()

    assert failure_kinds(document, "antigravity.hooks_installed") == ["antigravity_hooks_file_unusable"]
    detail = check_document(document, "antigravity.hooks_installed")["detail"]
    assert isinstance(detail, str)
    assert "line 2" in detail
    assert SYNTHETIC_SETTINGS_KEY not in json.dumps(document)


# ---------------------------------------------------------------------------
# Hooks that fail open, and the switch that turns them off (goodall-kbl1)


def test_the_hooks_off_file_fails_doctor_saying_how_to_turn_the_hooks_back_on(healthy_account: EvalAccount) -> None:
    (healthy_account.config_directory / "hooks-off").touch()

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.ERROR
    assert failure_kinds(document, "claude_code.hooks_are_on") == ["goodall_hooks_turned_off"]
    next_step = check_document(document, "claude_code.hooks_are_on")["next_step"]
    assert isinstance(next_step, str)
    # The settings folder is inside the test's home folder, so it is shown
    # as a person types it.
    assert "rm ~/" in next_step
    assert next_step.count("hooks-off") == 1


def test_claude_code_hooks_written_by_an_older_goodall_warn_that_they_fail_closed(
    healthy_account: EvalAccount,
) -> None:
    settings = claude_code_settings()
    hooks_of(settings)["Stop"] = [{"hooks": [{"type": "command", "command": f"{HOOK_GOODALL} hook Stop"}]}]
    healthy_account.write_claude_settings(settings)

    exit_code, document = doctor_json()

    assert exit_code == exit_codes.SUCCESS
    assert failure_kinds(document, "claude_code.hooks_installed") == ["claude_code_hook_not_fail_open"]
    detail = check_document(document, "claude_code.hooks_installed")["detail"]
    assert isinstance(detail, str)
    assert "Stop" in detail
    assert "UserPromptSubmit" not in detail
    assert HOOK_GOODALL not in json.dumps(document)


def test_antigravity_hooks_written_by_an_older_goodall_warn_that_they_fail_closed(healthy_account: EvalAccount) -> None:
    hooks = antigravity_hooks()
    entry = hooks["goodall"]
    assert isinstance(entry, dict)
    entry["Stop"] = [{"type": "command", "command": f"{HOOK_GOODALL} hook antigravity Stop"}]
    healthy_account.antigravity_hooks_file.write_text(json.dumps(hooks))

    _, document = doctor_json()

    assert failure_kinds(document, "antigravity.hooks_installed") == ["antigravity_hook_not_fail_open"]
