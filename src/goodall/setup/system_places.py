"""Where the administrator install puts things on the Mac, and what each file it stages says.

Used by three callers that must agree exactly: the administrator install,
which stages these files (goodall.setup.administrator_install); `goodall sign-in`,
which the first-run script runs at every sign-in (goodall.setup.sign_in); and
`goodall doctor`'s read-only checks that they are protected
(goodall.setup.first_sign_in_checks). The procedure is ADR 0022; what it does on
a real Mac is described, with what is not yet confirmed, in
docs/setup/administrator-install.md.

Decisions a reader would otherwise reverse-engineer:

- Every place is somewhere only root can change and every account can
  read, so nothing run in the eval account can alter
  what runs at the next sign-in. Never `/Users/Shared`, which every account
  can write (ADR 0022).
- Goodall itself is installed at `/usr/local/goodall`, with its command at
  `/usr/local/goodall/bin/goodall` (`INSTALLED_GOODALL`). ADR 0022 left the
  exact place to whoever built this. `/usr/local` is the traditional place
  for software an administrator adds for the whole Mac; on a Mac with an
  Apple chip, Homebrew lives in `/opt/homebrew` instead, so `/usr/local`
  stays root's. A folder of goodall's own keeps its whole uv tool
  environment, and the Python it runs on, in one place that is easy to
  check and to remove. The first-run script, the menu bar icon's
  LaunchAgent and the Claude Code hooks all name its full path, but a
  person typing `goodall annotate` in Terminal needs it on their PATH too:
  see the next point. The administrator install puts it there when it is
  missing (goodall.setup.every_account_install).
- The folder holding goodall's command is put on every account's PATH by a
  one-line file in `/etc/paths.d` (`paths_entry_file`). macOS's
  `path_helper` reads every file in that folder for each login shell, so a
  new Terminal window in any account finds `goodall`. A shell profile
  would only reach the one account it belongs to, and one an account owns
  is one that account can change; the file here is root's alone.
- What goodall stages for the first sign-in sits in
  `/Library/Application Support/goodall`, the folder macOS gives software
  for files shared by the whole Mac: the eval account's answers file, and
  the first-run script.
- The two LaunchAgents are in `/Library/LaunchAgents`, so launchd starts
  them at every sign-in to every account. launchd refuses one there that is
  not owned by root or that the group or others can write (launchctl(1)).
  The first-run script decides, through `goodall sign-in`, whether the
  account is the eval account; the menu bar icon's helper starts in every
  account and says in its menu when goodall is not set up there.
- The files are written as text here, by goodall, and copied into place
  with `install`, which sets owner and permissions as it copies.
- Every place is a module-level name, read when a function is called, so
  tests point each one at a temporary folder (tests/conftest.py) and no
  test can read or write the real one.

One LaunchAgent here is not the administrator install's: the one that
starts ActivityWatch at sign-in and again after a crash
(`activitywatch_agent_file`, goodall.capture.activitywatch_launch_agent). It is in
the eval account's own `~/Library/LaunchAgents`, written by onboarding in
that account, because ActivityWatch's data and port belong to one account
and it must never run in any other: one in `/Library/LaunchAgents` would
start it in every account on the Mac. It is named here beside the others
so that teardown (Beads issue goodall-ayy.4) finds every file goodall puts
on the Mac in one place.

A second LaunchAgent is in the account's own `~/Library/LaunchAgents` for
the same reason: the one that runs `goodall update --check` once a day
(`update_check_agent_file`, goodall-oxkk.5). Onboarding writes it in every
account mode, and teardown removes it. Per account, not in
`/Library/LaunchAgents`, because the check's answer is kept in each
account's own settings folder, and an account where goodall was never set
up should not look for anything. So "once a day" means once a day in each
account that was set up.
"""

import os
import plistlib
import pwd
from pathlib import Path

from goodall.surfaces import menu_bar_icon, notifications

# The home folders of the Mac's accounts. A folder here with the new
# account's name means an account had it, even if it was deleted since.
USERS_FOLDER = Path("/Users")

# Where LaunchAgents for every account go (launchd.plist(5)).
LAUNCH_AGENTS_FOLDER = Path("/Library/LaunchAgents")

# Where the administrator install stages first sign-in setup.
STAGING_FOLDER = Path("/Library/Application Support/goodall")

# Where macOS keeps one-line files listing folders to add to every account's
# PATH (path_helper(8)).
PATHS_FOLDER = Path("/etc/paths.d")

# Where goodall is installed for every account; see the module docstring.
GOODALL_INSTALL_FOLDER = Path("/usr/local/goodall")

# The owner every staged file must have, and its group. Tests set
# ROOT_USER_ID to their own user id, so a file they made counts as root's.
ROOT_USER_ID = 0
ROOT_USER_NAME = "root"
ROOT_GROUP_NAME = "wheel"

