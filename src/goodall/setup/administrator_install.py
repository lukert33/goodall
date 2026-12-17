"""The administrator install: create the eval account and stage its first sign-in setup (ADR 0022).

Called by goodall.setup.onboard when an answers file with `[eval_account]
create = true` is used in any account other than the one it names; in
practice an administrator account. It does not set up the account it runs
in. It stages, where only root can change it, everything the eval account's
first sign-in needs (goodall.setup.system_places says where, and what each file
says), and creates the eval account with macOS's `sysadminctl`. The first
time someone signs in to that account, the first-run script runs
`goodall sign-in`, which sets the account up from the staged answers file
(goodall.setup.sign_in). docs/setup/administrator-install.md describes it for people,
with the assumptions not yet confirmed on a real Mac.

How it keeps its promises, and why:

- Every planned change, and every command it will run, is shown before the
  first one runs, and `--plan` shows the same and runs none. The terminal
  never asks (ADR 0012): supplying the answers file is the go-ahead.
- Goodall runs each privileged command itself (the owner's answer to Q84),
  through the runner with the terminal handed over, so `sudo` and
  `sysadminctl` ask for passwords themselves and goodall never sees, holds,
  stores or logs one. No password is ever on a command line, where every
  program on the Mac can read it: `-password -` and `-adminPassword -`
  make `sysadminctl` ask for each (sysadminctl -h).
- `-adminUser` names this account, so `sysadminctl` asks for this account's
  password. On a Mac with FileVault that does not give the new account a
  secure token (Q79, read on a real Mac on 2026-12-16; sysadminctl warns
  "No clear text password or interactive option was specified"), so the eval
  account cannot unlock the disk at startup: another account unlocks it
  first. What to do about that is goodall-nxxw.
- The account is created as a standard account: `sysadminctl` makes an
  administrator only when given `-admin`, which goodall never passes.
- Before anything runs, goodall checks that no account has the name, by
  the system's own account list (`dscl . -list /Users`, which only reads)
  and by the home folder a deleted account may have left behind.
- The staged files are copied into place with `install`, which sets their
  owner (root), group (wheel) and permissions as it copies, so there is no
  moment at which another account could change one.
- Order: the files are staged first and the account is created last. The
  staged answers file names the account, so if creating the account fails,
  running the same command again creates it, and once it exists a later
  run recognizes it as the one this install made rather than refusing it
  as taken.
- The first changes install what the eval account's first sign-in cannot
  work without, when it is missing: goodall itself where every account can
  run it and only root can change it, and the menu bar icon, which is the
  recording indicator (ADR 0021). A person who followed the README has
  only a goodall of their own, so goodall installs both from the clone it
  came from (goodall.setup.every_account_install says how and why). They come
  first so that a failure leaves nothing staged and no account made. A
  goodall that is there but that an account other than root can change is
  refused, not installed over: someone put it there, and goodall does not
  guess why.
- For an eval that includes ActivityWatch, the next change has Homebrew
  install it when it is not in the Applications folder
  (goodall.setup.activitywatch_application says how and why), again before
  anything is staged. Homebrew and the menu bar icon's build are the
  commands not run with `sudo`. Without Homebrew the install
  warns and goes on, because the eval account's first sign-in copes with a
  missing ActivityWatch. Only a new eval's answers say whether it includes
  ActivityWatch; for an existing eval that is in its record repo, which
  this account does not have, so nothing is installed.

Running it again is safe: a file already in place, with the same text,
owner and permissions, is "unchanged", and nothing is run for it.
"""

import os
import re
import stat
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from goodall.capture import activitywatch_launch_agent
from goodall.core import exit_codes
from goodall.core.local_settings import DEDICATED_ACCOUNT_MODE
from goodall.core.runner import Command, OutputMode, Runner
from goodall.core.terminal import Failure, Terminal
from goodall.setup import activitywatch_application, every_account_install, system_places
from goodall.setup.answers_file import Answers
from goodall.setup.program_checks import ACCOUNT_GROUPS_COMMAND, ADMINISTRATOR_GROUPS

SUDO = "/usr/bin/sudo"
SYSADMINCTL = "/usr/sbin/sysadminctl"
INSTALL = "/usr/bin/install"

# Lists every local account's short name, one per line, and changes nothing.
ACCOUNT_LIST_COMMAND = ["/usr/bin/dscl", ".", "-list", "/Users"]

# What a change does, as the plan and `--json` show it (the same words as
# goodall onboard's plan).
CREATE = "create"
CHANGE = "change"
UNCHANGED = "unchanged"

# The id of the change that has Homebrew install ActivityWatch.
ACTIVITYWATCH_CHANGE_ID = "activitywatch_application"
GOODALL_CHANGE_ID = "goodall_for_every_account"
MENU_BAR_ICON_CHANGE_ID = "menu_bar_icon_application"
EVAL_ACCOUNT_CHANGE_ID = "eval_account"

