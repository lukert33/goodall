"""`goodall hook <event>`: what Claude Code runs each time one of its hooks fires.

Claude Code starts `goodall hook UserPromptSubmit` (or PostToolUse, Stop,
SessionEnd, SessionStart) as a new process, sends the event's details as one
JSON object on standard input, and reads the exit code and standard error.
docs/capture/claude-code-hooks.md shows the settings that make it do so. The command
is reached through goodall.command_line.entry_point, which hands `goodall hook` straight to
`run_hook_command` without loading the rest of goodall; goodall.command_line.cli also
routes it here, so both paths behave the same.

`goodall hook antigravity <event>` is Antigravity's hook, not Claude Code's:
run_hook_words hands it to goodall.capture.antigravity_hook, which speaks
Antigravity's protocol (JSON answers, exit codes ignored). The checks every
prompt gate shares are decide_gate here, so both apps refuse in the same
cases and order. `goodall hook codex <event>` goes the same way to
goodall.capture.codex_hook, whose protocol is Claude Code's but whose
input names a Codex thread. What follows describes Claude Code's side.

Two jobs, by event:

- UserPromptSubmit is the prompt gate. When a work block is active it leaves
  a heartbeat naming the Claude session, prints nothing and exits 0, and the
  prompt goes through. Otherwise it refuses the prompt: it writes one or two
  plain sentences to standard error saying what to do, and exits 2. The
  exception is a person who chose to end recording (goodall-t2b1): after
  `goodall pause` or `goodall stop`, and until recording starts again, a
  prompt goes through with nothing printed and nothing written, as in mixed
  account mode. Only recording that ended without the person's choice (the
  time limit, the idle limit, signing out), or that never started, is
  refused.
  When a work block is active but what Claude Code sent cannot be read, the
  prompt still goes through (see below). The one prompt of a run goodall
  started itself (goodall.capture.goodall_started_sessions, ADR 0038) goes
  through whether or not a work block is active, and that run leaves no
  heartbeat on any event. A second prompt under the same session is not
  goodall's, and is gated and recorded as any prompt is.
- Every other event leaves a heartbeat when a work block is active, and
  always exits 0 with nothing printed. These events must never disrupt
  Claude Code: exit 2 from a Stop hook, for one, would stop Claude from
  finishing its reply. They also remember, in the log directory, which
  Claude config folder this Claude Code uses (goodall.capture.claude_family), so
  goodall finds its session files when a work block ends. Hooks copy
  nothing: agent sessions are copied when a work block ends, the same way
  for every agent app (goodall.capture.agent_session_copies, ADR 0019).

Decisions a reader would otherwise reverse-engineer (PROVISIONAL unless the
owner says otherwise):

- Why exit 2, when AGENTS.md says goodall's code for a closed prompt gate is
  3: Claude Code refuses a prompt only when the hook exits 2 (any other
  non-zero code is shown as a hook error and the prompt goes through, which
  is the opposite of what the gate is for). So the hook returns
  exit_codes.CLAUDE_CODE_REFUSES_PROMPT, which is 2; PROMPT_GATE_CLOSED (3)
  stays for goodall's own commands. Exit 2 also means "usage error" to
  goodall's own commands, which is why the hook never uses it for one.
- Why the event name is on the command line rather than taken from the
  JSON's `hook_event_name`: the gate must know it is the gate even when the
  JSON cannot be read, so it can still refuse when no work block is active.
  When the two disagree, the command line wins.
- With no event name on the command line (owner decision 2026-11-17, Q56),
  the event is taken from `hook_event_name` in the input, and the hook then
  behaves exactly as if it had been named, so a UserPromptSubmit hook
  written as bare `goodall hook` is still a working prompt gate. Exit 1 only
  when neither names an event goodall handles: 1 is shown by Claude Code
  but stops nothing, while 2 would refuse a prompt or keep Claude from
  stopping when the event is exactly what is unknown. Nothing is printed
  (stderr would appear in Claude Code's transcript), and the occurrence is
  noted in the log directory, by category only (goodall.capture.hook_problems), so
  `goodall status` warns that the hook settings need checking. Only when a
  person runs `goodall hook` at a terminal is the fix printed.
- An event goodall does not handle, named on the command line (a hook
  installed on PreToolUse, say), is treated as every non-gate event is:
  a heartbeat, exit 0, nothing printed. It is noted the same way, since it
  means the settings differ from docs/capture/claude-code-hooks.md.
- In mixed account mode the gate is off (ADR 0021): the account is also
  used for things that are not the eval, so refusing a prompt is the worse
  failure there. A prompt with no work block active goes through with
  nothing printed and nothing written, and so does one when the log
  directory cannot be reached or goodall hits an unexpected error. The
  other events write nothing outside a work block either. Missing or
  unreadable local settings still show their notice, because without them
  goodall cannot know the mode. Everything below about refusing describes
  dedicated account mode.
- Only goodall, running and finding no work block, refuses a prompt
  (goodall-kbl1, the owner, 2026-12-13: hooks "must assume that goodall
  itself will some day get misconfigured or otherwise borked, and they need
  to not break the user's ability to operate in the meantime"). Missing or
  unreadable local settings, an unreachable log directory (ADR 0008) and
  any unexpected error let the prompt through, with a notice through
  `systemMessage` that says goodall did not check it and what to fix. This
  reverses the earlier rule that the gate fails closed: unrecorded work is
  a gap in an eval, while a goodall that blocks every prompt stops the
  person's work. A missing or broken program is the hook command's to
  handle (goodall.capture.hook_commands), since goodall is not running then.
- Every refusal ends by naming the hooks-off file, the switch that turns
  every goodall hook off without editing JSON. While it exists, `goodall
  hook` does nothing and exits 0 (printing `{}` for Antigravity), for hooks
  written before goodall-kbl1 that run goodall with no shell around it.
- Input goodall cannot read (empty, not JSON, or without a valid Claude
  session id) does NOT refuse the prompt while a work block is active: the
  owner decided (2026-11-17) to record with an empty value that can be
  reconciled later and to warn, so a Claude Code that changes its input
  shape cannot block every prompt until goodall is updated. The heartbeat
  names no Claude session, a line in the log directory notes the moment,
  the event, the work block and what was unreadable, as a fixed word and
  never the input itself (goodall.capture.hook_problems, which also says how the
  Claude session can be tied back to the work block), and the next
  `goodall status` warns. With no work block active the prompt is refused
  exactly as it would be with readable input: unreadable input never opens
  a gate that would otherwise be closed.
- The warning at the moment it happens is the JSON field `systemMessage`
  on standard output, which Claude Code's hooks documentation describes as
  a warning shown to the person; only `additionalContext` and plain-text
  standard output are added to Claude's context, so the hook prints that
  one JSON object and nothing else. Checked against the documentation on
  2026-11-17, not yet by hand in Claude Code.
- The prompt gate also checks the work block's telemetry receiver, because
  Claude Code drops telemetry silently when nothing listens (ADR 0002). It
  tries the lock the receiver holds on its receipt log (no program, no
  network call; goodall.capture.telemetry_capture). A receiver found down never
  refuses the prompt: it is noted in the log directory, so `goodall status`
  warns and the work block record says its telemetry is incomplete, and the
  first time only the person is told through `systemMessage`.
- Every other event fails open and silent: any error is swallowed, because
  a broken heartbeat is a gap in evidence, while a broken hook would get in
  the person's way on every tool call. Standard output stays empty, because
  Claude Code adds a SessionStart hook's output to Claude's context.
- Refusals never quote a value from local settings, not even the log
  directory: what Claude Code shows can end up in a transcript (ADR 0006).
  `goodall status` and `goodall doctor`, run in a terminal, give the detail.
- Imports: standard library and hook-safe goodall modules only (ADR 0005,
  AGENTS.md invariant 7), and nothing that starts programs. A test in
  tests/repository/test_hook_path_imports.py proves it in a fresh interpreter.
"""

