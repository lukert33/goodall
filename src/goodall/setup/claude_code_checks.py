"""The diagnostic checks of Claude Code's hooks, under the heading "Claude Code".

`goodall doctor` runs `CLAUDE_CODE_CHECKS` last (goodall.setup.doctor). Two
checks of the hooks (and a third, below):

- "Claude Code's user settings run goodall's hooks": Claude Code's user
  settings file has a `goodall hook <event>` command for every event goodall
  handles (goodall.capture.hook.KNOWN_EVENTS), and does not turn hooks off.
- "The goodall that the hooks run starts": each goodall program those
  commands name runs `goodall --version` successfully. A hook whose goodall
  cannot start records nothing: the command goodall writes then does
  nothing and lets every prompt through (goodall.capture.hook_commands),
  and a bare command written by an older goodall may block every prompt
  instead (goodall-kbl1), so this one fails.
- "Goodall's hooks are not turned off": the hooks-off file, which turns
  every goodall hook off in Claude Code and Antigravity at once, is not
  there. A failure, because while it is there nothing is gated or recorded
  through the hooks.

Which settings file counts, and why: only Claude Code's user settings,
`settings.json` in Claude Code's own folder (`~/.claude`, or the folder
CLAUDE_CONFIG_DIR names; goodall.capture.claude_family.claude_config_folder), which is
where docs/capture/claude-code-hooks.md tells a person to put the hooks. A project's
settings (`.claude/settings.json` or `.claude/settings.local.json` inside a
project folder) are not read: they apply only while Claude Code works in
that folder, so a prompt gate there leaves every other folder in the eval
account ungated, and doctor cannot know which folders the contributor will
work in. Settings an administrator manages for every account on the Mac are
not read either; hooks put there would be reported missing (a judgment
call recorded for the owner).

What is read, and what is never shown: from the whole settings file, only
`hooks`, `disableAllHooks` and the telemetry variables in `env` are looked at. The file also holds things
such as environment variables, which may include keys, so no value from it
ever appears in a message: not a command, not the path of the goodall a
command names, not the line JSON could not read. Messages name the
settings file, the events and the line number instead.

How a hook command is recognized (`read_goodall_hook_command`, through
goodall.capture.hook_commands): split as a shell would split it, it is a
program called `goodall` followed by `hook` and, optionally, one event
name, either bare or after goodall's fail-open `/bin/sh -c` script. Anything else, such as a sound played on
Stop, is some other hook and is left alone. A goodall command that names a
different event from the one it is installed on does not count for that
event, because goodall trusts the name on the command line over Claude
Code's (goodall.capture.hook).

Three things work but warn:

- A bare command written by a goodall older than goodall-kbl1, with no
  fail-open script around it, blocks every prompt in Claude Code's desktop
  app if that goodall is ever removed or broken.

- A bare `goodall hook`, with no event, takes the event from what Claude
  Code sends (owner decision 2026-11-17, Q56), but when that cannot be read
  it exits 1 and the prompt goes through unrecorded.
- A goodall named without its full path may not be found, because Claude
  Code can run hooks without the folders a terminal adds to PATH. It is
  still started by the second check, from doctor's own PATH, so a hook
  that cannot start is reported only when doctor cannot start it either.
  `~/` counts as a full path, because Claude Code runs hook commands
  through a shell, which expands it.

A third check, "Claude Code's user settings send telemetry to goodall's
receiver", warns when the `env` table of the same file does not hold the
variables goodall.capture.claude_telemetry_settings lists. Only variable names
are shown, never values.

A fourth, "Claude Code's telemetry leaves out prompt text and tool content",
warns when OTEL_LOG_USER_PROMPTS, OTEL_LOG_TOOL_DETAILS or
OTEL_LOG_TOOL_CONTENT is turned on, in that `env` table or in the
environment doctor runs in (which a terminal's Claude Code shares). Goodall
never sets them, but a person may have, and then the receiver keeps prompt
text or tool content verbatim beside the transcripts. A warning, not a
failure: recording still works, and whether to keep that content is the
person's call.

Like every check, these only look (AGENTS.md invariant 5): the settings
file is read and never written, and `goodall --version` changes nothing.
Both wait for valid local settings, because hooks matter only in an
account set up for an eval, and so that missing local settings stay one
failure.
"""

