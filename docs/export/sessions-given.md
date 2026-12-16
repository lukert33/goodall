# The record of sessions given to an agent

Shape version: **1** (`SESSIONS_GIVEN_VERSION` in
`src/goodall/export/sessions_given.py`).

When the insights command gives an agent the words of the sessions a
person approved (ADR 0048), it adds to this record which sessions they were
and when. A later Scout export reads it, and puts a note in place of the
words of any session listed here that were given. The words
themselves are read in place by the rules in
`docs/attribution/session-words-rules.md`; nothing here holds them.

## Where and what

`<log directory>/insights/sessions-given.jsonl`, one JSON line for each
session each time it is given:

```json
{"version": 1, "app_family": "claude", "session_id": "0f3a9c2e-1b4d-4e6f-8a7b-9c0d1e2f3a4b", "given_at": "2026-12-16T10:00:00.000000Z"}
```

| Key | What it holds |
| --- | --- |
| `version` | The version of this line's shape. |
| `app_family` | `claude`, `codex` or `antigravity`, as the timeline names the families. |
| `session_id` | The agent app's own id for the session: a Claude session id, a Codex thread id, or an Antigravity conversation id. |
| `given_at` | When goodall gave the words, in UTC to the microsecond, ending in `Z`. |

A session given twice has two lines.

## How it changes

Goodall cannot rebuild this record, so it follows ADR 0028. Lines are only
added, never rewritten. A new shape raises the version, and the reader
turns each older line into the current shape in memory, one documented step
per version. A line newer than this goodall reads stops the reader with a
message to update goodall, because skipping it could let a given session's
words into an export. A line that cannot be read is reported as a problem,
and the rest are read. The Scout export stops at any problem, and writes
nothing (`scout-export.md`, "Words given to an agent").