# Where a person reads about the install, and how to put goodall in place.
INSTALL_DOCUMENT = "docs/setup/administrator-install.md in goodall's documentation"


def applies_to(answers: Answers) -> bool:
    """True when these answers ask for the administrator install rather than setting up this account.

    In the account the answers name, the same file sets that account up as
    usual: that is what first sign-in setup does with the staged copy.
    """
    eval_account = answers.eval_account
    if eval_account is None or not eval_account.create:
        return False
    return eval_account.name != system_places.current_account_name()


@dataclass(frozen=True)
class PrivilegedChange:
    """One change the administrator install would make to the Mac, and the commands that make it.

    - `id` is stable, for agents; `what` names it for a person.
    - `action` is CREATE, CHANGE or UNCHANGED; an unchanged one has no commands.
    - `details` say what exactly it does.
    """

    id: str
    what: str
    path: Path
    action: str
    details: list[str] = field(default_factory=list)
    commands: list[Command] = field(default_factory=list)

    def as_json(self, done: bool) -> dict[str, object]:
        """This change as `--json` shows it: the same keys as goodall onboard's, and the commands."""
        commands = []
        for command in self.commands:
            commands.append(command.as_typed)
        return {
            "id": self.id,
            "what": self.what,
            "path": str(self.path),
            "action": self.action,
            "details": list(self.details),
            "commands": commands,
            "done": done,
        }


@dataclass(frozen=True)
class InstallReport:
    """What one run came to, in the same shape and outcomes as goodall onboard's report.

    `warnings` did not stop the install: today, only what a person should
    know about ActivityWatch (goodall.setup.activitywatch_application).
    """

    answers_file: Path
    plan_only: bool
    outcome: str
    changes: list[PrivilegedChange] = field(default_factory=list)
    done_ids: list[str] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)
    warnings: list[Failure] = field(default_factory=list)

    def as_json(self) -> dict[str, object]:
        changes = []
        for change in self.changes:
            changes.append(change.as_json(change.id in self.done_ids))
        failures = []
        for failure in self.failures:
            failures.append(failure.as_json())
        warnings = []
        for warning in self.warnings:
            warnings.append(warning.as_json())
        return {
            "answers_file": str(self.answers_file),
            "plan_only": self.plan_only,
            "outcome": self.outcome,
            "changes": changes,
            "warnings": warnings,
            "failures": failures,
        }


def run_administrator_install(
    terminal: Terminal, runner: Runner, answers: Answers, *, plan_only: bool, as_json: bool
) -> int:
    """Check, plan, show, and unless `plan_only` make the changes; return the exit code."""
    report = administrator_install_report(terminal, runner, answers, plan_only=plan_only, as_json=as_json)
    if report.outcome in ["rejected", "stopped"]:
        return exit_codes.ERROR
    return exit_codes.SUCCESS


def administrator_install_report(
    terminal: Terminal, runner: Runner, answers: Answers, *, plan_only: bool, as_json: bool
) -> InstallReport:
    """Do what `run_administrator_install` does, and return the report instead of the exit code.

    The setup page's waiting command needs the outcome: answers refused
    before anything changed ("rejected") can be corrected on the page that
    is still open, so it keeps waiting.
    """
    assert answers.eval_account is not None and answers.eval_account.name is not None
    account_name = answers.eval_account.name
    failures = check_ready(runner, answers)
    account_exists = False
    if not failures:
        account_reading = account_already_made(runner, account_name)
        if isinstance(account_reading, Failure):
            failures.append(account_reading)
        else:
            account_exists = account_reading
    if failures:
        report = InstallReport(answers.answers_file, plan_only, "rejected", failures=failures)
        show_report(terminal, report, account_name, as_json)
        return report

    # The files to copy into place are written first to a folder only this
    # account can open, and the folder goes when the run ends, so `--plan`
    # leaves nothing behind either.
    with tempfile.TemporaryDirectory(prefix="goodall-administrator-install-") as source_folder:
        changes = plan_changes(runner, answers, Path(source_folder), account_exists)
        if not as_json:
            show_plan(terminal, answers, changes, plan_only=plan_only)
        changes_to_make = []
        for change in changes:
            if change.action != UNCHANGED:
                changes_to_make.append(change)
        if plan_only:
            report = InstallReport(
                answers.answers_file, True, "planned", changes, warnings=activitywatch_warnings(answers)
            )
            show_report(terminal, report, account_name, as_json)
            return report
        if not changes_to_make:
            report = InstallReport(
                answers.answers_file, False, "nothing_to_change", changes, warnings=activitywatch_warnings(answers)
            )
            show_report(terminal, report, account_name, as_json)
            return report
        done_ids: list[str] = []
        if not as_json:
            show_before_first_command(terminal, changes_to_make)
        for step_number, change in enumerate(changes_to_make, start=1):
            if not as_json:
                show_step(terminal, step_number, len(changes_to_make), change, account_name)
            stopped_by = run_change(runner, change)
            if stopped_by is not None:
                report = InstallReport(answers.answers_file, False, "stopped", changes, done_ids, [stopped_by])
                show_report(terminal, report, account_name, as_json)
                return report
            done_ids.append(change.id)
    # Judged after the changes, so a version Homebrew has just installed is the one a warning is about.
    report = InstallReport(
        answers.answers_file, False, "applied", changes, done_ids, warnings=activitywatch_warnings(answers)
    )
    show_report(terminal, report, account_name, as_json)
    return report


