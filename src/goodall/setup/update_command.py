"""`goodall update`: move goodall's clone to the newest tagged version and reinstall it (goodall-oxkk.4).

Called by goodall.command_line.update_command. It is for a goodall in a person's own home folder, installed with
`uv tool install ./goodall`. It does, in this order, through the runner only:

1. Refuse when this goodall is the every-account install under `/usr/local/goodall`. That folder is owned by root so
   the eval account cannot change what records it (ADR 0022); `goodall update` changes nothing there and prints the
   one command an administrator runs.
2. Find the clone goodall was installed from (goodall.setup.every_account_install.folder_goodall_was_installed_from).
3. Refuse while a work block is open: the hooks run on every prompt, and a reinstall under them is not safe.
4. Refuse when the clone holds changes of the person's own, or a branch or commits of theirs. Nothing of a person's is
   ever discarded.
5. `git fetch --tags`, then check out the newest tag and run `uv tool install --reinstall <clone>`.

Decisions a reader would otherwise reverse-engineer:

- **Newest tag means highest version number, not latest date.** Only tags that read as `v1.2.3` or `1.2.3` count, and
  `v0.10.0` is newer than `v0.9.0`.
- **A clone left on `main` is fine** when everything on it is already on `origin/main`: the README's own install
  leaves the clone there, and checking out a tag loses nothing. Any other branch, or commits not upstream, is the
  person's own work and stops the update. A detached HEAD (where a previous update leaves the clone) is fine only
  when it is reachable from `origin/main` or a release tag; commits made there would be left on no branch.
- **Never backward.** `main` is normally ahead of the newest tag. When the newest tag is already an ancestor of
  HEAD, the clone is not moved. When the installed goodall is older than the tag (someone pulled main and did not
  reinstall), goodall is reinstalled from where the clone stands, so the menu's offer does not come back; otherwise
  the report says goodall is at or past the newest version. HEAD exactly at the tag with an older installed version
  retries a failed reinstall.
- **No migration.** Files goodall cannot rebuild are upgraded when read and never rewritten (ADR 0028).
- **The menu bar icon is not rebuilt or restarted.** It is installed only in `/Applications`, built and owned by
  root (ADR 0022, ADR 0024); it only runs goodall commands, so it works against the new goodall. When one is
  installed, the report says once that an administrator updates it.
- **Exit codes.** A refusal or a failure exits 1. The every-account answer exits 0: nothing is wrong, and the
  command it prints is the whole answer.
- **Network.** Only through `git fetch` and `uv`, which the person asked for by running this (ADR 0011).
- **A reinstall that fails leaves the clone at the new tag.** Running `goodall update` again retries it.
"""

import importlib.metadata
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from goodall import __version__
from goodall.capture import work_blocks
from goodall.capture.work_blocks import RunningWorkBlock
from goodall.core import exit_codes
from goodall.core.local_settings import read_local_settings
from goodall.core.runner import Command, CommandResult, Runner
from goodall.core.terminal import Failure, Terminal
from goodall.setup import every_account_install, system_places, update_check
from goodall.surfaces import menu_bar_icon, pages, update_page

ADMINISTRATOR_COMMAND = "scripts/install-for-every-account.sh"
RELEASE_TAG_PATTERN = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
# How long git and uv may run before the runner stops them.
GIT_TIMEOUT_SECONDS = 120.0
UV_TIMEOUT_SECONDS = 600.0


def installed_version() -> str:
    """The version of the goodall that is running."""
    try:
        return importlib.metadata.version("goodall")
    except importlib.metadata.PackageNotFoundError:
        return __version__


def is_under_every_account_install(program_folder: Path) -> bool:
    """True when `program_folder` is inside the folder an administrator installs goodall into."""
    return system_places.GOODALL_INSTALL_FOLDER in [program_folder, *program_folder.parents]


def running_from_every_account_install() -> bool:
    """True when this goodall is the one at `/usr/local/goodall`. Tests replace this."""
    return is_under_every_account_install(Path(__file__).resolve())


def active_work_block_now(now: datetime) -> RunningWorkBlock | None:
    """The open work block of this account, or None; also None when this account has no readable eval settings.

    Tests replace this. Trap: with no readable local settings there is no log directory to look in, and no eval
    whose hooks could be running, so there is nothing to protect.
    """
    settings = read_local_settings()
    if isinstance(settings, list):
        return None
    return work_blocks.active_work_block(settings.log_directory.path, now)