# Permissions: readable, and for a program runnable, by every account;
# writable by the owner, root, alone.
READABLE_BY_EVERY_ACCOUNT = 0o644
RUNNABLE_BY_EVERY_ACCOUNT = 0o755

# The permission bits that let the group or other accounts change a file.
GROUP_OR_OTHERS_MAY_WRITE = 0o022

# The file names inside the staging folder, and the LaunchAgents' labels,
# which are also their file names. The labels start with the menu bar
# icon's bundle identifier, so every piece of goodall is named alike.
STAGED_ANSWERS_FILE_NAME = "eval-account-answers.toml"
FIRST_RUN_SCRIPT_NAME = "first-run"
FIRST_RUN_LABEL = "io.github.lukert33.goodall.first-run"
MENU_BAR_ICON_LABEL = "io.github.lukert33.goodall.menu-bar-icon"

# The file's name in PATHS_FOLDER.
PATHS_ENTRY_FILE_NAME = "goodall"

# Where the program of goodall's own Python environment is, inside its folder.
INSTALLED_GOODALL_IN_FOLDER = Path("bin") / "goodall"

# The eval account's LaunchAgent for ActivityWatch, in that account's own
# LaunchAgents folder (see the module docstring), and its label.
ACTIVITYWATCH_LABEL = "io.github.lukert33.goodall.activitywatch"
LAUNCH_AGENTS_IN_HOME = Path("Library") / "LaunchAgents"
ACTIVITYWATCH_AGENT_IN_HOME = LAUNCH_AGENTS_IN_HOME / f"{ACTIVITYWATCH_LABEL}.plist"

# The LaunchAgent that runs `goodall update --check` once a day, in the
# account's own LaunchAgents folder (see the module docstring), its label,
# and the time of day it runs. launchd runs a run missed while the Mac was
# asleep when it wakes (launchd.plist(5), StartCalendarInterval). It runs a
# LaunchAgent only while its account is signed in, so a noon missed while
# the Mac was off or the account signed out is skipped, and the next check
# is at the next noon the account is signed in.
UPDATE_CHECK_LABEL = "io.github.lukert33.goodall.update-check"
UPDATE_CHECK_AGENT_IN_HOME = LAUNCH_AGENTS_IN_HOME / f"{UPDATE_CHECK_LABEL}.plist"
UPDATE_CHECK_HOUR = 12
UPDATE_CHECK_MINUTE = 0

# The LaunchAgent ActivityWatch's own start-at-login option writes, in the
# same folder: `LAUNCH_AGENT_LABEL` in aw-qt's `aw_qt/autostart.py`, at the
# aw-qt commit ActivityWatch v0.14.3 builds with
# (c31456c1d64a5edc12b1d059e11868a371e51db3). It is ActivityWatch's file,
# which goodall only looks for and never changes.
ACTIVITYWATCH_OWN_AGENT_IN_HOME = LAUNCH_AGENTS_IN_HOME / "net.activitywatch.aw-qt.plist"

# ActivityWatch's application, and its launcher inside it. The launcher,
# aw-qt, starts ActivityWatch's server and watchers and shows its menu-bar
# icon; it is what macOS runs when the application is opened. Its place is
# set by ActivityWatch's macOS packaging, `aw.spec` in the activitywatch
# repository at tag v0.14.3 (commit b1dbd358ef6e284baa33aa075a885716538f1e1a):
# `BUNDLE(name="ActivityWatch.app", ...)` with `"CFBundleExecutable":
# "MacOS/aw-qt"`. aw-qt's own start-at-login option runs the same file
# (`sys.executable` in `_command`, aw_qt/autostart.py).
ACTIVITYWATCH_APPLICATION_NAME = "ActivityWatch.app"
ACTIVITYWATCH_PROGRAM_IN_APPLICATION = Path("Contents") / "MacOS" / "aw-qt"

# The file inside the application that says which version it is, under the
# key below. The same `aw.spec` passes `version=` to PyInstaller's `BUNDLE`,
# which writes it there.
ACTIVITYWATCH_INFORMATION_IN_APPLICATION = Path("Contents") / "Info.plist"
ACTIVITYWATCH_VERSION_KEY = "CFBundleShortVersionString"

# The ActivityWatch version goodall's rules were checked against on a real
# Mac (the hand test of 2026-11-26, goodall-fs9.19). Another version is a
# warning, never a refusal: it will usually work, and the person should
# know that nobody has checked.
ACTIVITYWATCH_TESTED_VERSION = "0.14.3"

# Where a person downloads ActivityWatch by hand: its own downloads page,
# which also lists the Homebrew cask below as a way to install it.
ACTIVITYWATCH_DOWNLOADS_ADDRESS = "https://activitywatch.net/downloads/"

