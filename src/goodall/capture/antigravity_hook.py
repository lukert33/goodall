"""`goodall hook antigravity <event>`: what Antigravity runs each time one of its hooks fires.

Antigravity (the desktop app, `agy` and the IDE) reads its hooks from
`~/.gemini/config/hooks.json`, where `goodall onboard` puts goodall's
(docs/capture/antigravity-hooks.md). For each event it starts this command as a new
process, sends the event's details as one JSON object on standard input,
and reads one JSON object back on standard output. goodall.capture.hook routes the
`antigravity` word here; it is goodall.capture.hook's Claude Code counterpart, and
both share goodall.capture.hook.decide_gate, so the two apps' gates refuse in the
same cases, in the same order, with the same next steps.

Two jobs, by event:

- PreInvocation, before each model call, is the prompt gate when
  `invocationNum` is 0, which marks the first model call after a prompt.
  With a work block active it leaves a heartbeat naming the conversation
  and answers `{}`, and the prompt goes through. Otherwise it answers with
  an error message and `terminationBehavior: "terminate"`, which stops
  Antigravity before the model is called. A later call in the same turn
  (`invocationNum` 1 or more) is never refused, so a turn that was let
  through can finish after the work block ends; it leaves a heartbeat.
- SessionStart, PostToolUse and Stop leave a heartbeat when a work block is
  active and answer `{}`. They must never disrupt the agent.

Decisions a reader would otherwise reverse-engineer, each from the hook
spike of 2026-12-01 (Antigravity 2.35.2, `bd memories
antigravity-hook-spike`):

- Always exit 0 and print one JSON object. Antigravity gives exit codes no
  meaning. A hook that exits non-zero, prints anything but JSON, or takes
  longer than its timeout is passed over: the prompt goes through, but only
  after retries that Antigravity shows as "model unavailable" for minutes,
  which to a person is a blocked agent. So every error is caught, and the
  command goodall writes (goodall.capture.hook_commands) prints `{}` when
  goodall cannot run at all. As for Claude Code, only goodall running and
  finding no work block refuses a prompt; a goodall that is not set up or
  is broken lets it through with a notice (goodall-kbl1).
- A refused prompt stays in the conversation, and Gemini reads it along
  with the next prompt that goes through. The refusal therefore tells the
  person to send the prompt again in a new conversation. Goodall does not
  refuse the conversation's later prompts: what is written in the
  conversation is copied whole either way (goodall.capture.antigravity_family).
- A missing or unreadable `invocationNum` is gated as a prompt: unreadable
  input never opens a gate that would otherwise be closed.
- Input that cannot be read, or that names no conversation id, still lets
  the prompt through while a work block is active, with a heartbeat naming
  no conversation, and the person is shown a notice: an `errorMessage`
  without `terminationBehavior`, which Antigravity shows and does not send
  to the model. Unlike Claude Code's gate it is not noted in the log
  directory, because goodall.capture.hook_problems' warning speaks of Claude
  Code; the conversation is copied anyway when the work block ends.
- PreToolUse is not hooked: Antigravity takes a PreToolUse answer without a
  `decision` as a denial of the tool, and goodall has nothing to decide.
  Neither is PostInvocation: PreInvocation and Stop already mark each
  turn.
- No telemetry receiver check: that is Claude Code's telemetry (ADR 0002).
- Imports: standard library and hook-safe goodall modules only (ADR 0005,
  AGENTS.md invariant 7), and nothing that starts programs.
"""

import json
import shlex
from datetime import datetime
from pathlib import Path

from goodall.capture import records, work_blocks
from goodall.capture.hook import (
    ANTIGRAVITY_WORD,
    HOOK_INPUT_LIMIT,
    UNEXPECTED_PROBLEM_NOTICE,
    Clock,
    decide_gate,
    hooks_off_sentence,
    prompt_gate_is_off,
)
from goodall.core.local_settings import LocalSettings, read_local_settings
from goodall.core.terminal import Terminal

# The event before each model call, which carries the prompt gate.
PROMPT_GATE_EVENT = "PreInvocation"

# Every event goodall's Antigravity hooks are installed on (docs/capture/antigravity-hooks.md).
KNOWN_EVENTS = [PROMPT_GATE_EVENT, "SessionStart", "PostToolUse", "Stop"]

# The name of goodall's entry in Antigravity's hooks file. The file maps a
# name to each hook's events, so goodall owns this one key and leaves every
# other entry as it is.
HOOKS_ENTRY_NAME = "goodall"

# Added to every refusal: Antigravity keeps the refused prompt in the
# conversation, and Gemini reads it with the next prompt that goes through.
REFUSED_PROMPT_STAYS = (
    "Antigravity keeps this prompt in the conversation, so send it again in a new conversation once goodall is "
    "recording."
)

# Shown inside Antigravity when a prompt went through although goodall could
# not read what Antigravity sent with it.
UNREADABLE_INPUT_NOTICE = (
    "Goodall could not read the details Antigravity sent with this prompt, so it let the prompt through and kept "
    "your work block recording without linking this conversation to it; the conversation is still copied when "
    "the work block ends. Please tell your eval's researcher, who may need to update goodall."
)


