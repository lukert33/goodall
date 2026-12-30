"""`goodall teardown`: remove what goodall installed or added for an eval, and never the eval's records.

Called by `cli.main`. Run without a flag it only shows the plan: each thing
it would remove, where it is, and every command it would run. With
`--remove-setup` it removes them, then commits a teardown record to the
record repo saying what it removed and when (goodall.capture.records). Run again
once everything is gone, it says there is nothing to remove and exits 0.
docs/setup/setup-by-hand.md ("Before you start") is the checklist around it.

What it removes, in this order (each is one `Removal`):

1. In the account it runs in, recording first, as **Quit goodall** does:
   an active work block is ended, and a pause cleared, by `goodall stop`,
   so no work block is left active once the hooks are gone. If that fails,
   nothing else is removed.
2. The menu bar icon, if it is running in this account. One started at
   sign-in by its LaunchAgent is stopped through launchd (`launchctl
   bootout`), because the LaunchAgent would otherwise start it again: it
   brings the icon back after any exit that is not clean, and a signal is
   not clean. One that `goodall start` opened is ended with `pkill`.
3. The LaunchAgents onboarding wrote in this account's own
   `~/Library/LaunchAgents`: ActivityWatch's, and the one that runs
   `goodall update --check` once a day (goodall-oxkk.5). Each is unloaded
   first when launchd has it. The update check's is left out of the
   teardown record, as the hooks-off file is: it is about goodall, not
   about the eval, and the record names only what the eval's setup was.
4. goodall's hooks in Claude Code's settings and its entry in
   Antigravity's hooks file. Every other hook and setting is kept as it
   was; an event whose only hooks were goodall's goes with them, as does
   a `hooks` table left empty, because goodall added them.
5. The first-sign-in-done marker, the hooks-off file, the update check's
   last answer (`update-check.json`), the update page (`update-page.html`), the env file and local settings, and
   goodall's settings folder if that leaves it empty.
   The hooks-off file (goodall.capture.hook_commands) is the switch that
   turns every goodall hook off; left behind, a later `goodall onboard`
   would start with its hooks off (goodall-wpiq). Goodall did not install
   it, so it is not one of the teardown record's items.
6. From an administrator account only, with `sudo` and the terminal handed
   over, as the administrator install does (goodall.setup.administrator_install):
   the two LaunchAgents, the PATH file and the staged files, then the
   staging folder. With `--include-installed-goodall` as well, goodall
   itself (`/usr/local/goodall`) and the menu bar icon
   (`/Applications/goodall.app`), last. Every path comes from
   goodall.setup.system_places.

What it never touches, and says so with each path: the record repo, the
log directory, and ActivityWatch's own data and settings (including the
port line onboarding added to them: the files are ActivityWatch's). They
are the person's to keep, export or delete. Nor goodall's own logs in
`~/Library/Logs/goodall`: they say what setup did, and are left for the
person to read or delete.

Decisions a reader would otherwise reverse-engineer:

- The terminal never asks a question (AGENTS.md invariant 9), so the
  consent is a flag typed on purpose, spelled out as `goodall delete
  --delete-captured-data` is, so nobody types it from habit. The plan exits
  0: it is what was asked for. `--json` says `"plan_only": true`.
- Local settings and the env file are removed. They are not records: they
  are not in the record repo or the log directory, which hold everything
  about an eval (invariant 1), and nothing in them is lost. Local settings
  say where this account's record repo and log directory are, which
  contributor the account is and its main workstream, all of which the
  records hold too (the eval config, each record's `contributor_id`), and
  ActivityWatch's port and identifier, which each ActivityWatch copy in the
  log directory holds. The env file holds only references into 1Password,
  never a secret (invariant 4); the secrets stay in 1Password. Running
  `goodall onboard` for the existing eval writes both again. Their
  variable names are shown first, in the step to revoke each secret.
- goodall itself and the menu bar icon are removed only with a second
  flag, because they serve every account on the Mac: the hooks and the
  first-run script of any other account that still uses goodall name them.
- In an account that is not an administrator, what the administrator
  install staged is left, with a warning that names an administrator
  account as the place to finish. The first-sign-in-done marker is then
  left too, because without it the eval account's next sign-in would set
  goodall up again from the staged answers
  (`keep_marker_while_first_sign_in_setup_is_staged`).
- The steps of winding an eval down that are the person's own are listed,
  and goodall does none of them: a final export (not built yet), revoking
  tokens and API keys, closing paid accounts and deleting the eval account.
  With `--account-steps` (and `--remove-setup`), once everything is removed
  goodall opens a page (goodall.surfaces.teardown_steps_page) where the
  person confirms or skips each, never in the terminal (ADR 0030), and the
  outcomes go into the teardown record. The final export is recorded as
  `not_built`. If no choices arrive, that is a warning and teardown still
  exits 0: what was removed stays removed and the steps stay by hand.
- The teardown record is written last, so it can say everything this run
  removed, using what local settings said before they were removed. It
  names what was removed by fixed words, never a path, because a path
  names the account. With no local settings in this account there is no
  record repo to write to; with a record repo already gone, that is said,
  and teardown still succeeds.
- A step that fails stops teardown, which exits 1; what was removed before
  it is said, and running the same command again removes only what is
  still there.
- Planning only reads: the files, and three programs that change nothing
  (`id -Gn`, `pgrep`, `launchctl print`).
"""

import copy
import json
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