# ActivityWatch's name in Homebrew. The cask downloads the project's own
# disk image from its GitHub release, checks it against a checksum, and
# copies ActivityWatch.app into the Applications folder (checked
# 2026-12-03, when the cask was at 0.14.3).
ACTIVITYWATCH_HOMEBREW_CASK = "activitywatch"

# Where Homebrew puts its `brew` command: the first on a Mac with Apple
# silicon, the second on a Mac with an Intel processor. Goodall looks only
# here, by full path, so that what it runs does not depend on the PATH.
HOMEBREW_PROGRAMS = [Path("/opt/homebrew/bin/brew"), Path("/usr/local/bin/brew")]


def installed_goodall() -> Path:
    """Where goodall's own command is, once an administrator has installed it for every account."""
    return GOODALL_INSTALL_FOLDER / INSTALLED_GOODALL_IN_FOLDER


def paths_entry_file() -> Path:
    """The file that puts goodall's folder on every account's PATH."""
    return PATHS_FOLDER / PATHS_ENTRY_FILE_NAME


def paths_entry_text() -> str:
    """The one line `path_helper` reads: the folder holding goodall's command."""
    return f"{installed_goodall().parent}\n"


def staged_answers_file() -> Path:
    """The eval account's answers file, staged by the administrator install."""
    return STAGING_FOLDER / STAGED_ANSWERS_FILE_NAME


def first_run_script() -> Path:
    """The first-run script, which every account's sign-in runs."""
    return STAGING_FOLDER / FIRST_RUN_SCRIPT_NAME


def first_run_agent_file() -> Path:
    """The LaunchAgent that runs the first-run script at every sign-in."""
    return LAUNCH_AGENTS_FOLDER / f"{FIRST_RUN_LABEL}.plist"


def menu_bar_icon_agent_file() -> Path:
    """The LaunchAgent that starts the menu bar icon's helper at every sign-in."""
    return LAUNCH_AGENTS_FOLDER / f"{MENU_BAR_ICON_LABEL}.plist"


def menu_bar_icon_program() -> Path:
    """The helper's program inside goodall.app, which the menu bar icon's LaunchAgent runs."""
    return menu_bar_icon.APPLICATIONS_FOLDER / menu_bar_icon.APPLICATION_NAME / notifications.HELPER_PROGRAM


def first_run_script_text() -> str:
    """The first-run script: a few lines that hand over to `goodall sign-in`, where every decision is.

    `exec` replaces the shell with goodall, so what launchd sees ending is
    goodall itself.
    """
    return (
        "#!/bin/sh\n"
        "# goodall's first-run script, staged by the administrator install (ADR 0022).\n"
        "# Owned by root and read-only to every other account. launchd runs it at every\n"
        "# sign-in to every account; goodall sign-in does nothing unless this is the\n"
        "# eval account, sets that account up the first time, and starts recording.\n"
        f'exec "{installed_goodall()}" sign-in\n'
    )


def first_run_agent_text() -> str:
    """The first-run LaunchAgent: run the first-run script once, at sign-in, in a graphical session.

    `LimitLoadToSessionType` Aqua keeps it to a person signing in at the
    screen, not a remote shell. It is not kept alive: the script runs once
    per sign-in and ends.
    """
    agent: dict[str, object] = {
        "Label": FIRST_RUN_LABEL,
        "ProgramArguments": [str(first_run_script())],
        "RunAtLoad": True,
        "LimitLoadToSessionType": "Aqua",
    }
    return plistlib.dumps(agent).decode("utf-8")


def menu_bar_icon_agent_text() -> str:
    """The menu bar icon's LaunchAgent: start the helper at sign-in and bring it back if it dies.

    `KeepAlive` with `SuccessfulExit` false restarts the helper only when it
    ends with an error: "Quit goodall" exits with 0, so it is not undone
    (ADR 0024). GOODALL_COMMAND tells the helper where goodall is, because
    launchd gives it no PATH with goodall on it (goodall.surfaces.menu_bar_icon).
    """
    agent: dict[str, object] = {
        "Label": MENU_BAR_ICON_LABEL,
        "ProgramArguments": [str(menu_bar_icon_program())],
        "EnvironmentVariables": {menu_bar_icon.GOODALL_COMMAND_VARIABLE: str(installed_goodall())},
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "LimitLoadToSessionType": "Aqua",
        "ProcessType": "Interactive",
    }
    return plistlib.dumps(agent).decode("utf-8")


def activitywatch_agent_file() -> Path:
    """The eval account's LaunchAgent that starts ActivityWatch at sign-in and again after a crash.

    A function, so it follows the home folder of the moment. Teardown
    removes this file, after unloading it with `launchctl bootout
    gui/<uid>/<ACTIVITYWATCH_LABEL>`.
    """
    return Path.home() / ACTIVITYWATCH_AGENT_IN_HOME


