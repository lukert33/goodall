# `goodall backfill --dry-run`: the agent history already on this Mac

A person who installs goodall has usually worked with Claude Code for weeks
already. `goodall backfill --dry-run` lists the Claude sessions whose
transcripts are still on this Mac, by repository, then the Codex
threads whose rollout files are, by repository too, and last the
Antigravity conversations, in one group of their own. It copies nothing and
writes nothing, and it needs no eval to be set up. When goodall is set up, it
leaves out the sessions goodall started itself (below).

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
| `--repo <folder>` | Only this repository, with every worktree of it and everything that worked inside its folder. May be given more than once. Antigravity's conversations are listed whatever it says. |
| `--exclude <folder>` | Leave this repository or folder out. May be given more than once, and wins over `--repo`. |
| `--include-unattributed` | Also list, as one group, the sessions whose repository goodall could not name. Antigravity's conversations are listed either way. |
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
  for a work block (`source-applications.md`). From each rollout file it can read
  under `sessions/` and `archived_sessions/` it reads each record's own
  top-level `timestamp` and `type`, and the `cwd` in the payload of the
  file's first `session_meta` record, which is the thread's own. Nothing
  else.
- Antigravity's folders: `~/.gemini/antigravity`, `~/.gemini/antigravity-cli`
  and `~/.gemini/antigravity-ide`, as goodall finds them for a work block
  (`source-applications.md`). From each conversation's whole transcript
  (`brain/<id>/.system_generated/logs/transcript_full.jsonl`) and its
  chunks (`chunks/transcript_full/*.jsonl` beside it) it reads each step's
  `created_at`, and nothing else. The chunks are read as one stream,
  joined in name order before they are split into lines, since a step can
  be cut across two of them; a last chunk that does not end in a newline
  was taken mid-write, and its tail is not a step. An application folder
  that is a symbolic link is not followed, and is named in a warning.
- Git, asked which repository each session's or thread's folder belongs to.
- Goodall's local settings, for the log directory alone, and the records
  in its `goodall-started-sessions/` folder, which name the agent sessions
  goodall started itself (below).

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
- **Transcript gone**: sessions the desktop app's files name that have no
  transcript anywhere in the projects folder, and whose time between
  `createdAt` and `lastActivityAt` touches the range. Claude Code can leave
  a session's folder behind with no transcript in it, holding only
  `tool-results/`; such a session counts as gone too. They are counted
  beside the repository's sessions, never among them. When the projects
  folder, or a folder in it, cannot be listed, no session is counted here,
  since any could be in that folder; the folder is named in a warning.
  Seen on one Mac on 2026-12-17: every desktop session file named a session
  that had run at least once, and the one whose transcript was gone was
  marked `transcriptUnavailable: true` by the desktop app. A session that
  never had a transcript was not seen, so whether the desktop app keeps a
  file for one is still not known. A session's folder left with no
  transcript, and not named by the desktop app, is counted nowhere.

Then the sessions whose repository goodall could not name: a count, or with
`--include-unattributed` one group with the same facts and no folder. A
session is unattributed when its folder is in no git repository, is gone and
inside no repository goodall knows, or could not be asked about, or when its
records name no folder.

Then the coverage line: the range asked against the range found, and that
Claude Code deletes transcripts by its own retention settings. It is about
Claude Code's sessions only.

When a listed session's transcript is in more than one of Claude Code's
project folders, a line after it says how many such sessions there are,
and that each is counted once (see "Rules a reader might not expect").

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
  threads with no record inside the range in a rollout file goodall read,
  and a compressed one (`.jsonl.zst`) it could not read that may hold one.
  Codex compresses a rollout file nothing has written to for seven days.
  Goodall reads a compressed file as it reads a plain one when the Python
  it runs on has `compression.zstd` (from 3.14), as it does when a work
  block ends (`goodall-fs9.44`). Otherwise, or when the file is cut short
  or damaged, it cannot read it, and the line says which. A compressed
  file last changed before the range began holds nothing from it, and is
  not counted. Only the range's start can rule a compressed file out, so
  with `--until` alone every such thread is counted. Goodall cannot
  read the folder such a thread worked in either, so it is counted once,
  in no repository and in no group, whatever `--repo` and `--exclude` say.

Then the Antigravity conversations, in one group: how many conversations
have a step inside the range, the first and last step inside it, and the
days with activity. Antigravity keeps no folder for a conversation, so
goodall cannot say which repository one worked in: `--repo`, `--exclude`
and `--include-unattributed` do not choose them, and every conversation in
the range is listed, whatever folders were given. The output says so.

## Sessions goodall started itself

Goodall starts Claude Code sessions of its own (ADR 0038), such as the
one that writes a work block summary. They sit in the projects folder
beside the person's, so the list leaves them out. Each such session has a
record in the log directory's `goodall-started-sessions/`, which names its
app family and id.

- To find the log directory, the command reads goodall's local settings.
  With none (goodall is not set up on this account), goodall has started
  no session, and nothing is left out.
