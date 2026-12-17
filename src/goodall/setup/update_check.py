"""`goodall update --check`: say whether a newer tagged version of goodall exists (goodall-oxkk.3).

Called by goodall.setup.update_command when `--check` is given. It asks GitHub for goodall's tags, compares the
newest with the installed version, prints the answer and keeps it in a small file. It downloads and installs nothing;
`goodall update` does that.

The answer file is `update-check.json` in the folder that holds local settings (`GOODALL_CONFIG_DIR`, normally
`~/.config/goodall`), written whole through a temporary file and `os.replace`. The daily LaunchAgent
(goodall-oxkk.5) writes it by running this command, and the menu bar's state (goodall-oxkk.6) reads it, so both
need only the file's shape, not this code:

    {"schema_version": 1, "checked_at": "2026-12-16T12:00:00+00:00", "installed_version": "0.1.0",
     "newest_version": "0.10.0", "update_available": true}

Decisions a reader would otherwise reverse-engineer:

- **No account, no prompt.** The request goes to goodall's public HTTPS address with `git ls-remote --tags`, with
  git's terminal prompt off, credential helpers emptied, `HOME` pointed at an empty folder so no `~/.netrc` login
  can be sent, and a short timeout. It does not use the clone's own origin address: that may be an SSH address,
  which needs a key.
- **Only goodall's own repository is asked.** When the clone's origin names another repository (a fork) or the clone
  cannot be found, no request is made and the report says so. Nothing is written then: the file only ever holds an
  answer about goodall's own releases.
- **Offline is not an error a person must act on.** A failed or timed out request exits 0, says the check could not
  be made, and leaves the last answer in the file untouched and shows it.
- **A person can turn it off.** `check_for_updates = false` in local settings (goodall.core.local_settings) makes
  this command ask nothing, write nothing and exit 0, by hand or from the LaunchAgent, which stays in place so
  turning the check off or on again never rewrites it. Settings goodall cannot read or parse, or a value that is
  neither true nor false, also ask nothing and say why: the person may have tried to turn the check off.
- **Never called from a hook.** The hook path makes no network call and must stay fast.
- **Newest tag means highest version number**, as in `goodall update`: `v0.10.0` is newer than `v0.9.0`.
"""

import json
import os
import re
from datetime import datetime
from pathlib import Path

from goodall.core import exit_codes
from goodall.core.local_settings import (
    RelativeConfigDirectoryError,
    find_local_settings_location,
    read_check_for_updates,
)
from goodall.core.runner import Command, Runner
from goodall.core.terminal import Failure, Terminal

ANSWER_FILE_NAME = "update-check.json"
ANSWER_SCHEMA_VERSION = 1
GOODALL_REPOSITORY_ADDRESS = "https://github.com/lukert33/goodall.git"
# Every spelling of goodall's own repository an origin may have.
OWN_REPOSITORY_PATTERN = re.compile(
    r"^(https://github\.com/|ssh://git@github\.com/|git@github\.com:)lukert33/goodall(\.git)?/?$", re.IGNORECASE
)
RELEASE_TAG_PATTERN = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
VERSION_PATTERN = re.compile(r"^(\d+)\.(\d+)\.(\d+)")
# Short, because a person may be offline and the daily check must not hang.
LS_REMOTE_TIMEOUT_SECONDS = 20.0
GIT_LOCAL_TIMEOUT_SECONDS = 20.0


def answer_file() -> Path | None:
    """Where the last answer is kept, or None when GOODALL_CONFIG_DIR is a relative path."""
    try:
        return find_local_settings_location().config_directory / ANSWER_FILE_NAME
    except RelativeConfigDirectoryError:
        return None