def activitywatch_own_agent_file() -> Path:
    """The LaunchAgent ActivityWatch writes itself when its start-at-login option is on."""
    return Path.home() / ACTIVITYWATCH_OWN_AGENT_IN_HOME


def activitywatch_application() -> Path:
    """ActivityWatch's application in the Applications folder."""
    return menu_bar_icon.APPLICATIONS_FOLDER / ACTIVITYWATCH_APPLICATION_NAME


def activitywatch_program() -> Path:
    """ActivityWatch's launcher, aw-qt, inside its application in the Applications folder."""
    return activitywatch_application() / ACTIVITYWATCH_PROGRAM_IN_APPLICATION


def activitywatch_information_file() -> Path:
    """The file inside ActivityWatch's application that says which version it is."""
    return activitywatch_application() / ACTIVITYWATCH_INFORMATION_IN_APPLICATION


def homebrew_program() -> Path | None:
    """Homebrew's `brew` command on this Mac, or None when Homebrew is not installed."""
    for program in HOMEBREW_PROGRAMS:
        if program.is_file():
            return program
    return None


def activitywatch_agent_text() -> str:
    """ActivityWatch's LaunchAgent: start aw-qt at sign-in, and again if it crashes, but not after it is quit.

    `KeepAlive` with `SuccessfulExit` false has launchd start it again only
    when it ends with an error. What ActivityWatch v0.14.3 exits with, from
    aw-qt at commit c31456c1d64a5edc12b1d059e11868a371e51db3:

    - "Quit ActivityWatch" in its menu-bar menu, and the SIGTERM launchd
      sends at sign-out, both call `exit` in `aw_qt/trayicon.py`, which
      stops its modules and calls `QApplication.quit()`; `app.exec()` then
      returns 0 and `main` in `aw_qt/main.py` ends with `sys.exit(0)`. So a
      person who quits it sees it stay quit.
    - A crash ends it with a signal or a status other than 0, and launchd
      starts it again, at most once every ten seconds (launchd's default
      `ThrottleInterval`).
    - The trap: a second aw-qt that finds the first one running also exits
      with 1 (`_acquire_single_instance_lock` in `aw_qt/main.py`). So
      goodall never has launchd start it while another aw-qt runs in the
      account (goodall.capture.activitywatch_launch_agent); launchd would start the
      second one again and again. ActivityWatch's own start-at-login
      option has `KeepAlive` false for its own reason, and its comment
      warns that loading it while aw-qt runs would start a second one.

    `LimitLoadToSessionType` Aqua keeps it to a person signing in at the
    screen, and `ProcessType` Interactive is what ActivityWatch's own
    LaunchAgent uses, so macOS does not slow it down as a background job.
    """
    agent: dict[str, object] = {
        "Label": ACTIVITYWATCH_LABEL,
        "ProgramArguments": [str(activitywatch_program())],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "LimitLoadToSessionType": "Aqua",
        "ProcessType": "Interactive",
    }
    return plistlib.dumps(agent).decode("utf-8")


def update_check_agent_file() -> Path:
    """The account's LaunchAgent that runs `goodall update --check` once a day.

    A function, so it follows the home folder of the moment. Teardown
    removes this file, after unloading it with `launchctl bootout
    gui/<uid>/<UPDATE_CHECK_LABEL>` when launchd has it.
    """
    return Path.home() / UPDATE_CHECK_AGENT_IN_HOME


def update_check_agent_text(goodall_program: str) -> str:
    """The daily update check's LaunchAgent: run `<goodall_program> update --check` once a day, at noon.

    No `RunAtLoad`, so signing in does not ask; the first check is at the
    next noon, or at waking after it. Its output goes nowhere, because the
    answer is kept in `update-check.json` (goodall.setup.update_check) and
    a log would only grow. `ProcessType` Background lets macOS run it when
    it costs the person least.
    """
    agent: dict[str, object] = {
        "Label": UPDATE_CHECK_LABEL,
        "ProgramArguments": [goodall_program, "update", "--check"],
        "StartCalendarInterval": {"Hour": UPDATE_CHECK_HOUR, "Minute": UPDATE_CHECK_MINUTE},
        "StandardOutPath": "/dev/null",
        "StandardErrorPath": "/dev/null",
        "ProcessType": "Background",
    }
    return plistlib.dumps(agent).decode("utf-8")


def current_account_name() -> str:
    """The short name of the macOS user account goodall is running in, as the system's account list gives it.

    Asked of the system by user id, not read from USER or LOGNAME, which
    any program can set to anything before it starts goodall.
    """
    return pwd.getpwuid(os.getuid()).pw_name
