# goodall insights

`goodall insights --since <day> --until <day>` provides the agent that runs it
with transcripts of the person's agent sessions for those days, after the person
approves on a goodall page. ADR 0048 is the decision; this page says what
the command does. The code is `src/goodall/analysis/insights_command.py`,
with `insights_words.py` (what is given, the cut, the JSON) and
`insights_asking_app.py` (who asked).

An agent runs it from its own shell when a person asks it what their
history shows. The words then go to the company that runs that agent's
model.

## What it checks first

Each of these ends the command before any page opens, with no
transcript provided:

1. Both `--since` and `--until` are needed (exit 2), since the page names
   the days.
2. An eval must be set up on this account (exit 1): the list of sessions
   given is kept in its log directory. The message says to run
   `goodall onboard`. A log directory that is not there (a drive not
   connected) refuses too, and goodall does not make it.
3. No work block may be running (exit 1). Any marker refuses, a damaged
   one too.
4. The sandbox probe (exit 1). Each agent app folder that is there
   (Claude Code's projects folder, Codex's folders, `~/.gemini`) and
   `~/Downloads` must list, and goodall must be able to make and remove a
   file in `<log directory>/insights/`. A folder that is not there is an
   app not installed, and is passed over. Why a sandbox stops the command
   is in `insights-command-spike.md`, Q4.
5. The sessions in the days. With none, it says so and exits 0. With only
   Antigravity conversations, it refuses (exit 1): the page needs a project
   for the person to approve, and Antigravity records none.

## The page

The page (`src/goodall/surfaces/insights_approval_page.py`) lists the apps
and the projects that hold sessions in the days, all ticked. A project is
the repository a Claude Code session or Codex thread worked in, written
with `~` for the home folder. A session goodall could not place in a
repository is not offered, and is counted under "left out".

- **Approve**: what stayed ticked is given. Antigravity only when every
  project stayed ticked. `--repo` and `--exclude` narrow the projects, but
  not Antigravity, which records none: its conversations are listed on the
  page all the same, for the person to untick.
- **Cancel**: nothing is given, exit 0.
- **Control-C** in the Terminal while the page waits: nothing is given,
  exit 0, and goodall says the wait was stopped.
- **No answer** within `--wait-minutes` (1 to 60, 60 by default): nothing
  is given, exit 1.
- **The page could not open** (the browser cannot be started from inside a
  sandbox): nothing is given, exit 1.

After Approve, and after the words are read, goodall checks again that no
work block is running: the page may have waited an hour. If one started,
nothing is recorded or given, exit 1.

## What is given

For each approved session, the turns stamped inside the chosen days, in
this Mac's local time: the person's prompts and the agent's replies, with
each tool call named and its input and output left out. A session that
crosses the edge of the range gives only its part inside it. Which turns
are prompts and replies is decided by the session words rules
(`docs/attribution/session-words-rules.md`). The session that asked is
always left out. When no session in a project is found on this Mac for the
days (exit 0, no page), the command says no agent app transcript could be
found, and that a session that ran in the cloud may have its transcript only
on the provider's servers.

The export's redaction policy (`docs/export/redaction-rules.md`) runs over
every prompt, every reply, every tool name and every project folder, with
the term list in the record repo when there is one. A term list that is
there and cannot be read stops the command. Tool names are redacted because
Antigravity's are written as its steps give them, and an MCP tool's name
may name its server. Session ids are not redacted.

## The size limit

The output is cut to fit what the asking app shows of a command's output:
25,000 characters when goodall can tell Claude Code asked, and 8,000 bytes
of UTF-8 otherwise (`insights-command-spike.md`, Q2). The limit is measured
on exactly what is printed, the notices included; with `--json`, on the
JSON.

Sessions go newest first, by their last turn given, each whole while the
output still fits. The first that does not fit and every older one are
left out. When the newest session alone does not fit, its own turns are
given newest first, as many as fit. When even its newest turn does not
fit, the beginning of that turn is given, ending at
`[goodall cut the rest of this turn to fit]`, so a request is never
refused for size. The output then names each session and each day left
out, and says the person can ask again for fewer days.