import json
import os
from pathlib import Path

from goodall.capture.claude_family import claude_config_folder
from goodall.capture.claude_telemetry_settings import (
    FIXED_TELEMETRY_PORT,
    content_logging_turned_on,
    variables_not_set_for_goodall,
)
from goodall.capture.hook import KNOWN_EVENTS
from goodall.capture.hook_commands import (
    GoodallHookCommand,
    hooks_off_file,
    hooks_off_file_as_written,
    read_hook_command,
)
from goodall.core.runner import Command, CommandOutcome, CommandResult, OutputMode
from goodall.core.terminal import Failure
from goodall.setup.checks import Check, CheckContext, CheckOutcome, failed, passed, warned
from goodall.setup.settings_checks import LOCAL_SETTINGS_FOUND, LOCAL_SETTINGS_VALID

GROUP = "Claude Code"

HOOKS_INSTALLED = "claude_code.hooks_installed"
HOOKS_RUN_GOODALL = "claude_code.hooks_run_goodall"
HOOKS_ARE_ON = "claude_code.hooks_are_on"
TELEMETRY_POINTS_AT_RECEIVER = "claude_code.telemetry_points_at_receiver"
TELEMETRY_LEAVES_OUT_CONTENT = "claude_code.telemetry_leaves_out_content"

# The name of Claude Code's user settings file, inside its own folder.
CLAUDE_SETTINGS_FILE_NAME = "settings.json"

# How long the goodall a hook names may take to print its version. It does
# nothing else, so a goodall that takes longer would also slow every prompt.
GOODALL_START_TIMEOUT_SECONDS = 5.0

# Where a person finds the hook settings to copy.
HOOKS_DOCUMENT = "docs/capture/claude-code-hooks.md in goodall's documentation"


def read_goodall_hook_command(command: str) -> GoodallHookCommand | None:
    """The goodall program and event in one Claude Code hook command, or None when it is not goodall's."""
    hook_command = read_hook_command(command)
    if hook_command is None or hook_command.for_antigravity or hook_command.for_codex:
        return None
    return hook_command


def claude_user_settings_file() -> Path:
    """Claude Code's user settings file, in the folder Claude Code keeps its own files in."""
    return claude_config_folder() / CLAUDE_SETTINGS_FILE_NAME


def check_hooks_installed(context: CheckContext) -> CheckOutcome:
    """Claude Code's user settings run a `goodall hook` command on every event goodall handles."""
    settings_file = claude_user_settings_file()
    reading = read_claude_settings(settings_file)
    if isinstance(reading, Failure):
        return failed([reading])
    if reading.get("disableAllHooks") is True:
        return failed([hooks_disabled_failure(settings_file)])

    commands_by_event = goodall_hook_commands_by_event(reading.get("hooks"))
    missing_events = []
    for event in KNOWN_EVENTS:
        if not commands_by_event[event]:
            missing_events.append(event)
    if missing_events:
        return failed([hooks_missing_failure(settings_file, missing_events)])

    programs: dict[str, list[str]] = {}
    events_without_their_name = []
    events_without_a_full_path = []
    events_not_fail_open = []
    events_never_run = []
    for event in KNOWN_EVENTS:
        names_its_event = False
        for hook_command in commands_by_event[event]:
            if not hook_command.is_fail_open and event not in events_not_fail_open:
                events_not_fail_open.append(event)
            # The fail-open script tests the program as written, quoted, so
            # neither `~/` nor a bare name ever passes and goodall never runs.
            if hook_command.is_fail_open and not hook_command.program.startswith("/"):
                if event not in events_never_run:
                    events_never_run.append(event)
            events_for_program = programs.setdefault(hook_command.program, [])
            if event not in events_for_program:
                events_for_program.append(event)
            if hook_command.event_name is not None:
                names_its_event = True
            if not is_full_path(hook_command.program) and event not in events_without_a_full_path:
                events_without_a_full_path.append(event)
        if not names_its_event:
            events_without_their_name.append(event)
    context.hook_goodall_programs = programs
    if events_never_run:
        return failed([hook_never_runs_goodall_failure(settings_file, events_never_run)])

    warnings = []
    if events_not_fail_open:
        warnings.append(hook_not_fail_open_failure(settings_file, events_not_fail_open))
    if events_without_their_name:
        warnings.append(hook_without_event_failure(settings_file, events_without_their_name))
    if events_without_a_full_path:
        warnings.append(hook_not_full_path_failure(settings_file, events_without_a_full_path))
    if warnings:
        return warned(warnings)
    return passed()


