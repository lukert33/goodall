"""The diagnostic check of Antigravity's hooks, under the heading "Antigravity".

The check:

- "Antigravity runs goodall's hooks": Antigravity's hooks file,
  `~/.gemini/config/hooks.json` (goodall.capture.antigravity_hook), has goodall's
  entry, not turned off, with a `goodall hook antigravity <event>` command
  for every event goodall handles (goodall.capture.antigravity_hook.KNOWN_EVENTS).

It warns rather than fails: goodall cannot tell whether a person uses
Antigravity in this account, and an account that does not loses nothing
without the hooks. When Antigravity is used, though, nothing stops a
prompt while no work block is active, so the next step is to run goodall
onboard again, which installs them.

Who calls it: goodall.setup.doctor runs ANTIGRAVITY_CHECKS; goodall.setup.onboard reads
the file through read_antigravity_hooks before it writes goodall's entry.

Decisions a reader would otherwise reverse-engineer:

- Only the file for the whole account is read. A project's own
  `.agents/hooks.json` applies only inside that project, so hooks there do
  not count, as for Claude Code.
- The goodall program a hook names is not started here, as the Claude Code
  check's second step does: onboard writes the same program into both
  files, and that step starts it.
- A command written before goodall-kbl1, with no fail-open script around
  goodall, warns: if goodall is ever missing, Antigravity retries "model
  unavailable" for minutes on every prompt.
- The file is never quoted: a parse error is reported by its line number
  only, because the text there could be anything.
"""

import json
from pathlib import Path

from goodall.capture.antigravity_hook import HOOKS_ENTRY_NAME, KNOWN_EVENTS, antigravity_hooks_file
from goodall.capture.hook_commands import GoodallHookCommand, read_hook_command
from goodall.core.terminal import Failure
from goodall.setup.checks import Check, CheckContext, CheckOutcome, passed, warned
from goodall.setup.settings_checks import LOCAL_SETTINGS_VALID

GROUP = "Antigravity"

HOOKS_INSTALLED = "antigravity.hooks_installed"

# Where a person finds the hooks to copy.
HOOKS_DOCUMENT = "docs/capture/antigravity-hooks.md in goodall's documentation"

WHY_HOOKS_MATTER = (
    "When Antigravity is used in this account, goodall records it through Antigravity's hooks: the PreInvocation "
    "hook is the prompt gate, which refuses a prompt while no work block is active, and the others show the work "
    "block was active and which conversations were used in it."
)


def read_antigravity_hooks(hooks_file: Path) -> dict[str, object] | Failure | None:
    """Antigravity's hooks file as a dictionary; None when there is none; the failure when it cannot be used."""
    try:
        hooks_bytes = hooks_file.read_bytes()
    except FileNotFoundError:
        return None
    except IsADirectoryError:
        return hooks_file_unusable_failure(hooks_file, "it is a folder, not a file")
    except OSError as read_error:
        return hooks_file_unusable_failure(hooks_file, read_error.strerror or "it could not be read")
    try:
        hooks = json.loads(hooks_bytes)
    except json.JSONDecodeError as parse_error:
        return hooks_file_unusable_failure(
            hooks_file, f"it is not valid JSON (the problem is at line {parse_error.lineno})"
        )
    except ValueError:
        return hooks_file_unusable_failure(hooks_file, "it is not valid JSON (the problem is its text encoding)")
    if not isinstance(hooks, dict):
        return hooks_file_unusable_failure(hooks_file, "its top level is not a {...} table")
    return hooks


def check_hooks_installed(context: CheckContext) -> CheckOutcome:
    """Antigravity's hooks file runs a `goodall hook antigravity` command on every event goodall handles."""
    hooks_file = antigravity_hooks_file()
    reading = read_antigravity_hooks(hooks_file)
    if reading is None:
        return warned([hooks_missing_failure(hooks_file, list(KNOWN_EVENTS))])
    if isinstance(reading, Failure):
        return warned([reading])
    entry = reading.get(HOOKS_ENTRY_NAME)
    if not isinstance(entry, dict):
        return warned([hooks_missing_failure(hooks_file, list(KNOWN_EVENTS))])
    if entry.get("enabled") is False:
        return warned([hooks_turned_off_failure(hooks_file)])
    missing_events = []
    events_not_fail_open = []
    for event_name in KNOWN_EVENTS:
        hook_command = goodall_command_for(entry.get(event_name), event_name)
        if hook_command is None:
            missing_events.append(event_name)
            continue
        if not hook_command.is_fail_open:
            events_not_fail_open.append(event_name)
    if missing_events:
        return warned([hooks_missing_failure(hooks_file, missing_events)])
    if events_not_fail_open:
        return warned([hook_not_fail_open_failure(hooks_file, events_not_fail_open)])
    return passed()


