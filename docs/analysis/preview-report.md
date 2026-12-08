# The preview report: `goodall report`

`goodall report` shows what the Claude Code history already on this Mac
holds, before any eval copies it. It is part of the backfill demo (Beads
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
- The Claude desktop app's session files, in
  `~/Library/Application Support/Claude/claude-code-sessions/`, for five
  fields only: `cliSessionId`, `cwd`, `createdAt`, `lastActivityAt`, and
  whether `spawnedFrom`, `remoteControlSpawn` or `steeredByRemoteClient`
  marks the session (`goodall.analysis.desktop_sessions`). Never the title.
- Git, through the runner, to say which repository each session's folder
  belongs to (`goodall.capture.session_repositories`).

Nothing in any of these is written or changed. No transcript is copied. It
needs no eval.

Not read at all: Claude Code sessions run in the cloud, Cowork, Claude
chats, Codex and Antigravity. The report says so every time.

## Flags

The same as `goodall backfill --dry-run` (goodall-1wj.3):

| flag | meaning |
|---|---|
| `--since <YYYY-MM-DD>` | the first day, in local time. Default: no limit |
| `--until <YYYY-MM-DD>` | the last day, in local time, the whole day included. Default: now |
| `--repo <folder>` | only the repository this folder is in (a worktree or a subfolder stands for its repository), or, for a folder in no repository, the repositories inside it. Repeatable |
| `--exclude <folder>` | leave out sessions whose repository or folder is inside it. Repeatable |
| `--include-unattributed` | also count sessions goodall could not place in a repository |
| `--json` | one JSON document, in the shape below |

A `--since` after its `--until` is a usage error (exit 2). A range with no
session is not an error: the report says so and exits 0. Exit 1 means the
preview timeline could not be built.

## The rules, version 1

`REPORT_RULES_VERSION` in `goodall.analysis.preview_report`. Change this
page in the same edit as a rule, and raise the version.

1. **Which sessions.** Every `<project>/<session id>.jsonl` in the projects
   folder is placed in a repository. It is chosen when `--exclude` does not
   cover it, it is in a repository (or `--include-unattributed` is given),
   and, when `--repo` is given, its repository is one of those folders or
   inside one. A chosen session's subagents are read with it. With
   `--since`, a session whose transcript and subagents' transcripts were
   all last changed before the range is not read: Claude Code appends as it
   writes, so it can hold no record in range, and reading every session of
   a long history takes a minute or more.
2. **In range.** A session is found when any of its timeline entries is at
   least partly in the range, by the preview timeline's own rule. Lines a
   fork copied from its parent (actor label rule
   `entry_copied_from_another_session`) are left out of everything: they
   carry the parent's times, and the parent's transcript counts them.
3. **Listed, no transcript** (`sessions_known_to_be_gone`). A desktop session file whose `cliSessionId` has no
   transcript in the projects folder, whose `createdAt` to
   `lastActivityAt` overlaps the range, and whose `cwd` is chosen by rule 1.
   A file with no times or no folder is not counted.
4. **Interactive or headless.** By the first source application a
   session's entries name: the terminal and the desktop app's Code tab are
   counted as "terminal or app" (`interactive_sessions`), the SDK as "SDK"
   (`headless_sessions`), anything else as other. A program can start
   Claude Code in a terminal, so "terminal or app" does not mean a person
   was there.
5. **Days.** The local calendar days on which a repository's sessions have
   an entry.
6. **Agent-active hours.** A repository's entry times in order, with every
   gap of 15 minutes or less added up. A gap over 15 minutes adds nothing,
   and an entry alone adds nothing. This is when agents were recording, not
   how long anyone worked, and the report says so.
7. **Steer: actions by category.** Each timeline entry whose actor is
   `human` and that has a provisional category
   (`goodall.attribution.human_activity`), counted by category.
   Interruptions are counted from the oversight moments (rule 9), so the
   records of one act count once.
8. **Steer: prompts, four lines.** Kept together in `count_steer`, because
   the authorship rules are still changing.
   1. *Marked as the person's, in a session nothing marks as started by
      another* (`typed_in_sessions_the_person_started`): an entry of kind
      `typed_prompt`, `relayed_prompt`, `wrapped_prompt`, `queued_prompt`
      or `blocked_prompt`, in a session no desktop file marks as started by
      another. A session with no desktop file (every terminal session)
      counts here, and the report says how many sessions had a file.
   2. *Marked as the person's, in a session another agent or the app
      started* (`marked_typed_in_sessions_another_agent_or_the_app_started`): the
      same kinds, in a session whose desktop file has a `spawnedFrom` or
      `remoteControlSpawn` object, or `steeredByRemoteClient` true. Trap:
      `spawnedFrom` is also written for a fork the person made; version 1
      counts that here too.
   3. *Sent by another agent or a program*: an `sdk_prompt`, or a line whose
      actor label rule is `another_agent_sent_message` or
      `agent_started_side_session`. A main agent's instructions to its own
      subagent (`agent_instructed_subagent`) are not counted: they are the
      session talking to itself.
   4. *Sender undecided*: a whole `user` line (an `entry` or
      `unfamiliar_entry`, not a tool result) no actor label rule decided.
   A footnote counts the prompts on lines 1 and 2 whose transcript line has
   `sentAtMs`, `queueSkipSlashCommands` or `textNotTyped` at its top level.
   Only whether the key is there is read.
9. **Oversight moments.** Each entry of kind `interruption`,
   `tool_call_rejection`, `question_answer`, `plan_approval` or
   `permission_mode_change`, oldest first, with its transcript's full path
   and line number. Interruption records of one session no more than two
   seconds apart are one moment, pointing at the first, as
   `goodall.attribution.human_activity` merges them: one press of Escape
   can write two. The text shows five of each kind and says how many
   more; `--json` lists all of them.

There is no single share of the work for the person or the agents, and the
report never says how many hours anyone worked or calls anything a
mistake.

## The JSON document

Its keys are a contract: add keys, never rename or remove one without a
new version. The keys of the steer prompts keep the words of the owner's
request (goodall-1wj.5); the text says only what the records mark.

```json
{
  "preview": true,
  "report_rules_version": "1",
  "timeline_rules_version": "6",
  "coverage": {
    "range_asked": {"since": "2026-11-29", "until": "2026-12-07",
                    "started_at": "2026-11-29T00:00:00Z", "ended_at": "2026-12-07T23:59:59Z"},
    "range_found": {"first_record_at": "2026-11-30T09:01:00Z", "last_record_at": "2026-12-02T09:04:00Z"},
    "sessions_found": 5,
    "sessions_known_to_be_gone": 1,
    "sources_not_read": ["claude_code_cloud_sessions", "cowork", "claude_chat", "codex", "antigravity"]
  },
  "repositories": [
    {"repository": "/Users/example/work/example-app", "sessions": 4, "interactive_sessions": 3,
     "headless_sessions": 1, "other_sessions": 0, "active_days": 3, "hours_with_agent_activity": 0.07,
     "first_record_at": "2026-11-30T09:01:00Z", "last_record_at": "2026-12-02T09:04:00Z",
     "sessions_known_to_be_gone": 1}
  ],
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
     "file": "/Users/example/.claude/projects/-Users-example-work-example-app/<session id>.jsonl", "line": 7}
  ],
  "problems": []
}
```

Times are UTC, to the second. `repository` is null for the sessions goodall
could not place. `started_at` is null when no `--since` was given. When the
preview could not be built, the document is `{"preview": true, "failures":
[...], "problems": [...]}` and the exit code is 1.

## What it cannot know

- Sessions Claude Code has already removed, unless the desktop app still
  lists them, and then only that they existed. A session the desktop app
  lists with no transcript here may also never have had one in this
  projects folder (another `CLAUDE_CONFIG_DIR`, for example).
- Who started a terminal session: it has no desktop file, so it counts as
  the person's.
- Who wrote a prompt the transcript marks as the person's. The four lines
  say what the records mark, and the authorship spike of 8 December 2026
  found ways a prompt can be marked as typed and not be.
