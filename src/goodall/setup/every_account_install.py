"""Installing goodall and its menu bar icon for every account on the Mac, from the clone goodall came from.

Called by the administrator install (goodall.setup.administrator_install). A
person following the README has a goodall of their own, in their home
folder, from `uv tool install ./goodall`. The eval account needs more: a
goodall that it can run and cannot change, at `/usr/local/goodall`, and the
menu bar icon in the Applications folder (goodall.setup.system_places, ADR 0022,
ADR 0024). When either is missing, the administrator install starts with
the commands here, shown in its plan with every other command
(goodall-ayy.22):

    sudo env UV_TOOL_DIR=... UV_TOOL_BIN_DIR=... UV_PYTHON_INSTALL_DIR=... uv tool install --managed-python
        --reinstall <clone>
    <clone>/menu-bar-icon/build.sh <clone>/menu-bar-icon/build
    sudo rm -rf /Applications/goodall.app
    sudo cp -R <clone>/menu-bar-icon/build/goodall.app /Applications/goodall.app

They are the commands of `scripts/install-for-every-account.sh`, which
stays as the way to update goodall after `git pull`.

The decisions a reader would otherwise have to work out:

- **Where the clone is.** uv, like every Python installer, leaves a small
  record beside an installed package saying where it was installed from:
  `direct_url.json` (the Python packaging standard "Recording the Direct
  URL Origin of installed distributions"). For `uv tool install ./goodall`
  it holds the clone's folder, so the person is never asked for it. A
  folder counts as a clone only when it has goodall's `pyproject.toml` and
  the menu bar icon's build script, so a clone that was moved or deleted
  since is noticed before anything runs.
- **The clone is needed for the icon.** The built icon is not shipped
  inside goodall's package (ADR 0024); it is compiled on this Mac from the
  Swift source in the clone, which needs Apple's Command Line Tools.
- **uv installs goodall as root, with its own Python.** The three `UV_`
  settings keep goodall's tools, its command and the Python it runs on in
  one root-owned folder, and `--managed-python` makes uv use a Python of
  its own there: a Python from Homebrew is one this account can change.
  They are passed through `env` because `sudo` does not hand its own
  environment on, and uv is named by its full path because `sudo` does not
  search this account's PATH.
- **The icon is built as this account, never as root**: the build folder
  is inside the clone, and nothing compiled should be made by root there.
  Only removing an old copy and copying the new one into the Applications
  folder run with `sudo`, which leaves root as the owner.
- **uv uses the network**, to download that Python and the packages
  goodall needs. Installing what the person chose is the one use ADR 0011
  allows (amended 2026-12-03); goodall still makes no request of its own.
- **Only what is missing is installed.** A goodall already at
  `/usr/local/goodall`, or an icon already in the Applications folder, is
  left as it is, whatever its version: updating is the script's job.
- **The person's own goodall stays.** It is the one they ran this with,
  and the administrator account records nothing.
"""

import importlib.metadata
import json
import re
import urllib.parse
from pathlib import Path

from goodall.core.runner import Command, OutputMode, Runner
from goodall.core.terminal import Failure
from goodall.setup import system_places
from goodall.surfaces import menu_bar_icon

# Programs named by full path, so that what runs with `sudo` does not depend on the PATH.
SUDO = "/usr/bin/sudo"
ENV = "/usr/bin/env"
REMOVE = "/bin/rm"
COPY = "/bin/cp"

# The name goodall is installed under, and the record of where from (see the module docstring).
PACKAGE_NAME = "goodall"
INSTALLED_FROM_RECORD = "direct_url.json"

# What makes a folder a clone of goodall, and where its build script puts the icon when told to.
PROJECT_FILE_NAME = "pyproject.toml"
BUILD_SCRIPT_IN_CLONE = Path("menu-bar-icon") / "build.sh"
BUILD_FOLDER_IN_CLONE = Path("menu-bar-icon") / "build"

# The oldest uv whose `uv tool install --managed-python` goodall's install was written for, as
# scripts/install-for-every-account.sh also requires.
MINIMUM_UV_VERSION = (0, 13, 4)

# Prints the folder of Apple's developer tools and succeeds, or fails when
# none are installed. The Swift compiler that builds the icon comes with them.
COMMAND_LINE_TOOLS_COMMAND = ["/usr/bin/xcode-select", "-p"]


def folder_goodall_was_installed_from() -> Path | None:
    """The clone this goodall was installed from, or None when goodall cannot tell or it is no longer there.

    Tests replace this function (tests/conftest.py): in a developer's
    checkout the answer is the checkout itself.
    """
    try:
        record = importlib.metadata.distribution(PACKAGE_NAME).read_text(INSTALLED_FROM_RECORD)
    except importlib.metadata.PackageNotFoundError:
        return None
    return clone_named_by(record)