from goodall.attribution.timeline_command import build_timeline_after_work_block
from goodall.capture import records, work_blocks
from goodall.capture.antigravity_hook import HOOKS_ENTRY_NAME, antigravity_hooks_file
from goodall.capture.claude_telemetry_settings import telemetry_environment
from goodall.capture.hook_commands import HOOKS_OFF_FILE_NAME
from goodall.capture.record_repo import RecordWriteOutcome, write_record
from goodall.capture.work_block_commands import Clock, run_stop
from goodall.core import exit_codes
from goodall.core.local_settings import (
    LocalSettings,
    LocalSettingsLocation,
    RelativeConfigDirectoryError,
    find_local_settings_location,
    read_local_settings_file,
    relative_config_directory_failure,
)
from goodall.core.runner import Command, OutputMode, Runner
from goodall.core.terminal import Failure, Terminal
from goodall.setup import activitywatch_setup, system_places
from goodall.setup.antigravity_checks import read_antigravity_hooks
from goodall.setup.claude_code_checks import claude_user_settings_file, read_claude_settings
from goodall.setup.env_files import EnvFileReading, read_env_file, variable_as_shown
from goodall.setup.onboard import goodall_commands_in, without_goodall_hooks, write_file_in_one_step
from goodall.setup.program_checks import ACCOUNT_GROUPS_COMMAND, ADMINISTRATOR_GROUPS
from goodall.setup.secrets_checks import ENV_FILE_NAME
from goodall.setup.sign_in import FIRST_SIGN_IN_DONE_FILE_NAME, SIGN_IN_LOG_IN_HOME
from goodall.setup.update_check import ANSWER_FILE_NAME as UPDATE_CHECK_ANSWER_FILE_NAME
from goodall.surfaces import menu_bar_icon, teardown_steps_page
from goodall.surfaces.update_page import PAGE_FILE_NAME as UPDATE_PAGE_FILE_NAME

# The flag that makes teardown remove anything, and the one that adds goodall itself.
CONFIRMING_FLAG = "--remove-setup"
INCLUDE_INSTALLED_FLAG = "--include-installed-goodall"
ACCOUNT_STEPS_FLAG = "--account-steps"

SUDO = "/usr/bin/sudo"
REMOVE = "/bin/rm"
REMOVE_FOLDER = "/bin/rmdir"
LAUNCHCTL = "/bin/launchctl"
PGREP = "/usr/bin/pgrep"
PKILL = "/usr/bin/pkill"

# How each run can end, as `--json` says it.
PLANNED = "planned"
NOTHING_TO_REMOVE = "nothing_to_remove"
REMOVED = "removed"
REJECTED = "rejected"
STOPPED = "stopped"


def confirm_command(include_installed_goodall: bool) -> str:
    """The exact command that removes what the plan shows."""
    command = f"goodall teardown {CONFIRMING_FLAG}"
    if include_installed_goodall:
        command += f" {INCLUDE_INSTALLED_FLAG}"
    return command


# The steps a removal is made of. Each is a small record, so the plan holds
# exactly what will be done, and removing does only that.


@dataclass(frozen=True)
class StopRecording:
    """Run `goodall stop`, which ends the active work block, or clears a pause, and says what it did."""


@dataclass(frozen=True)
class RunCommand:
    """Run one program through the runner."""

    command: Command


@dataclass(frozen=True)
class WriteFile:
    """Write `text` to `path` with permissions `mode`, replacing the file in one step."""

    path: Path
    text: str
    mode: int


@dataclass(frozen=True)
class RemoveFile:
    """Remove one file of this account's."""

    path: Path


@dataclass(frozen=True)
class RemoveFolderIfEmpty:
    """Remove one folder of this account's, only if nothing is left in it."""

    path: Path


Step = StopRecording | RunCommand | WriteFile | RemoveFile | RemoveFolderIfEmpty


@dataclass(frozen=True)
class Removal:
    """One thing teardown would remove or end, and how.

    `id` is stable, for agents: one of records.TEARDOWN_ITEMS for a file or
    folder goodall installed or added for the eval, "hooks_off_file" for
    the switch a person or agent may have made, "update_check_agent",
    "update_check_answer" and "update_page" for what is about goodall rather than the eval,
    which the teardown record leaves out, or "recording" and "menu_bar_icon" for
    what is ended rather than removed. `what` names it for a person; `path` is where it is, or None
    for recording.
    """

    id: str
    what: str
    path: Path | None
    details: list[str]
    steps: list[Step]

    @property
    def shown_commands(self) -> list[str]:
        """Every command this removal runs, as a person would type it."""
        commands = []
        for step in self.steps:
            if isinstance(step, StopRecording):
                commands.append("goodall stop")
            if isinstance(step, RunCommand):
                commands.append(step.command.as_typed)
        return commands

    def as_json(self, done: bool) -> dict[str, object]:
        """This removal as `--json` shows it; `done` says whether this run made it."""
        path = None
        if self.path is not None:
            path = str(self.path)
        return {
            "id": self.id,
            "what": self.what,
            "path": path,
            "details": list(self.details),
            "commands": self.shown_commands,
            "done": done,
        }


@dataclass(frozen=True)
class Kept:
    """Something teardown never touches, and where it is."""

    id: str
    what: str
    path: Path

    def as_json(self) -> dict[str, object]:
        return {"id": self.id, "what": self.what, "path": str(self.path)}


@dataclass(frozen=True)
class ByHandStep:
    """One step of winding an eval down that is the person's own, and that goodall does not do."""

    id: str
    what: str

    def as_json(self) -> dict[str, object]:
        return {"id": self.id, "what": self.what}


@dataclass
class TeardownPlan:
    """Everything one run would remove, keep and leave, worked out by reading only.

    `left_in_place` names, from records.TEARDOWN_ITEMS, what is there and
    will not be removed. `notes` are sentences about it that need no action;
    `warnings` need one. `local_settings` are as they were before teardown,
    for the record it writes at the end.
    """

    removals: list[Removal] = field(default_factory=list)
    kept: list[Kept] = field(default_factory=list)
    by_hand: list[ByHandStep] = field(default_factory=list)
    left_in_place: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    warnings: list[Failure] = field(default_factory=list)
    privileged: bool = False
    local_settings: LocalSettings | None = None


