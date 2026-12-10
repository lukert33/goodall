"""Arguments that more than one command group adds, so each group's module does not copy them.

Called by the modules in goodall.command_line that build a command group's parser.
"""

import argparse


def add_json_argument(parser: argparse.ArgumentParser) -> None:
    """Add the --json flag every command agents call offers."""
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the result as one JSON document on standard output, for agents and scripts.",
    )