import json
import shlex
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from goodall.capture import (
    claude_family,
    goodall_started_sessions,
    hook_commands,
    hook_problems,
    records,
    telemetry_capture,
    work_blocks,
)
from goodall.core import exit_codes
from goodall.core.folders import describe_folder_problem
from goodall.core.local_settings import MIXED_ACCOUNT_MODE, LocalSettings, read_local_settings
from goodall.core.terminal import Terminal

# The one event that can refuse what the person asked for.
PROMPT_GATE_EVENT = "UserPromptSubmit"

# The word after `goodall hook` that means the hook is Antigravity's, not
# Claude Code's.
ANTIGRAVITY_WORD = hook_commands.ANTIGRAVITY_WORD

# The word after `goodall hook` that means the hook is Codex's.
CODEX_WORD = hook_commands.CODEX_WORD

# Every event goodall's hooks are installed on (docs/capture/claude-code-hooks.md).
KNOWN_EVENTS = [PROMPT_GATE_EVENT, "PostToolUse", "Stop", "SessionEnd", "SessionStart"]

# The most hook input goodall reads, in characters. Hook input carries the
# whole prompt and, after a tool call, the tool's whole output, so the limit
# is generous; input longer than this is treated as unreadable.
HOOK_INPUT_LIMIT = 64 * 1024 * 1024