@dataclass
class TeardownReport:
    """What one run came to, rendered once as text or as JSON."""

    plan_only: bool
    outcome: str
    include_installed_goodall: bool
    plan: TeardownPlan = field(default_factory=TeardownPlan)
    done_ids: list[str] = field(default_factory=list)
    account_steps: list[records.AccountStep] | None = None
    record: RecordWriteOutcome | None = None
    warnings: list[Failure] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)

    def as_json(self) -> dict[str, object]:
        """The stable `--json` document: the same keys whatever the outcome."""
        changes = []
        for removal in self.plan.removals:
            changes.append(removal.as_json(removal.id in self.done_ids))
        kept = []
        for kept_item in self.plan.kept:
            kept.append(kept_item.as_json())
        by_hand = []
        for step in self.plan.by_hand:
            by_hand.append(step.as_json())
        record = None
        if self.record is not None and self.record.written:
            record = {"path": str(self.record.path), "committed": self.record.committed}
        confirm = None
        if self.outcome != NOTHING_TO_REMOVE:
            confirm = confirm_command(self.include_installed_goodall)
        account_steps = None
        if self.account_steps is not None:
            account_steps = []
            for account_step in self.account_steps:
                account_steps.append({"step": account_step.step, "outcome": account_step.outcome})
        warnings = []
        for warning in [*self.plan.warnings, *self.warnings]:
            warnings.append(warning.as_json())
        failures = []
        for failure in self.failures:
            failures.append(failure.as_json())
        return {
            "plan_only": self.plan_only,
            "outcome": self.outcome,
            "confirm_command": confirm,
            "changes": changes,
            "left_in_place": list(self.plan.left_in_place),
            "kept": kept,
            "by_hand": by_hand,
            "account_steps": account_steps,
            "record": record,
            "warnings": warnings,
            "failures": failures,
        }


def run_teardown(
    terminal: Terminal,
    runner: Runner,
    clock: Clock,
    *,
    remove: bool,
    include_installed_goodall: bool,
    as_json: bool,
    account_steps: bool = False,
) -> int:
    """Plan, show, and with `remove` make the removals and record them; return the exit code.

    With `account_steps`, once everything is removed, the person confirms or
    skips each step that is their own on a page, and the outcomes go into
    the teardown record.
    """
    if account_steps and not remove:
        terminal.show_failures([account_steps_need_removal_failure()])
        return exit_codes.USAGE_ERROR
    planning = plan_teardown(runner, include_installed_goodall)
    if isinstance(planning, list):
        report = TeardownReport(not remove, REJECTED, include_installed_goodall, failures=planning)
        show_report(terminal, report, as_json)
        return exit_codes.ERROR
    plan = planning
    if not plan.removals:
        show_report(terminal, TeardownReport(not remove, NOTHING_TO_REMOVE, include_installed_goodall, plan), as_json)
        return exit_codes.SUCCESS
    if not as_json:
        show_plan(terminal, plan, remove)
    if not remove:
        show_report(terminal, TeardownReport(True, PLANNED, include_installed_goodall, plan), as_json)
        return exit_codes.SUCCESS

    # `goodall stop` prints as it goes; with --json its words go to standard
    # error, so standard output stays one JSON document.
    stop_terminal = terminal
    if as_json:
        stop_terminal = Terminal(terminal.standard_error, terminal.standard_error, terminal.standard_input)
    done_ids: list[str] = []
    failures: list[Failure] = []
    for removal in plan.removals:
        problem = make_removal(removal, stop_terminal, runner, clock)
        if problem is not None:
            failures.append(stopped_failure(removal, problem))
            break
        done_ids.append(removal.id)

    report = TeardownReport(False, REMOVED, include_installed_goodall, plan, done_ids, failures=failures)
    if failures:
        report.outcome = STOPPED
    elif account_steps:
        confirm_account_steps(report, stop_terminal, runner)
    record_teardown(report, runner, clock)
    show_report(terminal, report, as_json)
    if failures:
        return exit_codes.ERROR
    return exit_codes.SUCCESS


# ---------------------------------------------------------------------------
# Planning: work out what is there, reading only.


def plan_teardown(runner: Runner, include_installed_goodall: bool) -> TeardownPlan | list[Failure]:
    """Every removal, in the order it is made, or the failures that stop teardown before it changes anything."""
    try:
        location = find_local_settings_location()
    except RelativeConfigDirectoryError:
        return [relative_config_directory_failure()]
    failures: list[Failure] = []
    plan = TeardownPlan()
    if os.path.lexists(location.settings_file):
        reading = read_local_settings_file(location)
        if isinstance(reading, list):
            failures.extend(reading)
        else:
            plan.local_settings = reading

    if plan.local_settings is not None:
        stop = plan_stop_recording(plan.local_settings)
        if stop is not None:
            plan.removals.append(stop)
    icon = plan_quit_menu_bar_icon(runner)
    if icon is not None:
        plan.removals.append(icon)
    activitywatch_agent = plan_activitywatch_launch_agent(runner)
    if activitywatch_agent is not None:
        plan.removals.append(activitywatch_agent)
    update_check_agent = plan_update_check_launch_agent(runner)
    if update_check_agent is not None:
        plan.removals.append(update_check_agent)
    for hooks_reading in [plan_claude_code_hooks(), plan_antigravity_hooks()]:
        if isinstance(hooks_reading, Failure):
            failures.append(hooks_reading)
        elif hooks_reading is not None:
            plan.removals.append(hooks_reading)
    plan.removals.extend(plan_account_files(location))
    plan_system_places(plan, runner, include_installed_goodall)
    keep_marker_while_first_sign_in_setup_is_staged(plan)
    if failures:
        return failures

    plan.kept = kept_places(plan.local_settings)
    plan.by_hand = by_hand_steps(location)
    return plan