def read_last_answer() -> dict[str, object] | None:
    """The answer file's contents, or None when it is missing or not one goodall wrote."""
    file = answer_file()
    if file is None:
        return None
    try:
        loaded = json.loads(file.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(loaded, dict) or loaded.get("schema_version") != ANSWER_SCHEMA_VERSION:
        return None
    return loaded


def write_answer(answer: dict[str, object]) -> bool:
    """Replace the answer file whole; False when it could not be written.

    A folder that cannot be written does not fail the check: the answer was still given, so the caller warns.
    """
    file = answer_file()
    if file is None:
        return False
    temporary_file = file.with_name(file.name + ".tmp")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        temporary_file.write_text(json.dumps(answer, indent=2) + "\n")
        os.replace(temporary_file, file)
    except OSError:
        return False
    return True


def show_when(moment: object) -> str:
    """A saved timestamp as a person reads it, in local time like `2026-12-16 12:00`; the raw text if unreadable."""
    if isinstance(moment, str):
        try:
            return datetime.fromisoformat(moment).astimezone().strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return moment
    return str(moment)


def version_numbers(version: str, pattern: re.Pattern[str]) -> tuple[int, int, int] | None:
    matched = pattern.match(version)
    if matched is None:
        return None
    return (int(matched.group(1)), int(matched.group(2)), int(matched.group(3)))


def newest_release(listing: str) -> str | None:
    """The highest version among the release tags in `git ls-remote --tags` output, like `0.10.0`, or None."""
    best: tuple[int, int, int] | None = None
    for line in listing.splitlines():
        _, _, reference = line.partition("\t")
        name = reference.removeprefix("refs/tags/").removesuffix("^{}")
        numbers = version_numbers(name, RELEASE_TAG_PATTERN)
        if numbers is not None and (best is None or numbers > best):
            best = numbers
    if best is None:
        return None
    return f"{best[0]}.{best[1]}.{best[2]}"


def origin_address(runner: Runner, clone: Path) -> str:
    """The address the clone's `origin` names, or an empty string."""
    result = runner.run(
        Command(
            ["git", "-C", str(clone), "remote", "get-url", "origin"],
            timeout_seconds=GIT_LOCAL_TIMEOUT_SECONDS,
            removed_environment_prefixes=["GIT_"],
        )
    )
    return result.standard_output.strip() if result.succeeded else ""


def ask_for_tags(runner: Runner) -> str | None:
    """The listing of goodall's tags, or None when the request failed for any reason.

    Trap: a person's git settings may rewrite addresses (`url.<ssh address>.insteadOf = https://github.com/` is
    common), which would send this request over SSH with their key, and ADR 0011 says it carries no account and no
    credential. So the user and system settings are switched off, and the request runs in `/`, outside any
    repository, so a repository's own settings cannot rewrite it either. Cost: a person who reaches the internet only
    through a proxy set in their git settings gets the quiet "could not look" answer.

    Trap: emptying the credential helpers is not enough. git's HTTP layer also reads `$HOME/.netrc`, and sends a
    matching login when a server answers 401 (goodall-ebe3, seen against a local server). So `HOME` points at
    `/var/empty`, the empty folder macOS keeps for this, where no `.netrc` can be.
    """
    result = runner.run(
        Command(
            [
                "git",
                "-c",
                "credential.helper=",
                "-c",
                "credential.interactive=never",
                "ls-remote",
                "--tags",
                GOODALL_REPOSITORY_ADDRESS,
            ],
            timeout_seconds=LS_REMOTE_TIMEOUT_SECONDS,
            removed_environment_prefixes=["GIT_", "SSH_ASKPASS"],
            extra_environment={
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_CONFIG_GLOBAL": "/dev/null",
                "GIT_CONFIG_NOSYSTEM": "1",
                "HOME": "/var/empty",
            },
            working_directory=Path("/"),
        )
    )
    return result.standard_output if result.succeeded else None


def run_check(
    terminal: Terminal, runner: Runner, clone: Path | None, installed: str, now: datetime, as_json: bool
) -> int:
    """Run `goodall update --check` and return its exit code, always success."""
    setting = read_check_for_updates()
    if setting.problem is not None:
        return show_settings_unreadable(terminal, installed, as_json, setting.problem)
    if not setting.turned_on:
        return show_turned_off(terminal, installed, as_json)
    if clone is None or not OWN_REPOSITORY_PATTERN.match(origin_address(runner, clone)):
        return show_not_asked(terminal, installed, as_json)
    listing = ask_for_tags(runner)
    newest = newest_release(listing) if listing is not None else None
    if newest is None:
        return show_could_not_check(terminal, installed, as_json)
    installed_numbers = version_numbers(installed, VERSION_PATTERN)
    newest_numbers = version_numbers(newest, VERSION_PATTERN)
    update_available = (
        installed_numbers is not None and newest_numbers is not None and newest_numbers > installed_numbers
    )
    answer: dict[str, object] = {
        "schema_version": ANSWER_SCHEMA_VERSION,
        "checked_at": now.isoformat(),
        "installed_version": installed,
        "newest_version": newest,
        "update_available": update_available,
    }
    written = write_answer(answer)
    if not written:
        terminal.show_warnings([answer_not_kept_warning()])
    if as_json:
        terminal.write_json({"outcome": "checked", **answer})
    elif update_available:
        terminal.show_paragraph(f"Goodall {newest} is out, and you have {installed}. Run goodall update to install it.")
    else:
        terminal.show_paragraph(f"Goodall {installed} is the newest version.")
    return exit_codes.SUCCESS


def answer_not_kept_warning() -> Failure:
    return Failure(
        kind="update_answer_not_kept",
        what_happened="Goodall could not save this answer in a file, so the menu bar will not show it.",
        why="The folder that holds goodall's local settings could not be written.",
        what_to_do_next="Check that you can write to that folder (GOODALL_CONFIG_DIR, normally ~/.config/goodall).",
    )


def show_turned_off(terminal: Terminal, installed: str, as_json: bool) -> int:
    """Local settings say check_for_updates = false: nothing is asked."""
    if as_json:
        terminal.write_json({"outcome": "turned_off", "installed_version": installed})
        return exit_codes.SUCCESS
    terminal.show_paragraph(
        "Goodall did not look for a newer version, because your local settings turn it off "
        "(check_for_updates = false). To look, change that line to check_for_updates = true."
    )
    return exit_codes.SUCCESS


def show_settings_unreadable(terminal: Terminal, installed: str, as_json: bool, problem: str) -> int:
    """Goodall cannot tell whether local settings turn the check off, so nothing is asked, and it says why."""
    failure = settings_unreadable_failure(problem)
    if as_json:
        terminal.write_json(
            {"outcome": "settings_unreadable", "installed_version": installed, "failures": [failure.as_json()]}
        )
        return exit_codes.SUCCESS
    terminal.show_warnings([failure])
    return exit_codes.SUCCESS


def settings_unreadable_failure(problem: str) -> Failure:
    """The check asked nothing because goodall cannot read whether local settings turn it off."""
    return Failure(
        kind="update_check_settings_unreadable",
        what_happened=f"Goodall did not look for a newer version. {problem}",
        why="Your local settings may turn the check off, so goodall asks nothing until it can read them.",
        what_to_do_next=(
            "Fix your local settings: goodall doctor says what is wrong in them. The line that turns the check off "
            "is check_for_updates = false, and check_for_updates = true turns it on."
        ),
    )


def show_not_asked(terminal: Terminal, installed: str, as_json: bool) -> int:
    """This goodall is not a clone of goodall's own repository: nothing was asked, nothing is kept."""
    failure = Failure(
        kind="not_goodalls_own_repository",
        what_happened=(
            "This goodall was not installed from goodall's own repository, so it did not look for a newer version."
        ),
        why="It only asks about the releases of the repository it came from, and only when that is goodall's own.",
        what_to_do_next="Ask whoever gave you this goodall whether a newer version exists.",
    )
    if as_json:
        terminal.write_json({"outcome": "not_asked", "installed_version": installed, "failures": [failure.as_json()]})
    else:
        terminal.show_paragraph(failure.what_happened + " " + failure.what_to_do_next)
    return exit_codes.SUCCESS


def show_could_not_check(terminal: Terminal, installed: str, as_json: bool) -> int:
    """The request failed. Exit 0: being offline is nothing to fix. The last answer stays in its file."""
    last = read_last_answer()
    if as_json:
        document: dict[str, object] = {"outcome": "could_not_check", "installed_version": installed}
        if last is not None:
            document["last_answer"] = last
        terminal.write_json(document)
        return exit_codes.SUCCESS
    terminal.show_paragraph(
        "Goodall could not look for a newer version. Nothing was changed. Try again when you are online."
    )
    if last is not None:
        terminal.show_paragraph(
            f"The last check, at {show_when(last.get('checked_at'))}, found Goodall {last.get('newest_version')}."
        )
    return exit_codes.SUCCESS