# What the person sees inside Claude Code when the gate refuses a prompt.
# One or two sentences each, naming the command to run; no setting's value.
# The two that start recording name the menu bar icon's Record work block
# first and the command second (goodall-h3w): in a dedicated eval account
# the person works from the icon, and the account may have no shell set up
# to find goodall. The icon runs the same `goodall start`
# (docs/surfaces/menu-bar-icon.md), and its item name is the one in
# menu-bar-icon/MenuModel.swift.
NO_WORK_BLOCK_REFUSAL = (
    "Goodall is not recording, so this prompt was not sent. "
    "Choose Record work block from goodall's menu bar icon, or run goodall start in Terminal, "
    "then send your prompt again."
)
# Shown inside the agent when goodall is not set up or is broken, and so let
# a prompt through without its gate (goodall-kbl1): a goodall that cannot
# work must never stop the person's agents. Each says what to fix.
NOT_CHECKED = "so your prompt was sent without checking that goodall is recording."
LOCAL_SETTINGS_MISSING_NOTICE = (
    f"Goodall is not set up in this macOS user account, {NOT_CHECKED} Run goodall onboard in a terminal to set it up."
)
LOCAL_SETTINGS_UNREADABLE_NOTICE = (
    f"Goodall cannot read its local settings, {NOT_CHECKED} Run goodall doctor in a terminal to see what to fix."
)
LOG_DIRECTORY_UNREACHABLE_NOTICE = (
    f"Goodall cannot reach its log directory, {NOT_CHECKED} "
    "If the log directory is on an external drive, connect it; then run goodall status in a terminal."
)
# Shown inside Claude Code, through the hook's JSON `systemMessage`, when a
# prompt went through although goodall could not read what came with it.
# One plain sentence; it reaches the person, not Claude.
UNREADABLE_INPUT_NOTICE = (
    "Goodall could not read the details Claude Code sent with this prompt, so it sent the prompt and kept your "
    "work block recording without linking this Claude session to it; please tell your eval's researcher, who may "
    "need to update goodall."
)
# Shown inside Claude Code the first time the prompt gate finds the work
# block's telemetry receiver not running. Once only: status and stop say it
# again, and a notice on every prompt would teach people to ignore notices.
RECEIVER_DOWN_NOTICE = (
    "Goodall's telemetry receiver has stopped, so Claude Code's telemetry is not being kept; your prompt was sent "
    "and your transcripts are still recorded. Run goodall start in a terminal to start the receiver again."
)
UNEXPECTED_PROBLEM_NOTICE = (
    f"Goodall hit an unexpected problem while checking this prompt, {NOT_CHECKED} "
    "Run goodall status in a terminal to see what is wrong, and if it shows nothing, tell your eval's researcher."
)

# Shown only to a person who runs `goodall hook` at a terminal with no event
# name. Inside Claude Code nothing is printed; the problem is noted instead.
MISSING_EVENT_MESSAGE = (
    "goodall hook needs the name of the Claude Code hook event, for example goodall hook UserPromptSubmit. "
    "Correct the hook command in Claude Code's settings.json; docs/capture/claude-code-hooks.md in goodall shows them."
)

# The type of a clock: asked once per hook for the time now.
Clock = Callable[[], datetime]


