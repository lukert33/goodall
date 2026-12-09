# `goodall backfill --dry-run`: the agent history already on this Mac

A person who installs goodall has usually worked with Claude Code for weeks
already. `goodall backfill --dry-run` lists the Claude sessions whose
transcripts are still on this Mac, by repository, and then the Codex
threads whose rollout files are, by repository too. It copies nothing and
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
- Codex's folders: `$CODEX_HOME` and `~/.codex`, as goodall finds them
  for a work block (`source-applications.md`). From each plain rollout file
  under `sessions/` and `archived_sessions/` it reads each record's own
  top-level `timestamp` and `type`, and the `cwd` in the payload of the
  file's first `session_meta` record, which is the thread's own. Nothing
  else.
- Git, asked which repository each session's or thread's folder belongs to.

It never reads into its output, keeps or prints anything a person or a model
wrote. It prints a folder only when the folder is a repository. It prints no
session or thread id and no transcript's or rollout file's path, except the
path of a file it could not read, in a warning.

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

Then the coverage line: the range asked against the range found, and that
Claude Code deletes transcripts by its own retention settings. It is about
Claude Code's sessions only.

Last, the Codex threads, by repository: for each, how many threads, the
first and last record inside the range, and the days with activity. A
thread is in range by its records' times, under the same rules as a
session, and goes in a repository, or in the unattributed group, by the
same rules. Interactive and headless are not told apart for Codex. A
Codex subagent's rollout is a thread of its own, so it is counted as one,
where a Claude session's subagents are counted with their session. Then:

- the threads whose repository goodall could not name: a count, or with
  `--include-unattributed` one group;
- the threads found that goodall cannot read (`unreadable_thread_count`):
  threads with no record inside the range in a plain rollout file, and a
  compressed one (`.jsonl.zst`) that may hold one.
  Codex compresses a rollout file nothing has written to for seven days,
  and Python before 3.14 cannot read it (`goodall-fs9.44`). A compressed
  file last changed before the range began holds nothing from it, and is
  not counted. Only the range's start can rule a compressed file out, so
  with `--until` alone every compressed thread is counted. Goodall cannot
  read the folder such a thread worked in either, so it is counted once,
  in no repository and in no group, whatever `--repo` and `--exclude` say.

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
- Only Claude Code's and Codex's history is listed. Cowork, chat and
  Antigravity are not read.
- A listed Codex thread that also has a compressed rollout file is listed
  by its plain files alone, so its days with activity may be fewer than it
  had.
- A thread kept in two Codex folders (`$CODEX_HOME` and `~/.codex`) is
  read from the one where it was changed last, as for a work block. When
  that copy is compressed and the other is plain, it is counted among the
  threads goodall cannot read.
- `goodall report` counts the Codex threads listed here too, each in its
  repository's line, and leaves out those goodall cannot read
  (docs/analysis/preview-report.md).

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
  "codex": {
    "found": {
      "thread_count": 1,
      "first_record_at": "2026-12-01T14:00:00+00:00",
      "last_record_at": "2026-12-01T15:30:00+00:00"
    },
    "repositories": [
      {
        "repository": "/Users/example/work/example-app",
        "thread_count": 1,
        "first_record_at": "2026-12-01T14:00:00+00:00",
        "last_record_at": "2026-12-01T15:30:00+00:00",
        "active_days": ["2026-12-01"]
      }
    ],
    "unattributed": null,
    "unattributed_thread_count": 0,
    "unreadable_thread_count": 1
  },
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
  covered no session and no Codex thread in the range.
- `codex` holds the Codex threads, apart from the sessions: `found`,
  `repositories` and `unattributed` as for sessions, with `thread_count` in
  place of the session counts. `unreadable_thread_count` is the threads
  found that goodall cannot read.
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
Its `listed_histories(include_unattributed)` are the groups listed: each
repository, then the unattributed group when it was asked for and holds
anything. Each listed session carries its `transcript`. The Codex threads
are apart, in `codex_repositories` and `codex_unattributed`
(`listed_thread_histories`), so a command that reads only Claude sessions
is not handed them. `goodall report`
(goodall.analysis.report_command and preview_report) uses all four, so it
works on the same sessions, in the same groups, as the backfill.

What such a command should know:

- A `Selection`'s range may be open at either end (`started_at` or
  `ended_before` is None), and `ended_before` is the first moment after the
  range, not the last one in it.
- A session's `transcript` may not exist: a session with only subagents'
  transcripts is listed, and its `transcript` is where its own would be.
- A session is listed when any record with a time is in range. Not every
  such record becomes a timeline entry, so a listed session may give a
  timeline nothing.
