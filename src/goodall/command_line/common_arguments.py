"""Arguments that more than one command group adds, so each group's module does not copy them.

Called by the modules in goodall.command_line that build a command group's parser.
"""

import argparse

from goodall.capture.backfill_command import ANTIGRAVITY_NOT_CHOSEN_BY_FOLDER


def add_json_argument(parser: argparse.ArgumentParser) -> None:
    """Add the --json flag every command agents call offers."""
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the result as one JSON document on standard output, for agents and scripts.",
    )


def add_history_selection_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the flags that choose which history on this Mac a command is about.

    `goodall backfill --dry-run` takes them, and so does any command that
    works on the same sessions; goodall.capture.backfill_command.selection_from_flags
    turns what was typed into the sessions chosen, so they all choose alike.
    """
    parser.add_argument(
        "--since",
        metavar="<YYYY-MM-DD>",
        help="Only sessions with a record on or after this day, in this Mac's local time.",
    )
    parser.add_argument(
        "--until",
        metavar="<YYYY-MM-DD>",
        help="Only sessions with a record on or before this day, in this Mac's local time.",
    )
    parser.add_argument(
        "--repo",
        action="append",
        default=[],
        dest="repos",
        metavar="<folder>",
        help=(
            "Only this repository, with every worktree of it and everything that worked inside its folder. May "
            "be given more than once. A folder that is not a repository's main checkout stands for the sessions "
            "that worked in it or inside it. " + ANTIGRAVITY_NOT_CHOSEN_BY_FOLDER
        ),
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        dest="excludes",
        metavar="<folder>",
        help="Leave this repository or folder out, chosen as --repo chooses. May be given more than once.",
    )
