"""`goodall analyze`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the command to the parser, and `run` calls the
command a person typed. It follows the pilot, goodall.command_line.export_command
(goodall-j8ip). The command itself lives in goodall.analysis.analyze_command. Help
text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.analysis import model_written_summary
from goodall.analysis.analyze_command import AnalyzeRequest, run_analyze
from goodall.analysis.model_written_summary import SummaryRequest, run_work_block_summary
from goodall.command_line.command_context import CommandContext

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("analyze",)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall analyze` to the parser."""
    analyze = commands.add_parser(
        "analyze",
        help="Run one analysis layer over the eval's timeline, into a database of its own.",
        description=(
            "Run one analysis layer over the eval's timeline, into a database of its own under analyses/ in the "
            "log directory, changing nothing it reads (docs/analysis/analysis-layers.md)."
        ),
    )
    analyze.add_argument("layer_name", metavar="<layer>", help="The analysis layer's name, such as document_fidelity.")
    analyze.add_argument("--json", action="store_true", help="Print what was built as one JSON document.")
    analyze.add_argument(
        "--work-block",
        dest="work_block_id",
        metavar="<work block id>",
        help=(
            "For work_block_summary only: the work block a model you named in remote_model is to summarize "
            "(docs/analysis/analysis-layers/work_block_summary.md)."
        ),
    )
    analyze.set_defaults(command_name="analyze")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run `goodall analyze` (the only name in COMMAND_NAMES) and return its exit code."""
    if arguments.layer_name == model_written_summary.LAYER_NAME:
        summary_request = SummaryRequest(work_block_id=arguments.work_block_id, as_json=arguments.json)
        return run_work_block_summary(context.terminal, context.runner, context.clock, summary_request)
    analyze_request = AnalyzeRequest(
        layer_name=arguments.layer_name, as_json=arguments.json, work_block_id=arguments.work_block_id
    )
    return run_analyze(context.terminal, context.clock, analyze_request)