@dataclass(frozen=True)
class HookInput:
    """What Claude Code said about the event, read from standard input.

    `claude_session` is the Claude session id, always a valid one.
    `transcript_path` is where Claude Code keeps that session's transcript,
    or None when it did not say; the file may not exist yet, since Claude
    Code creates it only after the first prompt. `fields` keeps the whole
    JSON object for anything else a caller needs.
    """

    claude_session: str
    transcript_path: Path | None
    fields: dict[str, object]


@dataclass(frozen=True)
class GateDecision:
    """What the prompt gate decided: refuse with `refusal`, or let the prompt through, with `notice` if any.

    `notice` is what the person is shown inside Claude Code when the prompt
    goes through but something about it was not recorded fully.
    """

    refusal: str | None = None
    notice: str | None = None


def read_hook_fields(text: str | None) -> dict[str, object] | str:
    """The JSON object Claude Code sent, or the hook_problems.INPUT_PROBLEMS word for why there is none.

    The only place hook input is parsed. Never raises: input nested too
    deep for Python's json raises RecursionError, and an integer of more
    than 4,300 digits raises ValueError, of which JSONDecodeError is one
    kind; both are taken as `not_json` like any other input that is not
    JSON. The word
    is fixed, so what is noted holds nothing of the input, which carries
    the person's prompt.
    """
    if text is None or text.strip() == "":
        return "empty"
    try:
        fields = json.loads(text)
    except (ValueError, RecursionError):
        return "not_json"
    if not isinstance(fields, dict):
        return "not_json"
    return fields


def read_hook_input(text: str | None) -> HookInput | str:
    """Read the JSON Claude Code sent, or give the hook_problems.INPUT_PROBLEMS word for why it is not usable.

    Usable means a JSON object whose `session_id` is a Claude session id (a
    lowercase UUID). Never raises.
    """
    fields = read_hook_fields(text)
    if isinstance(fields, str):
        return fields
    if "session_id" not in fields:
        return "no_session_id"
    claude_session = fields["session_id"]
    if not isinstance(claude_session, str) or not records.CLAUDE_SESSION_ID_PATTERN.fullmatch(claude_session):
        return "session_id_not_uuid"
    transcript_path = None
    transcript_text = fields.get("transcript_path")
    if isinstance(transcript_text, str) and transcript_text != "":
        transcript_path = Path(transcript_text)
    return HookInput(claude_session=claude_session, transcript_path=transcript_path, fields=fields)


def run_hook_command(arguments: list[str]) -> int:
    """Run `goodall hook` from the command line: `arguments` are the words after `hook`.

    Called by goodall.command_line.entry_point; goodall.command_line.cli calls run_hook_words the same way.
    """
    return run_hook_words(arguments, Terminal(), real_clock)


def run_hook_words(words: list[str], terminal: Terminal, clock: Clock) -> int:
    """Handle `goodall hook ...`, or do nothing at all while the hooks-off file exists."""
    try:
        hooks_are_off = hook_commands.hooks_are_off()
    except Exception:
        hooks_are_off = False
    if hooks_are_off:
        # Hooks written before goodall-kbl1 run goodall with no shell around
        # it to read the switch, so goodall reads it too. Antigravity still
        # needs an answer, and `{}` lets everything through.
        if len(words) > 0 and words[0] == ANTIGRAVITY_WORD:
            terminal.show_antigravity_hook_answer({})
        return exit_codes.SUCCESS
    return run_hook_words_for_app(words, terminal, clock)


def run_hook_words_for_app(words: list[str], terminal: Terminal, clock: Clock) -> int:
    """Handle `goodall hook` with `words` after it: for Claude Code, or for Antigravity or Codex after their word.

    For Claude Code one word, the event's name, is expected. With none, or
    more than one (a mistake in Claude Code's settings), the event is taken
    from what Claude Code sends instead. `goodall hook antigravity <event>`
    goes to goodall.capture.antigravity_hook, which speaks Antigravity's protocol,
    and `goodall hook codex <event>` to goodall.capture.codex_hook. No Claude
    Code event is called `antigravity` or `codex`, so neither word can be
    mistaken for one. Each is imported only then, because it imports this
    module.
    """
    if len(words) > 0 and words[0] == ANTIGRAVITY_WORD:
        from goodall.capture.antigravity_hook import run_antigravity_hook

        event_name = None
        if len(words) == 2:
            event_name = words[1]
        return run_antigravity_hook(event_name, terminal, clock)
    if len(words) > 0 and words[0] == CODEX_WORD:
        from goodall.capture.codex_hook import run_codex_hook

        event_name = None
        if len(words) == 2:
            event_name = words[1]
        return run_codex_hook(event_name, terminal, clock)
    if len(words) != 1:
        return run_hook(None, terminal, clock)
    return run_hook(words[0], terminal, clock)