Clock = Callable[[], datetime]


def run_update(
    terminal: Terminal, runner: Runner, clock: Clock, as_json: bool, check_only: bool = False, show_page: bool = False
) -> int:
    """Run `goodall update` and return its exit code.

    With `check_only`, only say whether a newer version exists. With `show_page`, open the page that tells an
    administrator how to install the newest version found, and change nothing.
    """
    old_version = installed_version()
    if show_page:
        return open_administrator_page(terminal, runner, as_json)
    if check_only:
        clone = every_account_install.folder_goodall_was_installed_from()
        return update_check.run_check(terminal, runner, clone, old_version, clock(), as_json)
    if running_from_every_account_install():
        report = UpdateReport("administrator_needed", old_version, None, administrator_message())
        return show_report(terminal, report, as_json)
    clone = every_account_install.folder_goodall_was_installed_from()
    if clone is None:
        return show_report(terminal, UpdateReport("refused", old_version, None, clone_not_found()), as_json)
    if active_work_block_now(clock()) is not None:
        return show_report(terminal, UpdateReport("refused", old_version, None, work_block_open()), as_json)
    refusal = check_clone_is_the_persons_to_move(runner, clone)
    if refusal is not None:
        return show_report(terminal, UpdateReport("refused", old_version, None, refusal), as_json)
    newest = newest_tag(runner, clone)
    if isinstance(newest, Failure):
        return show_report(terminal, UpdateReport("failed", old_version, None, newest), as_json)
    tag, new_version = newest
    if describe_head(runner, clone) == tag:
        if new_version == old_version:
            return show_report(terminal, UpdateReport("already_newest", old_version, new_version, None), as_json)
        # The clone is at the tag but the installed goodall is older: an earlier reinstall failed. Retry it.
    elif git(runner, clone, "merge-base", "--is-ancestor", tag, "HEAD").succeeded:
        # The clone is past the newest tag (the README's install leaves it on main). Checking out the tag would
        # move the person backward, so the clone stays where it is.
        if not is_older(old_version, new_version):
            return show_report(terminal, UpdateReport("already_newest", old_version, new_version, None), as_json)
        # The installed goodall is older than the tag: someone pulled main and did not reinstall. The menu keeps
        # offering the update until the installed version catches up, so reinstall from where the clone stands.
        problem = reinstall(runner, clone, CLONE_NOT_MOVED)
        outcome = "updated" if problem is None else "failed"
        return show_report(terminal, UpdateReport(outcome, old_version, new_version, problem), as_json)
    problem = move_and_reinstall(runner, clone, tag)
    outcome = "updated" if problem is None else "failed"
    return show_report(terminal, UpdateReport(outcome, old_version, new_version, problem), as_json)


def is_older(installed: str, newest: str) -> bool:
    """True when the `installed` version is older than `newest`; False when either cannot be read as a version."""
    installed_numbers = update_check.version_numbers(installed, update_check.VERSION_PATTERN)
    newest_numbers = update_check.version_numbers(newest, update_check.VERSION_PATTERN)
    if installed_numbers is None or newest_numbers is None:
        return False
    return installed_numbers < newest_numbers


