# The metadata export

`goodall export metadata` writes a copy of a timeline that a person can
share: it holds no text they or their agents wrote. It applies ADR 0017's
release steps to the timeline (docs/attribution/timeline.md). The code is
`src/goodall/export/metadata_export.py`.

Rules version: **10** (`METADATA_EXPORT_RULES_VERSION`). Change this file
and the version in the same edit as the rules.

## What it reads

- **A preview**, when `--since <YYYY-MM-DD>`, `--until <YYYY-MM-DD>` or
  `--repo <folder>` is given. Goodall builds a preview timeline straight from Claude Code's
  projects folder (`$CLAUDE_CONFIG_DIR/projects`, or `~/.claude/projects`),
  read in place, in a temporary folder it deletes afterwards. With `--repo`
  (which may be given more than once) only the sessions that worked in
  those git repositories are read; without it, every session is. Only what
  happened from the start of the `--since` day, in this Mac's time zone,
  is kept. `--output <folder>` is required. New in rules version 2: a
  session goodall started itself (ADR 0038), such as a headless Claude
  Code asked to summarize a work block, is left out, because it is not the
  person's work. Goodall knows those sessions by their records in
  `goodall-started-sessions/` in this account's log directory, so an
  account with no log directory has none. When that folder exists but
  cannot be read, nothing is exported. Such a session is left out whole,
  even when a person went on working in it under the same id: its record
  does not say which part was theirs. A record
  counts only when the session's transcript bears it out, opening as
  goodall's own run does (headless, one prompt, tools off; see
  `docs/capture/claude-code-hooks.md`). A record could have been written by
  hand, and copying a work block trusts it no further, so a session whose
  transcript does not open that way is exported as the person's. What it
  cannot know: a person's own headless one-prompt run with tools off opens
  the same way, and is left out when a record names it.
  New in rules version 5: the Codex threads on this Mac are read too, in
  place from Codex's own folders (`$CODEX_HOME` and `~/.codex`), chosen as
  `goodall backfill` and `goodall report` choose them: a thread with a
  record since the start of the `--since` day and, with `--repo`, whose
  own folder is in a repository given or inside a folder given. Each is in
  no project (rule 3). A Codex subagent's replay of its parent's history
  is left out, because the parent's rollout file holds it already. Goodall
  never starts a Codex thread, so none is left out as goodall's own.
  New in rules version 6 (Beads `goodall-r6f9`): a preview also reads
  every Antigravity conversation in `~/.gemini`, in place, whatever
  `--repo` says. Antigravity keeps no folder for a conversation, so no
  repository can choose one; the README says so. Its steps since the
  `--since` day are entries with source `antigravity`, kind `entry`, no
  actor and a source application from the folder that keeps it
  (`docs/attribution/timeline.md`, Antigravity rules). Nothing a step holds
  is read beyond its time and type.
  New in rules version 7 (Beads `goodall-ssh5`): `--until <YYYY-MM-DD>`
  ends the preview at the end of that day, in this Mac's time zone, as
  `goodall report --until` does, so `--since` and `--until` the same day
  export that day alone. An entry is kept when any part of it is between
  the start of the `--since` day and the end of the `--until` day, and a
  Codex thread is read when it has a record in that range. A `--since`
  later than the `--until` exports nothing and is a usage error (exit 2).
  Without `--until` the preview runs to the moment it is built, as before.
- **This eval's timeline** otherwise, built again first when it is missing
  or was built by other rules. The default folder is `exports/metadata` in
  the log directory; inside the log directory an export may go only in
  `exports/`. New in rules version 3: the timeline's entry for a session
  goodall started itself (source `goodall`, kind `goodall_started_session`;
  `docs/attribution/timeline.md`, record repo rule 3) is left out. ADR 0038
  keeps such a session out of every export, and the entry would still say
  when goodall fed a model part of the record. The session's own entries
  are not in the timeline at all.
  An agent briefing's entry (kind `agent_briefing`, record repo rule 4) is
  kept like a note's: when, its kind, its actor and the work block it was
  written in. Which work blocks and mistakes it quoted are pointers, so
  they are dropped with the rest, and its text and the path it was written
  to are never in the timeline. The briefing's record itself is not read:
  it quotes marked mistakes word for word, which ADR 0039 keeps out of
  every export, and `written_to` may hold the Mac account's name.
  `tests/export/test_export_metadata.py` fails if its text, its path or
  any id it names reaches the export.

Telemetry's account details are never exported. Claude Code puts the
person's email address (`user.email`), account id (`user.account_uuid`)
and organization id (`organization.id`) on every telemetry record. The
timeline does not read telemetry today, and whatever later carries it into
the timeline or an export drops those attributes at that point.
`test_telemetrys_account_details_appear_nowhere_in_an_eval_export` in
`tests/export/test_export_metadata.py` fails if any of them reaches the
export.

An export is never written inside Claude Code's own folder
(`$CLAUDE_CONFIG_DIR`, or `~/.claude`), in either mode, and, when this
account has an eval, never in its log directory outside `exports/`. A
destination that already holds files is refused unless an earlier
`goodall export metadata` made it, which goodall knows by the
`goodall-export.json` file it leaves there with `built_by` set to
`goodall export metadata` (a Scout export's folder has the same file, and
is refused). That folder is replaced whole: the earlier export is moved
aside, the new one moved in, and only then is the earlier one deleted.

A `--repo` folder may be the repository's main checkout, a worktree of it,
or a folder inside it: each is asked of git, and stands for the repository
git names.

When some records cannot be read, the export holds everything else, and
the command says how many problems it met, never which files: their names
hold project folder names and session ids. `goodall timeline --rebuild`
shows them, for an eval.