def read_claude_settings(settings_file: Path) -> dict[str, object] | Failure:
    """Claude Code's settings as a dictionary, or the failure saying why they could not be read.

    Trap: the reason JSON gives for a parse error can quote the text it
    stopped at, which may be a key, so only its line number is kept.
    """
    try:
        settings_bytes = settings_file.read_bytes()
    except FileNotFoundError:
        return claude_settings_missing_failure(settings_file)
    except IsADirectoryError:
        return claude_settings_missing_failure(settings_file)
    except OSError as read_error:
        return claude_settings_unreadable_failure(settings_file, read_error.strerror or "it could not be read")
    try:
        settings = json.loads(settings_bytes)
    except json.JSONDecodeError as parse_error:
        return claude_settings_not_json_failure(settings_file, f"line {parse_error.lineno}")
    except ValueError:
        return claude_settings_not_json_failure(settings_file, "its text encoding")
    if not isinstance(settings, dict):
        return claude_settings_not_json_failure(settings_file, "its top level, which is not a {...} table")
    return settings


def goodall_hook_commands_by_event(hooks: object) -> dict[str, list[GoodallHookCommand]]:
    """Every `goodall hook` command in Claude Code's `hooks` table, by the event it is installed on.

    The table's shape is Claude Code's: each event holds a list of matcher
    groups, each with a list of hooks, each a {"type": "command",
    "command": "..."}. Anything in another shape is passed over, because
    Claude Code would not run it either.
    """
    found: dict[str, list[GoodallHookCommand]] = {}
    for event in KNOWN_EVENTS:
        found[event] = []
    if not isinstance(hooks, dict):
        return found
    for event in KNOWN_EVENTS:
        matcher_groups = hooks.get(event)
        if not isinstance(matcher_groups, list):
            continue
        for matcher_group in matcher_groups:
            if not isinstance(matcher_group, dict) or not isinstance(matcher_group.get("hooks"), list):
                continue
            for hook in matcher_group["hooks"]:
                if not isinstance(hook, dict) or hook.get("type") != "command":
                    continue
                command = hook.get("command")
                if not isinstance(command, str):
                    continue
                hook_command = read_goodall_hook_command(command)
                if hook_command is None:
                    continue
                if hook_command.event_name is not None and hook_command.event_name != event:
                    continue
                found[event].append(hook_command)
    return found


def is_full_path(program: str) -> bool:
    """True when `program` names one file wherever it is run from: from `/`, or from `~/`, which a shell expands."""
    return program.startswith("/") or program.startswith("~/")


