#!/usr/bin/env python3
"""Claude Code hook: keep a factory session inside the folders it was given.

Why this exists. The factory's runner (`tools/factory/factory_runner.py`, ADR 0035)
starts an agent session in a worktree of its own and makes one more worktree
for each issue the session takes, all side by side under
`.claude/worktrees/`. A session once wrote a whole tested fix in the
worktree of a different issue. Its commit there was refused, the session
ended, and the fix was never committed anywhere. This hook refuses the
first edit in the wrong folder, while moving is still cheap, and says which
folders are the session's own.

Who calls it. Claude Code, through `.claude/settings.json`, as a PreToolUse
hook on Edit, Write, NotebookEdit and Bash, with the hook's JSON on standard
input. It exits 2 with the reason on standard error to refuse; Claude Code
blocks the tool call and shows the agent the reason.

What it allows. A session the factory started may change files in:

- the folder it started in, `factory-session-<seat>-<session>`;
- the worktree of each issue it took with `factory.py take`,
  `factory-<issue id>`, and of a later attempt at it, `factory-<issue id>-2`;
- anywhere outside the repository, where handoff notes and verdict files go.

Every session may also use the worktree of any issue its seat has in
progress with a pull request linked, because the session prompt asks each one
to fix a conflict on its seat's open pull requests, and an earlier session
took those issues. A session started in place of one that left no handoff
note is told by the runner to carry that session's work on, so it may also
use that session's folder and the worktree of any issue its seat has in
progress, linked or not.

Everything else inside the repository is refused: another issue's worktree,
another session's folder, and the main checkout, which is the owner's.

Design decisions a reader would otherwise have to reverse-engineer:

- Only a session the factory started is judged. The hook knows one by two
  things together: the GOODALL_SEAT environment variable the runner sets,
  and the seat's Beads record naming this session as `factory_session`. A
  session the owner opened as a seat is left alone, because the owner
  points it wherever they like.
- Beads is asked afresh on every call (about half a second), so an issue
  taken a moment ago is allowed at once. Only factory sessions pay for it.
- For Bash, only `git commit` is judged: it is the moment the work is
  recorded, and where the session that lost its fix was stopped. Reading
  another worktree is always allowed. A file changed through Bash by other
  means (a script, a redirect) is not seen here; the commit is.
- When Beads cannot answer, the call is allowed. A broken check must not
  stop all work.
- Finding the `git commit` in a Bash command is the work of
  `branch_merge_status.py`, the hook beside this one, which already follows
  `cd` and `git -C`.
- Standard library only, and it calls `subprocess` directly. This file is
  repository tooling that runs before the `goodall` package is importable, so
  the package's runner gateway (AGENTS.md invariant 9) does not apply to it.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

# The hooks folder is not a package, so the hook beside this one is found by
# putting the folder on the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import branch_merge_status  # noqa: E402

EXIT_ALLOW = 0
# Claude Code treats exit code 2 from a PreToolUse hook as "block this tool
# call and show standard error to the agent".
EXIT_BLOCK = 2

BEADS_TIMEOUT_SECONDS = 15

PATH_FIELD_BY_EDIT_TOOL = {
    "Edit": "file_path",
    "Write": "file_path",
    "NotebookEdit": "notebook_path",
}

# How many characters of a session's id the runner puts in the name of the folder it starts in.
SESSION_ID_LENGTH_IN_FOLDER_NAME = 8


@dataclass
class FactorySession:
    """What the seat's Beads record says about the session the factory started for it."""

    seat_key: str
    session: str
    taken: list[str]  # the issues it took, as `factory.py take` wrote them
    restart_of: str  # the session that left no handoff note, when this one was started in its place


# --- Beads -------------------------------------------------------------------------


def ask_beads(arguments: list[str], directory: Path) -> object:
    """Run `bd ... --json` and return what it printed, parsed. None when it could not answer."""
    succeeded, output, _problem = branch_merge_status.run_command(
        ["bd", *arguments, "--json"], directory, BEADS_TIMEOUT_SECONDS
    )
    if not succeeded:
        return None
    try:
        return json.loads(output)
    except json.JSONDecodeError:
        return None


def factory_session_of(seat_key: str, directory: Path) -> FactorySession | None:
    """The session the factory has in flight for a seat, or None when there is none to read."""
    answer = ask_beads(["show", f"goodall-seat-{seat_key}"], directory)
    if not isinstance(answer, list) or not answer or not isinstance(answer[0], dict):
        return None
    metadata = answer[0].get("metadata")
    if not isinstance(metadata, dict):
        return None
    session = str(metadata.get("factory_session") or "")
    if not session:
        return None

    taken: list[str] = []
    # `factory_issue` is the one issue a session was started on before sessions took their own.
    for issue_id in [str(metadata.get("factory_issue") or ""), *str(metadata.get("factory_taken") or "").split(",")]:
        if issue_id and issue_id not in taken:
            taken.append(issue_id)
    return FactorySession(
        seat_key=seat_key,
        session=session,
        taken=taken,
        restart_of=str(metadata.get("factory_restart_of") or ""),
    )


def issues_in_progress_for(seat_key: str, directory: Path, *, with_pull_request: bool = False) -> list[str]:
    """The seat's issues in progress; with `with_pull_request`, only those linked to a pull request."""
    answer = ask_beads(["list", "--assignee", seat_key, "--status", "in_progress"], directory)
    if not isinstance(answer, list):
        return []
    issue_ids: list[str] = []
    for issue in answer:
        if not isinstance(issue, dict) or not issue.get("id"):
            continue
        if with_pull_request and not issue.get("external_ref"):
            continue
        issue_ids.append(str(issue["id"]))
    return issue_ids