def run_change(runner: Runner, change: PrivilegedChange) -> Failure | None:
    """Run one change's commands in order; None when all worked, else the failure that stops the install."""
    for command in change.commands:
        result = runner.run(command)
        if not result.succeeded:
            problem = result.problem or f"`{command.as_typed}` did not work"
            if change.id == ACTIVITYWATCH_CHANGE_ID:
                return activitywatch_application.homebrew_failed_failure(command, problem)
            if change.id in [GOODALL_CHANGE_ID, MENU_BAR_ICON_CHANGE_ID]:
                return every_account_install.install_failed_failure(change.what, command, problem)
            return stopped_failure(change, problem)
        # Homebrew can finish without an error and still leave nothing where goodall starts ActivityWatch from.
        if change.id == ACTIVITYWATCH_CHANGE_ID and not activitywatch_launch_agent.application_is_installed():
            return activitywatch_application.homebrew_left_nothing_failure(command)
    # So can uv and the menu bar icon's commands. Checked here because every later change relies on them.
    if change.id == GOODALL_CHANGE_ID:
        goodall_problem = describe_protection(runner, system_places.installed_goodall())
        if goodall_problem is not None:
            return every_account_install.goodall_install_left_nothing_failure(change.commands[0], goodall_problem)
    if change.id == MENU_BAR_ICON_CHANGE_ID and every_account_install.menu_bar_icon_is_missing():
        return every_account_install.menu_bar_icon_install_left_nothing_failure()
    return None


def includes_activitywatch(answers: Answers) -> bool:
    """True when these answers are for a new eval that includes ActivityWatch, in an eval account.

    In mixed account mode the ActivityWatch is the person's own, and
    goodall installs none (ADR 0021, amended 2026-12-12). An existing
    eval's choice is in its record repo, not in the answers (see the module
    docstring).
    """
    if answers.account_mode != DEDICATED_ACCOUNT_MODE or answers.new_eval is None:
        return False
    return answers.new_eval.activitywatch


def activitywatch_warnings(answers: Answers) -> list[Failure]:
    """What a person should know about this Mac's ActivityWatch, when the eval includes it; otherwise nothing."""
    if not includes_activitywatch(answers):
        return []
    return activitywatch_application.warnings_now()


# Checking that the Mac is ready, before anything is planned. Each check
# only looks.


def check_ready(runner: Runner, answers: Answers) -> list[Failure]:
    """Every reason the install cannot go ahead on this Mac, from this account, with these answers."""
    failures = []
    administrator_failure = check_administrator(runner)
    if administrator_failure is not None:
        failures.append(administrator_failure)
    installed_goodall = system_places.installed_goodall()
    if answers.goodall_program is not None and Path(answers.goodall_program) != installed_goodall:
        failures.append(hooks_goodall_not_for_every_account_failure(answers))
    # A goodall that is missing is installed by the first change; one that is there must be root's alone.
    if not every_account_install.goodall_is_missing():
        goodall_problem = describe_protection(runner, installed_goodall)
        if goodall_problem is not None:
            failures.append(goodall_not_protected_failure(goodall_problem))
    failures.extend(every_account_install.check_can_install(runner))
    return failures


def account_kind(runner: Runner) -> str:
    """ "administrator" or "standard" for the account goodall runs in, "unknown" when it cannot ask.

    The setup page starts from this (goodall.surfaces.setup_page), so a person
    in an administrator account is not offered "I already made it" as if it
    were a neutral choice. "unknown" makes the page ask, as it did before.
    """
    result = runner.run(Command(ACCOUNT_GROUPS_COMMAND))
    if not result.succeeded:
        return "unknown"
    for group_name in result.standard_output.split():
        if group_name in ADMINISTRATOR_GROUPS:
            return "administrator"
    return "standard"


def check_administrator(runner: Runner) -> Failure | None:
    """None when this account is an administrator account, else the failure saying where to run the install."""
    result = runner.run(Command(ACCOUNT_GROUPS_COMMAND))
    if not result.succeeded:
        return not_administrator_failure(f"goodall could not ask which groups it is in: {result.problem}")
    for group_name in result.standard_output.split():
        if group_name in ADMINISTRATOR_GROUPS:
            return None
    return not_administrator_failure("it is a standard account")