def names_joined(names: list[str]) -> str:
    """`names` in a sentence: "Stop", "Stop and SessionEnd", "PostToolUse, Stop and SessionEnd"."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


WHY_HOOKS_MATTER = (
    "Goodall records an eval through Claude Code's hooks: the UserPromptSubmit hook is the prompt gate, which "
    "refuses a prompt while no work block is active, and the other hooks show the work block was active and "
    "which Claude sessions were part of it."
)


def claude_settings_missing_failure(settings_file: Path) -> Failure:
    """The failure for an account whose Claude Code has no user settings file."""
    return Failure(
        kind="claude_code_settings_missing",
        what_happened=(
            f"Claude Code has no user settings file at {settings_file}, so none of goodall's hooks are installed "
            "and nothing stops a prompt while no work block is active."
        ),
        why=WHY_HOOKS_MATTER,
        what_to_do_next=(
            f"Run goodall onboard, or add the hooks by hand as {HOOKS_DOCUMENT} shows. Hooks in a project's own "
            ".claude folder do not count, because they apply only inside that project. Then run goodall doctor "
            "again."
        ),
    )


def claude_settings_unreadable_failure(settings_file: Path, reason: str) -> Failure:
    """The failure for a Claude Code settings file this account cannot read."""
    return Failure(
        kind="claude_code_settings_unreadable",
        what_happened=f"Goodall could not read Claude Code's user settings file {settings_file}: {reason}.",
        why=WHY_HOOKS_MATTER,
        what_to_do_next=(
            f"Check that this macOS user account owns {settings_file} and may read it (ls -l shows both). Then run "
            "goodall doctor again."
        ),
    )


def claude_settings_not_json_failure(settings_file: Path, where: str) -> Failure:
    """The failure for a Claude Code settings file that is not a JSON table; `where` says where, never what."""
    return Failure(
        kind="claude_code_settings_not_json",
        what_happened=(
            f"Claude Code's user settings file {settings_file} is not valid JSON (the problem is at {where}), so "
            "Claude Code cannot read goodall's hooks from it."
        ),
        why=WHY_HOOKS_MATTER,
        what_to_do_next=(
            f"Open {settings_file} in a text editor and fix it there: a missing comma or quotation mark is the "
            f"usual cause. {HOOKS_DOCUMENT[0].upper() + HOOKS_DOCUMENT[1:]} shows the hooks as they should look. "
            "Then run goodall doctor again."
        ),
    )


def hooks_disabled_failure(settings_file: Path) -> Failure:
    """The failure for Claude Code settings that turn every hook off."""
    return Failure(
        kind="claude_code_hooks_disabled",
        what_happened=(
            f"Claude Code's user settings file {settings_file} turns every hook off, so none of goodall's hooks run "
            "and nothing stops a prompt while no work block is active."
        ),
        why=WHY_HOOKS_MATTER,
        what_to_do_next=(
            f'Open {settings_file} in a text editor and delete the line "disableAllHooks": true, or set it to '
            "false. Then run goodall doctor again."
        ),
    )


def hooks_missing_failure(settings_file: Path, missing_events: list[str]) -> Failure:
    """The failure for Claude Code settings with no goodall hook on some events goodall handles."""
    return Failure(
        kind="claude_code_hooks_missing",
        what_happened=(
            f"Claude Code's user settings file {settings_file} runs no goodall hook on {names_joined(missing_events)}."
        ),
        why=WHY_HOOKS_MATTER,
        what_to_do_next=(
            f"Add the hook for each of those events to {settings_file} as {HOOKS_DOCUMENT} shows, beside any hooks "
            "already there. Each command names its own event, as in goodall hook Stop for Stop. Then run goodall "
            "doctor again."
        ),
    )


def hook_without_event_failure(settings_file: Path, events: list[str]) -> Failure:
    """The warning for goodall hooks that do not name their event."""
    return Failure(
        kind="claude_code_hook_without_event",
        what_happened=(
            f"The goodall hooks on {names_joined(events)} in {settings_file} do not name their event. They work, "
            "but whenever goodall cannot read what Claude Code sends, they record nothing, and a prompt on "
            "UserPromptSubmit goes through ungated."
        ),
        why=(
            "Goodall takes the event from the hook command first, so it still knows the event when Claude Code's "
            "input cannot be read."
        ),
        what_to_do_next=(
            f"Add each event's name to the end of its goodall hook command in {settings_file}, as in goodall hook "
            "UserPromptSubmit. Then run goodall doctor again."
        ),
    )


def hook_not_fail_open_failure(settings_file: Path, events: list[str]) -> Failure:
    """The warning for goodall hooks written before goodall's hook commands failed open."""
    return Failure(
        kind="claude_code_hook_not_fail_open",
        what_happened=(
            f"The goodall hooks on {names_joined(events)} in {settings_file} were written by an older goodall. "
            "If goodall is ever removed or broken, they may block every prompt in Claude Code."
        ),
        why=(
            "The hooks goodall writes now do nothing when goodall is missing or broken, so a problem with goodall "
            "never stops your work."
        ),
        what_to_do_next=(
            "Run goodall onboard again in this eval account, which rewrites goodall's hooks and leaves every other "
            f"hook alone, or copy them from {HOOKS_DOCUMENT}. Then run goodall doctor again."
        ),
    )


