# Codex rollout records the timeline rules were written from

What a few of Codex's rollout record types hold, as keys and value types
only: no values, and nothing anyone wrote. They were read on 2026-12-09
from real rollouts that codex-cli 0.171.0-alpha.13.2 (`codex exec`, bundled
in the ChatGPT app) wrote in a throwaway repository with toy content on the
owner's development account (goodall-28sf). The real rollouts are not in
this repository: they carry account and thread ids. The synthetic fixtures
built from these shapes are in `tests/fixtures/codex_rollouts/`
(`compacted_thread.jsonl`, `agent_message_thread.jsonl`).

The rules that read them are in `timeline.md` ("Codex family rollout
files") and `actor-label-rules.md` ("The Codex family"). When a Codex
release changes one of these shapes, record the new one here with its
version and date.

Every record has the top-level keys `timestamp` (text), `ordinal` (a whole
number), `type` (text) and `payload` (an object). A `response_item` also has
`metadata` (an object).

## `compacted`

Seen once, at line 59 (`ordinal` 58) of a rollout forced to compact with
`-c model_auto_compact_token_limit=30000`, its `payload` with no `type`.
Before it: a `token_usage_record`. After it: `world_state`, `turn_context`,
`event_msg` (`thread_settings_applied`), then the turn goes on. No earlier
record was written again after it.

```
payload:
  message: text (empty)
  replacement_history: list of objects, each a response item:
    additional_tools (role developer), message (role developer),
    message (role user), and last one of type `compaction`
    (its summary, encrypted)
  replacement_history_metadata: list, one for each item above:
    history_sequence: number, sampled_through_sequence: number,
    client_authored: true/false, model_search_state: text
  retained_context:
    verified_answers: list
    incomplete: true/false
    user_messages: list of {revision, order, turn_id, message_id, text, complete}
    user_messages_incomplete: true/false
    assistant_messages: list of {revision, order, turn_id, message_id, text, complete, phase}
    assistant_messages_incomplete: true/false
    next_order: number
  window_number: number
  first_window_id, previous_window_id, window_id: text
  compaction_response_id: text
  latest_token_usage_record:
    thread_id, turn_id, session_id, root_turn_id, response_id: text
    usage, turn_token_usage, thread_token_usage: token counts
  resume_metadata:
    dynamic_tools: {thread_id: text, tools: list}
    multi_agent_version: text
    last_started_turn_id: text
    turn_attribution: {turn_id, turn_trigger, parent_turn_id, initiating_agent_path, root_turn_id}
    previous_turn_settings: {model, cyber_access_program, comp_hash, realtime_active}
```

`replacement_history` and `retained_context` repeat the thread's own
earlier messages, text included, which is why rule 10 reads nothing inside
the record. `turn_trigger` was `exec`: it names what started the turn, not
the compaction.

## `inter_agent_communication_metadata` and `agent_message`

Seen in a parent rollout and its subagent's (`--enable multi_agent`). Each
time, the metadata record comes immediately before a `response_item` whose
`payload.type` is `agent_message`, and that pair is a message arriving in
this thread from another agent of the run. In the parent, it was at line
28 (`ordinal` 27), after an `event_msg` (`token_count`); in the subagent,
at line 24 (`ordinal` 23), after a `turn_context`.

```
inter_agent_communication_metadata payload:
  trigger_turn: true/false   (true in the subagent, where the message started its turn)

response_item, payload.type agent_message:
  id: text
  author: text      (an agent path: `/root` or `/root/<name>`)
  recipient: text   (an agent path)
  content: list of {type: input_text, text} and {type: encrypted_content, encrypted_content}
  internal_chat_message_metadata_passthrough:
    turn_id: text
    create_time: number
    content_item_metadata: list of {provenance: {type: text, namespace: text}}
      (seen: type `tool`, namespace `collaboration`)
metadata:
  history_sequence, sampled_through_sequence: number
  client_authored: true/false
  user_input_order: number
```

The parent's copy had `author` `/root/<name>` and `recipient` `/root`: the
subagent's reply. The subagent's had them the other way round: its task.
The sending side is a `function_call` response item in the sender's own
rollout, below.

## `function_call` and `function_call_output`

Response items, seen in the same parent and subagent rollouts. Their
`name`s were `spawn_agent` and `wait_agent`, each with the `namespace`
`collaboration`. The subagent's rollout also held its parent's
`spawn_agent` call, replayed from the parent's history.

```
response_item, payload.type function_call:
  type, status, id, name, namespace: text
  arguments: text (a JSON object written as text; it holds the task)
  call_id: text
  internal_chat_message_metadata_passthrough: {turn_id: text, create_time: number}

response_item, payload.type function_call_output:
  type, id, call_id: text
  output: text
  internal_chat_message_metadata_passthrough: {turn_id: text, create_time: number}
```

## Other record types seen, all bookkeeping

`world_state`, `token_usage_record`, and the `event_msg` types
`item_completed`, `thread_settings_applied` and `turn_aborted` give no
entry (rule 2). `turn_aborted` may mark an interruption, a human action not
read yet. `response_item` `additional_tools` is the application's tool list
(Codex actor label rule 1).