def plan_stop_recording(local_settings: LocalSettings) -> Removal | None:
    """End recording first, when a work block is active or recording is paused."""
    log_directory = local_settings.log_directory.path
    if work_blocks.read_marker(log_directory) is None and work_blocks.read_pause(log_directory) is None:
        return None
    details = [
        "ends the active work block cleanly, or clears the pause, as Quit goodall does, so no work block is "
        "left active once the hooks are gone",
        "if it cannot, goodall removes nothing else",
    ]
    return Removal("recording", "Recording", None, details, [StopRecording()])


def plan_quit_menu_bar_icon(runner: Runner) -> Removal | None:
    """Quit the menu bar icon if it is running in this account, so that launchd does not start it again.

    `pgrep -f` matches the helper's full path, because macOS keeps only the
    first 16 characters of a program's name, and `goodall-menu-bar-icon`
    is longer. `launchctl print` says whether the LaunchAgent started it.
    """
    account_id = str(os.getuid())
    program = str(system_places.menu_bar_icon_program())
    running = runner.run(Command([PGREP, "-U", account_id, "-f", program], output=OutputMode.DISCARD))
    if not running.succeeded:
        return None
    service = f"gui/{account_id}/{system_places.MENU_BAR_ICON_LABEL}"
    started_at_sign_in = runner.run(Command([LAUNCHCTL, "print", service], output=OutputMode.DISCARD))
    if started_at_sign_in.succeeded:
        command = Command([LAUNCHCTL, "bootout", service])
        details = [
            "it was started at sign-in by its LaunchAgent, so launchd stops it, and does not start it again until "
            "the next sign-in"
        ]
    else:
        command = Command([PKILL, "-U", account_id, "-f", program])
        details = ["it was opened by goodall start, so it is ended"]
    return Removal("menu_bar_icon", "Menu bar icon", Path(program), details, [RunCommand(command)])


def plan_activitywatch_launch_agent(runner: Runner) -> Removal | None:
    """Unload and remove the LaunchAgent onboarding wrote to keep ActivityWatch running (goodall.setup.system_places).

    goodall wrote it, so goodall removes it; ActivityWatch itself, its
    settings and everything it recorded are left alone. Unloading it first,
    when launchd has it, ends the ActivityWatch it started, because
    otherwise launchd would start it again after the file is gone, until the
    next sign-in. The person can open ActivityWatch from Applications again.
    """
    agent_file = system_places.activitywatch_agent_file()
    if not os.path.lexists(agent_file):
        return None
    steps: list[Step] = []
    details = [
        "goodall wrote it so that launchd starts ActivityWatch at sign-in and again after a crash",
        "ActivityWatch, its settings and everything it recorded stay",
    ]
    service = f"gui/{os.getuid()}/{system_places.ACTIVITYWATCH_LABEL}"
    loaded = runner.run(Command([LAUNCHCTL, "print", service], output=OutputMode.DISCARD))
    if loaded.succeeded:
        steps.append(RunCommand(Command([LAUNCHCTL, "bootout", service])))
        details.append("launchd has it loaded, so it is unloaded first, which ends the ActivityWatch it started")
    steps.append(RemoveFile(agent_file))
    return Removal("activitywatch_agent", "ActivityWatch LaunchAgent", agent_file, details, steps)


def plan_update_check_launch_agent(runner: Runner) -> Removal | None:
    """Unload and remove the LaunchAgent onboarding wrote to run `goodall update --check` once a day (goodall-oxkk.5).

    Unloaded first when launchd has it, as ActivityWatch's is, so launchd
    does not run the check again before the next sign-in.
    """
    agent_file = system_places.update_check_agent_file()
    if not os.path.lexists(agent_file):
        return None
    steps: list[Step] = []
    details = ["goodall wrote it so that launchd runs goodall update --check once a day"]
    service = f"gui/{os.getuid()}/{system_places.UPDATE_CHECK_LABEL}"
    loaded = runner.run(Command([LAUNCHCTL, "print", service], output=OutputMode.DISCARD))
    if loaded.succeeded:
        steps.append(RunCommand(Command([LAUNCHCTL, "bootout", service])))
        details.append("launchd has it loaded, so it is unloaded first")
    steps.append(RemoveFile(agent_file))
    return Removal("update_check_agent", "Update check LaunchAgent", agent_file, details, steps)


def plan_claude_code_hooks() -> Removal | Failure | None:
    """Take goodall's hooks and telemetry environment out of Claude Code's user settings, keeping all else.

    Traps: an event whose only hooks were goodall's is left out, because
    goodall added it; one the person had left empty themselves, and goodall
    then added to, goes too, which changes nothing Claude Code does. A
    telemetry variable goes only while it still holds the value goodall
    wrote (goodall.capture.claude_telemetry_settings); one the person
    changed since is theirs now. An `env` table that goodall's removal
    empties goes too.
    """
    settings_file = claude_user_settings_file()
    if not os.path.lexists(settings_file):
        return None
    reading = read_claude_settings(settings_file)
    if isinstance(reading, Failure):
        return reading
    settings = copy.deepcopy(reading)
    details = []

    hooks = reading.get("hooks")
    if isinstance(hooks, dict):
        kept_hooks: dict[str, object] = {}
        events_with_goodall = []
        for event, matcher_groups in hooks.items():
            if not isinstance(matcher_groups, list) or not goodall_commands_in(matcher_groups):
                kept_hooks[event] = matcher_groups
                continue
            events_with_goodall.append(event)
            other_groups = without_goodall_hooks(matcher_groups)
            if other_groups:
                kept_hooks[event] = other_groups
        if events_with_goodall:
            if kept_hooks:
                settings["hooks"] = kept_hooks
            else:
                del settings["hooks"]
            details.append(f"removes goodall's hooks on {', '.join(events_with_goodall)}")

    env = reading.get("env")
    if isinstance(env, dict):
        kept_env = dict(env)
        removed_variables = []
        for name, value in telemetry_environment().items():
            if kept_env.get(name) == value:
                del kept_env[name]
                removed_variables.append(name)
        if removed_variables:
            if kept_env:
                settings["env"] = kept_env
            else:
                del settings["env"]
            details.append(f"removes the telemetry settings goodall added: {', '.join(removed_variables)}")

    if not details:
        return None
    mode = stat.S_IMODE(settings_file.stat().st_mode)
    details.append("every other hook and setting in the file is kept, and the file is written back as indented JSON")
    text = json.dumps(settings, indent=2) + "\n"
    return Removal(
        "claude_code_hooks", "Claude Code hooks", settings_file, details, [WriteFile(settings_file, text, mode)]
    )