def hook_never_runs_goodall_failure(settings_file: Path, events: list[str]) -> Failure:
    """The failure for fail-open goodall hooks that name goodall by `~/` or by name alone, so never run it."""
    return Failure(
        kind="claude_code_hook_never_runs_goodall",
        what_happened=(
            f"The goodall hooks on {names_joined(events)} in {settings_file} name goodall without a path starting "
            "with /, so they never run it: they record nothing and check no prompt against a work block."
        ),
        why=WHY_HOOKS_MATTER,
        what_to_do_next=(
            "Run goodall onboard again in this eval account, which writes goodall's full path into its hooks, or "
            "run command -v goodall in Terminal and put the full path it prints in place of the program in each of "
            f"those commands in {settings_file}. Then run goodall doctor again."
        ),
    )


def check_hooks_are_on(context: CheckContext) -> CheckOutcome:
    """The hooks-off file, which turns every goodall hook off, is not there."""
    switch = hooks_off_file()
    if switch is None or not switch.exists():
        return passed()
    return failed([hooks_turned_off_failure()])


def hooks_turned_off_failure() -> Failure:
    """The failure for an account where the hooks-off file turns every goodall hook off."""
    switch = hooks_off_file_as_written()
    return Failure(
        kind="goodall_hooks_turned_off",
        what_happened=(
            f"Goodall's hooks are turned off: {switch} exists, so in Claude Code and Antigravity no prompt is "
            "checked against a work block and the hooks record nothing."
        ),
        why=(
            "The hooks-off file is the switch for when goodall itself is not working, so that it never stops your "
            "work. Agent sessions are still copied when a work block ends."
        ),
        what_to_do_next=f"Once goodall doctor shows nothing else to fix, run rm {switch} in Terminal.",
    )


def hook_not_full_path_failure(settings_file: Path, events: list[str]) -> Failure:
    """The warning for goodall hooks that name goodall without saying where it is."""
    return Failure(
        kind="claude_code_hook_not_full_path",
        what_happened=(
            f"The goodall hooks on {names_joined(events)} in {settings_file} name goodall without its full path. "
            "Claude Code may run hooks without the folders your terminal adds to PATH, and then cannot find it."
        ),
        why="A hook Claude Code cannot run lets every prompt through, unrecorded.",
        what_to_do_next=(
            "Run command -v goodall in Terminal in this eval account, and put the full path it prints in place of "
            f"goodall at the start of each of those commands in {settings_file}. Then run goodall doctor again."
        ),
    )


