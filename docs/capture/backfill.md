# `goodall backfill --dry-run`: the agent history already on this Mac

A person who installs goodall has usually worked with Claude Code for weeks
already. `goodall backfill --dry-run` lists the Claude sessions whose
transcripts are still on this Mac, by repository. It copies nothing and
writes nothing, and it needs no eval to be set up.

Only `--dry-run` is built. Without it, `goodall backfill` says that copying
history into an eval is not built yet, and exits 1.

The code is `src/goodall/capture/backfill_inventory.py` (what is found) and
`src/goodall/capture/backfill_command.py` (what is printed). Which repository
a session worked in is decided by `src/goodall/capture/session_repositories.py`.

## Flags

| Flag | What it does |
| --- | --- |
| `--dry-run` | List what is here and change nothing. |
| `--since <YYYY-MM-DD>` | Only sessions with a record on or after this day. |
| `--until <YYYY-MM-DD>` | Only sessions with a record on or before this day. The whole day counts. |
| `--repo <folder>` | Only this repository, with every worktree of it and everything that worked inside its folder. May be given more than once. |
| `--exclude <folder>` | Leave this repository or folder out. May be given more than once, and wins over `--repo`. |
| `--include-unattributed` | Also list, as one group, the sessions whose repository goodall could not name. |
| `--json` | Print one JSON document, described below. |

A day is a day in this Mac's local time.

A folder given to `--repo` or `--exclude` that is a repository's main
checkout stands for the whole repository: every session of it matches, from
whichever worktree it worked. Every folder, that one included, also matches
the sessions that worked in it or inside it. So one worktree stands for its
own sessions, a folder that holds several repositories stands for them all,
and a repository nested inside another is chosen with the outer one.

A folder's path is compared as written, capital letters included. When a
folder given covers no session in the range, goodall says so, because a
folder typed in the wrong case would otherwise show an empty list
unexplained.

## What it reads

- Claude Code's projects folder: `$CLAUDE_CONFIG_DIR/projects`, or
  `~/.claude/projects`. From each record of a session's transcript, and of
  its subagents' transcripts, it reads the record's own top-level
  `timestamp`, `entrypoint` and `cwd`, and nothing else.
- The files the Claude desktop app keeps about the sessions it started:
  `~/Library/Application Support/Claude/claude-code-sessions/*/*/local_*.json`.
  From each it reads `cliSessionId`, `cwd`, `createdAt` and `lastActivityAt`,
  and nothing else. That layout and those four keys were seen on a
  development account on 2026-12-08 (key names only).
- Git, asked which repository each session's folder belongs to.

It never reads into its output, keeps or prints anything a person or a model
wrote. It prints a folder only when the folder is a repository. It prints no
session id and no transcript's path, except the path of a file it could not
read, in a warning.

## What it says

For each repository:

- **Sessions**, and how many were interactive and how many headless. This
  goes by the `entrypoint` of the session's records, and only by the values
  seen so far (`source-applications.md`): `cli` and `claude-desktop` are
  interactive, `sdk-cli` is headless. A session with any other value, or
  none, is counted as "other".
- **First record** and **last record**: the earliest and latest record
  inside the range asked.
- **Days with activity**: the local days on which a record inside the range
  was written.
- **Transcript gone**: sessions the desktop app's files name whose id is
  nowhere in the projects folder, and whose time between `createdAt` and
  `lastActivityAt` touches the range. They are counted beside the
  repository's sessions, never among them. Not checked: whether the desktop
  app ever keeps such a file for a session that never had a transcript, and
  whether Claude Code's own clean-up can leave a session's folder behind
  with no transcript in it, which goodall would not count here.

Then the sessions whose repository goodall could not name: a count, or with
`--include-unattributed` one group with the same facts and no folder. A
session is unattributed when its folder is in no git repository, is gone and
inside no repository goodall knows, or could not be asked about, or when its
records name no folder.

Last, the coverage line: the range asked against the range found, and that
Claude Code deletes transcripts by its own retention settings.

## Rules a reader might not expect