def open_administrator_page(terminal: Terminal, runner: Runner, as_json: bool) -> int:
    """Write the page naming the commands an administrator runs, and open it (`goodall update --page`).

    The version is the newest one the last `goodall update --check` found and kept: this command makes no request.
    It refuses in a home-folder install, where the page's words ("installed for every account") would be untrue and
    goodall update itself installs the newer version. When the browser cannot open, it exits 1 so the menu bar icon
    shows the failure, and the message names the page's file so a person can open it themselves.
    """
    if not running_from_every_account_install():
        return show_page_failure(terminal, page_not_for_this_install(), as_json)
    last = update_check.read_last_answer()
    newest = last.get("newest_version") if last is not None else None
    if not isinstance(newest, str):
        failure = Failure(
            kind="no_newer_version_known",
            what_happened="Goodall has not found a newer version, so it has no update page to open.",
            why="The page names the newest version that goodall update --check found and kept.",
            what_to_do_next="Run goodall update --check, then run goodall update --page again.",
            commands_to_try=("goodall update --check", "goodall update --page"),
        )
        return show_page_failure(terminal, failure, as_json)
    folder = update_check.answer_file()
    if folder is None:
        return show_page_failure(terminal, page_not_written("GOODALL_CONFIG_DIR is a relative path"), as_json)
    try:
        page = update_page.write_page(folder.parent, newest)
    except OSError as error:
        return show_page_failure(terminal, page_not_written(str(error)), as_json)
    open_problem = pages.open_in_browser(runner, page)
    not_opened = None if open_problem is None else browser_not_opened(open_problem, page)
    if as_json:
        document: dict[str, object] = {"outcome": "page_opened" if not_opened is None else "page_not_opened"}
        document["newest_version"] = newest
        document["page"] = str(page)
        if not_opened is not None:
            document["failures"] = [not_opened.as_json()]
        terminal.write_json(document)
    elif not_opened is None:
        terminal.show_paragraph(f"Goodall opened a page in your browser that says how to install goodall {newest}.")
    else:
        terminal.show_failure(not_opened)
    return exit_codes.SUCCESS if not_opened is None else exit_codes.ERROR


def browser_not_opened(problem: str, page: Path) -> Failure:
    return Failure(
        kind="browser_not_opened",
        what_happened=f"Goodall could not open your browser ({problem}).",
        why="The update page was written, but macOS did not show it.",
        what_to_do_next=f"Open this file yourself: {pages.as_written_for_people(page)}",
    )


def page_not_for_this_install() -> Failure:
    return Failure(
        kind="page_not_for_this_install",
        what_happened="This goodall is installed in your own account, so it has no update page to open.",
        why="The page is for goodall installed for every account, which only an administrator can update.",
        what_to_do_next="Run goodall update to install the newest version yourself.",
        commands_to_try=("goodall update",),
    )


def page_not_written(reason: str) -> Failure:
    return Failure(
        kind="update_page_not_written",
        what_happened=f"Goodall could not write the update page: {reason}.",
        why="The page is kept in the folder that holds goodall's local settings.",
        what_to_do_next="Check that you can write to that folder (GOODALL_CONFIG_DIR, normally ~/.config/goodall).",
    )


def show_page_failure(terminal: Terminal, failure: Failure, as_json: bool) -> int:
    if as_json:
        terminal.write_json({"outcome": "failed", "failures": [failure.as_json()]})
    else:
        terminal.show_failure(failure)
    return exit_codes.ERROR


@dataclass(frozen=True)
class UpdateReport:
    """What one run came to: `outcome` is updated, already_newest, administrator_needed, refused or failed."""

    outcome: str
    old_version: str
    new_version: str | None
    failure: Failure | None


def show_report(terminal: Terminal, report: UpdateReport, as_json: bool) -> int:
    """Print the report as text or one JSON document and return the exit code."""
    exit_code = exit_codes.ERROR if report.outcome in ("refused", "failed") else exit_codes.SUCCESS
    icon_note = menu_bar_icon.installed_helper() is not None and report.outcome == "updated"
    if as_json:
        document: dict[str, object] = {
            "old_version": report.old_version,
            "new_version": report.new_version,
            "outcome": report.outcome,
        }
        if report.failure is not None:
            document["failures"] = [report.failure.as_json()]
        if icon_note:
            document["menu_bar_icon"] = ICON_NOTE
        terminal.write_json(document)
        return exit_code
    if report.failure is not None and exit_code == exit_codes.ERROR:
        terminal.show_failure(report.failure)
    elif report.failure is not None:
        terminal.show_paragraph(report.failure.what_happened + " " + report.failure.what_to_do_next)
        terminal.show_commands(report.failure.commands_to_try)
    elif report.outcome == "already_newest":
        terminal.show_paragraph(f"goodall {report.old_version} is at or past the newest version. Nothing was changed.")
    else:
        terminal.show_paragraph(f"Updated goodall from {report.old_version} to {report.new_version}.")
    if icon_note:
        terminal.show_paragraph(ICON_NOTE)
    return exit_code


ICON_NOTE = (
    f"The menu bar icon was not changed: an administrator updates it by running {ADMINISTRATOR_COMMAND} from the clone."
)


