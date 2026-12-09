"""Installing ActivityWatch's application with Homebrew, and saying which version is installed.

Called by the administrator install (goodall.setup.administrator_install) when
the answers say the eval includes ActivityWatch. Goodall does not install
ActivityWatch with goodall itself, because a person first reads what it
records and chooses it on the setup page. Once they have chosen it, it is
in effect something goodall needs, so the administrator install has
Homebrew install it (goodall-ayy.21):

    brew install --cask activitywatch

The decisions a reader would otherwise have to work out:

- **Homebrew does the downloading, not goodall.** The cask downloads
  ActivityWatch's own disk image from its GitHub release, checks it against
  the checksum the cask holds, and copies ActivityWatch.app into the
  Applications folder. The owner decided on 2026-12-03 that a network
  request to install something the person chose is fine (ADR 0011,
  amended that day); goodall still makes none of its own, and nothing an
  eval recorded is ever sent.
- **Never with `sudo`.** Homebrew refuses to run as root. It runs as the
  administrator account, with the terminal handed over, so it shows its
  progress and asks for a password itself if it needs one.
- **Goodall does not install Homebrew.** Without it, the install warns,
  says where to download ActivityWatch, and goes on: the eval account's
  first sign-in already copes with a missing ActivityWatch and tries again
  at each sign-in (goodall.setup.sign_in).
- **Goodall does not check the application's signature itself.** Homebrew
  checks its download against a checksum, and macOS checks the signature
  of anything downloaded the first time it is opened.
- **The version is read from the application, not asked of Homebrew**, so
  the same check covers an ActivityWatch installed by hand. A version
  other than the one goodall was tested with is a warning, never a
  refusal.

Not yet confirmed on a real Mac (docs/setup/administrator-install.md, item 22):
that the cask installs without `sudo` from an administrator account that
did not install Homebrew itself, and what macOS shows the first time the
eval account's LaunchAgent starts an ActivityWatch that Homebrew
downloaded.
"""

import plistlib

from goodall.capture.activitywatch_launch_agent import application_is_installed
from goodall.core.runner import Command, OutputMode
from goodall.core.terminal import Failure
from goodall.setup import system_places


def installed_version() -> str | None:
    """The version the installed ActivityWatch says it is, or None when it does not say or is not installed."""
    try:
        with system_places.activitywatch_information_file().open("rb") as information_file:
            information = plistlib.load(information_file)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None
    if not isinstance(information, dict):
        return None
    version = information.get(system_places.ACTIVITYWATCH_VERSION_KEY)
    if isinstance(version, str) and version:
        return version
    return None


def homebrew_install_command() -> Command | None:
    """The command that has Homebrew install ActivityWatch, or None when Homebrew is not on this Mac."""
    homebrew = system_places.homebrew_program()
    if homebrew is None:
        return None
    return Command(
        [str(homebrew), "install", "--cask", system_places.ACTIVITYWATCH_HOMEBREW_CASK],
        output=OutputMode.HAND_OVER,
    )


def homebrew_install_details() -> list[str]:
    """What the Homebrew command does, as the plan says it before the command runs."""
    return [
        "the eval includes ActivityWatch, and it is not in the Applications folder",
        "Homebrew downloads ActivityWatch's own disk image from its GitHub release, checks it against the "
        "checksum in its cask, and copies ActivityWatch.app into the Applications folder",
        "run as this account and not with sudo, because Homebrew refuses to run as root; Homebrew asks for your "
        "password itself if it needs it",
        f"goodall was tested with ActivityWatch {system_places.ACTIVITYWATCH_TESTED_VERSION}, and warns if "
        "Homebrew installs another version",
    ]


def warnings_now() -> list[Failure]:
    """What a person should know about the ActivityWatch on this Mac as it is now; each warning has a next step.

    Called for an eval that includes ActivityWatch, before the install's
    changes for a plan and after them otherwise, so a version Homebrew has
    just installed is the one judged.
    """
    if not application_is_installed():
        if system_places.homebrew_program() is None:
            return [not_installed_and_no_homebrew_warning()]
        return []
    version = installed_version()
    if version != system_places.ACTIVITYWATCH_TESTED_VERSION:
        return [version_not_tested_warning(version)]
    return []