def plan_antigravity_hooks() -> Removal | Failure | None:
    """Take goodall's entry out of Antigravity's hooks file, keeping every other entry."""
    hooks_file = antigravity_hooks_file()
    reading = read_antigravity_hooks(hooks_file)
    if reading is None or isinstance(reading, Failure):
        return reading
    if HOOKS_ENTRY_NAME not in reading:
        return None
    hooks = copy.deepcopy(reading)
    del hooks[HOOKS_ENTRY_NAME]
    mode = stat.S_IMODE(hooks_file.stat().st_mode)
    details = [
        f"removes the entry named {HOOKS_ENTRY_NAME}",
        "every other entry in the file is kept, and the file is written back as indented JSON",
    ]
    text = json.dumps(hooks, indent=2) + "\n"
    return Removal("antigravity_hooks", "Antigravity hooks", hooks_file, details, [WriteFile(hooks_file, text, mode)])


def plan_account_files(location: LocalSettingsLocation) -> list[Removal]:
    """The marker, the hooks-off file, the update check's answer, the update page, the env file and local settings."""
    removals = []
    marker = location.config_directory / FIRST_SIGN_IN_DONE_FILE_NAME
    if os.path.lexists(marker):
        details = ["the note that first sign-in setup finished in this account"]
        removals.append(Removal("first_sign_in_marker", "First sign-in marker", marker, details, [RemoveFile(marker)]))
    hooks_off = location.config_directory / HOOKS_OFF_FILE_NAME
    if os.path.lexists(hooks_off):
        details = ["turns goodall's hooks off; a later goodall onboard would otherwise start with them off"]
        removals.append(Removal("hooks_off_file", "Hooks-off file", hooks_off, details, [RemoveFile(hooks_off)]))
    update_check_answer = location.config_directory / UPDATE_CHECK_ANSWER_FILE_NAME
    if os.path.lexists(update_check_answer):
        details = ["the last answer to whether a newer version of goodall exists"]
        removals.append(
            Removal(
                "update_check_answer",
                "Update check answer",
                update_check_answer,
                details,
                [RemoveFile(update_check_answer)],
            )
        )
    update_page = location.config_directory / UPDATE_PAGE_FILE_NAME
    if os.path.lexists(update_page):
        details = ["the page that says how an administrator installs a newer version of goodall"]
        removals.append(Removal("update_page", "Update page", update_page, details, [RemoveFile(update_page)]))
    env_file = location.config_directory / ENV_FILE_NAME
    if os.path.lexists(env_file):
        details = ["holds only references into the secrets manager, never a secret; the secrets stay there"]
        removals.append(Removal("env_file", "Env file", env_file, details, [RemoveFile(env_file)]))
    settings_file = location.settings_file
    if os.path.lexists(settings_file):
        details = [
            "says where the record repo and the log directory are, and which contributor this account is; the "
            "records hold the same, and goodall onboard for the existing eval writes it again",
            "goodall's settings folder goes too if nothing else is left in it",
        ]
        steps: list[Step] = [RemoveFile(settings_file), RemoveFolderIfEmpty(location.config_directory)]
        removals.append(Removal("local_settings", "Local settings", settings_file, details, steps))
    return removals


def plan_system_places(plan: TeardownPlan, runner: Runner, include_installed_goodall: bool) -> None:
    """Add what the administrator install put on the Mac: removed from an administrator account, else left.

    `id -Gn` is asked only when there is something an administrator would
    remove, so a Mac without the administrator install runs no program here.
    """
    staged_files = [
        ("first_run_agent", "First-run LaunchAgent", system_places.first_run_agent_file()),
        ("menu_bar_icon_agent", "Menu bar icon LaunchAgent", system_places.menu_bar_icon_agent_file()),
        ("paths_entry", "goodall on every account's PATH", system_places.paths_entry_file()),
        ("staged_answers", "Answers for the eval account", system_places.staged_answers_file()),
        ("first_run_script", "First-run script", system_places.first_run_script()),
    ]
    present_files = []
    for item_id, what, path in staged_files:
        if os.path.lexists(path):
            present_files.append((item_id, what, path))
    staging_folder = system_places.STAGING_FOLDER
    staging_folder_present = os.path.lexists(staging_folder)
    installed = [
        ("installed_goodall", "goodall, installed for every account", system_places.GOODALL_INSTALL_FOLDER),
        (
            "menu_bar_icon_application",
            "The menu bar icon",
            menu_bar_icon.APPLICATIONS_FOLDER / menu_bar_icon.APPLICATION_NAME,
        ),
    ]
    present_installed = []
    for item_id, what, path in installed:
        if os.path.lexists(path):
            present_installed.append((item_id, what, path))

    if present_installed and not include_installed_goodall:
        for item_id, _, _ in present_installed:
            plan.left_in_place.append(item_id)
        installed_paths = []
        for _, _, path in present_installed:
            installed_paths.append(str(path))
        plan.notes.append(
            f"goodall itself and the menu bar icon stay installed ({', '.join(installed_paths)}): every account on "
            f"this Mac that uses goodall runs them. To remove them too, from an administrator account, once no "
            f"account uses goodall, add {INCLUDE_INSTALLED_FLAG}."
        )
        present_installed = []
    if not present_files and not staging_folder_present and not present_installed:
        return

    if not is_administrator(runner):
        left_paths = []
        for item_id, _, path in present_files:
            plan.left_in_place.append(item_id)
            left_paths.append(path)
        if staging_folder_present:
            plan.left_in_place.append("staging_folder")
            left_paths.append(staging_folder)
        for item_id, _, path in present_installed:
            plan.left_in_place.append(item_id)
            left_paths.append(path)
        plan.warnings.append(needs_administrator_warning(left_paths, include_installed_goodall))
        return

    plan.privileged = True
    for item_id, what, path in present_files:
        details = ["owned by root, so it is removed with sudo"]
        command = privileged([REMOVE, "-f", str(path)])
        plan.removals.append(Removal(item_id, what, path, details, [RunCommand(command)]))
    if staging_folder_present:
        plan_staging_folder(plan, staging_folder, present_files)
    for item_id, what, path in present_installed:
        details = [
            "every account on this Mac that uses goodall runs it; their hooks and the first-run script stop working"
        ]
        command = privileged([REMOVE, "-rf", str(path)])
        plan.removals.append(Removal(item_id, what, path, details, [RunCommand(command)]))


