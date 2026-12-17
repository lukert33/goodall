"""`goodall hook codex <event>`: what Codex runs each time one of its hooks fires.

Codex (the `codex` command line and the ChatGPT desktop app's Codex, which
drives the same engine through `codex app-server`) reads hooks from
`<CODEX_HOME>/hooks.json` and from a trusted project's `.codex/hooks.json`
(docs/capture/codex-hooks.md). For each event it starts the command as a new
process and sends the event's details as one JSON object on standard input.
goodall.capture.hook routes the `codex` word here. Like
goodall.capture.antigravity_hook, it shares goodall.capture.hook.decide_gate,
so all three apps' gates refuse in the same cases, in the same order.

Codex reads a hook's answer as Claude Code does (codex-cli 0.177.1 and its
source, `bd memories codex-hooks-spike`), so this module answers as
goodall.capture.hook does for Claude Code:

- UserPromptSubmit is the prompt gate. With a work block active it leaves a
  heartbeat naming the Codex thread, prints nothing and exits 0. Otherwise
  it writes the refusal on standard error and exits 2, and Codex stops the
  turn before the model is called.
- SessionStart, PostToolUse, Stop and SessionEnd leave a heartbeat when a
  work block is active, print nothing and exit 0.

Decisions a reader would otherwise reverse-engineer, each from the hook
spike of 2026-12-17:

- Standard output stays empty except for a notice. Codex adds plain text a
  hook prints to the model's context, and shows a JSON `systemMessage` to
  the person as a warning without sending it to the model. So a notice is
  that one JSON object and nothing else (Terminal.show_hook_notice).
- A refusal always has words on standard error. Codex lets the prompt
  through when a hook exits 2 with nothing on standard error, and when it
  exits with any code but 0 or 2, runs past its timeout, or cannot be
  started at all. Codex therefore fails open by itself; the shell script
  around goodall (goodall.capture.hook_commands) is Claude Code's, kept for
  the hooks-off file, the missing-program check and the watchdog.
- A refused prompt leaves no trace in Codex's records: neither the prompt
  nor the refusal is written to the thread's rollout file. So unlike
  Antigravity's refusal, this one does not ask for a new conversation, and
  there is nothing for goodall to copy.
- Input that cannot be read, or that names no thread, still lets the
  prompt through while a work block is active, with a heartbeat naming no
  thread and a notice; with no work block it is refused as readable input
  would be. Not noted in the log directory, because
  goodall.capture.hook_problems' warning speaks of Claude Code; threads are
  listed from Codex's own files when a work block ends
  (goodall.capture.codex_family), whatever the heartbeats name.
- With no event name on the command line, the input's `hook_event_name` is
  used. An event goodall does not hook is treated like any event but the
  gate: a heartbeat, exit 0, nothing printed.
- Imports: standard library and hook-safe goodall modules only (ADR 0005,
  AGENTS.md invariant 7), and nothing that starts programs.
"""

import json
from datetime import datetime

from goodall.capture import records, work_blocks
from goodall.capture.hook import (
    HOOK_INPUT_LIMIT,
    UNEXPECTED_PROBLEM_NOTICE,
    Clock,
    GateDecision,
    decide_gate,
    hooks_off_sentence,
    prompt_gate_is_off,
)
from goodall.core import exit_codes
from goodall.core.local_settings import LocalSettings, read_local_settings
from goodall.core.terminal import Terminal

# The event sent when the person sends a prompt, which carries the prompt gate.
PROMPT_GATE_EVENT = "UserPromptSubmit"

# Every event goodall's Codex hooks are installed on (docs/capture/codex-hooks.md).
KNOWN_EVENTS = [PROMPT_GATE_EVENT, "SessionStart", "PostToolUse", "Stop", "SessionEnd"]

# Shown inside Codex when a prompt went through although goodall could not
# read what Codex sent with it.
UNREADABLE_INPUT_NOTICE = (
    "Goodall could not read the details Codex sent with this prompt, so it sent the prompt and kept your work block "
    "recording without linking this Codex thread to it; the thread is still copied when the work block ends. Please "
    "tell your eval's researcher, who may need to update goodall."
)


def run_codex_hook(event_name: str | None, terminal: Terminal, clock: Clock) -> int:
    """Handle one Codex hook event and return the exit code Codex will act on: 2 refuses the prompt, 0 lets it through.

    `event_name` is the event named on the command line, or None when it
    named none; then the input's `hook_event_name` is used.
    """
    try:
        hook_input_text = terminal.read_piped_text(HOOK_INPUT_LIMIT)
    except Exception:
        hook_input_text = None
    fields = read_fields(hook_input_text)
    if event_name is None and fields is not None and isinstance(fields.get("hook_event_name"), str):
        event_name = str(fields["hook_event_name"])

    if event_name != PROMPT_GATE_EVENT:
        try:
            record_activity(fields, clock())
        except Exception:
            # Deliberately silent: a broken heartbeat is a gap in evidence,
            # while a broken hook would get in the person's way.
            pass
        return exit_codes.SUCCESS

    try:
        decision = check_prompt(fields, clock())
    except Exception:
        # Trap: this catches goodall's own bugs too. That is deliberate: a
        # bug in goodall must not stop the person's agents (goodall-kbl1).
        decision = GateDecision(notice=UNEXPECTED_PROBLEM_NOTICE)
        if prompt_gate_is_off():
            decision = GateDecision()
    if decision.refusal is not None:
        terminal.show_hook_message(f"{decision.refusal} {hooks_off_sentence()}")
        return exit_codes.CLAUDE_CODE_REFUSES_PROMPT
    if decision.notice is not None:
        terminal.show_hook_notice(decision.notice)
    return exit_codes.SUCCESS


def read_fields(hook_input_text: str | None) -> dict[str, object] | None:
    """The JSON object Codex sent, or None when there is none. Never raises.

    Input nested too deep for Python's json raises RecursionError, and an
    integer of more than 4,300 digits raises ValueError, of which
    JSONDecodeError is one kind; both are taken as no object like any
    other input that is not JSON.
    """
    if hook_input_text is None:
        return None
    try:
        fields = json.loads(hook_input_text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(fields, dict):
        return None
    return fields


def thread_in(fields: dict[str, object] | None) -> str | None:
    """The Codex thread id Codex named as `session_id`, when it is one (a lowercase UUID); None otherwise."""
    if fields is None:
        return None
    thread = fields.get("session_id")
    if not isinstance(thread, str) or not records.CLAUDE_SESSION_ID_PATTERN.fullmatch(thread):
        return None
    return thread


def check_prompt(fields: dict[str, object] | None, now: datetime) -> GateDecision:
    """Codex's prompt gate: leave a heartbeat and let the prompt through, or say why it is refused."""
    thread = thread_in(fields)
    outcome = decide_gate(
        now,
        lambda log_directory: work_blocks.record_heartbeat(log_directory, now, codex_thread=thread),
    )
    if outcome.decision.refusal is not None or outcome.decision.notice is not None:
        return outcome.decision
    if outcome.work_block is not None and thread is None:
        return GateDecision(notice=UNREADABLE_INPUT_NOTICE)
    return outcome.decision


def record_activity(fields: dict[str, object] | None, now: datetime) -> None:
    """Leave a heartbeat naming the thread if a work block is active; nothing otherwise.

    record_heartbeat writes nothing when no work block is active, so in
    mixed account mode, too, nothing is written outside a work block
    (ADR 0021).
    """
    settings = read_local_settings()
    if not isinstance(settings, LocalSettings):
        return
    work_blocks.record_heartbeat(settings.log_directory.path, now, codex_thread=thread_in(fields))