def clone_named_by(record: str | None) -> Path | None:
    """The clone of goodall that the text of a `direct_url.json` names, or None when it names none."""
    if record is None:
        return None
    try:
        origin = json.loads(record)
    except json.JSONDecodeError:
        return None
    if not isinstance(origin, dict):
        return None
    address = origin.get("url")
    if not isinstance(address, str):
        return None
    parts = urllib.parse.urlsplit(address)
    if parts.scheme != "file":
        return None
    folder = Path(urllib.parse.unquote(parts.path))
    if not (folder / PROJECT_FILE_NAME).is_file() or not (folder / BUILD_SCRIPT_IN_CLONE).is_file():
        return None
    return folder


def goodall_is_missing() -> bool:
    """True when nothing at all is where goodall is installed for every account.

    Something there that is not protected is a different matter, which the
    administrator install refuses rather than installs over.
    """
    return not system_places.installed_goodall().exists()


def menu_bar_icon_is_missing() -> bool:
    """True when the menu bar icon is not in the Applications folder."""
    return menu_bar_icon.installed_helper() is None


def installed_application() -> Path:
    """Where the menu bar icon goes: goodall.app in the Applications folder."""
    return menu_bar_icon.APPLICATIONS_FOLDER / menu_bar_icon.APPLICATION_NAME


# Checking that what is missing can be installed, before anything is planned. Each check only looks.


def check_can_install(runner: Runner) -> list[Failure]:
    """Every reason goodall cannot install what is missing; an empty list when nothing is missing or all is ready."""
    install_goodall = goodall_is_missing()
    install_icon = menu_bar_icon_is_missing()
    if not install_goodall and not install_icon:
        return []
    if folder_goodall_was_installed_from() is None:
        return [clone_not_found_failure(install_goodall, install_icon)]
    failures = []
    if install_goodall:
        uv_failure = check_uv(runner)
        if uv_failure is not None:
            failures.append(uv_failure)
    if install_icon:
        result = runner.run(Command(COMMAND_LINE_TOOLS_COMMAND))
        if not result.succeeded:
            failures.append(command_line_tools_missing_failure())
    return failures


def check_uv(runner: Runner) -> Failure | None:
    """None when uv is on the PATH and new enough, else the failure saying what to do."""
    uv = runner.find_program("uv")
    if uv is None:
        return uv_not_found_failure()
    result = runner.run(Command([str(uv), "--version"]))
    version = None
    if result.succeeded:
        version = uv_version_in(result.standard_output)
    if version is None or version < MINIMUM_UV_VERSION:
        return uv_too_old_failure(version)
    return None


def uv_version_in(printed: str) -> tuple[int, int, int] | None:
    """The version in what `uv --version` prints, such as "uv 0.13.4 (abc123 2026-01-01)", as three numbers.

    Numbers, so that 0.100.0 counts as newer than 0.13.4, which comparing
    the text would get wrong.
    """
    found = re.match(r"uv (\d+)\.(\d+)\.(\d+)", printed)
    if found is None:
        return None
    return (int(found.group(1)), int(found.group(2)), int(found.group(3)))


def version_as_text(version: tuple[int, int, int]) -> str:
    return f"{version[0]}.{version[1]}.{version[2]}"


# The commands, and what the plan says about them.


def goodall_install_command(runner: Runner) -> Command | None:
    """The command that installs goodall for every account, or None when uv or the clone cannot be found."""
    uv = runner.find_program("uv")
    clone = folder_goodall_was_installed_from()
    if uv is None or clone is None:
        return None
    install_folder = system_places.GOODALL_INSTALL_FOLDER
    return Command(
        [
            SUDO,
            ENV,
            f"UV_TOOL_DIR={install_folder / 'tools'}",
            f"UV_TOOL_BIN_DIR={system_places.installed_goodall().parent}",
            f"UV_PYTHON_INSTALL_DIR={install_folder / 'python'}",
            str(uv),
            "tool",
            "install",
            "--managed-python",
            "--reinstall",
            str(clone),
        ],
        output=OutputMode.HAND_OVER,
    )


def goodall_install_details() -> list[str]:
    """What installing goodall does, as the plan says it before the command runs."""
    return [
        f"uv installs goodall from {folder_goodall_was_installed_from()} into "
        f"{system_places.GOODALL_INSTALL_FOLDER}, owned by root, with a Python of its own, so that the eval "
        "account can run it and neither that account nor an agent in it can change what records it",
        "uv downloads that Python and the packages goodall needs",
        "the goodall you ran this with stays where it is",
    ]


def menu_bar_icon_commands() -> list[Command] | None:
    """The commands that build the menu bar icon and put it in the Applications folder; None without the clone."""
    clone = folder_goodall_was_installed_from()
    if clone is None:
        return None
    build_folder = clone / BUILD_FOLDER_IN_CLONE
    application = installed_application()
    return [
        Command([str(clone / BUILD_SCRIPT_IN_CLONE), str(build_folder)], output=OutputMode.HAND_OVER),
        Command([SUDO, REMOVE, "-rf", str(application)], output=OutputMode.HAND_OVER),
        Command(
            [SUDO, COPY, "-R", str(build_folder / menu_bar_icon.APPLICATION_NAME), str(application)],
            output=OutputMode.HAND_OVER,
        ),
    ]