# --- Folders -----------------------------------------------------------------------


def main_checkout_of(directory: Path) -> Path | None:
    """The repository's main checkout, whichever of its worktrees `directory` is in."""
    succeeded, output, _problem = branch_merge_status.run_command(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        directory,
        branch_merge_status.GIT_TIMEOUT_SECONDS,
    )
    if not succeeded or not output.strip():
        return None
    # The common folder is the main checkout's `.git`.
    return Path(output.strip()).parent.resolve()


def worktree_name_of(path: Path, main_checkout: Path) -> str | None:
    """Which folder under `.claude/worktrees/` a path is in.

    "" for a path in the main checkout itself, and None for a path outside the repository.
    """
    try:
        inside = path.relative_to(main_checkout)
    except ValueError:
        return None
    parts = inside.parts
    if len(parts) >= 3 and parts[0] == ".claude" and parts[1] == "worktrees":
        return parts[2]
    return ""


def is_the_worktree_of(folder_name: str, issue_id: str) -> bool:
    """Whether a folder is an issue's worktree: `factory-<id>`, or `factory-<id>-<attempt>`."""
    return re.fullmatch(re.escape(f"factory-{issue_id}") + r"(-\d+)?", folder_name) is not None


def session_folder_name(seat_key: str, session: str) -> str:
    return f"factory-session-{seat_key}-{session[:SESSION_ID_LENGTH_IN_FOLDER_NAME]}"


def is_allowed(folder_name: str, session: FactorySession, directory: Path) -> bool:
    if folder_name == session_folder_name(session.seat_key, session.session):
        return True
    for issue_id in session.taken:
        if is_the_worktree_of(folder_name, issue_id):
            return True
    if session.restart_of:
        if folder_name == session_folder_name(session.seat_key, session.restart_of):
            return True
        for issue_id in issues_in_progress_for(session.seat_key, directory):
            if is_the_worktree_of(folder_name, issue_id):
                return True
    # Keeping the seat's open pull requests mergeable is part of every session's job, and the issue
    # behind one was usually taken by an earlier session, so its worktree is allowed too.
    for issue_id in issues_in_progress_for(session.seat_key, directory, with_pull_request=True):
        if is_the_worktree_of(folder_name, issue_id):
            return True
    return False


# --- What the tool call would change ----------------------------------------------------


def folders_the_call_changes(hook_input: dict[str, object], working_directory: Path) -> list[Path]:
    """The file an edit tool would write, or the folder of each `git commit` in a Bash command."""
    tool_input = hook_input.get("tool_input")
    if not isinstance(tool_input, dict):
        return []
    tool_name = hook_input.get("tool_name")

    if isinstance(tool_name, str) and tool_name in PATH_FIELD_BY_EDIT_TOOL:
        file_path = tool_input.get(PATH_FIELD_BY_EDIT_TOOL[tool_name])
        if not isinstance(file_path, str) or not file_path:
            return []
        return [working_directory / file_path]

    if tool_name == "Bash":
        bash_command = tool_input.get("command")
        if not isinstance(bash_command, str):
            return []
        folders: list[Path] = []
        for call in branch_merge_status.find_guarded_git_calls(bash_command, working_directory):
            if call.subcommand == "commit":
                folders.append(call.directory)
        return folders
    return []


def refusal(path: Path, folder_name: str, session: FactorySession, main_checkout: Path) -> str:
    worktrees = main_checkout / ".claude" / "worktrees"
    if folder_name:
        where = f"{worktrees / folder_name}, a worktree this agent session was not given"
    else:
        where = "the repository's main checkout, which is the owner's"
    lines = [
        f"Blocked: {path} is in {where}.",
        f"An agent session the factory started changes files only in the folder it started in and in the "
        f"worktree of each issue it took (ADR 0035). This session's folders, as the {session.seat_key} "
        "seat's record has them:",
        f"- {worktrees / session_folder_name(session.seat_key, session.session)} (where it started)",
    ]
    for issue_id in session.taken:
        lines.append(f"- {worktrees / f'factory-{issue_id}'} ({issue_id})")
    lines.append(
        "Make the change in the worktree of the issue it belongs to. If you have already made changes in "
        "the wrong folder, move them with `git -C <wrong folder> diff > <file outside the repository>` and "
        "`git -C <right folder> apply <that file>`. To work on another issue in your queue, take it first: "
        f"`python3 tools/factory.py take <issue id> --seat {session.seat_key} --session {session.session}`."
    )
    return "\n".join(lines)


def main() -> int:
    seat_key = os.environ.get("GOODALL_SEAT", "").strip()
    if not seat_key:
        return EXIT_ALLOW

    hook_input = branch_merge_status.read_hook_input()
    working_directory = branch_merge_status.directory_from_hook_input(hook_input)
    changed = folders_the_call_changes(hook_input, working_directory)
    if not changed:
        return EXIT_ALLOW

    main_checkout = main_checkout_of(working_directory)
    if main_checkout is None:
        return EXIT_ALLOW

    session: FactorySession | None = None
    for path in changed:
        # `resolve` works out `..` and symbolic links, so the path is compared as the folder it really is.
        folder_name = worktree_name_of(path.expanduser().resolve(), main_checkout)
        if folder_name is None:
            continue
        if session is None:
            session = factory_session_of(seat_key, working_directory)
            if session is None or session.session != hook_input.get("session_id"):
                # Beads could not answer, or this is not the session the factory started.
                return EXIT_ALLOW
        if not is_allowed(folder_name, session, working_directory):
            print(refusal(path, folder_name, session, main_checkout), file=sys.stderr)
            return EXIT_BLOCK
    return EXIT_ALLOW


if __name__ == "__main__":
    sys.exit(main())