def goodall_command_for(handlers: object, event_name: str) -> GoodallHookCommand | None:
    """The first `goodall hook antigravity <that event>` command in one event's handlers, or None.

    A handler is either the hook itself or, for tool events, a matcher with
    a nested list of hooks; both shapes are looked in.
    """
    if not isinstance(handlers, list):
        return None
    for handler in handlers:
        if not isinstance(handler, dict):
            continue
        hooks = handler.get("hooks", [handler])
        if not isinstance(hooks, list):
            continue
        for hook in hooks:
            if not isinstance(hook, dict) or not isinstance(hook.get("command"), str):
                continue
            hook_command = read_hook_command(str(hook["command"]))
            if hook_command is not None and hook_command.for_antigravity and hook_command.event_name == event_name:
                return hook_command
    return None


def names_joined(names: list[str]) -> str:
    """`names` in a sentence: "Stop", "Stop and SessionStart", "PreInvocation, PostToolUse and Stop"."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def hooks_file_unusable_failure(hooks_file: Path, reason: str) -> Failure:
    """The failure for an Antigravity hooks file goodall cannot read or use; `reason` never quotes the file."""
    return Failure(
        kind="antigravity_hooks_file_unusable",
        what_happened=f"Goodall cannot use Antigravity's hooks file {hooks_file}: {reason}.",
        why=WHY_HOOKS_MATTER,
        what_to_do_next=(
            f"Open {hooks_file} in a text editor and fix it, or move it aside if nothing in it is needed, then run "
            f"goodall onboard again to add goodall's hooks, or add them by hand as {HOOKS_DOCUMENT} shows. Then run "
            "goodall doctor again."
        ),
    )


def hooks_missing_failure(hooks_file: Path, missing_events: list[str]) -> Failure:
    """The warning for an Antigravity hooks file with no goodall hook on some events goodall handles."""
    return Failure(
        kind="antigravity_hooks_missing",
        what_happened=(
            f"Antigravity's hooks file {hooks_file} runs no goodall hook on {names_joined(missing_events)}. If "
            "Antigravity is used in this account, nothing stops a prompt while no work block is active."
        ),
        why=WHY_HOOKS_MATTER,
        what_to_do_next=(
            f"Run goodall onboard again, which adds goodall's entry to {hooks_file} and keeps every other entry, "
            f"or add it by hand as {HOOKS_DOCUMENT} shows. If Antigravity is not used in this account, this can "
            "be left. Then run goodall doctor again."
        ),
    )


def hook_not_fail_open_failure(hooks_file: Path, events: list[str]) -> Failure:
    """The warning for goodall hooks in Antigravity's file written before goodall's hook commands failed open."""
    return Failure(
        kind="antigravity_hook_not_fail_open",
        what_happened=(
            f"The goodall hooks on {names_joined(events)} in {hooks_file} were written by an older goodall. If "
            "goodall is ever removed or broken, Antigravity may hold up every prompt for minutes."
        ),
        why=(
            "The hooks goodall writes now do nothing when goodall is missing or broken, so a problem with goodall "
            "never stops your work."
        ),
        what_to_do_next=(
            "Run goodall onboard again in this eval account, which rewrites goodall's entry and keeps every other "
            f"entry, or copy it from {HOOKS_DOCUMENT}. Then run goodall doctor again."
        ),
    )


def hooks_turned_off_failure(hooks_file: Path) -> Failure:
    """The warning for goodall's entry in Antigravity's hooks file turned off with "enabled": false."""
    return Failure(
        kind="antigravity_hooks_turned_off",
        what_happened=(
            f"goodall's entry in Antigravity's hooks file {hooks_file} says \"enabled\": false, so none of "
            "goodall's Antigravity hooks run."
        ),
        why=WHY_HOOKS_MATTER,
        what_to_do_next=(
            f'Open {hooks_file} in a text editor and delete the line "enabled": false in the "goodall" entry, or '
            "run goodall onboard again. Then run goodall doctor again."
        ),
    )


ANTIGRAVITY_CHECKS = [
    Check(
        id=HOOKS_INSTALLED,
        group=GROUP,
        summary="Antigravity runs goodall's hooks",
        prerequisites=[LOCAL_SETTINGS_VALID],
        run=check_hooks_installed,
    ),
]
