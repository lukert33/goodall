# The preview report: `goodall report`

`goodall report` shows what the Claude Code, Codex and Antigravity history
already on this Mac holds, before any eval copies it. It is part of the backfill demo (Beads
epic goodall-1wj, issue goodall-1wj.5). It is a preview: its output begins
with the word, and it is not an eval's record.

```
goodall report --since 2026-11-24 --until 2026-12-07 --repo ~/work/example-app
goodall report --since 2026-11-24 --json
```

## What it reads, and what it leaves alone

- Claude Code's projects folder (`$CLAUDE_CONFIG_DIR/projects`, or
  `~/.claude/projects`), in place, through a preview timeline
  (`goodall.attribution.timeline_preview`). The timeline is written to a
  temporary folder and removed before the command ends.
- Codex's own folders (`$CODEX_HOME`, and `~/.codex`), in place, through
  the same preview timeline: the rollout files of the threads the backfill
  inventory chose. A thread kept in a second Codex folder is read in a
  preview timeline of its own, removed the same way.
- Antigravity's folder (`~/.gemini`), in place, through the same preview
  timeline: the transcripts of every conversation the backfill inventory
  found with a step in the range, whatever folders were asked for (rule
  12).
- The Claude desktop app's session files, in
  `~/Library/Application Support/Claude/claude-code-sessions/`, for five
  fields only: `cliSessionId`, `cwd`, `createdAt` and `lastActivityAt`, read
  by the backfill inventory (`goodall.capture.backfill_inventory`), and
  whether `spawnedFrom`, `remoteControlSpawn` or `steeredByRemoteClient`
  marks the session (`goodall.analysis.desktop_session_markers`). Never the
  title.
- Git, through the runner, to say which repository each session's or
  thread's folder belongs to (`goodall.capture.session_repositories`).
- Goodall's local settings, for the log directory and the record repo,
  and the records in the log directory's `goodall-started-sessions/`
  folder, which name the agent sessions goodall started itself (rule 4).
- For `--json` only, the eval's copies of ActivityWatch's data in the log
  directory (`activitywatch/`), its window and away-from-keyboard buckets
  alone, and the record repo's work block records, for when each work
  block ran (rule 15). A running ActivityWatch is never asked anything.

Nothing in any of these is written or changed. No transcript is copied. It
needs no eval.

Not read at all: Claude Code sessions run in the cloud, Cowork and Claude
chats. The report says so every time. Version 2 of the rules did not read
Codex either, and version 6 did not read Antigravity.

## Flags