def git(runner: Runner, clone: Path, *arguments: str) -> CommandResult:
    """Run git in the clone, with no prompt and none of the caller's `GIT_*` settings."""
    return runner.run(
        Command(
            ["git", "-c", "credential.interactive=never", "-C", str(clone), *arguments],
            timeout_seconds=GIT_TIMEOUT_SECONDS,
            removed_environment_prefixes=["GIT_", "SSH_ASKPASS"],
            extra_environment={"GIT_TERMINAL_PROMPT": "0"},
        )
    )


def check_clone_is_the_persons_to_move(runner: Runner, clone: Path) -> Failure | None:
    """None when checking out a tag in the clone loses nothing of the person's, else the reason it stops."""
    status = git(runner, clone, "status", "--porcelain")
    if not status.succeeded:
        return git_failed("look at the clone", status)
    if status.standard_output.strip():
        return Failure(
            kind="clone_has_changes",
            what_happened=f"The clone at {clone} has changes of your own. Nothing was changed.",
            why="Moving to a newer version would discard them.",
            what_to_do_next="Commit or stash your changes, or undo them, then run goodall update again.",
        )
    branch = git(runner, clone, "branch", "--show-current").standard_output.strip()
    if branch not in ("", "main"):
        return Failure(
            kind="clone_on_own_branch",
            what_happened=f"The clone at {clone} is on your own branch, {branch}. Nothing was changed.",
            why="goodall update moves the clone to a release, which would leave your branch behind.",
            what_to_do_next=f"Switch back with git -C {clone} switch main, then run goodall update again.",
        )
    fetched = git(runner, clone, "fetch", "--tags", "origin")
    if not fetched.succeeded:
        return git_failed("fetch the newest versions", fetched)
    upstream = git(runner, clone, "merge-base", "--is-ancestor", "HEAD", "origin/main")
    if upstream.succeeded or head_is_inside_a_release(runner, clone):
        return None
    where = "on main" if branch == "main" else "on a detached HEAD"
    return Failure(
        kind="clone_has_own_commits",
        what_happened=f"The clone at {clone} has commits of your own {where}. Nothing was changed.",
        why="Moving to a release would leave them behind.",
        what_to_do_next=(
            "Move your commits to a branch of their own (git branch my-work), then run goodall update again."
        ),
    )


def head_is_inside_a_release(runner: Runner, clone: Path) -> bool:
    """True when some release tag contains HEAD, so HEAD is a released commit (where an update leaves the clone)."""
    containing = git(runner, clone, "tag", "--contains", "HEAD")
    for tag in containing.standard_output.split():
        if RELEASE_TAG_PATTERN.match(tag):
            return True
    return False


def newest_tag(runner: Runner, clone: Path) -> tuple[str, str] | Failure:
    """The newest release tag in the clone and its version, or the failure. The clone was fetched just before."""
    listed = git(runner, clone, "tag", "--list")
    best: tuple[tuple[int, int, int], str] | None = None
    for tag in listed.standard_output.split():
        matched = RELEASE_TAG_PATTERN.match(tag)
        if matched is None:
            continue
        numbers = (int(matched.group(1)), int(matched.group(2)), int(matched.group(3)))
        if best is None or numbers > best[0]:
            best = (numbers, tag)
    if best is None:
        return Failure(
            kind="no_release_tag",
            what_happened=f"The clone at {clone} has no tagged version. Nothing was changed.",
            why="goodall update moves to the newest tag, and there is none to move to.",
            what_to_do_next="Ask whoever gave you goodall whether a release exists, then run goodall update again.",
        )
    numbers, tag = best
    return tag, f"{numbers[0]}.{numbers[1]}.{numbers[2]}"


def describe_head(runner: Runner, clone: Path) -> str | None:
    """The tag the clone is exactly at, or None."""
    described = git(runner, clone, "describe", "--tags", "--exact-match", "HEAD")
    if not described.succeeded:
        return None
    return described.standard_output.strip()