def menu_bar_icon_details() -> list[str]:
    """What installing the menu bar icon does, as the plan says it before the commands run."""
    return [
        "the menu bar icon shows that goodall is recording, and is compiled on this Mac from the Swift source in "
        f"{folder_goodall_was_installed_from()}, as this account and not with sudo",
        "it is then copied into the Applications folder with sudo, so that root owns it and the eval account "
        "cannot swap it for one that shows something else",
    ]


# Failures. Each says what happened, why it matters and what to do next.


def describe_missing(install_goodall: bool, install_icon: bool) -> str:
    """What is not on this Mac yet, in words."""
    goodall_words = f"goodall is not installed for every account at {system_places.installed_goodall()}"
    icon_words = f"the menu bar icon is not installed at {installed_application()}"
    if install_goodall and install_icon:
        return f"{goodall_words}, and {icon_words}"
    if install_goodall:
        return goodall_words
    return icon_words


def clone_not_found_failure(install_goodall: bool, install_icon: bool) -> Failure:
    missing = describe_missing(install_goodall, install_icon)
    return Failure(
        kind="goodall_clone_not_found",
        what_happened=(
            f"On this Mac {missing}. goodall installs both from the clone of its repository that it was itself "
            "installed from, and it cannot find that clone. Nothing was changed."
        ),
        why=(
            "The eval account runs a goodall that only root can change, and the menu bar icon, which shows that "
            "goodall is recording, is compiled from the Swift source in the clone."
        ),
        what_to_do_next=(
            "Clone goodall again if the clone is gone (git clone https://github.com/lukert33/goodall.git), run "
            "uv tool install --reinstall ./goodall in the folder that holds the clone, then run the same goodall "
            "onboard command again."
        ),
    )


def uv_not_found_failure() -> Failure:
    return Failure(
        kind="uv_not_found",
        what_happened="goodall could not find uv on this account's PATH. Nothing was changed.",
        why="goodall installs itself for every account with uv, the program you installed goodall with.",
        what_to_do_next=(
            f"Install uv {version_as_text(MINIMUM_UV_VERSION)} or newer (https://docs.astral.sh/uv/), open a new "
            "Terminal window, then run the same goodall onboard command again."
        ),
    )


def uv_too_old_failure(version: tuple[int, int, int] | None) -> Failure:
    if version is None:
        found = "uv did not say which version it is"
    else:
        found = f"uv is version {version_as_text(version)}"
    needed = version_as_text(MINIMUM_UV_VERSION)
    return Failure(
        kind="uv_too_old",
        what_happened=f"{found[0].upper()}{found[1:]}, and goodall needs {needed} or newer. Nothing was changed.",
        why=f"The command that installs goodall for every account was written for uv {needed} and newer.",
        what_to_do_next="Update uv (uv self update, or brew upgrade uv), then run the same goodall onboard command.",
    )


def command_line_tools_missing_failure() -> Failure:
    return Failure(
        kind="command_line_tools_not_installed",
        what_happened="Apple's Command Line Tools are not installed on this Mac. Nothing was changed.",
        why="The menu bar icon is compiled on this Mac with the Swift compiler that comes with them.",
        what_to_do_next=(
            "Run xcode-select --install in Terminal, wait for it to finish, then run the same goodall onboard "
            "command again."
        ),
    )


def install_failed_failure(what: str, command: Command, problem: str) -> Failure:
    return Failure(
        kind="every_account_install_failed",
        what_happened=f"{what} was not installed: {problem}. The eval account was not created.",
        why="goodall stops at the first command that does not work, so it never creates an account it cannot set up.",
        what_to_do_next=(
            f"Read what `{command.as_typed}` printed above; a mistyped password and no network are the usual "
            "causes. Then run the same goodall onboard command again: it makes only what is still missing."
        ),
    )


def goodall_install_left_nothing_failure(command: Command, problem: str) -> Failure:
    return Failure(
        kind="goodall_install_left_nothing",
        what_happened=(
            f"`{command.as_typed}` finished without an error, but at {system_places.installed_goodall()} {problem}. "
            "The eval account was not created."
        ),
        why="The eval account's first sign-in, its Claude Code hooks and the menu bar icon all run goodall from there.",
        what_to_do_next=(
            "Read what uv printed above, which says where it put goodall, then run the same goodall onboard "
            "command again."
        ),
    )


def menu_bar_icon_install_left_nothing_failure() -> Failure:
    return Failure(
        kind="menu_bar_icon_install_left_nothing",
        what_happened=(
            f"The menu bar icon's commands finished without an error, but {installed_application()} is not there. "
            "The eval account was not created."
        ),
        why="In an eval account the menu bar icon is what shows the person that goodall is recording (ADR 0021).",
        what_to_do_next=(
            "Read what the build and the copy printed above, then run the same goodall onboard command again."
        ),
    )
