"""The command lines goodall writes into the agent apps' hook settings, and how to recognize them.

goodall.setup.onboard writes these commands, goodall.setup.teardown takes
them out, and goodall doctor's checks read them back, so all three agree
here on one shape. goodall.capture.hook and goodall.capture.antigravity_hook
read the hooks-off switch from here too.

Why a hook is not simply `/usr/local/goodall/bin/goodall hook <event>`
(goodall-kbl1, the owner, 2026-12-13): a hook must assume that goodall
itself will some day be missing, broken or misconfigured, and must not stop
the person's agents working in the meantime. A bare command fails closed
when the program is gone: the shell exits 127, Claude Code's desktop app
showed "Prompt blocked by a hook" on every prompt, and Antigravity, which
passes over a hook that prints no JSON, retried "model unavailable" for
minutes. So each command is a short `/bin/sh` script that

- does nothing, successfully, when the hooks-off file exists (the switch a
  person can use without editing JSON);
- does nothing, successfully, when the goodall it names is not an
  executable file;
- otherwise runs goodall, and passes on only what goodall decided: for
  Claude Code, exit 2 (goodall refusing the prompt) is kept and every other
  failure becomes exit 0; for Antigravity, whose answer is the JSON printed,
  a failure prints `{}`, which lets the prompt through. Codex reads exit
  codes as Claude Code does (exit 2 with words on standard error refuses),
  so its hooks use Claude Code's script.

The script is fixed text, and the goodall program and event go after it as
arguments (`sh -c <script> goodall-hook <program> hook <event>`), so a
program path needs no quoting inside the script, and the arguments read
the same as the older bare command. `/bin/sh` is named rather than left to
the app's own shell, because a person's login shell may not be one that
reads this syntax.

A hang is the script's to end: a watchdog stops goodall after
WATCHDOG_SECONDS and the prompt goes through. Claude Code's own `timeout`
beside each hook is a second line, longer than the watchdog.

Commands in the older bare shape, written before this module, are still
recognized, so onboarding replaces them and teardown removes them;
`is_fail_open` tells the two apart for goodall doctor.

Imports: standard library and hook-safe goodall modules only (AGENTS.md
invariant 7), because goodall.capture.hook reads the hooks-off switch on
every prompt.

goodall start, goodall status and goodall icon-state warn while the
hooks-off file exists (goodall-wpiq), in the words below, so a work block
never runs without its prompt gate and heartbeats unnoticed. Any agent with
a terminal can create the file, and every refusal names it.
"""

import shlex
from dataclasses import dataclass
from pathlib import Path

from goodall.capture.work_blocks import IDLE_LIMIT
from goodall.core.durations import describe_time
from goodall.core.local_settings import RelativeConfigDirectoryError, find_local_settings_location
from goodall.core.terminal import Failure

# The file whose presence turns every goodall hook off, in the settings
# folder beside local settings (`~/.config/goodall/hooks-off`).
HOOKS_OFF_FILE_NAME = "hooks-off"

# The word after `goodall hook` that means the hook is Antigravity's.
ANTIGRAVITY_WORD = "antigravity"

# The word after `goodall hook` that means the hook is Codex's.
CODEX_WORD = "codex"

# The shell every hook runs in, named in full (see the module docstring).
SHELL = "/bin/sh"

# The name the script runs under ($0), which also marks a command as goodall's.
SCRIPT_NAME = "goodall-hook"

# Where the shell looks for the hooks-off file: the same folder goodall's
# local settings are in, GOODALL_CONFIG_DIR when it is set.
HOOKS_OFF_TEST = '[ -e "${GOODALL_CONFIG_DIR:-$HOME/.config/goodall}/' + HOOKS_OFF_FILE_NAME + '" ]'

# How long goodall may take before the script stops it and lets the prompt
# through. The hook takes a fraction of a second; one that takes this long
# is stuck. Shorter than either app's own timeout, so the script decides.
WATCHDOG_SECONDS = 5

