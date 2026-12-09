"""Actor labels for the Codex family's rollout files: who produced each response item.

Who calls it: goodall.attribution.timeline_codex, for each `response_item`
record of a rollout file and for each `compacted` record. goodall.attribution.actor_labels does the same for
Claude Code transcripts; Codex's records are different enough (no human
action rules read them yet, and they say little about who typed) that its
rules have a version of their own, CODEX_ACTOR_LABEL_RULES_VERSION. The
rules are written out in docs/attribution/actor-label-rules.md, under "The
Codex family"; change both together and raise the version (ADR 0004).

Decisions a reader would otherwise reverse-engineer:

- Only `response_item` and `compacted` records are labeled. Each turn is
  in the file twice, as `response_item` (what went to the model) and as
  `event_msg` with `item_completed` (what the application showed), so
  entries come from the first only. A `compacted` record is the moment
  Codex replaced the thread's history with a model's summary; it is labeled
  as one thing, and the copies of earlier messages it carries are not
  read, because they are in the file already.
- An `agent_message` response item is a message another agent of the same
  run sent this thread (its `author` and `recipient` are agent paths such
  as `/root/<name>`), so it is `ai`. The `inter_agent_communication_metadata`
  record just before it says only whether it starts a turn, and is not
  labeled.
- Whether the person typed a prompt is known only for a thread whose own
  `session_meta` names an interactive `originator` (INTERACTIVE_ORIGINATORS)
  and says no agent started it (`ThreadOrigin.started_by_agent`: a
  `thread_source` of `subagent`, or a `source` naming a subagent). A
  thread's own `session_meta` is its file's first: a subagent's rollout
  carries its parent's `session_meta` second, and reading that one would
  make the subagent's prompts the person's. `codex exec` prompts come from
  a script or a person, and a subagent's prompt comes from another agent;
  both are left without an actor, as Claude's SDK prompts are. An
  `originator` goodall has not met is left without one too, which is the
  safe error: a `human` label is never given on a guess.
- A user message made only of text the application injects (INJECTED_TEXT_STARTS)
  is the harness. The field `metadata.client_authored` is not used: it was
  false on every record seen, typed prompts included.
- A subagent's rollout begins with a replay of its parent's history,
  stamped at the moment of the fork, and its own `session_meta` names the
  record where the subagent's own work begins
  (`subagent_history_start_ordinal`). Every record before it is labeled
  `codex_replayed_from_parent`, `harness`, ahead of every other rule, so
  the person's prompts and the model's work in the parent are counted once,
  in the parent's rollout: the Claude family's rule 0 does the same for a
  forked session's copies. The start is compared with each record's
  top-level `ordinal`, never its line: a forked rollout's ordinals can begin
  above 0 (seen 2026-12-09). A record with no ordinal is not marked.
- Text is read to decide, and none of it is kept or returned.
"""

from dataclasses import dataclass
from typing import Any

CODEX_ACTOR_LABEL_RULES_VERSION = "6"

# `session_meta.originator` values whose user messages a person types.
# `codex-tui` was seen in an earlier hand test. `Codex Desktop` (the ChatGPT
# app's Codex, cli 0.171.0-alpha.13.2) was seen 2026-12-05 and 2026-12-07 on a
# dedicated eval account, with `thread_source` `user` on its main threads.
# An originator not listed here gets no actor.
INTERACTIVE_ORIGINATORS = ("codex-tui", "Codex Desktop")

# `session_meta.thread_source` of a thread another agent started, and how its
# `session_meta.source` names one: an object with this key (seen as
# `{"subagent": {"thread_spawn": {...}}}`) or a string that begins with it.
SUBAGENT_THREAD_SOURCE = "subagent"

# How the text Codex injects into a user message begins (seen 2026-12-03).
INJECTED_TEXT_STARTS = ("# AGENTS.md instructions", "<environment_context>")


@dataclass(frozen=True)
class CodexRule:
    """One rule: its name, what it says, and the actor label it gives (None when it leaves the actor undecided)."""

    name: str
    description: str
    label: str | None


CODEX_ACTOR_LABEL_RULES: tuple[CodexRule, ...] = (
    CodexRule(
        "codex_replayed_from_parent",
        "A record before the hand-over a subagent's own `session_meta` names: its parent's history, replayed.",
        "harness",
    ),
    CodexRule(
        "codex_developer_message",
        "A message or tool list with the role `developer` is the application's own instructions.",
        "harness",
    ),
    CodexRule(
        "codex_injected_context",
        "A user message made only of text the application injects (AGENTS.md text, the environment).",
        "harness",
    ),
    CodexRule(
        "codex_typed_prompt",
        "A user message in a thread whose originator is interactive and that no agent started.",
        "human",
    ),
    CodexRule(
        "codex_scripted_prompt",
        "A user message in any other thread: a script, another agent or an application goodall has not met.",
        None,
    ),
    CodexRule("codex_model_output", "The model's words, reasoning and tool calls of either kind.", "ai"),
    CodexRule("codex_agent_message", "A message another agent of the same run sent this thread.", "ai"),
    CodexRule(
        "codex_compaction",
        "Codex replaced the thread's history with a model's summary; the record does not say what started it.",
        "ai",
    ),
    CodexRule("codex_tool_output", "What a tool returned to the model, written by the application.", "harness"),
    CodexRule("codex_unfamiliar_item", "A response item of a type no rule knows.", None),
)
CODEX_LABEL_RULE_NAMES = tuple(rule.name for rule in CODEX_ACTOR_LABEL_RULES)
RULES_BY_NAME = {rule.name: rule for rule in CODEX_ACTOR_LABEL_RULES}