## What it writes

- `timeline.json`: facts about the export (`format`, `made_by`, `made_at`,
  `made_from`, `goodall_version`, `rule_versions`, and `window`, or
  `highlights` and `highlighted_entries`, when the incident file marks
  the context the person chose),
  then `evidence` (the evidence header's parts),
  `work_blocks`, `projects`, `sessions` and `entries`.
- `README.md`: the evidence header first (`evidence-header.md`), then what
  is in the export, what is not, what it can still reveal, and every rule
  version.
- `goodall-export.json`: what made the folder, so a later export may
  replace it.

## The context window

From rules version 10 (goodall-5cxp), a window marks and cuts nothing.
The export holds the whole range chosen: every entry from every
application in the days and folders given, as it did before version 8.
The owner asked for this on 2026-12-13, after an export of one day held
10 of the day's 132 steps: the highlights and their context were taken
for the whole export. `timeline.json` still gives `window`, or
`highlights` as a list of `{"number", "window"}` in the highlights'
order (a highlight with no window has `"window": null`), and, with
highlights, `highlighted_entries`: how many of its entries the
highlights cover. A highlight of one step covers that entry; a range
covers every entry, from every application, from its first step's time
to its last's. Each entry is counted once. `--json` gives the same count
as `counts.highlighted_entries` (0 with no highlights), and the summary
in Terminal says it beside the count of all steps. Nothing warns of a
window any more, and the evidence header no longer counts what was
"left out" outside it. The context will matter again for the middle
format, which is to redact the records of the highlighted steps only.

What versions 8 and 9 did, for an export made by them:

New in rules version 8 (goodall-fxs6): when the incident file given with
`--incident` has a `[window]` (`evidence-header.md`), the export holds only
the entries that started inside it, from every application, both ends
kept, compared by the second. The window is applied after the timeline is
read and before anything is numbered, so `session-1` is the first session
with an entry inside the window, and nothing in the export says what was
outside but a count in the evidence header. `timeline.json` gives the
window as `window`, with `started_at` and `ended_at` cut to the minute in
UTC, or `null` for a side left open. A window that holds nothing stops the
export. Without a `[window]`, the export is what it was in version 7.

New in rules version 9 (goodall-q55e): an incident file of version 3 gives
several numbered highlights, each with a window of its own
(`evidence-header.md`). The export holds the entries that started inside
any of those windows, and `timeline.json` gives `highlights` in place of
`window`: a list of `{"number", "window"}`, in the highlights' order, each
window as above. When a highlight gives no window it shares the whole
range, so the export is not cut at all and gives no `highlights`; it
warns when other highlights did give a window.
The README's "In this evidence" then says what happened outside "the
windows shared" was left out, when there are two or more.

## The person's own words

New in rules version 4: with `--incident <file>`, the export holds the
words the person wrote in their incident file (what is claimed, the
environment, what was lost), after redaction policy version 0, in the
evidence header (`evidence-header.md`). They are the one text in the
export, the README and the summary say so, and they are there only
because the person gave the file. Without `--incident` the export holds no
text anyone wrote, as before. The incident file's marked moment is used
to find an entry and is not itself exported: only the entry's time, kind,
tool, actor, application and the export's own session and project names
are.

## The rules

1. **Pointers are dropped.** No entry keeps its raw record's path, its line
   or its content block.
2. **Ids mean something only inside the export.** Work blocks are
   `work-block-1`, `work-block-2`, ... in the order they started. Sessions
   are `session-1`, ... and repositories `project-1`, ... in the order of
   their first entry. A session is a Claude session's transcript together
   with its subagents' transcripts, a Codex rollout file, or (from version
   4) an Antigravity conversation, its whole transcript and its chunks
   together; ActivityWatch's
   events and notes belong to no session. A subagent's transcript is
   anywhere under `<session id>/subagents/`, at any depth. An entry belongs
   to the work block it started in, if any.
3. **A project is a git repository.** A session's repository is found by
   the rules in `src/goodall/capture/session_repositories.py`: git is asked
   about the folder the session worked in, and a folder since removed is
   placed only by its path inside a repository already known. A session in
   a folder that is in no repository, one goodall cannot place, every
   Codex session and every Antigravity conversation are in no project
   (`null`).
4. **Times are cut to the minute, in UTC** (`2026-11-16T09:35Z`), for
   entries and work blocks alike. A duration is rounded to the second.
5. **An entry keeps only these**: `started_at`, `duration_seconds`,
   `actor`, `kind`, `category`, `tool`, `application`, `outcome`,
   `in_subagent`, `source`, `source_application`, and its `session`,
   `project` and `work_block`. A work block keeps `started_at`, `ended_at`
   and `end_state`.
6. **Every value is checked again before anything is written.** Each
   listed column must hold a value from its list in
   `src/goodall/attribution/timeline_entries.py`, each id must be one the
   export gave, and `end_state` must be on its list. One value off its list
   refuses the whole export, and the failure names the column, never the
   value.

## What it cannot promise

- It is not a promise that nobody can tell who made it. The times and
  lengths of activity remain, and they show when and how long someone was
  at work, and with which tools and applications. Someone who knows other
  facts about a person may recognize them from those patterns. The README
  says so, and never calls the export "anonymous".
- A tool or an application goodall does not list appears as `other_tool`
  or `other_application`, and every MCP tool as `mcp_tool`, so the export
  cannot say which one it was.
- A session placed in the wrong repository is possible only for a folder
  that no longer exists and was a repository of its own inside another
  (see the traps in `session_repositories.py`).
