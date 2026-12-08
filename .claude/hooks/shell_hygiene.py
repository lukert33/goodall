#!/usr/bin/env python3
"""Claude Code hook: refuse two Bash commands that are known to waste a session's time.

Why this exists. Two mistakes kept coming back in agent sessions on this
repository (AGENTS.md, "Shell"):

- A `cat` with no file to read, as in `cat | gh pr create --body-file -` or
  `--body "$(cat)"`. An agent's Bash command has nobody typing into it, so
  the `cat` waits until the command times out, and the pull request is
  never opened.
- An in-place `sed` whose script spans lines. macOS's `sed` does not read
  `\\n` in a replacement as a new line and wants its own layout for `a`, `i`
  and `c`, so these edits fail, or worse, change the wrong lines of a file.

Both have an obvious right way that always works, so the hook refuses the
command and names it.

Who calls it. Claude Code, through `.claude/settings.json`, as a PreToolUse
hook on Bash, with the hook's JSON on standard input. It exits 2 with the
reason on standard error to refuse; Claude Code blocks the command and shows
the agent the reason.

Design decisions a reader would otherwise have to reverse-engineer:

- The hook reads the command's text and nothing else: no files, no git.
- It reads the command as shell words (`shlex`, with shell punctuation kept
  apart), so `cat` inside a quoted string, or as part of another word, is
  not mistaken for the program. A command `shlex` cannot read is allowed:
  the hook refuses only what it is sure of.
- A `sed` that only prints (no `-i`) is left alone, whatever its script: it
  changes no file, so a mistake in it costs nothing.
- A long `sleep` is the third habit AGENTS.md names. Claude Code already
  refuses it, so this hook does not.
- Standard library only. This file is repository tooling that runs before
  the `goodall` package is importable.
"""

from __future__ import annotations

import json
import re
import shlex
import sys

EXIT_ALLOW = 0
# Claude Code treats exit code 2 from a PreToolUse hook as "block this tool
# call and show standard error to the agent".
EXIT_BLOCK = 2

# Shell words after which a new command starts.
STARTS_A_COMMAND = {"&&", "||", ";", "|", "(", "&"}
# Shell words that end a command's own words.
ENDS_A_COMMAND = {"&&", "||", ";", "|", ")", "&"}

# `$(cat)` inside double quotes is one shell word, so the words above never
# see it. This finds it in the command's text instead.
CAT_ALONE_IN_A_SUBSTITUTION = re.compile(r"\$\(\s*cat\s*\)")

# `-i`, `-i.bak`, `-Ei` and `--in-place` all make sed change the file.
SED_IN_PLACE_OPTION = re.compile(r"^(-[A-Za-z]*i.*|--in-place.*)$")

CAT_REFUSAL = (
    "Blocked: this `cat` has nothing to read. A Bash command here has no one typing into it, so `cat` "
    "would wait until the command times out.\n"
    "Write the text to a file and name the file (`gh pr create --body-file <file>`, "
    "`bd create --body-file <file>`), or give it in a here-document: `cat <<'EOF' ... EOF`."
)
SED_REFUSAL = (
    "Blocked: an in-place `sed` whose script spans lines. macOS's sed does not turn `\\n` into a new line "
    "and lays out `a`, `i` and `c` its own way, so these edits fail or change the wrong lines.\n"
    "Make the change with the Edit tool, or with a short Python script for a replacement across many "
    "files. A one-line `sed -i '' 's/old/new/'` is still allowed."
)


def shell_words(bash_command: str) -> list[str] | None:
    """The command as shell words, with `|`, `&&`, `;`, brackets and redirects as words of their own.

    None when the command cannot be read, such as one with an unfinished quote.
    """
    lexer = shlex.shlex(bash_command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    # shlex would otherwise treat everything after a `#` as a comment, and a
    # `#` is common inside issue titles and sed scripts.
    lexer.commenters = ""
    try:
        return list(lexer)
    except ValueError:
        return None


def commands_in(words: list[str]) -> list[tuple[str, list[str]]]:
    """Each command as (the word before it, its own words). The word before is "" for the first.

    A new line ends a command too, but `shlex` drops new lines between words, so a command that
    follows another on the next line is read as more words of the first. That only ever hides a
    command from this hook, which is the safe direction.
    """
    commands: list[tuple[str, list[str]]] = []
    word_before = ""
    current: list[str] = []
    for word in words:
        if word in STARTS_A_COMMAND or word in ENDS_A_COMMAND:
            if current:
                commands.append((word_before, current))
            current = []
            word_before = word
            continue
        current.append(word)
    if current:
        commands.append((word_before, current))
    return commands


def has_a_cat_with_nothing_to_read(bash_command: str, words: list[str]) -> bool:
    """Whether a `cat` is given no file, no redirect, and no output of another command to read."""
    if CAT_ALONE_IN_A_SUBSTITUTION.search(bash_command):
        return True
    for word_before, command in commands_in(words):
        # After a `|` the cat reads what the command before it printed.
        if command == ["cat"] and word_before != "|":
            return True
    return False


def has_an_in_place_sed_that_spans_lines(words: list[str]) -> bool:
    for _word_before, command in commands_in(words):
        if command[0] != "sed":
            continue
        changes_the_file = False
        spans_lines = False
        for argument in command[1:]:
            if SED_IN_PLACE_OPTION.match(argument):
                changes_the_file = True
            # A real new line inside the quoted script, or the two characters `\n`.
            if "\n" in argument or "\\n" in argument:
                spans_lines = True
        if changes_the_file and spans_lines:
            return True
    return False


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
    hook_input = read_hook_input()
    if hook_input.get("tool_name") != "Bash":
        return EXIT_ALLOW
    tool_input = hook_input.get("tool_input")
    if not isinstance(tool_input, dict):
        return EXIT_ALLOW
    bash_command = tool_input.get("command")
    if not isinstance(bash_command, str):
        return EXIT_ALLOW

    words = shell_words(bash_command)
    if words is None:
        return EXIT_ALLOW

    if has_a_cat_with_nothing_to_read(bash_command, words):
        print(CAT_REFUSAL, file=sys.stderr)
        return EXIT_BLOCK
    if has_an_in_place_sed_that_spans_lines(words):
        print(SED_REFUSAL, file=sys.stderr)
        return EXIT_BLOCK
    return EXIT_ALLOW


if __name__ == "__main__":
    sys.exit(main())