# Runs goodall ("$@": the program, `hook` and the event) with a watchdog
# that stops it after WATCHDOG_SECONDS, and leaves its exit status in $s.
# Traps: a command started with `&` in a script reads nothing unless given
# standard input from another descriptor. `<&0` is enough for macOS's
# /bin/sh but not for dash, Linux's /bin/sh, which still gives it nothing;
# so the app's input is copied to descriptor 3 first and goodall reads that,
# and 3 is closed again everywhere else. The watchdog's own output goes nowhere,
# so a `sleep` left behind holds no pipe the app is waiting on; and `wait`'s
# note that goodall was stopped is kept out of what the app shows. Only
# goodall's own process is stopped: the hook path starts no programs
# (goodall.capture.hook), so nothing of its own is left holding the pipe.
RUN_WITH_WATCHDOG = (
    'exec 3<&0; "$@" <&3 3<&- & p=$!; exec 3<&-; '
    f"(sleep {WATCHDOG_SECONDS}; kill $p) >/dev/null 2>&1 </dev/null & w=$!; "
    "wait $p 2>/dev/null; s=$?; kill $w 2>/dev/null"
)

# Claude Code's script. Only exit 2 is goodall refusing the prompt; anything
# else, a crash or a stop by the watchdog included, lets it through.
CLAUDE_CODE_SCRIPT = (
    f'if {HOOKS_OFF_TEST} || [ ! -x "$1" ]; then exit 0; fi; '
    f"{RUN_WITH_WATCHDOG}; if [ $s -eq 2 ]; then exit 2; fi; exit 0"
)

# Antigravity's script. Antigravity acts only on the JSON printed, and `{}`
# lets everything through. Goodall's answer is held until it has finished,
# and printed only when goodall succeeded, so a failure part way through
# never leaves Antigravity half an answer.
ANTIGRAVITY_SCRIPT = (
    f'if {HOOKS_OFF_TEST} || [ ! -x "$1" ]; then echo {{}}; exit 0; fi; '
    f"answer=$({RUN_WITH_WATCHDOG}; exit $s); "
    'if [ $? -eq 0 ] && [ -n "$answer" ]; then printf "%s\\n" "$answer"; else echo {}; fi; exit 0'
)

# How long Claude Code waits for one of goodall's hooks, in seconds, before
# it ends the hook and carries on. The hook takes a fraction of a second.
CLAUDE_CODE_TIMEOUT_SECONDS = 10


@dataclass(frozen=True)
class GoodallHookCommand:
    """One goodall hook command from an app's hook settings.

    - `program` is the goodall it runs, as written (a full path, a path
      starting with `~/`, or just `goodall`). It is never shown.
    - `event_name` is the event it names, or None for a bare `goodall hook`.
    - `for_antigravity` is True for `goodall hook antigravity <event>`.
    - `for_codex` is True for `goodall hook codex <event>`.
    - `is_fail_open` is True when the command is the current wrapped shape,
      False for an older bare command that fails closed when goodall is gone.
    """

    program: str
    event_name: str | None
    for_antigravity: bool
    is_fail_open: bool
    for_codex: bool = False


def claude_code_hook_command(program: str, event_name: str) -> str:
    """The command one of goodall's Claude Code hooks runs."""
    return wrapped_command(CLAUDE_CODE_SCRIPT, [program, "hook", event_name])


def antigravity_hook_command(program: str, event_name: str) -> str:
    """The command one of goodall's Antigravity hooks runs."""
    return wrapped_command(ANTIGRAVITY_SCRIPT, [program, "hook", ANTIGRAVITY_WORD, event_name])


def codex_hook_command(program: str, event_name: str) -> str:
    """The command one of goodall's Codex hooks runs: Claude Code's script, as Codex reads exit codes alike."""
    return wrapped_command(CLAUDE_CODE_SCRIPT, [program, "hook", CODEX_WORD, event_name])