def check_hooks_run_goodall(context: CheckContext) -> CheckOutcome:
    """Each goodall the hooks name starts and prints its version.

    Each program is started once, however many events it is installed on,
    with its output discarded: only whether it started matters, and its
    output is not something goodall needs to hold.
    """
    programs = context.hook_goodall_programs
    if programs is None:
        raise RuntimeError(f"{HOOKS_RUN_GOODALL} needs {HOOKS_INSTALLED} as a prerequisite.")
    settings_file = claude_user_settings_file()
    failures = []
    for program, events in programs.items():
        command = Command(
            [str(Path(program).expanduser()), "--version"],
            output=OutputMode.DISCARD,
            timeout_seconds=GOODALL_START_TIMEOUT_SECONDS,
        )
        result = context.runner.run(command)
        if not result.succeeded:
            failures.append(hook_goodall_does_not_start_failure(settings_file, events, result))
    if failures:
        return failed(failures)
    return passed()


def goodall_start_described(result: CommandResult) -> str:
    """What happened when goodall was started, in goodall's words, without its path."""
    if result.outcome == CommandOutcome.NOT_FOUND:
        return "there is no program at the place the hook command names"
    if result.outcome == CommandOutcome.COULD_NOT_START:
        return "the system would not start it"
    if result.outcome == CommandOutcome.TIMED_OUT:
        return f"it did not finish within {GOODALL_START_TIMEOUT_SECONDS:g} seconds"
    return f"it stopped with exit code {result.exit_code}"


def hook_goodall_does_not_start_failure(settings_file: Path, events: list[str], result: CommandResult) -> Failure:
    """The failure for a goodall, named in the hooks on `events`, that does not start.

    Names the events and not the program's path: the path is a value from
    Claude Code's settings (see the module docstring), and the person can
    find it beside the event's name in the settings file.
    """
    return Failure(
        kind="hook_goodall_does_not_start",
        what_happened=(
            f"The goodall that Claude Code's hooks on {names_joined(events)} run did not start: "
            f"{goodall_start_described(result)}. Until it does, the hooks record nothing and check no prompt "
            "against a work block, and a hook written by an older goodall may block every prompt instead."
        ),
        why=WHY_HOOKS_MATTER,
        what_to_do_next=(
            "Run command -v goodall in Terminal in this eval account, and put the full path it prints in place of "
            f"the program at the start of each goodall hook command in {settings_file}. If it prints nothing, "
            "goodall is not installed for this macOS user account: ask whoever installed goodall on this Mac. "
            "Then run goodall doctor again."
        ),
    )


def check_telemetry_points_at_receiver(context: CheckContext) -> CheckOutcome:
    """Claude Code's user settings tell it to send telemetry to goodall's receiver, on goodall's fixed port.

    A warning, not a failure: without it the work block still records, and
    its transcripts are still copied, but every work block's telemetry is
    missing (goodall-1mq). Only the names of the variables are shown.
    """
    settings_file = claude_user_settings_file()
    reading = read_claude_settings(settings_file)
    if isinstance(reading, Failure):
        return failed([reading])
    names = variables_not_set_for_goodall(reading.get("env"))
    if not names:
        return passed()
    return warned([telemetry_not_pointed_failure(settings_file, names)])


def telemetry_not_pointed_failure(settings_file: Path, names: list[str]) -> Failure:
    """The warning for Claude Code settings that do not send telemetry to goodall's receiver."""
    return Failure(
        kind="claude_code_telemetry_not_pointed_at_receiver",
        what_happened=(
            f"Claude Code's user settings file {settings_file} does not set {names_joined(names)} in its env "
            f"table as goodall needs, so Claude Code sends no telemetry to goodall's receiver (port "
            f"{FIXED_TELEMETRY_PORT}) and every work block's telemetry will be recorded as missing."
        ),
        why=(
            "Claude Code reads where to send telemetry from its settings or environment, and sends it nowhere "
            "otherwise. The transcripts are still copied when a work block ends."
        ),
        what_to_do_next=(
            "Run goodall onboard again, which adds them to that file and keeps everything else in it. Then start "
            "a new Claude Code session, because a running one keeps the settings it started with, and run "
            "goodall doctor again."
        ),
    )