def not_installed_and_no_homebrew_warning() -> Failure:
    return Failure(
        kind="activitywatch_not_installed_and_no_homebrew",
        what_happened=(
            "The eval includes ActivityWatch, which is not in the Applications folder, and Homebrew is not on this "
            "Mac, so goodall did not install it. The rest of the install is not affected."
        ),
        why=(
            "goodall installs ActivityWatch only through Homebrew, which checks what it downloads; goodall "
            "downloads nothing itself and does not install Homebrew. Without ActivityWatch the eval account still "
            "records agent sessions, and its sign-in log says ActivityWatch is missing."
        ),
        what_to_do_next=(
            f"From this administrator account, download ActivityWatch {system_places.ACTIVITYWATCH_TESTED_VERSION} "
            f"from {system_places.ACTIVITYWATCH_DOWNLOADS_ADDRESS} and drag it into the Applications folder. The "
            "eval account's next sign-in then finishes setting it up. Or install Homebrew and run the same "
            "goodall onboard command again."
        ),
    )


def version_not_tested_warning(version: str | None) -> Failure:
    if version is None:
        found = "does not say which version it is"
    else:
        found = f"is version {version}"
    return Failure(
        kind="activitywatch_version_not_tested",
        what_happened=(
            f"The ActivityWatch in the Applications folder {found}; goodall was tested with "
            f"{system_places.ACTIVITYWATCH_TESTED_VERSION}."
        ),
        why=(
            "goodall's rules for ActivityWatch (its port settings, what its server answers, how it starts) were "
            "checked against that version on a real Mac. Another version will usually work, but nobody has checked."
        ),
        what_to_do_next=(
            "Carry on, and run goodall doctor in the eval account after its first sign-in: it checks that "
            "ActivityWatch answers and records. If a check fails there, install ActivityWatch "
            f"{system_places.ACTIVITYWATCH_TESTED_VERSION} from {system_places.ACTIVITYWATCH_DOWNLOADS_ADDRESS} "
            "in its place."
        ),
    )


def homebrew_failed_failure(command: Command, problem: str) -> Failure:
    return Failure(
        kind="activitywatch_homebrew_install_failed",
        what_happened=(
            f"ActivityWatch was not installed: `{command.as_typed}` did not work ({problem}). Nothing else was "
            "changed: no file was staged and no account was created."
        ),
        why=(
            "goodall installs ActivityWatch first and stops at the first command that does not work, so goodall "
            "has changed nothing of its own by then. Homebrew may have changed things before it failed. What went "
            "wrong is in Homebrew's own output above; a common cause is a Homebrew that another account on this Mac "
            "installed and owns."
        ),
        what_to_do_next=(
            "Fix what Homebrew reported and run the same goodall onboard command again. Or install ActivityWatch "
            f"by hand: download it from {system_places.ACTIVITYWATCH_DOWNLOADS_ADDRESS}, drag it into the "
            "Applications folder, and run the same command again, which then leaves Homebrew out."
        ),
    )


def homebrew_left_nothing_failure(command: Command) -> Failure:
    return Failure(
        kind="activitywatch_homebrew_left_nothing",
        what_happened=(
            f"`{command.as_typed}` finished without an error, but ActivityWatch is still not where goodall starts "
            f"it from: {system_places.activitywatch_program()} is not there. Nothing else was changed."
        ),
        why=(
            "The eval account's LaunchAgent starts ActivityWatch by that full path, so an ActivityWatch anywhere "
            "else would never be started."
        ),
        what_to_do_next=(
            f"Look for ActivityWatch.app with `{system_places.homebrew_program() or 'brew'} list --cask "
            f"{system_places.ACTIVITYWATCH_HOMEBREW_CASK}`, move it into the Applications folder, and run the "
            "same goodall onboard command again."
        ),
    )