The same as `goodall backfill --dry-run` (goodall-1wj.3), read by the
same code, so for the same flags the two commands list the same sessions
and threads, repository by repository (goodall-1wj.12). What each flag chooses is
written once, in [the backfill's page](../capture/backfill.md):

| flag | meaning |
|---|---|
| `--since <YYYY-MM-DD>` | the first day, in local time. Default: no limit |
| `--until <YYYY-MM-DD>` | the last day, in local time, the whole day included. Default: now |
| `--repo <folder>` | a repository's main checkout stands for the whole repository, every worktree included; any other folder, a worktree too, for the sessions that worked in it or inside it. Repeatable. It does not choose Antigravity's conversations (rule 12) |
| `--exclude <folder>` | leave out what the same folder would choose with `--repo`; it wins over `--repo`. Repeatable |
| `--include-unattributed` | also count sessions and threads goodall could not place in a repository. Antigravity's conversations are counted either way |
| `--json` | one JSON document, in the shape below |

A day goodall cannot read, or a `--since` after its `--until`, is a usage
error (exit 2). A range with no
session, thread or conversation is not an error: the report says so and exits 0. Exit 1 means the
preview timeline could not be built.

## The rules, version 10

`REPORT_RULES_VERSION` in `goodall.analysis.preview_report`. Change this
page in the same edit as a rule, and raise the version.

1. **Which sessions, and in range.** Chosen by the backfill inventory,
   by its rules: a session is in range when one of its records, or its
   subagents' records, carries a time inside the range; records a fork
   copied from its parent are passed over; a file last changed before the
   range began is not opened. Version 1 had rules of its own here, and
   could list other sessions than the backfill. Codex threads are chosen
   by the inventory's rules for them
   ([the backfill's page](../capture/backfill.md)); a thread only a
   compressed rollout file goodall could not read could place in the
   range is counted as not read (`codex_threads_unreadable`), in no
   repository. On a Python with `compression.zstd` (3.14 on) a compressed
   file is read like a plain one, and only one cut short or damaged is
   left unread; before 3.14 none is read. The text says which of the two
   reasons applies.
2. **Lines copied from a parent.** Timeline entries of actor label rule
   `entry_copied_from_another_session` (a Claude fork's copies of its
   parent's lines) or `codex_replayed_from_parent` (the parent's history
   Codex replays at the start of a subagent's rollout, stamped when the
   subagent was forked) are left out of everything: the parent's
   transcript or rollout counts them. Version 5 added the Codex rule;
   before it, a replay's tool calls and replies added to a subagent
   thread's hours with agent activity. An entry that began before the
   range is left out too, as a record would be.
3. **Listed, no transcript** (`sessions_known_to_be_gone`). The
   inventory's sessions whose transcript is gone: a desktop session file
   whose `cliSessionId` has no transcript in the projects folder, and whose
   `createdAt` to `lastActivityAt` touches the range.
4. **Interactive or headless.** The inventory's count, by the first
   `entrypoint` a session's records name: `cli` and `claude-desktop` are
   "terminal or app" (`interactive_sessions`), `sdk-cli` is "SDK"
   (`headless_sessions`), anything else is other. A program can start
   Claude Code in a terminal, so "terminal or app" does not mean a person
   was there. A Codex thread is counted in `codex_threads` and in none of
   these: the inventory reads no `originator` from a rollout, and Codex
   writes nothing like `entrypoint`. A Codex subagent's rollout is a thread
   of its own, so it counts as one.

   Goodall's own sessions are in none of these. Goodall starts Claude Code
   sessions of its own (ADR 0038), such as the one that writes a work
   block summary, and they sit in the projects folder beside the
   person's, headless. The inventory leaves out every session goodall's
   records in the log directory name, and counts it in
   `goodall_started_sessions_left_out`, unless one of its records in the
   range names `cli` or `claude-desktop`: then a person resumed it, and it
   is counted whole, as theirs, as a work block's copying keeps it.
   Goodall's record holds no end time, so the session is not split. A
   Codex thread the records name is left out the same way
   (`goodall_started_codex_threads_left_out`), resumed or not, since a
   thread has no entrypoint. With no local settings nothing is left out,
   since goodall has started nothing; settings with something wrong in
   them, a log directory that is not there, or records it cannot read are
   a line in `problems`, and what it could not read is not left out. The
   rules are the backfill's ([its page](../capture/backfill.md), "Sessions
   goodall started itself"). Version 3 counted goodall's own sessions as
   the person's.
5. **One line per repository.** A repository's Claude sessions and Codex
   threads share one line, and so do the unattributed ones when
   `--include-unattributed` is given. A repository with only Codex
   threads has a line with no sessions.
6. **Days.** The local calendar days on which a repository's sessions or
   threads have a record in the range, as the backfill lists them.
7. **Agent-active hours.** A repository's entry times in order, Claude's
   and Codex's together, with every
   gap of 15 minutes or less added up. A gap over 15 minutes adds nothing,
   and an entry alone adds nothing. This is when agents were recording, not
   how long anyone worked, and the report says so.
8. **Steer: actions by category.** Each timeline entry whose actor is
   `human` and that has a provisional category
   (`goodall.attribution.human_activity`), counted by category.
   Interruptions are counted from the oversight moments (rule 10), so the
   records of one act count once. A Codex prompt marked as typed
   (`typed_prompt`) is one of these.
9. **Steer: prompts, four lines.** Kept together in `count_steer`, because
   the authorship rules are still changing.
   1. *Marked as the person's, in a session nothing marks as started by
      another* (`typed_in_sessions_the_person_started`): an entry of kind
      `typed_prompt`, `relayed_prompt`, `wrapped_prompt`, `queued_prompt`
      or `blocked_prompt`, in a session no desktop file marks as started by
      another. A session with no desktop file (every terminal session)
      counts here, and the report says how many sessions had a file. A
      Codex `typed_prompt` counts here too: the Codex actor label rules
      mark one only in a thread an interactive `originator` (`codex-tui`
      or `Codex Desktop`) wrote and no agent started, and the Claude
      desktop app keeps no file about a thread.
   2. *Marked as the person's, in a session another agent or the app
      started* (`marked_typed_in_sessions_another_agent_or_the_app_started`): the
      same kinds, in a session whose desktop file has a `spawnedFrom` or
      `remoteControlSpawn` object, or `steeredByRemoteClient` true. Trap:
      `spawnedFrom` is also written for a fork the person made; version 2
      counts that here too.
   3. *Sent by another agent or a program*: a Claude `sdk_prompt`, or a
      line whose actor label rule is `another_agent_sent_message` or
      `agent_started_side_session`. A main agent's instructions to its own
      subagent (`agent_instructed_subagent`) are not counted: they are the
      session talking to itself.
   4. *Sender undecided*: a whole Claude `user` line (an `entry` or
      `unfamiliar_entry`, not a tool result) no actor label rule decided,
      or a Codex `sdk_prompt` in a thread no agent started. The Codex
      actor label rules give that kind to every user message they cannot
      say a person typed: a `codex exec` thread's, whose prompt may come
      from a script or a person, and one whose `originator` goodall has
      not met or whose rollout file holds no `session_meta`.
   Between the agents of one Codex run, nothing is counted: a Codex
   `sdk_prompt` in a thread an agent started (its instructions) and a
   `codex_agent_message`. They are the run talking to itself, as a Claude
   subagent's instructions are. History replayed into a subagent from its
   parent is no prompt at all: it is labeled `codex_replayed_from_parent`
   (timeline Codex rule 11), and its prompts are counted in the parent.
   A footnote counts the prompts on lines 1 and 2 whose transcript line has
   `sentAtMs`, `queueSkipSlashCommands` or `textNotTyped` at its top level.
   Only whether the key is there is read, and only in Claude Code's
   transcripts, which are the only ones that write these keys.
10. **Oversight moments.** Each entry of kind `interruption`,
   `tool_call_rejection`, `question_answer`, `plan_approval` or
   `permission_mode_change`, oldest first, with its transcript's full path
   and line number. Interruption records of one session no more than two
   seconds apart are one moment, pointing at the first, as
   `goodall.attribution.human_activity` merges them: one press of Escape
   can write two. The text shows five of each kind and says how many
   more; `--json` lists all of them. Only Claude Code's transcripts give
   them: no human action rules read Codex's rollout files yet, and the
   text says so when a Codex thread was found.
11. **A session kept in two project folders.** Claude Code sometimes
   keeps one session's transcript under two project folders. The report
   counts it as one session, by its id, in every section. The inventory
   lists it once, in the repository the copy in the first project folder
   by path places it in ([the backfill's page](../capture/backfill.md)),
   and the preview timeline is given every copy and keeps each line found
   in more than one, matched by its `sessionId` and `uuid`, from the copy
   in that same first folder (timeline Claude rule 6). The desktop file
   about the session is counted once in `sessions_with_desktop_metadata`,
   and interruption records in two copies within two seconds are one
   moment (rule 10). Version 5 keyed a session by its project folder as
   well as its id, so such a session counted its desktop file once per
   copy, and its copies' interruptions were never merged.

12. **Antigravity, one group in no repository.** Added in version 7, as a
   coarse stand-in (Beads `goodall-r6f9`). Antigravity keeps no folder for
   a conversation, so the inventory places none in a repository, and
   `--repo`, `--exclude` and `--include-unattributed` do not choose them:
   every conversation with a step in the range is counted
   (`antigravity_conversations_found`), and the text says so. They are one
   line after the repositories: conversations and days, from the
   inventory; agent-active hours, by rule 7 from the times of their
   timeline entries; and the entries themselves, one for each step that
   began in the range (timeline, Antigravity rules). Their steps join
   neither the steer lines nor the oversight moments: the timeline gives
   a step no actor, since no versioned rule decides who wrote one yet
   (Beads `goodall-fs9.36`). The text says "Antigravity's steps are
   counted, not yet read for who sent them".

13. **By agent app and by local day.** Added in version 8, in `--json`
   only (`agent_apps` and `days`); the text is unchanged. Each breaks down
   the counts above, so a person's agent can compare apps and weeks
   without reading a transcript.
   - *Agent app* is the timeline's word for the program that wrote a
     record (`source_application`: `claude_code_terminal`,
     `claude_desktop_code_tab`, `claude_code_sdk`, `codex_tui`,
     `codex_exec`, `codex_desktop`, `antigravity_app`, `antigravity_cli`,
     `antigravity_ide`, or `other_source_application`;
     [source applications](../capture/source-applications.md)). Antigravity
     is its own agent app, one for each folder in `~/.gemini` that keeps a
     conversation; it is not folded into another.
   - *A day* is a local calendar day, as `--since` and `--until` read one,
     written `YYYY-MM-DD`.
   - *Sessions* counts Claude sessions, Codex threads and Antigravity
     conversations alike, as one word. Under an agent app, each counts
     once, under one agent app: a Claude session under the one its first
     `entrypoint` gives (rule 4's reading), an Antigravity conversation
     under its folder's, and a Codex thread under the one its earliest
     counted entry names, since the inventory reads no `originator`. One
     none of whose counted entries names an agent app counts under
     `null`, listed last. Under a day, a session counts on every day it
     has an entry in the range, so the days' `sessions` add up to more
     than the sessions found whenever a session runs over more than one
     day, and they are not meant to add up.
   - *Timeline entries*, *actions by category* and *prompts* go to the
     agent app and day of the entry they were counted from. An entry
     whose record names no agent app (a Claude line with no
     `entrypoint`, for example) goes to its session's. An interruption
     goes to its oversight moment's: the agent app and day of the first
     record of the act (rule 10).
   - *Hours with agent activity* are rule 7's, worked out in the same
     groups (each repository's entries, and Antigravity's), and each gap
     of 15 minutes or less goes to the agent app and day of the entry that
     ends it. So a gap that crosses midnight adds its time to the day it
     ends in.
   - Only what the counts above count is broken down: lines copied from a
     parent (rule 2), entries before the range, goodall's own sessions
     (rule 4) and unattributed sessions without `--include-unattributed`
     stay out here too.

   The parts add up to the whole. The agent apps' `sessions` add up to
   `sessions_found` plus `codex_threads_found` plus
   `antigravity_conversations_found`. For both the agent apps and the
   days: `actions_by_category` adds up to `steer.actions_by_category`,
   each of the four `prompts` to the same line of `steer.prompts`, and
   `hours_with_agent_activity`, before rounding, to the repositories'
   hours plus `antigravity.hours_with_agent_activity`. The document has
   no total of timeline entries for Claude and Codex, so the agent apps'
   `timeline_entries` and the days' add up to the same number, and the
   Antigravity agent apps' to `antigravity.timeline_entries`. Each hours
   figure is rounded to the hundredth on its own, so the rounded sums can
   differ by a few hundredths.

14. **By model.** Added in version 9, in `--json` only (`models`), the
   same way as rule 13. *Model* is the timeline's word for the model that
   wrote an entry (`model`: an id from the timeline's fixed list, or
   `other_model`; timeline Claude rule 8 and Codex rule 12). Only entries
   a model wrote carry one: a Claude assistant line's entries, and a Codex
   entry after a `turn_context` that names one. Prompts, tool results,
   the person's actions, Claude Code's `<synthetic>` lines, history
   replayed from a parent and every Antigravity step name none, and count
   under `null`.
   - *Sessions*: a session counts once under each model one of its
     counted entries names, so a session that switched model counts under
     each, and the models' `sessions` add up to more than the sessions
     found whenever one did. A session none of whose counted entries
     names a model (every Antigravity conversation, today) counts under
     `null`; a session with a model is not also counted under `null` for
     its prompts and tool results.
   - *Timeline entries, actions by category and prompts* go to the model
     of the entry they were counted from, never to its session's. So
     nearly every prompt and every action of the person's is under
     `null`: a prompt is not written by a model. The models do not say
     which model a prompt was sent to.
   - *Hours with agent activity*: each gap of rule 7 goes to the model of
     the entry that ends it, as in rule 13. A gap that ends at a tool's
     result or a prompt goes to `null`, so much of the time is there, and
     a model's hours are the gaps that ended at something it wrote, not
     how long it ran.
   - The same things stay out as in rule 13.

   The models' `timeline_entries`, `actions_by_category`, `prompts` and
   `hours_with_agent_activity` add up to the same totals as the agent
   apps' (rule 13). Their `sessions` do not.

15. **Time by application, inside work blocks.** Added in version 10, in
   `--json` only (`activity`); the text is unchanged
   (`goodall.analysis.report_activity`). When goodall is set up on this
   account, the report reads what the eval copied from ActivityWatch
   into the log directory, and counts only the time inside the eval's
   ended work blocks: a copy can hold window events from outside every
   work block (goodall-g2g), and they are left out. The adding up is the
   activity page's (`goodall.attribution.activity_summary`), so the two
   give the same numbers.
   - *A day* is a local day, as in rule 13, and there is one for each
     day in the range asked that a work block ran on. A work block that
     runs past midnight counts toward each day.
   - *Work block seconds* is how long work blocks ran that day.
   - *Applications*: the seconds each application was in front while the
     person was at the keyboard, longest first. An application is named
     only when goodall lists it (the timeline's `listed_application`), and
     every other one is `other_application`, since an application's own
     name can say something private. No window title, page address or
     file path is in the document.
   - *Away from keyboard seconds*: the time a window was in front and
     ActivityWatch's away-from-keyboard watcher said the person was away.
   - *Not watched seconds*: the rest of the work blocks' time, when
     ActivityWatch recorded no window in front (it was not running, for
     example, or the screen was locked).
   - Each part is rounded to the second first, and `not_watched_seconds`
     is worked out from the rounded parts, so the applications' seconds,
     `away_from_keyboard_seconds` and `not_watched_seconds` add up to
     `work_block_seconds` exactly. `not_watched_seconds` is never below
     zero.
   - When there is nothing to read, `days` is empty and `why_none` says
     why, as one word: `no_local_settings` (goodall is not set up on this
     account), `local_settings_unreadable` (the problems say what is
     wrong), `log_directory_not_found`, or `no_activitywatch_copies`
     (ActivityWatch is not part of the eval, or no work block has ended
     since it was added). `why_none` is null when the copies were read,
     even when no day in the range has a work block.

There is no single share of the work for the person or the agents, and the
report never says how many hours anyone worked or calls anything a
mistake.

## The JSON document

Its keys are a contract: add keys, never rename or remove one without
raising `schema_version`. The keys of the steer prompts keep the words of the owner's
request (goodall-1wj.5); the text says only what the records mark.

Two versions say what changed, and each moves for its own reason:

- `schema_version`, a whole number (`REPORT_SCHEMA_VERSION`), is the
  version of the shape. It goes up when a key goes away or changes
  meaning. Adding a key does not raise it. A program that reads the
  document, such as an agent's skill, checks this one. Every document
  carries it, the failure document too.
- `report_rules_version` is the version of the rules above. It goes up
  when a counting rule changes, even when no key does, so the same key
  may count a little differently from one version to the next.

`test_the_json_document_keeps_every_key_it_has_promised` in
`tests/analysis/test_preview_report.py` lists every key below and fails
when one is renamed or removed.

```json
{
  "preview": true,
  "schema_version": 1,
  "report_rules_version": "10",
  "timeline_rules_version": "17",
  "coverage": {
    "range_asked": {"since": "2026-11-29", "until": "2026-12-07",
                    "started_at": "2026-11-29T00:00:00Z", "ended_at": "2026-12-07T23:59:59Z"},
    "range_found": {"first_record_at": "2026-11-30T09:01:00Z", "last_record_at": "2026-12-03T09:35:02Z"},
    "sessions_found": 5,
    "sessions_known_to_be_gone": 1,
    "unattributed_sessions_left_out": 1,
    "codex_threads_found": 2,
    "codex_threads_unreadable": 1,
    "unattributed_codex_threads_left_out": 1,
    "goodall_started_sessions_left_out": 0,
    "goodall_started_codex_threads_left_out": 0,
    "antigravity_conversations_found": 2,
    "unmatched_folders": [],
    "sources_not_read": ["claude_code_cloud_sessions", "cowork", "claude_chat"]
  },
  "repositories": [
    {"repository": "/Users/example/work/example-app", "sessions": 4, "interactive_sessions": 3,
     "headless_sessions": 1, "other_sessions": 0, "codex_threads": 1, "active_days": 4,
     "hours_with_agent_activity": 0.07,
     "first_record_at": "2026-11-30T09:01:00Z", "last_record_at": "2026-12-03T09:35:02Z",
     "sessions_known_to_be_gone": 1}
  ],
  "antigravity": {"conversations": 2, "active_days": 2, "hours_with_agent_activity": 0.17,
                  "timeline_entries": 4,
                  "first_record_at": "2026-12-01T15:00:00Z", "last_record_at": "2026-12-03T08:00:00Z"},
  "steer": {
    "actions_by_category": {"directed_the_agent": 7, "stopped_the_agent": 1},
    "prompts": {"typed_in_sessions_the_person_started": 7,
                "marked_typed_in_sessions_another_agent_or_the_app_started": 0,
                "sent_by_another_agent_or_a_program": 1, "undecided": 0},
    "sessions_with_desktop_metadata": 0,
    "prompts_marked_human_with_unusual_delivery": 0
  },
  "oversight": [
    {"kind": "interruption", "at": "2026-12-01T09:01:30Z",
     "file": "/Users/example/.claude/projects/-Users-example-work-example-app/<session id>.jsonl", "line": 7,
     "agent_app": "claude_code_terminal"}
  ],
  "agent_apps": [
    {"agent_app": "antigravity_app", "sessions": 2, "timeline_entries": 4, "hours_with_agent_activity": 0.17,
     "actions_by_category": {},
     "prompts": {"typed_in_sessions_the_person_started": 0,
                 "marked_typed_in_sessions_another_agent_or_the_app_started": 0,
                 "sent_by_another_agent_or_a_program": 0, "undecided": 0}},
    {"agent_app": "claude_code_terminal", "sessions": 5, "timeline_entries": 30, "hours_with_agent_activity": 0.06,
     "actions_by_category": {"directed_the_agent": 6, "stopped_the_agent": 1},
     "prompts": {"typed_in_sessions_the_person_started": 6,
                 "marked_typed_in_sessions_another_agent_or_the_app_started": 0,
                 "sent_by_another_agent_or_a_program": 1, "undecided": 0}},
    {"agent_app": "codex_tui", "sessions": 2, "timeline_entries": 11, "hours_with_agent_activity": 0.01,
     "actions_by_category": {"directed_the_agent": 1},
     "prompts": {"typed_in_sessions_the_person_started": 1,
                 "marked_typed_in_sessions_another_agent_or_the_app_started": 0,
                 "sent_by_another_agent_or_a_program": 0, "undecided": 0}}
  ],
  "days": [
    {"day": "2026-12-01", "sessions": 3, "timeline_entries": 25, "hours_with_agent_activity": 0.2,
     "actions_by_category": {"directed_the_agent": 4, "stopped_the_agent": 1},
     "prompts": {"typed_in_sessions_the_person_started": 4,
                 "marked_typed_in_sessions_another_agent_or_the_app_started": 0,
                 "sent_by_another_agent_or_a_program": 0, "undecided": 0}}
  ],
  "models": [
    {"model": "claude-opus-5-5", "sessions": 5, "timeline_entries": 14, "hours_with_agent_activity": 0.03,
     "actions_by_category": {},
     "prompts": {"typed_in_sessions_the_person_started": 0,
                 "marked_typed_in_sessions_another_agent_or_the_app_started": 0,
                 "sent_by_another_agent_or_a_program": 0, "undecided": 0}},
    {"model": "gpt-6-luna", "sessions": 2, "timeline_entries": 6, "hours_with_agent_activity": 0.0,
     "actions_by_category": {},
     "prompts": {"typed_in_sessions_the_person_started": 0,
                 "marked_typed_in_sessions_another_agent_or_the_app_started": 0,
                 "sent_by_another_agent_or_a_program": 0, "undecided": 0}},
    {"model": null, "sessions": 2, "timeline_entries": 25, "hours_with_agent_activity": 0.21,
     "actions_by_category": {"directed_the_agent": 7, "stopped_the_agent": 1},
     "prompts": {"typed_in_sessions_the_person_started": 7,
                 "marked_typed_in_sessions_another_agent_or_the_app_started": 0,
                 "sent_by_another_agent_or_a_program": 1, "undecided": 0}}
  ],
  "activity": {
    "why_none": null,
    "covers": "work_blocks_only",
    "days": [
      {"day": "2026-12-01", "work_block_seconds": 3600,
       "applications": [{"application": "Terminal", "seconds": 1500},
                        {"application": "other_application", "seconds": 900},
                        {"application": "Safari", "seconds": 600}],
       "away_from_keyboard_seconds": 300, "not_watched_seconds": 300}
    ]
  },
  "problems": []
}
```

Times are UTC, to the second. `repository` is null for the sessions goodall
could not place. `started_at` is null when no `--since` was given.
`unattributed_sessions_left_out` counts the sessions goodall could not
place that were left out because `--include-unattributed` was not given
(0 when it was), and `unattributed_codex_threads_left_out` the same for
Codex threads. `codex_threads_found` counts the threads in the
repositories listed, and `codex_threads_unreadable` the threads only a
compressed rollout file goodall could not read could place in the range. `unmatched_folders`
names each `--repo` or `--exclude` folder that covered no session or
thread in the range. Version 3 added the three `codex_` keys of
`coverage` and each repository's `codex_threads`, and took `codex` out of
`sources_not_read`. `goodall_started_sessions_left_out` and
`goodall_started_codex_threads_left_out` count what was left out as
goodall's own (rule 4); version 4 added them. Version 7 added
`antigravity_conversations_found` and the `antigravity` object (rule 12),
which is there with zeros and nulls when none was found, and took
`antigravity` out of `sources_not_read`. When the
preview could not be built, the document is `{"preview": true,
"schema_version": 1, "failures": [...], "problems": [...]}` and the exit
code is 1; a usage error writes the same shape, with exit code 2.
`schema_version` was added with no change to the rules, so
`report_rules_version` stayed at 7. Version 8 added `agent_apps`, `days`
and each oversight moment's `agent_app` (rule 13); they only add keys, so
`schema_version` stayed at 1. `agent_apps` has one object for each agent
app found, in order of its name, with `null` (no record named one) last;
`days` has one for each local day with a counted entry, in date order.
Both are empty lists when nothing was found. An oversight moment's
`agent_app` is null when neither its record nor its session names one.
Version 9 added `models` (rule 14), in the same shape and order as
`agent_apps`, under `model`; `schema_version` stayed at 1. Version 10
added `activity` (rule 15), always there; `covers` is always
`work_blocks_only`, so no reader takes it for the whole day, and
`schema_version` stayed at 1.

## What it cannot know

- What the person did outside every work block, from ActivityWatch: the
  activity counts work blocks only (rule 15), and a day with no work
  block has no row. Nor anything another macOS account's ActivityWatch
  recorded: only this account's eval's copies are read.
- Whether the person was working while an application was in front: the
  away-from-keyboard watcher goes by keyboard and mouse alone, so reading
  or a call can count as away, and a window left in front as at the
  keyboard until the watcher's idle time runs out.

- Sessions Claude Code has already removed, unless the desktop app still
  lists them, and then only that they existed. A session the desktop app
  lists with no transcript here may also never have had one in this
  projects folder (another `CLAUDE_CONFIG_DIR`, for example).
- Whether a line with no `uuid` or no `sessionId` that two copies of a
  session both hold is one line or two: nothing matches it, so the report
  counts it once from each copy (rule 11).
- Who started a terminal session: it has no desktop file, so it counts as
  the person's.
- What a compressed Codex rollout file holds, on a Python before 3.14
  (which has no `compression.zstd`), or when the file is cut short or
  damaged: such a thread is counted only as not read, and a listed thread
  that also has such a file is counted by its plain files alone.
- Whether a Codex thread was interactive or headless, in the repository
  lines: only its prompts' labels say anything about who sent them.
- Which repository an Antigravity conversation worked in, or who sent
  each of its steps: nothing goodall reads in a step says either.
- Which model a prompt was sent to, or how long a model ran: the
  models' counts say only which entries a model wrote, and time that
  ends at a tool's result or a prompt is under no model (rule 14).
- Who wrote a prompt the transcript marks as the person's. The four lines
  say what the records mark, and the authorship spike of 8 December 2026
  found ways a prompt can be marked as typed and not be.