def check_telemetry_leaves_out_content(context: CheckContext) -> CheckOutcome:
    """Neither Claude Code's user settings nor doctor's environment turn on prompt or tool content logging.

    The environment is read because Claude Code started from a terminal
    inherits it, so a variable exported in a shell startup file reaches
    every session started there.
    """
    settings_file = claude_user_settings_file()
    reading = read_claude_settings(settings_file)
    if isinstance(reading, Failure):
        return failed([reading])
    names_in_settings = content_logging_turned_on(reading.get("env"))
    names_in_environment = content_logging_turned_on(os.environ)
    if not names_in_settings and not names_in_environment:
        return passed()
    return warned([telemetry_logs_content_failure(settings_file, names_in_settings, names_in_environment)])


def telemetry_logs_content_failure(
    settings_file: Path, names_in_settings: list[str], names_in_environment: list[str]
) -> Failure:
    """The warning for content-logging variables turned on in Claude Code's settings, doctor's environment, or both."""
    places = []
    steps = []
    if names_in_settings:
        places.append(f"by {names_joined(names_in_settings)} in the env table of {settings_file}")
        steps.append(
            f"Open {settings_file} in a text editor and delete {names_joined(names_in_settings)} from its env table."
        )
    if names_in_environment:
        places.append(f"by {names_joined(names_in_environment)} in the environment goodall doctor runs in")
        steps.append(
            f"Run unset {' '.join(names_in_environment)} in this terminal, and delete the line that sets each one "
            "from your shell's startup file (such as ~/.zshrc)."
        )
    return Failure(
        kind="claude_code_telemetry_logs_content",
        what_happened=(
            f"Claude Code is told to put prompt text or tool content into its telemetry, {', and '.join(places)}. "
            "Goodall's receiver keeps that telemetry verbatim in the work "
            "block's raw records."
        ),
        why=(
            "Goodall never sets these variables: Claude Code's telemetry already carries your email address, "
            "account id and organization id, and the prompt text and tool content are in the transcripts goodall "
            "copies, where an export can treat them with care. A second copy in telemetry is one more place to "
            "look after."
        ),
        what_to_do_next=(
            " ".join(steps) + " Then start a new Claude Code session, because a running one keeps the settings it "
            "started with, and run goodall doctor again."
        ),
    )


CLAUDE_CODE_CHECKS = [
    Check(
        id=HOOKS_INSTALLED,
        group=GROUP,
        summary="Claude Code's user settings run goodall's hooks",
        prerequisites=[LOCAL_SETTINGS_VALID],
        run=check_hooks_installed,
    ),
    Check(
        id=HOOKS_RUN_GOODALL,
        group=GROUP,
        summary="The goodall that the hooks run starts",
        prerequisites=[HOOKS_INSTALLED],
        run=check_hooks_run_goodall,
    ),
    Check(
        id=HOOKS_ARE_ON,
        group=GROUP,
        summary="Goodall's hooks are not turned off",
        # Not waiting for valid settings: broken settings are when the switch
        # is most likely on.
        prerequisites=[LOCAL_SETTINGS_FOUND],
        run=check_hooks_are_on,
    ),
    Check(
        id=TELEMETRY_POINTS_AT_RECEIVER,
        group=GROUP,
        summary="Claude Code's user settings send telemetry to goodall's receiver",
        prerequisites=[HOOKS_INSTALLED],
        run=check_telemetry_points_at_receiver,
    ),
    Check(
        id=TELEMETRY_LEAVES_OUT_CONTENT,
        group=GROUP,
        summary="Claude Code's telemetry leaves out prompt text and tool content",
        prerequisites=[HOOKS_INSTALLED],
        run=check_telemetry_leaves_out_content,
    ),
]
