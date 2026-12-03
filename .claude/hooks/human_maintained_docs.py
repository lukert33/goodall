#!/usr/bin/env python3
"""Claude Code hook: keep agents from changing the owner's strategy briefs.

Why this exists. `docs/strategy-briefs/human-maintained/` holds what the
project owner has decided goodall is for. Agents read it to learn the goal.
If an agent could also tidy or "update" it, the owner could no longer trust
that the words there are their own. AGENTS.md states the rule; this hook
refuses the tool call when an agent forgets it, and says what to do instead.

Who calls it. Claude Code, through `.claude/settings.json`, as a PreToolUse
hook on Edit, Write, NotebookEdit and Bash, with the hook's JSON on standard
input. Exit 2 blocks the tool call and shows standard error to the agent.

Design decisions a reader would otherwise have to reverse-engineer:

- The folder is recognized by its path, wherever the checkout is. Agents work
  in git worktrees, and a brief must be safe in every one of them and in the
  main checkout, so the hook looks for `docs/strategy-briefs/human-maintained`
  inside the path instead of comparing against one repository root.
- Bash is judged by a list of commands known only to read (`cat`, `grep`,
  `git diff` and so on). A command that names the folder and is not on the
  list is refused. Wrongly refusing a harmless command is cheap: the agent
  reads the file another way. Wrongly allowing a change is what this hook
  exists to prevent.
- Only the part of a Bash line that names the folder is judged, so
  `cat <brief> && echo done > notes.txt` is allowed.
- This stops mistakes, not a determined agent. A command that reaches the
  folder without naming it (`rm -rf docs`, a wildcard, a script that builds
  the path) is not seen. Two other layers cover that: the permission rule in
  `.claude/settings.json`, and the pull request check
  (`.github/scripts/human_maintained_commits.py`), which is the only layer
  that also covers tools other than Claude Code.
- Standard library only. This file is repository tooling that runs before
  the `goodall` package is importable.
"""

from __future__ import annotations

import json
import os.path
import re
import shlex
import sys
from pathlib import Path

EXIT_ALLOW = 0
# Claude Code treats exit code 2 from a PreToolUse hook as "block this tool
# call and show standard error to the agent".
EXIT_BLOCK = 2

PROTECTED_FOLDER = "docs/strategy-briefs/human-maintained"

# The folder's name inside a Bash command, written from any directory:
# `docs/strategy-briefs/human-maintained/x.md` from the repository root, or
# `strategy-briefs/human-maintained` from inside `docs`. The ending keeps a
# sibling such as `human-maintained-drafts` from matching.
FOLDER_IN_A_COMMAND = re.compile(r"strategy-briefs/human-maintained(?![\w-])")

# The tools that change a file, and the name each gives the file's path.
PATH_FIELD_BY_EDIT_TOOL = {
    "Edit": "file_path",
    "Write": "file_path",
    "NotebookEdit": "notebook_path",
}

# Programs that only read the files they are given.
READ_ONLY_PROGRAMS = {
    "awk",
    "bat",
    "cat",
    "diff",
    "file",
    "find",
    "grep",
    "head",
    "less",
    "ls",
    "more",
    "rg",
    "sed",
    "stat",
    "tail",
    "tree",
    "wc",
}
READ_ONLY_GIT_SUBCOMMANDS = {"blame", "cat-file", "diff", "grep", "log", "ls-files", "ls-tree", "show", "status"}

# The options that turn two of the read-only programs into ones that write.
SED_OPTIONS_THAT_WRITE = ("-i", "--in-place")
FIND_OPTIONS_THAT_WRITE = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls"}

# git options that take a separate value, so the value is not mistaken for
# the subcommand: `git -C some/dir log`.
GIT_OPTIONS_WITH_A_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}

# Splits one shell line into its separate commands. Good enough for the
# commands agents write; it does not try to be a full shell parser.
SHELL_COMMAND_SEPARATORS = re.compile(r"&&|\|\||;|\||\n")

# Where a command sends its output: `> file`, `>> file`, `2> file`.
REDIRECT_TARGET = re.compile(r">>?\s*(\S+)")
# `2>&1` copies one stream to another and writes no file. It is removed
# first so that the pattern above does not read `&1` as a file name.
STREAM_COPY = re.compile(r"\d?>&\d")

WHAT_TO_DO_INSTEAD = (
    f'Only the owner edits {PROTECTED_FOLDER}/ (AGENTS.md, "Where guidance lives"). '
    "Leave its files as they are and describe the change you would make, in your reply or in the "
    "pull request description, so the owner can make it."
)


# --- The edit tools ----------------------------------------------------------