- A session is in range when one of its records carries a time inside the
  range, the same rule that decides whether an agent session belongs to a
  work block. The file's own time decides nothing, with one saving: a file
  last changed before the range began is not opened. A file brought from
  another Mac by a tool that kept an old modification time would be missed.
- A forked session's transcript begins with copies of its parent's
  records, each still naming the parent's `sessionId`, at the parent's
  times. They are passed over, so a fork is in range, and has days with
  activity, by its own records only. When no record in a file names its own
  session (a renamed file), none is taken for a copy. `goodall report`
  leaves the same records out (actor label rule 0), so the two commands
  list the same sessions.
- Everything said about a session is about its records inside the range. A
  session that ran for three days, asked about for its last day, has one day
  with activity.
- A file in the projects folder that is not named by a Claude session id is
  passed over, as it is when goodall copies a work block's sessions.
- The same session id in two project folders is listed once for each.
- Only Claude Code's history is listed. Codex, Cowork, chat and Antigravity
  are not read.

## The JSON document

```json
{
  "dry_run": true,
  "asked": {
    "since": "2026-11-30",
    "until": null,
    "repos": [],
    "excludes": ["/Users/example/work/example-notes"],
    "include_unattributed": false
  },
  "found": {
    "session_count": 5,
    "first_record_at": "2026-11-30T09:01:00+00:00",
    "last_record_at": "2026-12-02T09:04:40.001000+00:00"
  },
  "repositories": [
    {
      "repository": "/Users/example/work/example-app",
      "session_count": 4,
      "interactive_session_count": 3,
      "headless_session_count": 1,
      "other_session_count": 0,
      "first_record_at": "2026-11-30T09:01:00+00:00",
      "last_record_at": "2026-12-02T09:04:40.001000+00:00",
      "active_days": ["2026-11-30", "2026-12-01", "2026-12-02"],
      "transcript_gone_session_count": 1
    }
  ],
  "unattributed": null,
  "unattributed_session_count": 1,
  "unmatched_folders": [],
  "problems": [],
  "failures": []
}
```

- Times are in UTC. `active_days` are days in this Mac's local time.
- `asked.since` and `asked.until` are as typed; `asked.repos` and
  `asked.excludes` are the folders as absolute, resolved paths.
- `found` is about the sessions listed: those in `repositories`, and those
  in `unattributed` when it was asked for.
- `repositories` is in order of path. A repository with only sessions whose
  transcript is gone has `session_count` 0 and null times.
- `unattributed` is null unless `--include-unattributed` was given; then it
  has the keys of a repository except `repository`.
  `unattributed_session_count` is always the number of such sessions.
- `unmatched_folders` are the folders given to `--repo` or `--exclude` that
  covered no session in the range.
- `problems` is a sentence for each file or folder that could not be read.
  It names the file, never what is in it. The exit code is still 0.
- When the command stops (a date it cannot read, `--since` after `--until`,
  or no `--dry-run`), the
  document is `{"dry_run": <bool>, "failures": [...]}`, each failure in the
  shape every goodall command uses, and the exit code is 2 or 1.

## For a command that takes the same flags

`add_history_selection_arguments` in `command_line/cli.py` adds the four
flags to a parser, `goodall.capture.backfill_command.selection_from_flags`
turns them into a `Selection`, and
`goodall.capture.backfill_inventory.find_history` returns an `Inventory`.
`goodall report` (goodall.analysis.report_command and preview_report) calls
all three, so it chooses the same sessions as the backfill. It then walks
the inventory's `repositories`, and its `unattributed` group when
`--include-unattributed` is given, because it needs to know which group each
session is in; each listed session carries its `transcript`. The inventory's
`chosen_sessions(include_unattributed)` gives the same sessions as one flat
list, without their groups; no command calls it today.

What such a command should know:

- A `Selection`'s range may be open at either end (`started_at` or
  `ended_before` is None), and `ended_before` is the first moment after the
  range, not the last one in it.
- A session's `transcript` may not exist: a session with only subagents'
  transcripts is listed, and its `transcript` is where its own would be.
- A session is listed when any record with a time is in range. Not every
  such record becomes a timeline entry, so a listed session may give a
  timeline nothing.