def plan_staging_folder(plan: TeardownPlan, staging_folder: Path, present_files: list[tuple[str, str, Path]]) -> None:
    """Remove the staging folder once its two files are gone, unless it holds something goodall did not put there.

    `rmdir` removes only an empty folder, so even a file that arrived after
    planning is never removed with it.
    """
    goodall_names = {system_places.STAGED_ANSWERS_FILE_NAME, system_places.FIRST_RUN_SCRIPT_NAME}
    try:
        names_inside = set(os.listdir(staging_folder))
    except OSError:
        names_inside = {"(unreadable)"}
    if names_inside - goodall_names:
        plan.left_in_place.append("staging_folder")
        plan.warnings.append(staging_folder_not_empty_warning(staging_folder))
        return
    details = ["removed once the files in it are gone; rmdir removes only an empty folder"]
    command = privileged([REMOVE_FOLDER, str(staging_folder)])
    plan.removals.append(Removal("staging_folder", "Staging folder", staging_folder, details, [RunCommand(command)]))


def keep_marker_while_first_sign_in_setup_is_staged(plan: TeardownPlan) -> None:
    """Leave the first-sign-in-done marker while the staged answers stay, so the next sign-in sets nothing up again.

    `goodall sign-in` runs first sign-in setup again in the eval account
    whenever the marker is missing and the staged answers are there. With
    the marker kept, and local settings gone, the next sign-in sets nothing
    up and records nothing. Teardown run again once an administrator has
    removed the staged answers removes the marker too.
    """
    if not os.path.lexists(system_places.staged_answers_file()):
        return
    removal_ids = []
    for removal in plan.removals:
        removal_ids.append(removal.id)
    if "staged_answers" in removal_ids or "first_sign_in_marker" not in removal_ids:
        return
    kept_removals = []
    for removal in plan.removals:
        if removal.id != "first_sign_in_marker":
            kept_removals.append(removal)
    plan.removals = kept_removals
    plan.left_in_place.append("first_sign_in_marker")
    plan.notes.append(
        "The first sign-in marker stays until an administrator removes the staged first sign-in setup: without "
        "it, the next sign-in to the eval account would set goodall up again. Run this command again here "
        "afterwards to remove it."
    )


def is_administrator(runner: Runner) -> bool:
    """True when this account is an administrator account; False when it is not, or goodall cannot tell."""
    result = runner.run(Command(ACCOUNT_GROUPS_COMMAND))
    if not result.succeeded:
        return False
    for group_name in result.standard_output.split():
        if group_name in ADMINISTRATOR_GROUPS:
            return True
    return False


def privileged(arguments: list[str]) -> Command:
    """A command run with `sudo`, with the terminal handed over so macOS asks for the password itself."""
    return Command([SUDO, *arguments], output=OutputMode.HAND_OVER)


def kept_places(local_settings: LocalSettings | None) -> list[Kept]:
    """What teardown never touches, with where it is, so the person can keep, export or delete it."""
    kept = []
    if local_settings is not None:
        kept.append(Kept("record_repo", "Record repo", local_settings.record_repo.path))
        kept.append(Kept("log_directory", "Log directory", local_settings.log_directory.path))
    activitywatch_folder = activitywatch_setup.activitywatch_folder()
    if os.path.lexists(activitywatch_folder):
        kept.append(Kept("activitywatch_data", "ActivityWatch's own data", activitywatch_folder))
    logs_folder = Path.home() / SIGN_IN_LOG_IN_HOME.parent
    if os.path.lexists(logs_folder):
        kept.append(Kept("goodall_logs", "goodall's own logs", logs_folder))
    return kept


def by_hand_steps(location: LocalSettingsLocation) -> list[ByHandStep]:
    """The steps of winding an eval down that are the person's own. Goodall does none of them."""
    secrets = "the tokens and API keys this eval used"
    reading = read_env_file(location.config_directory / ENV_FILE_NAME)
    if isinstance(reading, EnvFileReading) and reading.entries:
        names = []
        for entry in reading.entries:
            names.append(variable_as_shown(entry.name))
        secrets = f"the tokens and API keys this eval used ({', '.join(names)} in the env file)"
    return [
        ByHandStep(
            "final_export",
            "Make a final export of the eval before deleting anything. Goodall's final export is not built yet; "
            "until it is, copy the record repo and the log directory somewhere safe.",
        ),
        ByHandStep(
            "revoke_secrets",
            f"Revoke {secrets}, in each service that issued them, then remove their items from 1Password.",
        ),
        ByHandStep("close_paid_accounts", "Close or downgrade any paid account opened for this eval."),
        ByHandStep(
            "delete_eval_account",
            "Delete the eval account, if this eval had one, once its records are safe: from an administrator "
            "account, in System Settings, Users & Groups. That deletes its home folder too.",
        ),
    ]


# ---------------------------------------------------------------------------
# Removing