def path_is_inside_protected_folder(file_path: str, working_directory: Path) -> bool:
    """Whether a path given to an edit tool points into the protected folder.

    A relative path is taken from the working directory. `..` is worked out
    before looking, so `human-maintained/../notes.md` is outside.
    """
    absolute_path = os.path.normpath(working_directory / file_path)
    # The slashes on both sides make this match whole folder names only.
    return f"/{PROTECTED_FOLDER}/" in absolute_path + "/"


# --- Bash --------------------------------------------------------------------


def split_into_words(shell_command: str) -> list[str]:
    """Split one command into words the way a shell would, forgivingly.

    `shlex` raises on an unfinished quote. A hook must not crash on odd
    input, so fall back to splitting on whitespace.
    """
    try:
        return shlex.split(shell_command)
    except ValueError:
        return shell_command.split()


def git_subcommand(words: list[str]) -> str:
    """The subcommand of a git command: "log" for `git -C some/dir log`."""
    index = 1
    while index < len(words):
        word = words[index]
        if word in GIT_OPTIONS_WITH_A_VALUE:
            index += 2
            continue
        if word.startswith("-"):
            index += 1
            continue
        return word
    return ""


def command_only_reads(words: list[str]) -> bool:
    """Whether one command is known to leave the files it names unchanged."""
    program = Path(words[0]).name

    if program == "git":
        return git_subcommand(words) in READ_ONLY_GIT_SUBCOMMANDS
    if program not in READ_ONLY_PROGRAMS:
        return False

    if program == "sed":
        for word in words[1:]:
            # `-i` is also written with its backup suffix attached: `-i.bak`.
            if word.startswith(SED_OPTIONS_THAT_WRITE):
                return False
    if program == "find":
        for word in words[1:]:
            if word in FIND_OPTIONS_THAT_WRITE:
                return False
    return True


def problem_with_bash_command(bash_command: str) -> str:
    """Why a Bash line may change the protected folder, or "" if it may not."""
    for piece in SHELL_COMMAND_SEPARATORS.split(bash_command):
        if not FOLDER_IN_A_COMMAND.search(piece):
            continue
        words = split_into_words(piece.strip())
        if not words:
            continue

        if words[0] == "cd":
            # Commands after the `cd` would no longer name the folder, so
            # nothing below could judge them.
            return (
                f"Blocked `cd` into {PROTECTED_FOLDER}/. Read its files with paths from the repository root "
                "instead, so each command can be checked. " + WHAT_TO_DO_INSTEAD
            )

        for target in REDIRECT_TARGET.findall(STREAM_COPY.sub("", piece)):
            if FOLDER_IN_A_COMMAND.search(target):
                return f"Blocked a command that writes its output to {target}. " + WHAT_TO_DO_INSTEAD

        if not command_only_reads(words):
            return (
                f"Blocked `{piece.strip()}`: it names {PROTECTED_FOLDER}/ and is not a command known only to "
                "read (cat, head, tail, grep, rg, ls, wc, find, sed -n, git diff, git log, git show). "
                + WHAT_TO_DO_INSTEAD
            )
    return ""


# --- The hook ----------------------------------------------------------------


def problem_with_tool_call(hook_input: dict[str, object]) -> str:
    """Why this tool call is refused, or "" to allow it."""
    tool_name = hook_input.get("tool_name")
    tool_input = hook_input.get("tool_input")
    if not isinstance(tool_name, str) or not isinstance(tool_input, dict):
        return ""

    if tool_name == "Bash":
        bash_command = tool_input.get("command")
        if not isinstance(bash_command, str):
            return ""
        return problem_with_bash_command(bash_command)

    path_field = PATH_FIELD_BY_EDIT_TOOL.get(tool_name)
    if path_field is None:
        return ""
    file_path = tool_input.get(path_field)
    if not isinstance(file_path, str) or not file_path:
        return ""

    working_directory = hook_input.get("cwd")
    if not isinstance(working_directory, str) or not working_directory:
        working_directory = str(Path.cwd())
    if path_is_inside_protected_folder(file_path, Path(working_directory)):
        return f"Blocked {tool_name} of {file_path}. " + WHAT_TO_DO_INSTEAD
    return ""


def read_hook_input() -> dict[str, object]:
    """Read the JSON Claude Code sends on standard input; {} if unreadable."""
    try:
        hook_input = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(hook_input, dict):
        return {}
    return hook_input


def main() -> int:
    problem = problem_with_tool_call(read_hook_input())
    if problem:
        print(problem, file=sys.stderr)
        return EXIT_BLOCK
    return EXIT_ALLOW


if __name__ == "__main__":
    sys.exit(main())
