"""What goodall does when the work blocks page asks for a model-written summary (ADR 0038).

Called by goodall.surfaces.retrospective, which finds the small file the
page's button makes the browser save (`action = "summarize"`). The page has
no server (ADR 0012), so asking is a file, as marking a mistake is.

In order: check what the page sent; when use of a remote model provider is
off and the file names a model, turn it on, which is the person agreeing on
goodall's own page (ADR 0030) and it then stays on; have the model write the
summary with goodall.analysis.model_written_summary, whose own command
refuses when the setting is still off; and say in a notification how it
went, since the person is looking at the browser.

Decisions a reader would otherwise reverse-engineer:

- **The setting is changed by the same function onboarding uses**
  (goodall.setup.onboard.edit_local_settings): one line, the person's other
  lines and comments untouched, checked by the settings' own reader before
  it is written. A model name that could be read as a flag is refused before
  anything is written.
- **A file naming a model while the setting is already on changes nothing.**
  The model the person named in their settings stays; the page shows it.
- **Nothing the model wrote, or was sent, is printed.** The analysis
  function keeps that rule and this module adds no output of its own about
  words.
"""

import stat
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from goodall.analysis import model_written_summary
from goodall.core.local_settings import REMOTE_MODEL_PATTERN, LocalSettings, check_settings_table, read_local_settings
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.setup.onboard import edit_local_settings, write_file_in_one_step
from goodall.surfaces import notifications


@dataclass(frozen=True)
class SummaryAsked:
    """A request from the page: summarize this work block, turning the setting on with `remote_model` if it is off."""

    work_block_id: str
    remote_model: str | None


def apply_summary_request(
    terminal: Terminal, runner: Runner, clock: Callable[[], datetime], asked: SummaryAsked
) -> bool:
    """Do what the page asked, say how it went in a notification too, and return whether a summary was kept."""
    settings = read_local_settings()
    if not isinstance(settings, LocalSettings):
        terminal.show_failures(settings)
        notify(terminal, runner, notifications.summary_not_written("Goodall could not read this account's settings."))
        return False
    if settings.remote_model is None:
        problem = turn_on_remote_model(settings.settings_file, asked.remote_model, clock())
        if problem is not None:
            terminal.show_failures([problem])
            reason = "Use of a remote model provider is still off."
            notify(terminal, runner, notifications.summary_not_written(reason))
            return False
        terminal.show_paragraph(
            f"Use of a remote model provider is now on, with the model {asked.remote_model}. It stays on until you "
            f"remove remote_model from {settings.settings_file}."
        )
    request = model_written_summary.SummaryRequest(asked.work_block_id, as_json=False)
    exit_code = model_written_summary.run_work_block_summary(terminal, runner, clock, request)
    if exit_code != 0:
        notify(terminal, runner, notifications.summary_not_written("The model's summary could not be written."))
        return False
    notify(terminal, runner, notifications.summary_written())
    return True


def notify(terminal: Terminal, runner: Runner, notification: notifications.Notification) -> None:
    """Show a notification; a warning in the terminal when it could not be shown."""
    warning = notifications.show(runner, notification)
    if warning is not None:
        terminal.show_warnings([warning])


def turn_on_remote_model(settings_file: Path, model: str | None, now: datetime) -> Failure | None:
    """Set `remote_model` in local settings with the one line goodall changes; a failure when it cannot be."""
    if model is None:
        return asked_without_a_model_failure()
    if REMOTE_MODEL_PATTERN.fullmatch(model) is None:
        return model_not_a_name_failure()
    try:
        existing_text = settings_file.read_text(encoding="utf-8")
        existing_table = tomllib.loads(existing_text)
        edit = edit_local_settings(existing_text, existing_table, {"remote_model": model}, now, [])
        if edit.keys_not_replaceable:
            return settings_not_changeable_failure(settings_file)
        checked = check_settings_table(settings_file, tomllib.loads(edit.text))
        if isinstance(checked, list):
            return checked[0]
        mode = stat.S_IMODE(settings_file.stat().st_mode)
        write_file_in_one_step(settings_file, edit.text, mode)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return settings_not_changeable_failure(settings_file)
    return None


def asked_without_a_model_failure() -> Failure:
    """The refusal when the page asked while use of a remote model provider is off, and named no model."""
    return Failure(
        kind="summary_remote_model_off",
        what_happened="No summary was written, and nothing was sent, because use of a remote model provider is off.",
        why="The request from the page did not turn it on, so goodall did not.",
        what_to_do_next=(
            "On the work blocks page, which is still open, choose Turn on and write the summary, name the model and "
            "press the button again."
        ),
    )


def model_not_a_name_failure() -> Failure:
    """The refusal for a model name that is not shaped like one. The name is not repeated back."""
    return Failure(
        kind="summary_model_not_a_name",
        what_happened="No summary was written, and nothing was sent, because the model's name is not usable.",
        why=(
            "A model's name is made of letters, digits, dots, dashes, underscores and square brackets, starting "
            "with a letter or digit, so Claude Code cannot read it as an option of its own."
        ),
        what_to_do_next="Change the name on the work blocks page, which is still open, such as sonnet, and try again.",
    )


def settings_not_changeable_failure(settings_file: Path) -> Failure:
    """The failure when local settings could not be changed on the one line goodall edits."""
    return Failure(
        kind="summary_settings_not_changed",
        what_happened=f"No summary was written, because goodall could not turn on remote_model in {settings_file}.",
        why="Goodall changes a setting only by its one line, so the rest of that file stays as you wrote it.",
        what_to_do_next=f'Add the line remote_model = "sonnet" to {settings_file} yourself, or run goodall settings.',
        commands_to_try=("goodall settings",),
    )