- Local settings with something wrong in them, a log directory that is
  not there (a volume not mounted, say), or a records folder that cannot
  be listed are a warning, and a sentence in `problems`; nothing is left
  out then, and the list may hold goodall's own sessions. A single record
  that cannot be read, such as one a newer goodall wrote, is a warning
  too, and only its session may be listed. The command still exits 0.
- A session a record names is left out of every group and counted
  (`goodall_started_session_count`), unless one of its records inside the
  range names an interactive entrypoint (`cli` or `claude-desktop`).
  Goodall's own run is headless (`sdk-cli`), so such a record means a
  person resumed the session, and from then on its work is theirs. It is
  then listed whole, as the person's, as a work block's copying keeps a
  session a person resumed (though copying knows it by the work block's
  heartbeats, not by the entrypoint). Goodall's record holds no end time, so the session cannot be
  split at the moment the person took over. Two traps follow. A person who
  resumes it some other way (`claude -p --resume`, or an application whose
  entrypoint goodall does not know yet) leaves it goodall's, their work
  too. And only records inside the range count, so a range that ends
  before the person resumed leaves the session out, while a wider one
  lists it whole.
- A Codex thread a record names is left out the same way
  (`codex.goodall_started_thread_count`). A thread has no entrypoint, so a
  resumed one cannot be told apart, and is left out too. Goodall starts
  no Codex thread today.
- Only the sessions and threads that the folders asked for choose are
  counted.
- The inventory itself reads no settings: the command passes it the
  sessions to leave out (`find_history`'s `goodall_started`).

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
- Claude Code sometimes keeps one session's transcript under two project
  folders, both files named for the session. A session id is listed and
  counted once however many project folders hold it. Only the copies with a record inside the range are
  joined; a copy with none adds nothing. Its first and last record and
  its days with activity are of every copy. Its entrypoint, folder and
  repository are of the copy in the first project folder by path,
  compared folder by folder, the copy `goodall report`'s timeline counts
  an entry kept in both from. So the session goes in that copy's
  repository, or among the unattributed when that copy's folder has none,
  and `--repo` and `--exclude` match that copy's folder alone. When any
  listed session is kept in more than one project folder, a line after
  the coverage line says how many
  (`found.sessions_in_more_than_one_project_folder_count`).
- Only Claude Code's, Codex's and Antigravity's history is listed.
  Cowork and chat are not read.
- An Antigravity conversation is listed by its steps' times alone: nothing
  in a step says which folder it worked in, which application window it was
  in, or who sent it.
- A listed Codex thread that also has a compressed rollout file goodall
  cannot read is listed by the files it read alone, so its days with
  activity may be fewer than it had.
- A thread kept in two Codex folders (`$CODEX_HOME` and `~/.codex`) is
  read from the one where it was changed last, as for a work block. When
  that copy is compressed, the other is plain, and goodall cannot read a
  compressed file, it is counted among the threads goodall cannot read.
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
    "last_record_at": "2026-12-02T09:04:40.001000+00:00",
    "sessions_in_more_than_one_project_folder_count": 0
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
  "goodall_started_session_count": 0,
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
    "unreadable_thread_count": 1,
    "goodall_started_thread_count": 0
  },
  "antigravity": {
    "found": {
      "conversation_count": 1,
      "first_record_at": "2026-12-01T10:00:00+00:00",
      "last_record_at": "2026-12-01T10:05:00+00:00"
    },
    "active_days": ["2026-12-01"]
  },
  "problems": [],
  "failures": []
}
```

- Times are in UTC. `active_days` are days in this Mac's local time.
- `asked.since` and `asked.until` are as typed; `asked.repos` and
  `asked.excludes` are the folders as absolute, resolved paths.
- `found` is about the sessions listed: those in `repositories`, and those
  in `unattributed` when it was asked for. A session kept in more than one
  project folder is one session in every count;
  `sessions_in_more_than_one_project_folder_count` is how many of the
  listed sessions are (see "Rules a reader might not expect").
- `repositories` is in order of path. A repository with only sessions whose
  transcript is gone has `session_count` 0 and null times.
- `unattributed` is null unless `--include-unattributed` was given; then it
  has the keys of a repository except `repository`.
  `unattributed_session_count` is always the number of such sessions.
- `goodall_started_session_count` is the sessions left out as goodall's
  own (see "Sessions goodall started itself").
- `unmatched_folders` are the folders given to `--repo` or `--exclude` that
  covered no session and no Codex thread in the range.
- `codex` holds the Codex threads, apart from the sessions: `found`,
  `repositories` and `unattributed` as for sessions, with `thread_count` in
  place of the session counts. `unreadable_thread_count` is the threads
  found that goodall cannot read, and `goodall_started_thread_count` the
  threads left out as goodall's own.
- `antigravity` holds the Antigravity conversations with a step inside the
  range, whatever folders were asked for: `found` with
  `conversation_count` and the first and last step's times, and
  `active_days`. It has no repositories and no unattributed group.
- `problems` is a sentence for each file or folder that could not be read,
  and for local settings goodall could not use to find its own sessions.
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
anything. Each listed session carries its `transcript`, and in
`transcripts` the path of every copy with a record in the range, that
one first: read them all to read the whole session. The Codex threads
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