@dataclass(frozen=True)
class ThreadOrigin:
    """What a thread's own `session_meta` says about how it was started; empty when none was read.

    `history_start_ordinal` is the `ordinal` of the first record that is
    the thread's own, when its history begins with a replay of its
    parent's; None when the `session_meta` names none.
    """

    originator: str | None = None
    started_by_agent: bool = False
    history_start_ordinal: int | None = None

    def prompts_are_typed(self) -> bool:
        """Whether a user message here is known to be typed by a person."""
        return self.originator in INTERACTIVE_ORIGINATORS and not self.started_by_agent


def thread_origin(session_meta_payload: dict[str, Any]) -> ThreadOrigin:
    """How a thread was started, from the payload of its own `session_meta` record.

    An agent started it when `thread_source` is `subagent`, or when `source`
    names a subagent: an object with a `subagent` key, or a string beginning
    `subagent`. Codex has written both fields, and either one is enough, so
    a rollout that drops one of them is still known to be a subagent's.
    """
    originator = session_meta_payload.get("originator")
    started_by_agent = session_meta_payload.get("thread_source") == SUBAGENT_THREAD_SOURCE
    source = session_meta_payload.get("source")
    if isinstance(source, dict) and SUBAGENT_THREAD_SOURCE in source:
        started_by_agent = True
    if isinstance(source, str) and source.startswith(SUBAGENT_THREAD_SOURCE):
        started_by_agent = True
    history_start_ordinal = session_meta_payload.get("subagent_history_start_ordinal")
    # JSON's true is a Python int too, and is not an ordinal.
    if not isinstance(history_start_ordinal, int) or isinstance(history_start_ordinal, bool):
        history_start_ordinal = None
    return ThreadOrigin(originator if isinstance(originator, str) else None, started_by_agent, history_start_ordinal)


def is_replayed_from_parent(record: dict[str, Any], origin: ThreadOrigin) -> bool:
    """Whether a record comes before the hand-over its thread's own `session_meta` names, by its top-level `ordinal`."""
    ordinal = record.get("ordinal")
    if origin.history_start_ordinal is None:
        return False
    if not isinstance(ordinal, int) or isinstance(ordinal, bool):
        return False
    return ordinal < origin.history_start_ordinal


@dataclass(frozen=True)
class CodexLabel:
    """The rule that decided an item, and its actor label (None when the rule leaves it undecided)."""

    rule_name: str
    actor_label: str | None


def label_response_item(payload: dict[str, Any], origin: ThreadOrigin) -> CodexLabel:
    """The label for one `response_item` record's payload, by the rules above."""
    item_type = payload.get("type")
    if item_type == "additional_tools" or payload.get("role") == "developer":
        return labeled("codex_developer_message")
    if item_type == "message" and payload.get("role") == "user":
        if is_only_injected_text(payload.get("content")):
            return labeled("codex_injected_context")
        if origin.prompts_are_typed():
            return labeled("codex_typed_prompt")
        return labeled("codex_scripted_prompt")
    if item_type == "message" and payload.get("role") == "assistant":
        return labeled("codex_model_output")
    # A `function_call` is the model calling a tool by the general function
    # interface, such as `spawn_agent` (seen 2026-12-09); `custom_tool_call`
    # is how `exec` is called.
    if item_type in ("reasoning", "custom_tool_call", "function_call"):
        return labeled("codex_model_output")
    if item_type == "agent_message":
        return labeled("codex_agent_message")
    if item_type in ("custom_tool_call_output", "function_call_output"):
        return labeled("codex_tool_output")
    return labeled("codex_unfamiliar_item")


def labeled(rule_name: str) -> CodexLabel:
    """The label a named rule gives."""
    return CodexLabel(rule_name, RULES_BY_NAME[rule_name].label)


def is_only_injected_text(content: object) -> bool:
    """Whether every text in a message's content begins as injected text does, and there is at least one."""
    if not isinstance(content, list):
        return False
    found_text = False
    for item in content:
        text = item.get("text") if isinstance(item, dict) else None
        if not isinstance(text, str):
            continue
        found_text = True
        if not text.startswith(INJECTED_TEXT_STARTS):
            return False
    return found_text