def run_antigravity_hook(event_name: str | None, terminal: Terminal, clock: Clock) -> int:
    """Handle one Antigravity hook event, print the answer, and return 0, the only exit code Antigravity accepts.

    `event_name` is the event named on the command line, or None when it
    named none; then the input's `hookEventName` is used, as goodall.capture.hook
    does for Claude Code.
    """
    try:
        hook_input_text = terminal.read_piped_text(HOOK_INPUT_LIMIT)
    except Exception:
        hook_input_text = None
    fields = read_fields(hook_input_text)
    if event_name is None and fields is not None and isinstance(fields.get("hookEventName"), str):
        event_name = str(fields["hookEventName"])

    answer: dict[str, object] = {}
    if event_name == PROMPT_GATE_EVENT and is_first_model_call(fields):
        try:
            answer = check_prompt(fields, clock())
        except Exception:
            # Trap: this catches goodall's own bugs too. That is deliberate:
            # a bug in goodall must not stop the person's agents (goodall-kbl1).
            answer = notice_answer(UNEXPECTED_PROBLEM_NOTICE)
            if prompt_gate_is_off():
                answer = {}
    else:
        try:
            record_activity(fields, clock())
        except Exception:
            # Deliberately silent: a broken heartbeat is a gap in evidence,
            # while a broken hook would get in the person's way.
            pass
    terminal.show_antigravity_hook_answer(answer)
    return 0


def read_fields(hook_input_text: str | None) -> dict[str, object] | None:
    """The JSON object Antigravity sent, or None when there is none. Never raises.

    Input nested too deep for Python's json raises RecursionError, not
    JSONDecodeError, and is taken as no object like any other input that
    is not JSON.
    """
    if hook_input_text is None:
        return None
    try:
        fields = json.loads(hook_input_text)
    except (json.JSONDecodeError, RecursionError):
        return None
    if not isinstance(fields, dict):
        return None
    return fields


def conversation_in(fields: dict[str, object] | None) -> str | None:
    """The conversation id Antigravity named, when it is one (a lowercase UUID); None otherwise."""
    if fields is None:
        return None
    conversation = fields.get("conversationId")
    if not isinstance(conversation, str) or not records.CLAUDE_SESSION_ID_PATTERN.fullmatch(conversation):
        return None
    return conversation


def is_first_model_call(fields: dict[str, object] | None) -> bool:
    """True unless the input says plainly that this is a later model call in a turn already let through.

    `invocationNum` is 0 for the first model call after a prompt and counts
    up within the turn. Anything else, a missing or unreadable value
    included, counts as a first call, so it is gated.
    """
    if fields is None:
        return True
    invocation_number = fields.get("invocationNum")
    if isinstance(invocation_number, bool) or not isinstance(invocation_number, int):
        return True
    return invocation_number <= 0


def check_prompt(fields: dict[str, object] | None, now: datetime) -> dict[str, object]:
    """Antigravity's prompt gate: leave a heartbeat and answer `{}`, or answer with a refusal."""
    conversation = conversation_in(fields)
    outcome = decide_gate(
        now,
        lambda log_directory: work_blocks.record_heartbeat(log_directory, now, antigravity_conversation=conversation),
    )
    if outcome.decision.refusal is not None:
        return refusal_answer(outcome.decision.refusal)
    if outcome.decision.notice is not None:
        return notice_answer(outcome.decision.notice)
    if outcome.work_block is not None and conversation is None:
        return notice_answer(UNREADABLE_INPUT_NOTICE)
    return {}


def refusal_answer(refusal: str) -> dict[str, object]:
    """The answer that shows `refusal` and stops Antigravity before the model is called."""
    return {
        "injectSteps": [{"errorMessage": {"userMessage": f"{refusal} {REFUSED_PROMPT_STAYS} {hooks_off_sentence()}"}}],
        "terminationBehavior": "terminate",
    }


def notice_answer(notice: str) -> dict[str, object]:
    """The answer that shows `notice` to the person and lets the prompt through; the model does not see it."""
    return {"injectSteps": [{"errorMessage": {"userMessage": notice}}]}


def record_activity(fields: dict[str, object] | None, now: datetime) -> None:
    """Leave a heartbeat naming the conversation if a work block is active; nothing otherwise.

    record_heartbeat writes nothing when no work block is active, so in
    mixed account mode, too, nothing is written outside a work block
    (ADR 0021).
    """
    settings = read_local_settings()
    if not isinstance(settings, LocalSettings):
        return
    work_blocks.record_heartbeat(settings.log_directory.path, now, antigravity_conversation=conversation_in(fields))


# ---------------------------------------------------------------------------
# The hooks file, for `goodall onboard` and `goodall doctor` (goodall.setup.antigravity_checks)


def antigravity_hooks_file() -> Path:
    """Antigravity's hooks file for this macOS user account, read by the app, `agy` and the IDE alike."""
    return Path.home() / ".gemini" / "config" / "hooks.json"


def hook_command(program: str, event_name: str) -> str:
    """The command one of goodall's Antigravity hooks runs, with the goodall program quoted for the shell."""
    return f"{shlex.quote(program)} hook {ANTIGRAVITY_WORD} {event_name}"


def goodall_hooks_entry(program: str) -> dict[str, object]:
    """goodall's entry in Antigravity's hooks file, in the shape Antigravity's documentation gives.

    Tool events take a matcher and a nested list of hooks; the others take
    their handlers directly. No timeout is set, so Antigravity's default of
    30 seconds applies: the hook takes a fraction of a second, and one that
    took longer would be passed over, letting the prompt through.
    """
    entry: dict[str, object] = {}
    for event_name in KNOWN_EVENTS:
        handler = {"type": "command", "command": hook_command(program, event_name)}
        if event_name == "PostToolUse":
            entry[event_name] = [{"matcher": "*", "hooks": [handler]}]
        else:
            entry[event_name] = [handler]
    return entry