def make_removal(removal: Removal, terminal: Terminal, runner: Runner, clock: Clock) -> str | None:
    """Make one removal's steps in order; None when all were made, else what went wrong."""
    for step in removal.steps:
        problem = make_step(step, terminal, runner, clock)
        if problem is not None:
            return problem
    return None


def make_step(step: Step, terminal: Terminal, runner: Runner, clock: Clock) -> str | None:
    """Make one step; None when it was made, else what went wrong."""
    if isinstance(step, StopRecording):
        if run_stop(terminal, runner, clock, timeline_builder=build_timeline_after_work_block) != exit_codes.SUCCESS:
            return "goodall stop did not end recording, for the reason it gives above"
        return None
    if isinstance(step, RunCommand):
        result = runner.run(step.command)
        if not result.succeeded:
            return result.problem or f"`{step.command.as_typed}` did not work"
        return None
    try:
        if isinstance(step, WriteFile):
            write_file_in_one_step(step.path, step.text, step.mode)
        elif isinstance(step, RemoveFile):
            step.path.unlink(missing_ok=True)
        else:
            remove_folder_if_empty(step.path)
    except OSError as error:
        return f"{error.strerror} ({error.filename})"
    return None


def remove_folder_if_empty(folder: Path) -> None:
    """Remove `folder` if nothing is in it; leave it, without a word, if anything is or it is gone."""
    try:
        folder.rmdir()
    except OSError:
        pass


def confirm_account_steps(report: TeardownReport, terminal: Terminal, runner: Runner) -> None:
    """Take the person through the steps that are their own, on a page; note the outcomes in `report`.

    Everything goodall removes is already removed, so this only adds to what
    teardown did: when no choices arrive, that is a warning and the steps
    stay by hand, and teardown still succeeds.
    """
    page_steps = []
    for step in report.plan.by_hand:
        page_steps.append(teardown_steps_page.PageStep(step.id, step.what, built=step.id != "final_export"))
    report.account_steps = teardown_steps_page.ask(terminal, runner, page_steps)
    if report.account_steps is None:
        report.warnings.append(account_steps_not_confirmed_warning())


def record_teardown(report: TeardownReport, runner: Runner, clock: Clock) -> None:
    """Commit a teardown record to the record repo, as the last step, when this run removed any file.

    Uses local settings as they were before teardown removed them. A record
    repo that is gone, or a record that git would not commit, is a warning:
    what was asked is done.
    """
    local_settings = report.plan.local_settings
    removed = []
    for item_id in records.TEARDOWN_ITEMS:
        if item_id in report.done_ids:
            removed.append(item_id)
    if local_settings is None or not removed:
        return
    record_repo = local_settings.record_repo.path
    if not record_repo.is_dir():
        report.warnings.append(record_repo_gone_warning(record_repo))
        return
    left_in_place = []
    for item_id in records.TEARDOWN_ITEMS:
        if item_id in report.plan.left_in_place:
            left_in_place.append(item_id)
    teardown = records.build_teardown(
        local_settings.contributor, clock(), removed, left_in_place, report.account_steps or ()
    )
    report.record = write_record(runner, record_repo, teardown)
    if not report.record.committed:
        report.warnings.extend(report.record.failures)


# ---------------------------------------------------------------------------
# What a person reads, or an agent parses


def show_plan(terminal: Terminal, plan: TeardownPlan, remove: bool) -> None:
    """Every removal, its details and every command, before any of it is done."""
    if remove:
        terminal.show_paragraph(
            "Removing what goodall installed or added for this eval, in this order. Goodall never removes the "
            "eval's records."
        )
    else:
        terminal.show_paragraph(
            f"Nothing has been removed. With {CONFIRMING_FLAG}, goodall removes what it installed or added for this "
            "eval, in this order, and never removes the eval's records:"
        )
    rows = []
    for removal in plan.removals:
        path = ""
        if removal.path is not None:
            path = str(removal.path)
        rows.append([removal.what, path])
    terminal.show_rows(["What", "Path"], rows)
    commands = []
    for removal in plan.removals:
        terminal.show_paragraph(f"{removal.what}: " + "; ".join(removal.details) + ".")
        commands.extend(removal.shown_commands)
    if commands:
        sentence = "Goodall runs these commands, in this order."
        if plan.privileged:
            sentence += (
                " Each one with sudo is handed the terminal, so macOS asks for the password you sign in to this Mac "
                "with; goodall never sees it."
            )
        terminal.show_paragraph(sentence)
        terminal.show_commands(tuple(commands), label_word="Runs")


def show_report(terminal: Terminal, report: TeardownReport, as_json: bool) -> None:
    """How the run ended: the JSON document, or the closing words, what is kept, what stays by hand, and warnings."""
    if as_json:
        terminal.write_json(report.as_json())
        return
    if report.outcome == REJECTED:
        terminal.show_failures(report.failures)
        return
    for note in report.plan.notes:
        terminal.show_paragraph(note)
    if report.outcome == NOTHING_TO_REMOVE:
        terminal.show_paragraph(
            "Nothing to remove: goodall's hooks, settings and files are not in this account, and nothing goodall "
            "can remove from here is left on this Mac."
        )
        terminal.show_warnings(report.plan.warnings)
        return
    if report.outcome == REMOVED:
        terminal.show_paragraph(f"Done. Goodall removed or ended the {len(report.done_ids)} things above.")
    if report.outcome == STOPPED:
        terminal.show_paragraph(f"Stopped after {len(report.done_ids)} of the {len(report.plan.removals)} above.")
    show_record(terminal, report)
    show_kept(terminal, report.plan.kept)
    if report.account_steps is None:
        show_by_hand(terminal, report.plan.by_hand)
    else:
        show_account_steps(terminal, report.plan.by_hand, report.account_steps)
    terminal.show_warnings([*report.plan.warnings, *report.warnings])
    terminal.show_failures(report.failures)
    if report.outcome == PLANNED:
        terminal.show_commands((confirm_command(report.include_installed_goodall),))


