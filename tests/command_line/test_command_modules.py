"""Each command module in goodall.command_line follows the pilot's pattern (goodall-j8ip).

A module gives `add_arguments` and `run`, and names every full command name it runs in
`COMMAND_NAMES`, so cli.py can route by name from an explicit list. These tests hold that
each name the module claims is a command the parser really builds, and that nothing is
claimed twice, so a rename in one place cannot leave a command routed nowhere.
"""

from test_help_golden import walk_parser

from goodall.command_line import (
    activity_command,
    activitywatch_command,
    analyze_command,
    automatic_commands,
    backfill_command,
    briefing_command,
    cli,
    end_of_eval_commands,
    export_command,
    feedback_command,
    insights_command,
    logs_command,
    mistake_command,
    recording_commands,
    report_command,
    setup_commands,
    summary_command,
    timeline_command,
    update_command,
    work_block_command,
)

COMMAND_MODULES = (
    export_command,
    feedback_command,
    mistake_command,
    briefing_command,
    timeline_command,
    summary_command,
    activity_command,
    analyze_command,
    report_command,
    insights_command,
    backfill_command,
    setup_commands,
    work_block_command,
    activitywatch_command,
    update_command,
    recording_commands,
    automatic_commands,
    logs_command,
    end_of_eval_commands,
)


def test_every_name_a_command_module_claims_is_a_real_command() -> None:
    _groups, runnable_commands = walk_parser(cli.build_parser(), [])
    real_names = {" ".join(words) for words in runnable_commands}
    for module in COMMAND_MODULES:
        for command_name in module.COMMAND_NAMES:
            assert command_name in real_names, f"{module.__name__} claims {command_name!r}, which no parser builds"


def test_no_command_name_is_claimed_by_two_modules() -> None:
    claimed: list[str] = []
    for module in COMMAND_MODULES:
        claimed.extend(module.COMMAND_NAMES)
    assert len(claimed) == len(set(claimed))


def test_every_real_command_is_claimed_by_a_module_or_is_a_stub() -> None:
    _groups, runnable_commands = walk_parser(cli.build_parser(), [])
    claimed = {name for module in COMMAND_MODULES for name in module.COMMAND_NAMES}
    unclaimed = {" ".join(words) for words in runnable_commands} - claimed
    assert unclaimed == {"sync", "release"}