Words come first. The cut is decided as if the notice named nothing and no
problem were listed; then as many names, and then problems, are added as
still fit, and the rest are counted. The output never passes the limit.

While the page waits, its reminders go to standard error, so they never
land among the words or inside the JSON.

## The record of what was given

Before printing anything, goodall adds a line for each session given to
`<log directory>/insights/sessions-given.jsonl`
(`src/goodall/export/sessions_given.py`). Only sessions with at least one
turn given are listed. If the line cannot be written, nothing is printed
and the command exits 1: a session given and not listed could reach a
later export whole. Goodall keeps nothing else: not the words, not the
answer, not what the agent writes.

## Who asked

Goodall names the asking app on the page only when exactly one app's mark
is in the command's environment and its session id names that app's own
session file here (`insights-command-spike.md`, Q3); otherwise the page
says "your agent". Antigravity is never named until a person confirms its
marks by hand (goodall-4ev6.11.9). The command never refuses because an
agent runs it.

## The text

Plain text, in this order: three lines saying what the transcripts are and
that they were redacted (`Transcripts of 3 sessions from ... to ...`, or
`Transcript of 1 session`); for each session a heading
(`## Claude Code session <id>, in ~/work/garden`) and its turns, each a
line `### Prompt, 2026-12-01 09:01` (or `Reply`) followed by its words, or
`### Tool call, 2026-12-01 09:02: Edit`; then `## Cut to fit` when
anything was cut, `## Left out` with counts by reason, and
`## Not everything could be read` with the problems met reading the
approved sessions and goodall's own records. Files that could not be read
while finding sessions are only counted under `## Left out`, since they
may belong to a project the person unticked.

## The JSON

With `--json`, one document. When transcripts are provided:

```json
{
  "insights_version": 1,
  "outcome": "given",
  "first_day": "2026-12-01",
  "last_day": "2026-12-07",
  "asking_app": "Claude Code",
  "sessions": [
    {
      "app_family": "claude",
      "session_id": "11111111-1111-4111-8111-111111111111",
      "project": "~/work/garden",
      "turns": [
        {"at": "2026-12-01T09:01:00Z", "kind": "prompt", "text": "Please add a greeting.", "tool": null},
        {"at": "2026-12-01T09:02:00Z", "kind": "tool_call", "text": null, "tool": "Edit"}
      ]
    }
  ],
  "left_out": {"sessions goodall could not place in a project": 2, "turns outside the chosen days": 4},
  "cut": null,
  "problems": [],
  "problems_not_shown": 0,
  "redaction_policy_version": "0",
  "session_words_rules_version": 2
}
```

- `asking_app` is null when goodall cannot tell.
- `kind` is `prompt`, `reply` or `tool_call`; `at` is UTC.
- `left_out` counts by reason, as the text's `## Left out` does; its keys
  are words for a person and may grow.
- `cut` is null when nothing was cut, and otherwise
  `{"limit", "unit" ("characters" or "bytes"), "sessions_left_out": [{"app_family", "session_id"}], "sessions_left_out_count", "days_left_out": ["YYYY-MM-DD"], "days_left_out_count", "cut_inside": null or {"app_family", "session_id", "turns_left_out", "turn_cut_short"}}`.
  The two lists may be shorter than their counts when naming every one
  would not fit.
- `problems` may be shorter than all the problems met when listing every
  one would not fit; `problems_not_shown` says how many were left out.

When no transcript is provided, the document is
`{"insights_version": 1, "outcome": ..., "failures": [...]}`, with
`outcome` one of `usage_error`, `refused`, `nothing_found`, `cancelled`,
`stopped` or `no_answer`, and each failure in the shape every goodall failure has.

`insights_version` rises when a key changes meaning or goes away.
`goodall report --json` is unchanged by this command.

## Not yet

- The words come in one part. Parts with a request id wait on the owner's
  decision (goodall-4ev6.11.10).
- Codex's and Antigravity's limits and marks are from source and
  third-party reports, not a hand test (goodall-4ev6.11.9).
