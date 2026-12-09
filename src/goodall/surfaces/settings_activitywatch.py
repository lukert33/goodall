"""Apply the ActivityWatch choice a settings page saved, by running `goodall activitywatch add` or `remove`.

Called by goodall.surfaces.setup_page once goodall has applied the rest of
a settings page's answers file. The page asks the question (ADR 0030) and
saves the answer as `activitywatch` under `[existing_eval]`; the terminal
never asks, and the two commands already ask nothing
(goodall.setup.activitywatch_command), so this module only compares the
answer with the eval config and runs the command that closes the gap.

Decisions a reader would otherwise reverse-engineer:

- **It runs the commands' own functions, in this process,** with the same
  runner and terminal, rather than starting a second `goodall`: what a
  person reads in the log is the same text `goodall activitywatch add`
  prints, and a test needs no second fake.
- **A choice that matches the eval config runs nothing.** Saving a page
  with ActivityWatch left as it was must not commit anything or touch
  ActivityWatch.
- **`--plan` runs nothing**; it says which command would run.
- **It runs after the rest of the answers**, so a workstream added in the
  same save is already committed and the eval config is read in its final
  state.
"""

from collections.abc import Callable
from datetime import datetime

from goodall.core import exit_codes
from goodall.core.eval_config import read_eval_config
from goodall.core.local_settings import LocalSettings, read_local_settings
from goodall.core.runner import Runner
from goodall.core.terminal import Terminal
from goodall.setup.activitywatch_command import run_activitywatch_add, run_activitywatch_remove


def apply_activitywatch_choice(
    terminal: Terminal, runner: Runner, clock: Callable[[], datetime], wanted: bool | None, plan_only: bool
) -> int:
    """Make the eval's ActivityWatch choice match `wanted`; return the exit code.

    `wanted` is None when the answers file does not say, which changes
    nothing. When the eval config cannot be read there is nothing to
    compare: the onboarding that ran just before has already said why, so
    this stays silent and succeeds.
    """
    if wanted is None:
        return exit_codes.SUCCESS
    settings = read_local_settings()
    if not isinstance(settings, LocalSettings):
        return exit_codes.SUCCESS
    eval_config = read_eval_config(settings.record_repo.path, settings.settings_file)
    if isinstance(eval_config, list):
        return exit_codes.SUCCESS
    if eval_config.activitywatch == wanted:
        return exit_codes.SUCCESS

    command_name = "goodall activitywatch add" if wanted else "goodall activitywatch remove"
    if plan_only:
        terminal.show_paragraph(f"Goodall would run {command_name}. Nothing was changed.")
        return exit_codes.SUCCESS
    terminal.show_paragraph(f"Running {command_name}.")
    if wanted:
        return run_activitywatch_add(terminal, runner, clock, as_json=False)
    return run_activitywatch_remove(terminal, runner, clock, as_json=False)