def run_hook(event_name: str | None, terminal: Terminal, clock: Clock) -> int:
    """Handle one hook event and return the exit code Claude Code will act on.

    `event_name` is the event named on the command line, or None when it
    named none.
    """
    if event_name is None:
        return run_hook_without_event_name(terminal, clock)
    return handle_event(event_name, lambda: terminal.read_piped_text(HOOK_INPUT_LIMIT), terminal, clock)


def run_hook_without_event_name(terminal: Terminal, clock: Clock) -> int:
    """Take the event from `hook_event_name` in what Claude Code sent; exit 1, noted, when it names no known one."""
    try:
        hook_input_text = terminal.read_piped_text(HOOK_INPUT_LIMIT)
    except Exception:
        hook_input_text = None
    event_name, problem = event_named_in_input(read_hook_fields(hook_input_text))
    if event_name is not None:
        return handle_event(event_name, lambda: hook_input_text, terminal, clock)
    if terminal.standard_input is not None and terminal.standard_input.isatty():
        # A person at a terminal, not Claude Code, which always sends input.
        terminal.show_hook_message(MISSING_EVENT_MESSAGE)
        return exit_codes.ERROR
    try:
        note_hook_problem(clock(), None, problem)
    except Exception:
        # Silent: whatever goes wrong here must not reach Claude Code.
        pass
    return exit_codes.ERROR


def event_named_in_input(fields: dict[str, object] | str) -> tuple[str | None, str]:
    """The known event `hook_event_name` names, or None with the hook_problems word for why not.

    `fields` is read_hook_fields' answer, so the input is parsed only once.
    """
    if isinstance(fields, str) or not isinstance(fields.get("hook_event_name"), str):
        return None, "no_event_name"
    event_name = str(fields["hook_event_name"])
    if event_name not in KNOWN_EVENTS:
        return None, "event_not_known"
    return event_name, ""


def note_hook_problem(now: datetime, event_name: str | None, problem: str) -> None:
    """Note `problem` in the log directory, with the active work block if any; silently nothing without one."""
    settings = read_local_settings()
    if not isinstance(settings, LocalSettings):
        return
    log_directory = settings.log_directory.path
    if describe_folder_problem(log_directory, needs_writing=True) is not None:
        return
    work_block_id = None
    active = work_blocks.active_work_block(log_directory, now)
    if active is not None:
        work_block_id = active.id
    elif settings.account_mode == MIXED_ACCOUNT_MODE:
        # Outside a work block this account is not the eval's business, and
        # the note would hold when the person used Claude Code (ADR 0021).
        return
    hook_problems.record_hook_problem(log_directory, now, event_name, work_block_id, problem)


def handle_event(event_name: str, read_input: Callable[[], str | None], terminal: Terminal, clock: Clock) -> int:
    """Handle one event whose name is known, reading Claude Code's input with `read_input`."""
    if event_name == PROMPT_GATE_EVENT:
        try:
            decision = check_prompt(read_input(), clock())
        except Exception:
            # Trap: this catches goodall's own bugs too. That is deliberate:
            # a bug in goodall must not stop the person's agents (goodall-kbl1).
            decision = GateDecision(notice=UNEXPECTED_PROBLEM_NOTICE)
            if prompt_gate_is_off():
                decision = GateDecision()
        if decision.refusal is not None:
            terminal.show_hook_message(f"{decision.refusal} {hooks_off_sentence()}")
            return exit_codes.CLAUDE_CODE_REFUSES_PROMPT
        if decision.notice is not None:
            terminal.show_hook_notice(decision.notice)
        return exit_codes.SUCCESS

    try:
        record_activity(event_name, read_input(), clock())
    except Exception:
        # Deliberately silent: see "Every other event fails open" above.
        pass
    return exit_codes.SUCCESS