def wrapped_command(script: str, goodall_words: list[str]) -> str:
    """`/bin/sh -c <script> goodall-hook <goodall words>`, each word quoted for the shell."""
    words = [SHELL, "-c", script, SCRIPT_NAME, *goodall_words]
    quoted = []
    for word in words:
        quoted.append(shlex.quote(word))
    return " ".join(quoted)


def read_hook_command(command: str) -> GoodallHookCommand | None:
    """The goodall program and event in one hook command, wrapped or bare; None when it is not goodall's."""
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    is_fail_open = False
    if len(words) >= 4 and Path(words[0]).name == "sh" and words[1] == "-c" and words[3] == SCRIPT_NAME:
        script = words[2]
        words = words[4:]
        is_fail_open = script in [CLAUDE_CODE_SCRIPT, ANTIGRAVITY_SCRIPT]
    if len(words) < 2 or Path(words[0]).name != "goodall" or words[1] != "hook":
        return None
    program = words[0]
    if len(words) >= 3 and words[2] == ANTIGRAVITY_WORD:
        if len(words) != 4:
            return None
        return GoodallHookCommand(program, words[3], for_antigravity=True, is_fail_open=is_fail_open)
    if len(words) >= 3 and words[2] == CODEX_WORD:
        if len(words) != 4:
            return None
        return GoodallHookCommand(program, words[3], for_antigravity=False, is_fail_open=is_fail_open, for_codex=True)
    if len(words) == 2:
        return GoodallHookCommand(program, None, for_antigravity=False, is_fail_open=is_fail_open)
    if len(words) == 3:
        return GoodallHookCommand(program, words[2], for_antigravity=False, is_fail_open=is_fail_open)
    return None


def hooks_off_file() -> Path | None:
    """The hooks-off file in this account's settings folder, or None when GOODALL_CONFIG_DIR is unusable."""
    try:
        location = find_local_settings_location()
    except RelativeConfigDirectoryError:
        return None
    return location.config_directory / HOOKS_OFF_FILE_NAME


def hooks_are_off() -> bool:
    """True when the hooks-off file exists, so every goodall hook should do nothing."""
    switch = hooks_off_file()
    return switch is not None and switch.exists()


def hooks_off_file_as_written() -> str:
    """The hooks-off file as a person would type it: starting `~/` when it is in the home folder."""
    switch = hooks_off_file()
    if switch is None:
        return "~/.config/goodall/" + HOOKS_OFF_FILE_NAME
    try:
        return "~/" + str(switch.relative_to(Path.home()))
    except ValueError:
        return str(switch)


def hooks_off_warning() -> Failure:
    """The warning goodall start and goodall status give while the hooks-off file exists.

    It says only what stops. The prompt gate and the heartbeats stop; agent
    sessions are still copied when a work block ends, because that copy
    reads the applications' own files (goodall.capture.agent_session_copies),
    and other collectors such as ActivityWatch and telemetry go on. A work
    block that hears no heartbeat is closed at its last one once
    IDLE_LIMIT passes, which is why the person is told.
    """
    switch = hooks_off_file_as_written()
    idle_limit = describe_time(IDLE_LIMIT)
    return Failure(
        kind="goodall_hooks_turned_off",
        what_happened=(
            "Goodall's hooks are turned off, so goodall is not checking your prompts in Claude Code and "
            "Antigravity or noting that you are still active there."
        ),
        why=(
            f"The file {switch} turns them off; it is the switch for when goodall itself is not working. Agent "
            f"sessions are still copied when a work block ends, but a work block with no activity for {idle_limit} "
            "ends by itself, at the last activity goodall noted."
        ),
        what_to_do_next="To turn the hooks back on, delete the file. Run this in Terminal:",
        commands_to_try=(f"rm {switch}",),
    )


def hooks_off_menu_line() -> str:
    """The line the menu bar icon shows under its status line while the hooks-off file exists."""
    return f"Goodall's hooks are turned off. To turn them back on, delete {hooks_off_file_as_written()}."