def show_record(terminal: Terminal, report: TeardownReport) -> None:
    """Where the teardown record is, when this run wrote one."""
    if report.record is None or not report.record.written:
        return
    committed = "committed in the record repo on this Mac"
    if not report.record.committed:
        committed = "written in the record repo but not committed yet; see below"
    terminal.show_paragraph(f"What it removed, and when, is recorded in {report.record.path}, {committed}.")


def show_kept(terminal: Terminal, kept: list[Kept]) -> None:
    """What goodall never removes, and where each is."""
    if not kept:
        return
    terminal.show_paragraph(
        "Goodall never removes these. They are the eval's records and ActivityWatch's own data, and yours to keep, "
        "export or delete:"
    )
    facts = []
    for kept_item in kept:
        facts.append((kept_item.what, str(kept_item.path)))
    terminal.show_facts(facts)


def show_by_hand(terminal: Terminal, by_hand: list[ByHandStep]) -> None:
    """The steps that are the person's own, numbered; goodall does none of them."""
    terminal.show_paragraph("Goodall does none of these; each is yours to do:")
    facts = []
    for number, step in enumerate(by_hand, start=1):
        facts.append((f"{number}.", step.what))
    terminal.show_facts(facts)


def show_account_steps(terminal: Terminal, by_hand: list[ByHandStep], outcomes: list[records.AccountStep]) -> None:
    """How each step that is the person's own ended; the ones not done stay listed as theirs to do."""
    words = {"confirmed": "you did this", "skipped": "skipped", "not_built": "not built yet"}
    terminal.show_paragraph("The steps that are yours, as you chose them on the page:")
    facts = []
    still_yours = []
    for number, step in enumerate(by_hand, start=1):
        outcome = "skipped"
        for account_step in outcomes:
            if account_step.step == step.id:
                outcome = account_step.outcome
        facts.append((f"{number}.", f"{words[outcome]}: {step.what}"))
        if outcome != "confirmed":
            still_yours.append(step.id)
    terminal.show_facts(facts)
    if still_yours:
        terminal.show_paragraph("Goodall does none of these. The ones not marked as done are still yours to do.")


# ---------------------------------------------------------------------------
# Failures and warnings. Each says what happened, why it matters and what to do next.


def needs_administrator_warning(paths: list[Path], include_installed_goodall: bool) -> Failure:
    shown_paths = []
    for path in paths:
        shown_paths.append(str(path))
    return Failure(
        kind="teardown_needs_administrator",
        what_happened=(
            f"Goodall left what the administrator install put on this Mac, because this is not an administrator "
            f"account: {', '.join(shown_paths)}."
        ),
        why=(
            "Only an administrator can remove files owned by root. Until they are gone, the first-run script and "
            "the menu bar icon still start at every sign-in to every account on this Mac."
        ),
        what_to_do_next="Sign in to an administrator account on this Mac and run this command there.",
        commands_to_try=(confirm_command(include_installed_goodall),),
    )


def staging_folder_not_empty_warning(staging_folder: Path) -> Failure:
    return Failure(
        kind="teardown_staging_folder_not_empty",
        what_happened=(
            f"Goodall left the staging folder {staging_folder}: it holds files goodall did not put there. "
            "Goodall's own two files in it are removed."
        ),
        why="Goodall removes only what it put on the Mac.",
        what_to_do_next=(
            "Look at what is in the folder. Once nothing in it is needed, remove it from an administrator account."
        ),
        commands_to_try=(f"sudo rm -r '{staging_folder}'",),
    )


def record_repo_gone_warning(record_repo: Path) -> Failure:
    return Failure(
        kind="teardown_record_repo_gone",
        what_happened=(
            f"No teardown record was written: the record repo is no longer at {record_repo}. Everything above was "
            "removed."
        ),
        why="Goodall records what teardown removed in the record repo, and only there.",
        what_to_do_next=(
            "Nothing needs doing for teardown. If you moved the record repo rather than deleting it, note in it "
            "yourself that teardown ran, and when."
        ),
    )


def stopped_failure(removal: Removal, problem: str) -> Failure:
    """Teardown stopped at one removal. Its name is shown as the plan's table writes it, never lowercased,
    because names such as ActivityWatch and Claude Code keep their capitals (goodall-7j9e)."""
    return Failure(
        kind="teardown_stopped",
        what_happened=f"Teardown stopped at {removal.what}: {problem}.",
        why=(
            "Goodall stops at the first step that does not work, so nothing is removed out of order. What was "
            "removed before it is listed above."
        ),
        what_to_do_next=(
            "Fix what is named above, then run the same command again: it removes only what is still there. If "
            "you mistyped a password, just run it again."
        ),
    )


def account_steps_need_removal_failure() -> Failure:
    """The usage failure for --account-steps without --remove-setup."""
    return Failure(
        kind="teardown_account_steps_need_removal",
        what_happened=f"{ACCOUNT_STEPS_FLAG} was given without {CONFIRMING_FLAG}. Nothing was changed.",
        why=(
            "The page that confirms the steps that are yours comes after goodall has removed what it installed, so "
            "it only makes sense with the removal."
        ),
        what_to_do_next=f"Add {CONFIRMING_FLAG}, or leave {ACCOUNT_STEPS_FLAG} off to see the plan.",
        commands_to_try=(f"goodall teardown {CONFIRMING_FLAG} {ACCOUNT_STEPS_FLAG}",),
    )


def account_steps_not_confirmed_warning() -> Failure:
    """The warning when the page's choices did not arrive: what teardown removed stays removed."""
    return Failure(
        kind="teardown_account_steps_not_confirmed",
        what_happened=(
            "No choices arrived from the teardown steps page, so the steps that are yours are not in the teardown "
            "record. Everything goodall removes is removed."
        ),
        why="Goodall can learn of your choices only from the file the page saves.",
        what_to_do_next="Do the steps listed above by hand. The record repo is unchanged by this.",
    )