def hooks_off_sentence() -> str:
    """The sentence every refusal ends with, naming the switch that turns goodall's hooks off.

    A refusal is the one moment goodall stands between the person and their
    agent, so it says how to step around goodall if goodall itself is what
    is wrong. The path is shown as a person types it, never a setting's value.
    """
    switch = hook_commands.hooks_off_file_as_written()
    if not switch.startswith("~/"):
        switch = shlex.quote(switch)
    return f"If goodall itself is not working, turn its hooks off with touch {switch} in Terminal."


def prompt_gate_is_off() -> bool:
    """True when local settings can be read and say mixed account mode, where no prompt is ever refused.

    Asked only after an unexpected error, so it reads local settings again
    and trusts nothing the failed check worked out. Not knowing means the
    gate stays on.
    """
    try:
        settings = read_local_settings()
    except Exception:
        return False
    return isinstance(settings, LocalSettings) and settings.account_mode == MIXED_ACCOUNT_MODE


@dataclass(frozen=True)
class GateOutcome:
    """What the checks every prompt gate shares decided, and what they found on the way.

    `log_directory` and `work_block` are set only when the prompt goes
    through with a heartbeat recorded in the active work block; each app's
    gate then adds what is its own (goodall.capture.antigravity_hook is the other).
    """

    decision: GateDecision
    log_directory: Path | None = None
    work_block: work_blocks.RunningWorkBlock | None = None


def decide_gate(
    now: datetime,
    record_heartbeat: Callable[[Path], work_blocks.RunningWorkBlock | None],
    is_goodall_started: Callable[[Path], bool] | None = None,
) -> GateOutcome:
    """The checks every prompt gate shares, Claude Code's and Antigravity's, in one order.

    Checked in the order a person would fix things: goodall set up at all,
    then the log directory, then the work block. Only the last refuses: a
    goodall that is not set up, or cannot reach its log directory, lets the
    prompt through with a notice saying what to fix (goodall-kbl1). `record_heartbeat` is
    called with the log directory and records the heartbeat for whichever
    agent session the app named; it returns the active work block, or None
    when no work block is active, so the heartbeat and the question are
    one step.

    `is_goodall_started`, when given, is asked with the log directory
    before any heartbeat: True means the prompt is the one a run goodall
    started itself sends (goodall.capture.goodall_started_sessions, ADR 0038),
    which goes through with no heartbeat, whether or not a work block is active.

    In mixed account mode the last two never refuse: the prompt goes
    through silently, recorded only when a work block is active (ADR 0021).
    In dedicated account mode a prompt with no work block active goes
    through silently too when the person chose to pause or stop
    (goodall-t2b1, ADR 0021 as amended 2026-12-15).
    """
    settings = read_local_settings()
    if not isinstance(settings, LocalSettings):
        for failure in settings:
            if failure.kind == "local_settings_missing":
                return GateOutcome(GateDecision(notice=LOCAL_SETTINGS_MISSING_NOTICE))
        return GateOutcome(GateDecision(notice=LOCAL_SETTINGS_UNREADABLE_NOTICE))

    gate_is_off = settings.account_mode == MIXED_ACCOUNT_MODE
    log_directory = settings.log_directory.path
    if describe_folder_problem(log_directory, needs_writing=True) is not None:
        if gate_is_off:
            return GateOutcome(GateDecision())
        return GateOutcome(GateDecision(notice=LOG_DIRECTORY_UNREACHABLE_NOTICE))

    if is_goodall_started is not None and is_goodall_started(log_directory):
        return GateOutcome(GateDecision())

    # record_heartbeat answers "is a work block active?" and records the
    # heartbeat in one step. None covers no work block, an overdue one, and a
    # heartbeat that could not be written: in each, this prompt would go
    # unrecorded, which ADR 0008 treats as the same observable state.
    work_block = record_heartbeat(log_directory)
    if work_block is None:
        if gate_is_off:
            # Mixed account mode: paused or not, nothing is refused and
            # nothing is written, and the pause is not even read.
            return GateOutcome(GateDecision())
        # Asked only now, so a prompt recorded in a work block looks at no
        # extra file. The person chose to stop recording, so the prompt is
        # theirs to send unrecorded; nothing is written.
        if work_blocks.recording_was_ended_by_choice(log_directory):
            return GateOutcome(GateDecision())
        return GateOutcome(GateDecision(refusal=NO_WORK_BLOCK_REFUSAL))
    return GateOutcome(GateDecision(), log_directory, work_block)