# Where uv is usually installed, besides a PATH: the menu bar icon starts goodall with almost no PATH
# (docs/surfaces/menu-bar-icon.md), so `goodall update` run from the menu cannot find uv by searching. The first two
# are inside the home folder (uv's own installer, and cargo); the others are Homebrew's and a manual install's.
# Tests replace UV_FIXED_PLACES, so a real uv on the developer's Mac never answers for a test.
UV_HOME_PLACES = (".local/bin/uv", ".cargo/bin/uv")
UV_FIXED_PLACES = (Path("/opt/homebrew/bin/uv"), Path("/usr/local/bin/uv"))


def find_uv(runner: Runner) -> Path | None:
    """Where uv is: on the PATH, else in the places uv is usually installed; None when it is in none of them.

    git needs no such search: it is /usr/bin/git on a Mac, and a program started with no PATH at all still
    finds it there. (Trap: a git installed only by Homebrew is found by a Terminal's PATH and not by the menu.)
    """
    found = runner.find_program("uv")
    if found is not None:
        return found
    candidates = [Path.home() / place for place in UV_HOME_PLACES] + list(UV_FIXED_PLACES)
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def move_and_reinstall(runner: Runner, clone: Path, tag: str) -> Failure | None:
    """Check out `tag` and reinstall goodall from the clone; None when both worked."""
    if find_uv(runner) is None:
        return uv_not_found()
    checked_out = git(runner, clone, "checkout", "--detach", tag)
    if not checked_out.succeeded:
        return git_failed(f"check out {tag}", checked_out)
    return reinstall(runner, clone, CLONE_MOVED)


# Why a failed reinstall leaves goodall where it is, for each way of getting there.
CLONE_MOVED = "The clone is now at the newest version, but the installed goodall is not."
CLONE_NOT_MOVED = "The clone is already past the newest version, but the installed goodall is older."


def reinstall(runner: Runner, clone: Path, why_it_matters: str) -> Failure | None:
    """Reinstall goodall from the clone as it stands; None when it worked."""
    uv = find_uv(runner)
    if uv is None:
        return uv_not_found()
    installed = runner.run(
        Command([str(uv), "tool", "install", "--reinstall", str(clone)], timeout_seconds=UV_TIMEOUT_SECONDS)
    )
    if installed.succeeded:
        return None
    return Failure(
        kind="reinstall_failed",
        what_happened=(
            f"uv could not reinstall goodall from {clone}: {installed.problem or installed.standard_error.strip()}"
        ),
        why=why_it_matters,
        what_to_do_next="Fix what uv reported above, then run goodall update again.",
    )


def uv_not_found() -> Failure:
    return Failure(
        kind="uv_not_found",
        what_happened="goodall could not find uv on your PATH. Nothing was changed.",
        why="goodall reinstalls itself with uv, the program you installed it with.",
        what_to_do_next=(
            "Install uv (https://docs.astral.sh/uv/), open a new Terminal window, then run goodall update again."
        ),
    )


def git_failed(step: str, result: CommandResult) -> Failure:
    return Failure(
        kind="git_failed",
        what_happened=f"git could not {step}: {result.problem or result.standard_error.strip()}",
        why="goodall update uses git in the clone it was installed from.",
        what_to_do_next="Fix what git reported, check you are online, then run goodall update again.",
    )


def clone_not_found() -> Failure:
    return Failure(
        kind="clone_not_found",
        what_happened="goodall could not find the clone it was installed from. Nothing was changed.",
        why="It was moved or deleted, or goodall was not installed from a folder.",
        what_to_do_next=(
            "Clone goodall again, then run uv tool install --reinstall ./goodall in the folder that holds the clone."
        ),
    )


def work_block_open() -> Failure:
    return Failure(
        kind="work_block_open",
        what_happened="A work block is open, so goodall was not updated.",
        why="The hooks run on every prompt, and a reinstall under them is not safe.",
        what_to_do_next="End the work block with goodall stop, then run goodall update again.",
        commands_to_try=("goodall stop", "goodall update"),
    )


def administrator_message() -> Failure:
    return Failure(
        kind="administrator_needed",
        what_happened="This goodall is installed for every account, so goodall update changed nothing.",
        why="An administrator owns that install, so the eval account cannot change what records it.",
        what_to_do_next=(
            "An administrator moves the clone to the newest tagged version, then runs this from the clone:"
        ),
        commands_to_try=(ADMINISTRATOR_COMMAND,),
    )
