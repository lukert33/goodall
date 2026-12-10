"""A golden test of every subcommand's `--help` and its usage error.

The command line's parser is being split into one module per command group
(goodall-j8ip). That move must not change one word of help, one default or
one usage error, so this test records what `goodall <command> --help` and
`goodall <command> --no-such-flag` print today, for every command and group,
in `golden/help_and_usage_errors.json`, and fails on any difference.

To accept an intended change of wording, run
`GOODALL_UPDATE_GOLDEN=1 uv run pytest tests/command_line/test_help_golden.py`
and review the diff of the golden file like any other change.
Traps: argparse wraps help at the terminal's width, so the test pins COLUMNS;
and it aligns the help column differently between Python 3.12 patch releases
(CI has 3.12.3, a Mac may have 3.12.13). So the recorded output has every run
of whitespace removed (older argparse also breaks a line after a hyphen
inside a word, so a space cannot be trusted): wording, order and defaults
are compared, layout is not.
"""

import argparse
import contextlib
import io
import json
import os
from pathlib import Path

import pytest

from goodall.command_line import cli
from goodall.core.fake_runner import FakeRunner

GOLDEN_FILE = Path(__file__).parent / "golden" / "help_and_usage_errors.json"


def walk_parser(parser: argparse.ArgumentParser, prefix: list[str]) -> tuple[list[list[str]], list[list[str]]]:
    """Return the words of every group and of every runnable command the parser knows.

    argparse has no public way to list subcommands, so this reads the
    `_SubParsersAction` it keeps in `parser._actions` (as test_cli.py does).
    Reading the parser, not a copied list, means a new command is covered
    the moment it exists, and the golden file then fails until it is recorded.
    """
    groups: list[list[str]] = []
    commands: list[list[str]] = []
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        for name, subparser in action.choices.items():
            words = [*prefix, name]
            child_groups, child_commands = walk_parser(subparser, words)
            if child_commands:
                groups.append(words)
                groups.extend(child_groups)
                commands.extend(child_commands)
            else:
                commands.append(words)
    return groups, commands


def capture(arguments: list[str]) -> dict[str, object]:
    """Run goodall in-process and return its exit code and everything it printed."""
    captured_output = io.StringIO()
    with contextlib.redirect_stdout(captured_output), contextlib.redirect_stderr(captured_output):
        exit_code = cli.main(arguments, runner=FakeRunner())
    return {"exit_code": exit_code, "output": "".join(captured_output.getvalue().split())}


def current_behavior() -> dict[str, dict[str, object]]:
    """Capture help for the program, every group and every command, and a usage error for each."""
    behavior: dict[str, dict[str, object]] = {}
    behavior["goodall --help"] = capture(["--help"])
    behavior["goodall"] = capture([])
    behavior["goodall --no-such-flag"] = capture(["--no-such-flag"])
    group_words, command_words = walk_parser(cli.build_parser(), [])
    for words in group_words:
        behavior[f"goodall {' '.join(words)}"] = capture(words)
        behavior[f"goodall {' '.join(words)} --help"] = capture([*words, "--help"])
    for words in command_words:
        behavior[f"goodall {' '.join(words)} --help"] = capture([*words, "--help"])
        behavior[f"goodall {' '.join(words)} --no-such-flag"] = capture([*words, "--no-such-flag"])
    return behavior


def test_help_and_usage_errors_match_the_golden_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", "100")
    behavior = current_behavior()
    if os.environ.get("GOODALL_UPDATE_GOLDEN") == "1":
        GOLDEN_FILE.parent.mkdir(exist_ok=True)
        GOLDEN_FILE.write_text(json.dumps(behavior, indent=2, sort_keys=True) + "\n")
    golden = json.loads(GOLDEN_FILE.read_text())
    assert sorted(behavior) == sorted(golden)
    for key in sorted(golden):
        assert behavior[key] == golden[key], f"`{key}` changed"