def check_prompt(hook_input_text: str | None, now: datetime) -> GateDecision:
    """Claude Code's prompt gate: leave a heartbeat and let the prompt through, or say why it is refused.

    The shared checks are decide_gate's. What Claude Code sent only decides
    which Claude session the heartbeat names, so it can never open a gate
    the checks closed. Then come the checks of Claude Code's own: input it
    could not read, and its telemetry receiver.
    """
    hook_input = read_hook_input(hook_input_text)
    claude_session = None
    if isinstance(hook_input, HookInput):
        claude_session = hook_input.claude_session

    outcome = decide_gate(
        now,
        lambda log_directory: work_blocks.record_heartbeat(log_directory, now, claude_session),
        lambda log_directory: goodall_started_sessions.let_through(log_directory, claude_session, now),
    )
    if outcome.log_directory is None or outcome.work_block is None:
        return outcome.decision
    log_directory = outcome.log_directory
    work_block = outcome.work_block
    notices = []
    if isinstance(hook_input, str):
        hook_problems.record_hook_problem(log_directory, now, PROMPT_GATE_EVENT, work_block.id, hook_input)
        notices.append(UNREADABLE_INPUT_NOTICE)
    if receiver_newly_down(log_directory, work_block.id, now):
        notices.append(RECEIVER_DOWN_NOTICE)
    if notices:
        return GateDecision(notice=" ".join(notices))
    return GateDecision()


def receiver_newly_down(log_directory: Path, work_block_id: str, now: datetime) -> bool:
    """Note the work block's telemetry receiver down if it is; True only the first time.

    Cheap enough for every prompt: one file opened and a lock tried, no
    program and no network call (goodall.capture.telemetry_capture). Any error is
    swallowed, because telemetry must never decide whether a prompt goes
    through: the gate is about recording the work, and transcripts still are.
    """
    try:
        return telemetry_capture.notice_receiver_down(log_directory, work_block_id, now)
    except Exception:
        return False


def record_activity(event_name: str, hook_input_text: str | None, now: datetime) -> None:
    """Leave a heartbeat if a work block is active, and remember which Claude config folder this Claude Code uses.

    A run goodall started itself leaves no heartbeat while it is under way
    (goodall.capture.goodall_started_sessions). Unreadable input still leaves a heartbeat, without a Claude session: the
    moment is evidence even when the session is unknown.

    The config folder is remembered because a terminal running `goodall
    stop` may not have this Claude Code's CLAUDE_CONFIG_DIR, and goodall
    must still find the session files to copy (goodall.capture.claude_family). It
    comes from this process's own environment, never from the hook's
    input. A heartbeat that fails must not stop that, so each is tried on
    its own. In mixed account mode none of this happens outside a work
    block; the folder is remembered by the first event inside one.
    """
    settings = read_local_settings()
    if not isinstance(settings, LocalSettings):
        return
    log_directory = settings.log_directory.path
    hook_input = read_hook_input(hook_input_text)
    claude_session = None
    if isinstance(hook_input, HookInput):
        claude_session = hook_input.claude_session
    active = None
    try:
        if not goodall_started_sessions.is_goodall_started_session(log_directory, claude_session, now):
            active = work_blocks.record_heartbeat(log_directory, now, claude_session)
    except Exception:
        # Silent, as every event but the prompt gate is; see the module docstring.
        pass
    if active is None and settings.account_mode == MIXED_ACCOUNT_MODE:
        # Outside a work block, mixed account mode writes nothing at all (ADR 0021).
        return
    if event_name not in KNOWN_EVENTS:
        work_block_id = None
        if active is not None:
            work_block_id = active.id
        hook_problems.record_hook_problem(log_directory, now, None, work_block_id, "event_not_known")
    try:
        config_folder = claude_family.claude_config_folder().resolve(strict=True)
        claude_family.remember_claude_config_folder(log_directory, config_folder)
    except Exception:
        # Silent too. Goodall still looks in `~/.claude` and in the folder
        # the terminal's own environment names.
        pass


def real_clock() -> datetime:
    """The time now, in UTC: the clock the hook uses outside tests."""
    return datetime.now(UTC)