def describe_protection(runner: Runner, path: Path) -> str | None:
    """None when `path` is a file only root can change or replace; otherwise what is wrong.

    Used for goodall's own command and, by `goodall doctor`, for every
    staged file (goodall.setup.first_sign_in_checks). Root owning the file
    and no one else holding a write bit is not enough: an account that can
    write a folder above the file renames the folder or deletes the file and
    puts its own in place, and an access control list can grant a write
    that the permission bits do not show. So the folders up to `/` and the
    lists on all of them are read too (`describe_surroundings`).
    """
    try:
        path_status = path.stat()
    except FileNotFoundError:
        return "there is nothing there"
    except OSError as stat_error:
        return f"it cannot be reached: {stat_error.strerror}"
    if not stat.S_ISREG(path_status.st_mode):
        return "it is not a file"
    if path_status.st_uid != system_places.ROOT_USER_ID:
        return "it is not owned by root, so the account that owns it can change it"
    if path_status.st_mode & system_places.GROUP_OR_OTHERS_MAY_WRITE:
        return "it can be changed by accounts other than root"
    return describe_surroundings(runner, path)


def describe_surroundings(runner: Runner, path: Path) -> str | None:
    """None when no folder above `path`, and no access control list on it or them, lets another account replace it.

    A folder above counts when an account other than root owns it, or when
    group or others can write it. A world-writable folder with the sticky
    bit (like `/tmp`) does not count: there an account may only delete or
    rename what it owns. Accounts that own a folder are trusted only when
    they are root (user id 0, or `system_places.ROOT_USER_ID`, which tests
    change). The access control lists are read with `ls -lde`, which only
    looks, in one call for the path and every folder above it.
    """
    absolute_path = path.absolute()
    places = [absolute_path, *absolute_path.parents]
    for folder in absolute_path.parents:
        folder_problem = describe_folder_above(folder)
        if folder_problem is not None:
            return folder_problem
    return describe_access_control_lists(runner, places)


def describe_folder_above(folder: Path) -> str | None:
    """What lets another account change what is in `folder`, or None when nothing does."""
    trusted_owners = {0, system_places.ROOT_USER_ID}
    try:
        link_status = folder.lstat()
        folder_status = folder.stat()
    except OSError as stat_error:
        return f"the folder {folder} above it cannot be reached: {stat_error.strerror}"
    if link_status.st_uid not in trusted_owners or folder_status.st_uid not in trusted_owners:
        return f"the folder {folder} above it is not owned by root, so an account that owns it can replace it"
    if folder_status.st_mode & system_places.GROUP_OR_OTHERS_MAY_WRITE and not folder_status.st_mode & stat.S_ISVTX:
        return f"the folder {folder} above it can be changed by accounts other than root, so one could replace it"
    return None


# Rights in an access control list entry that let an account change a file or what is in a folder.
ACCESS_CONTROL_LIST_WRITE_RIGHTS = {
    "write",
    "append",
    "delete",
    "delete_child",
    "add_file",
    "add_subdirectory",
    "writeattr",
    "writeextattr",
    "writesecurity",
    "chown",
}


# `ls -lde` entry lines start with an index and a colon. Any line that does is an entry and must be
# understood; a line that does not is a path's own line.
ACCESS_CONTROL_LIST_ENTRY_START = re.compile(r"^\s*\d+:")
# An entry is: index, principal (which may hold spaces), `inherited` when a folder passes it down,
# allow or deny, then the rights joined by commas. Finding allow or deny as a word, not counting
# fields, is what keeps a principal such as `group:Domain Users` whole.
ACCESS_CONTROL_LIST_ENTRY = re.compile(
    r"^\s*\d+:\s+(?P<principal>.+?)(?:\s+inherited)?\s+(?P<verdict>allow|deny)\s+(?P<rights>\S+)\s*$"
)


def describe_access_control_lists(runner: Runner, places: list[Path]) -> str | None:
    """The first access control list entry on any of `places` that allows a write, or None when none does.

    `ls -lde` prints each path's entries beneath it, numbered and
    indented: ` 0: group:staff allow add_file,delete_child`, or
    ` 0: group:staff inherited allow write` when a folder passes it down. An
    entry that denies, or allows only reading, is fine. A listing, or one
    entry in it, that goodall cannot read counts as a problem: guessing that
    nothing is granted would be a pass for a file that may not be protected.
    """
    result = runner.run(Command(["ls", "-lde", *[str(place) for place in places]]))
    if not result.succeeded:
        return f"its access control list could not be read ({result.problem or 'ls printed nothing'})"
    for line in result.standard_output.splitlines():
        if not ACCESS_CONTROL_LIST_ENTRY_START.match(line):
            continue
        entry = ACCESS_CONTROL_LIST_ENTRY.match(line)
        if entry is None:
            return (
                f"an access control list entry could not be read: {line.strip()!r}. "
                "Run `ls -lde` on the file and the folders above it, remove any entry that lets another "
                "account write, then run this again"
            )
        if entry.group("verdict") != "allow":
            continue
        for right in entry.group("rights").split(","):
            if right in ACCESS_CONTROL_LIST_WRITE_RIGHTS:
                principal = entry.group("principal")
                return (
                    f"an access control list on it or a folder above it lets {principal} change it ({right}), "
                    "so another account could replace it"
                )
    return None


def account_already_made(runner: Runner, account_name: str) -> bool | Failure:
    """False when no account has the name; True when one does that this install made; else the failure.

    An account counts as made by this install when the staged answers file,
    which only root can write, names it: a run that staged the files and then
    created the account, or a run that stopped in between.
    """
    result = runner.run(Command(ACCOUNT_LIST_COMMAND))
    if not result.succeeded:
        return account_list_unknown_failure(result.problem or "it printed nothing")
    existing_names = result.standard_output.split()
    home_folder = system_places.USERS_FOLDER / account_name
    home_folder_exists = os.path.lexists(home_folder)
    if account_name not in existing_names and not home_folder_exists:
        return False
    if staged_answers_name(runner) == account_name and account_name in existing_names:
        return True
    return account_name_taken_failure(account_name, home_folder, home_folder_exists)


def staged_answers_name(runner: Runner) -> str | None:
    """The eval account the staged answers file names, when it is there and protected; otherwise None."""
    staged_file = system_places.staged_answers_file()
    if describe_protection(runner, staged_file) is not None:
        return None
    return eval_account_name_in(staged_file)


def eval_account_name_in(answers_file: Path) -> str | None:
    """The `[eval_account] name` an answers file gives, or None when it gives none or cannot be read.

    Reads only that one answer, so `goodall sign-in` in any other account
    can tell it has nothing to do without checking the rest of the file.
    """
    try:
        table = tomllib.loads(answers_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    eval_account = table.get("eval_account")
    if not isinstance(eval_account, dict):
        return None
    name = eval_account.get("name")
    if isinstance(name, str):
        return name
    return None


# Planning: work out each change and the commands that make it.


def plan_changes(runner: Runner, answers: Answers, source_folder: Path, account_exists: bool) -> list[PrivilegedChange]:
    """Every change, in the order it is made: what is installed, the staged files, and the account last.

    The module docstring gives the reason for the order. `source_folder`
    is where the text of each staged file is written, to be copied from.
    """
    assert answers.eval_account is not None and answers.eval_account.name is not None
    account_name = answers.eval_account.name
    changes = [plan_goodall_for_every_account(runner), plan_menu_bar_icon_application()]
    if includes_activitywatch(answers):
        activitywatch_change = plan_activitywatch_application()
        if activitywatch_change is not None:
            changes.append(activitywatch_change)
    changes.append(plan_staging_folder(runner))
    staged_files = [
        (
            "staged_answers",
            "Answers for the eval account",
            system_places.staged_answers_file(),
            answers.text,
            system_places.READABLE_BY_EVERY_ACCOUNT,
            f"a copy of {answers.answers_file}, which {account_name}'s first sign-in sets the account up from",
        ),
        (
            "first_run_script",
            "First-run script",
            system_places.first_run_script(),
            system_places.first_run_script_text(),
            system_places.RUNNABLE_BY_EVERY_ACCOUNT,
            f"runs {system_places.installed_goodall()} sign-in, which does nothing in any account but {account_name}",
        ),
        (
            "first_run_agent",
            "First-run LaunchAgent",
            system_places.first_run_agent_file(),
            system_places.first_run_agent_text(),
            system_places.READABLE_BY_EVERY_ACCOUNT,
            "runs the first-run script at every sign-in, in every account",
        ),
        (
            "menu_bar_icon_agent",
            "Menu bar icon LaunchAgent",
            system_places.menu_bar_icon_agent_file(),
            system_places.menu_bar_icon_agent_text(),
            system_places.READABLE_BY_EVERY_ACCOUNT,
            (
                "starts the menu bar icon at every sign-in, telling it where goodall is, and brings it back if it "
                "stops with an error, but not after Quit goodall"
            ),
        ),
        (
            "paths_entry",
            "goodall on every account's PATH",
            system_places.paths_entry_file(),
            system_places.paths_entry_text(),
            system_places.READABLE_BY_EVERY_ACCOUNT,
            (
                f"lists {system_places.installed_goodall().parent}, which macOS adds to every account's PATH in "
                "each new Terminal window, so typing goodall there finds it"
            ),
        ),
    ]
    for change_id, what, destination, text, mode, detail in staged_files:
        changes.append(plan_staged_file(runner, change_id, what, destination, text, mode, detail, source_folder))
    changes.append(plan_eval_account(account_name, account_exists))
    return changes


def plan_goodall_for_every_account(runner: Runner) -> PrivilegedChange:
    """Goodall where every account can run it and only root can change it, installed by uv when it is missing."""
    what = "goodall for every account"
    goodall = system_places.installed_goodall()
    if not every_account_install.goodall_is_missing():
        return PrivilegedChange(GOODALL_CHANGE_ID, what, goodall, UNCHANGED)
    command = every_account_install.goodall_install_command(runner)
    # check_ready refused the install unless uv and the clone were both found.
    assert command is not None
    details = every_account_install.goodall_install_details()
    return PrivilegedChange(GOODALL_CHANGE_ID, what, goodall, CREATE, details, [command])


def plan_menu_bar_icon_application() -> PrivilegedChange:
    """The menu bar icon in the Applications folder, built from the clone when it is missing."""
    what = "Menu bar icon"
    application = every_account_install.installed_application()
    if not every_account_install.menu_bar_icon_is_missing():
        return PrivilegedChange(MENU_BAR_ICON_CHANGE_ID, what, application, UNCHANGED)
    commands = every_account_install.menu_bar_icon_commands()
    # check_ready refused the install unless the clone was found.
    assert commands is not None
    details = every_account_install.menu_bar_icon_details()
    return PrivilegedChange(MENU_BAR_ICON_CHANGE_ID, what, application, CREATE, details, commands)


def plan_activitywatch_application() -> PrivilegedChange | None:
    """ActivityWatch in the Applications folder, installed by Homebrew; None when there is no Homebrew to ask.

    The one change whose command does not run with `sudo`
    (goodall.setup.activitywatch_application). With neither ActivityWatch nor
    Homebrew there is nothing goodall can do, so no change is planned and
    the report carries a warning instead.
    """
    what = "ActivityWatch"
    application = system_places.activitywatch_application()
    if activitywatch_launch_agent.application_is_installed():
        return PrivilegedChange(ACTIVITYWATCH_CHANGE_ID, what, application, UNCHANGED)
    command = activitywatch_application.homebrew_install_command()
    if command is None:
        return None
    details = activitywatch_application.homebrew_install_details()
    return PrivilegedChange(ACTIVITYWATCH_CHANGE_ID, what, application, CREATE, details, [command])


def plan_staging_folder(runner: Runner) -> PrivilegedChange:
    """The folder the staged files go in, owned by root."""
    folder = system_places.STAGING_FOLDER
    details = ["owned by root, readable by every account, changeable by root alone"]
    if folder_in_place(runner, folder):
        return PrivilegedChange("staging_folder", "Staging folder", folder, UNCHANGED)
    command = privileged(
        [
            INSTALL,
            "-d",
            "-o",
            system_places.ROOT_USER_NAME,
            "-g",
            system_places.ROOT_GROUP_NAME,
            "-m",
            octal(system_places.RUNNABLE_BY_EVERY_ACCOUNT),
            str(folder),
        ]
    )
    return PrivilegedChange("staging_folder", "Staging folder", folder, CREATE, details, [command])


def plan_staged_file(
    runner: Runner, change_id: str, what: str, destination: Path, text: str, mode: int, detail: str, source_folder: Path
) -> PrivilegedChange:
    """One file to copy into place, owned by root with `mode`; unchanged when it is already exactly so."""
    if file_in_place(runner, destination, text, mode):
        return PrivilegedChange(change_id, what, destination, UNCHANGED)
    action = CREATE
    if os.path.lexists(destination):
        action = CHANGE
    source = source_folder / destination.name
    source.write_text(text, encoding="utf-8")
    command = privileged(
        [
            INSTALL,
            "-o",
            system_places.ROOT_USER_NAME,
            "-g",
            system_places.ROOT_GROUP_NAME,
            "-m",
            octal(mode),
            str(source),
            str(destination),
        ]
    )
    details = [detail, f"owned by root, permissions {octal(mode)}"]
    return PrivilegedChange(change_id, what, destination, action, details, [command])


def plan_eval_account(account_name: str, account_exists: bool) -> PrivilegedChange:
    """The eval account, created as a standard account by `sysadminctl`, which asks for each password itself."""
    home_folder = system_places.USERS_FOLDER / account_name
    if account_exists:
        return PrivilegedChange(EVAL_ACCOUNT_CHANGE_ID, f"Eval account {account_name}", home_folder, UNCHANGED)
    command = privileged(
        [
            SYSADMINCTL,
            "-addUser",
            account_name,
            "-password",
            "-",
            "-adminUser",
            system_places.current_account_name(),
            "-adminPassword",
            "-",
        ]
    )
    details = [
        "a standard account, not an administrator",
        "macOS asks for two passwords here: the one you sign in to this Mac with, and a new one that you "
        f"choose for {account_name}",
    ]
    return PrivilegedChange(
        EVAL_ACCOUNT_CHANGE_ID, f"Eval account {account_name}", home_folder, CREATE, details, [command]
    )


def privileged(arguments: list[str]) -> Command:
    """A command run with `sudo`, with the terminal handed over so macOS asks for the password itself."""
    return Command([SUDO, *arguments], output=OutputMode.HAND_OVER)


def octal(mode: int) -> str:
    """Permissions as `install -m` and a person read them, such as 0644."""
    return f"{mode:04o}"


def file_in_place(runner: Runner, path: Path, text: str, mode: int) -> bool:
    """True when `path` already holds `text`, owned by root, with exactly `mode`."""
    if describe_protection(runner, path) is not None:
        return False
    if stat.S_IMODE(path.stat().st_mode) != mode:
        return False
    try:
        return path.read_text(encoding="utf-8") == text
    except (OSError, UnicodeDecodeError):
        return False


def folder_in_place(runner: Runner, folder: Path) -> bool:
    """True when `folder` is a folder owned by root that no other account can change or replace.

    Like `describe_protection`, it also looks at the folders above and at
    access control lists.
    """
    try:
        folder_status = folder.stat()
    except OSError:
        return False
    if not stat.S_ISDIR(folder_status.st_mode) or folder_status.st_uid != system_places.ROOT_USER_ID:
        return False
    if folder_status.st_mode & system_places.GROUP_OR_OTHERS_MAY_WRITE:
        return False
    return describe_surroundings(runner, folder) is None


# Showing what is planned and what happened.


def show_plan(terminal: Terminal, answers: Answers, changes: list[PrivilegedChange], *, plan_only: bool) -> None:
    """The table of changes, then every command goodall will run, before any of them runs.

    The paragraph of details for each change (who owns a file, its
    permissions) is shown only for `--plan`, where a person reads before
    deciding. When the changes are about to be made, the owner found it a
    wall of text (goodall-8lj): the table and the commands already say what
    will happen, and the next thing the person does is type a password.
    """
    assert answers.eval_account is not None
    terminal.show_paragraph(
        f"Administrator install from the answers file {answers.answers_file}: goodall installs what is missing "
        f"for every account on this Mac, stages first sign-in setup for the eval account "
        f"{answers.eval_account.name} and creates that account. Nothing is set up in this account. This install has "
        f"not yet been tried on a real Mac: {INSTALL_DOCUMENT} lists what to check."
    )
    rows = []
    for change in changes:
        rows.append([change.action, change.what, str(change.path)])
    terminal.show_rows(["Change", "What", "Path"], rows)
    commands = []
    for change in changes:
        if change.details and plan_only:
            terminal.show_paragraph(f"{change.what}: " + "; ".join(change.details) + ".")
        for command in change.commands:
            commands.append(command.as_typed)
    if commands:
        terminal.show_paragraph(
            "Goodall runs these commands in this order, and never sees a password. Two use the network, when "
            "listed: uv downloads Python and goodall's packages, and Homebrew downloads ActivityWatch."
        )
        terminal.show_commands(tuple(commands), label_word="Runs")


def show_before_first_command(terminal: Terminal, changes_to_make: list[PrivilegedChange]) -> None:
    """The last words before anything changes: what the password prompt is, and what stopping there leaves.

    The terminal never asks a question (invariant 9), so the password
    prompt is where a person agrees to the plan above. `sudo` prints only
    "Password:", which says neither who is asking nor what stopping costs,
    so goodall says both first.

    What is true of stopping depends on the first command. When it runs
    with `sudo`, nothing has changed at the first prompt. When it does not
    (building the menu bar icon, or Homebrew installing ActivityWatch),
    changes are made before any prompt, so the words must not promise
    otherwise. And `sudo` asks nothing at all for a few minutes after a
    password was typed in the same Terminal window, which is said too.
    """
    words = (
        "Nothing has changed yet. When the word Password: appears below, type the password you sign in to this "
        "Mac with and press Return. Nothing shows as you type."
    )
    if first_command_asks_for_a_password(changes_to_make):
        words += (
            " To stop instead, press Control-C at that prompt. Nothing will have changed. If macOS does not ask, "
            "it remembers a password typed in this Terminal window in the last few minutes, and the commands "
            "start at once."
        )
    else:
        words += (
            f" The first step, {changes_to_make[0].what}, starts without a password, so it makes its changes "
            "before macOS asks. To stop, press Control-C. The changes made by then stay in place."
        )
    words += " If Password: appears again later, stopping then leaves in place the changes already made."
    terminal.show_paragraph(words)


def first_command_asks_for_a_password(changes_to_make: list[PrivilegedChange]) -> bool:
    """True when the first command to run is one `sudo` runs, so nothing changes before a password prompt."""
    first_commands = changes_to_make[0].commands
    return bool(first_commands) and first_commands[0].arguments[0] == SUDO


def show_step(
    terminal: Terminal, step_number: int, step_count: int, change: PrivilegedChange, account_name: str
) -> None:
    """Name the change whose commands run next, so whatever those commands print or ask has a heading."""
    terminal.show_paragraph(f"Step {step_number} of {step_count}: {change.what}.")
    if change.id != EVAL_ACCOUNT_CHANGE_ID:
        return
    # The two passwords are named on lines of their own, in bold, so a person who reads only this
    # much still knows which is which. Advice about choosing the new one is a separate paragraph.
    terminal.show_paragraph("macOS asks for two passwords now.")
    terminal.show_emphasized_lines(
        [
            ("SIGN-IN password:", "the one you sign in to this Mac with, in this account."),
            ("NEW password:", f"a new one that you choose for {account_name}."),
            ("Never type your sign-in password as the new one,", "or the new one as your sign-in password."),
        ]
    )
    terminal.show_paragraph(
        "Choose a new password you use nowhere else and can type at the Mac's sign-in screen, such as four "
        "random words. Save it in your password manager."
    )


def show_report(terminal: Terminal, report: InstallReport, account_name: str, as_json: bool) -> None:
    """How the run ended: the JSON document, or the closing words and any failure."""
    if as_json:
        terminal.write_json(report.as_json())
        return
    if report.failures:
        terminal.show_failures(report.failures)
    if report.warnings:
        terminal.show_warnings(report.warnings)
    if report.outcome == "planned":
        terminal.show_paragraph(
            "Nothing was changed: this was the plan only. Run the same command without --plan to make these changes."
        )
    elif report.outcome == "nothing_to_change":
        terminal.show_paragraph(
            f"Nothing to change: the eval account {account_name} and its first sign-in setup are already in place."
        )
    elif report.outcome == "applied":
        terminal.show_paragraph(
            f"Done. Next: sign out of this account and sign in as {account_name} with the password you chose. "
            "macOS shows its own setup screens first; after them goodall sets up the account by itself and "
            "starts recording."
        )
    elif report.outcome == "stopped":
        terminal.show_paragraph(
            f"Stopped after {len(report.done_ids)} changes. Those changes stay in place. Running the install "
            "again makes only the changes still missing."
        )


# Failures. Each says what happened, why it matters and what to do next.


def not_administrator_failure(reason: str) -> Failure:
    return Failure(
        kind="administrator_install_needs_administrator",
        what_happened=(
            f"The administrator install cannot run in this macOS user account: {reason}. Nothing was changed."
        ),
        why="Creating an account and installing for every account on the Mac needs an administrator account.",
        what_to_do_next=(
            "Sign in to an administrator account on this Mac and run the same goodall onboard command there. "
            "To set up this account instead, remove the [eval_account] section from the answers file."
        ),
    )


def hooks_goodall_not_for_every_account_failure(answers: Answers) -> Failure:
    return Failure(
        kind="administrator_install_hooks_goodall",
        what_happened=(
            f"In the answers file at {answers.answers_file}, [claude_code] goodall_program is not "
            f"{system_places.installed_goodall()}. Nothing was changed."
        ),
        why=(
            "The eval account's Claude Code hooks must run the goodall installed for every account, which the eval "
            "account can run and cannot change, not a goodall in another account's home folder."
        ),
        what_to_do_next=(
            f'Set goodall_program = "{system_places.installed_goodall()}" under [claude_code], or remove the line, '
            "which means the same for the eval account."
        ),
    )


def goodall_not_protected_failure(problem: str) -> Failure:
    return Failure(
        kind="goodall_not_installed_for_every_account",
        what_happened=(
            f"The goodall at {system_places.installed_goodall()} is not one every account can trust: {problem}. "
            "Nothing was changed."
        ),
        why=(
            "The eval account's first sign-in, its Claude Code hooks and the menu bar icon all run goodall from "
            "there. It must be owned by root so that what runs cannot be changed from the eval account. "
            "goodall did not put this one there, so it does not replace it."
        ),
        what_to_do_next=(
            f"From this administrator account, remove it with sudo rm -rf {system_places.GOODALL_INSTALL_FOLDER}, "
            "then run the same goodall onboard command again, which installs goodall there."
        ),
    )


def account_list_unknown_failure(problem: str) -> Failure:
    return Failure(
        kind="account_list_unknown",
        what_happened=f"goodall could not list the accounts on this Mac: {problem}. Nothing was changed.",
        why="goodall creates the eval account only once it knows no account already has its name.",
        what_to_do_next="Run dscl . -list /Users in Terminal to see why it fails, then run goodall onboard again.",
    )


def account_name_taken_failure(account_name: str, home_folder: Path, home_folder_exists: bool) -> Failure:
    if home_folder_exists:
        where = f"the home folder {home_folder} is there, left by an account of that name"
    else:
        where = "it is in this Mac's list of accounts"
    return Failure(
        kind="eval_account_name_taken",
        what_happened=(
            f"This Mac already has an account named {account_name}, or had one: {where}. Nothing was changed."
        ),
        why=(
            "An eval account starts empty and is used for one eval only, so goodall never takes over an account "
            "or a home folder that already exists."
        ),
        what_to_do_next=(
            "Choose another name for [eval_account] name in the answers file and run goodall onboard again. To "
            "use the existing account instead, sign in to it and run goodall onboard there without the "
            "[eval_account] section."
        ),
    )


def stopped_failure(change: PrivilegedChange, problem: str) -> Failure:
    return Failure(
        kind="administrator_install_stopped",
        what_happened=f"{change.what} was not made: {problem}.",
        why="goodall stops at the first command that does not work, so it never stages half a setup unnoticed.",
        what_to_do_next=(
            "If you mistyped a password, run the same goodall onboard command again: it makes only what is still "
            "missing. If it fails again, the message above is macOS's own; the changes made so far are listed "
            "above."
        ),
    )
