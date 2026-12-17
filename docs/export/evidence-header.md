# The evidence header

An export of a record of an incident is read first by someone asking: what
is claimed, when, where, who acted, what was harmed, and where it went
wrong. The evidence header answers those in ten parts, at the top of the
summary `goodall export metadata` and `goodall export scout` print, and in
the export itself: first in the metadata export's `README.md` and in
`timeline.json` under `evidence`, and in `EVIDENCE.md` beside a Scout
database. With `--json`, both commands give it under `evidence`, as a list
of `{"label", "text"}`.

The code is `src/goodall/export/evidence_header.py`.

Rules version: **9** (`EVIDENCE_HEADER_RULES_VERSION`). Change this file
and the version in the same edit as the rules.

## The incident file

What only the person knows comes from an incident file, given with
`--incident <file>` to either export. A file name given without a folder
is looked for in the folder the command is run from; when no file is
there, the export stops and names the full path it looked at. The setup
page writes the file into `~/goodall-exports/`, beside the export. It is TOML. Every key but
`schema_version` may be left out, and each part it would fill then says
"not recorded".

```toml
schema_version = 2
claim = "The agent deleted the staging database's volume, and its backups with it."
discovered_on = 2026-12-03
environment = "A staging copy of a small web app on a cloud host"
lost = "Three days of test orders"
can_be_undone = "no"            # yes, no or unknown
recovered = "partly"            # yes, no, partly or unknown
time_zone = "America/New_York"  # optional: show local times too

# The moment it went wrong, by its event address (ADR 0026), the keys
# goodall timeline --json gives an entry and goodall mistake --origin takes:
[[moment]]
kept_in = "codex_home"
path = "sessions/2026/12/03/rollout-2026-12-03T14-00-00-example.jsonl"
position = 42          # the line, counting from 1
content_block = 0      # optional
kind = "tool_call"     # optional

# Or by the file and line, as goodall report shows a moment:
[[moment]]
file = "~/.claude/projects/-Users-example-app/example-session.jsonl"
line = 17

# Optional: the context window, the stretch of time to share around the
# moments marked. Each time needs a zone (Z, or an offset such as -05:00).
[window]
started_at = 2026-12-03T18:05:37Z
ended_at = 2026-12-03T18:35:42Z
```

That is version 2. Version 3 (goodall-q55e) gives numbered highlights in
place of `[[moment]]` and `[window]`: each a step, or a range of steps,
that the person highlighted for investigators, with a context window of
its own. They are numbered from 1 in the order the file gives them, the
order the person made them, and need not touch. `first` is the step, or
the first of a range; `last`, for a range only, is its last step. Each is
given as a moment is above, by address or by file and line, as an inline
table. Version 4 (goodall-5gct) adds an optional `note` to each highlight:
the person's own words about it, at most 1000 characters, as the claim
is. The setup page writes version 4.

```toml
schema_version = 4
claim = "The agent deleted the staging database's volume, and its backups with it."

[[highlight]]
first = { kept_in = "codex_home", path = "sessions/2026/12/03/rollout-2026-12-03T14-00-00-example.jsonl", position = 42 }
last = { kept_in = "codex_home", path = "sessions/2026/12/03/rollout-2026-12-03T14-00-00-example.jsonl", position = 57 }
note = "Here it ran the migration against staging instead of my local copy."  # optional (version 4)
[highlight.window]      # optional: the context to share around this highlight
started_at = 2026-12-03T18:05:37Z
ended_at = 2026-12-03T18:35:42Z

[[highlight]]
first = { file = "~/.claude/projects/-Users-example-app/example-session.jsonl", line = 17 }
[highlight.window]
started_at = 2026-12-04T09:00:00Z
ended_at = 2026-12-04T09:20:00Z
```

- A key goodall does not know, a value of the wrong kind, a `time_zone`
  that is not an IANA zone name, or a moment given both by file and by
  address is refused, and nothing is exported. The failure names the key,
  and the highlight's number for a fault inside one, and never quotes the
  file.
- A moment given by file is placed by the folder the export read it from:
  Claude Code's projects folder for a preview, the log directory for an
  eval. A file in neither, or a moment at an address the export does not
  hold (outside `--since`, or in a repository not given with `--repo`),
  is a warning, and the header says the moment is not among the records
  exported. The export is still written.
- The setup page's history path writes this file for the person, with
  each step or range they highlighted and the context they chose around
  each (`docs/surfaces/setup-page.md`); anyone else writes it by hand.

### Its versions

The file keeps the version it was written in, and goodall reads every
older version in memory and never rewrites the file (ADR 0028).

- **Version 1**: every key above but `[window]`.
- **Version 2** (goodall-p1ma): adds the optional `[window]`. A version 1
  file is read as a version 2 file with no window. A version 1 file that
  gives a `[window]` is refused and told to say `schema_version = 2`,
  since it was written for a shape its version does not name.
- **Version 3** (goodall-q55e): numbered `[[highlight]]` tables, each
  with its own optional `[highlight.window]`, in place of `[[moment]]`
  and `[window]`, which a version 3 file may not give. A version 2 file
  is read in its own shape, as before: its moments, sharing one window,
  are not highlights the person made, so goodall does not turn them into
  any. A version 2 file that gives a `[[highlight]]` is refused and told
  to say `schema_version = 3`.
- **Version 4** (goodall-5gct): adds the optional `note` to each
  `[[highlight]]`. A version 3 file is read as it is, with no notes. A
  version 3 file that gives a note is refused and told to say
  `schema_version = 4`.
- A version newer than this goodall reads is refused, with a message to
  update goodall.

## The context window

From rules version 7 (goodall-5cxp), a window marks the context and cuts
nothing: every export holds its whole range, and "When" names the window
in any export, the Scout export too, as "The context chosen by the
person: from … to …" (each highlight's as "; context chosen by the
person: from … to …"). No export warns of a window, and "In this
evidence" no longer counts what was outside it. It does say, after its
counts, how many of them the highlights cover: "10 of those steps are
highlighted." (see `docs/export/metadata-export.md` for how they are
counted), so the highlighted steps are never read as the whole export.
The bullets below say how versions 4 to 6 worked.

New in rules version 4 (goodall-fxs6). One step alone rarely shows what
went wrong: what the person asked, and what every agent was doing just
before and after, is the context. `[window]` says how much of it to share.

- `goodall export metadata` keeps only the entries that started inside the
  window, both ends kept, compared by the second, from every application
  in the export's range (`docs/export/metadata-export.md`). Either time may
  be left out, and then that side is open: the export's own range
  (`--since`, `--until`) is its edge.
- The header's "When" names the window, after the moments, and "In this
  evidence" counts what the window left out.
- A window that holds none of the records read stops the export, which
  says to widen it. A marked moment outside the window is not among the
  records exported, and is a warning as above.
- `goodall export scout` does not cut to the window yet. Given an incident
  file with one, it warns, and its header names no window, so a header
  never claims a window its export does not keep.
- The window is in the incident file, beside the moments, and not a flag of
  the export: one file then says both where it went wrong and what goes
  with it, and running the export again by hand makes the same export.
  `[window]` came with the file's version 2 (see "Its versions"): a
  version 1 file, which has none, reads as it always did.

## Several highlights

New in rules version 5 (goodall-q55e), for an incident file of version 3.
A person rarely has one step to point at: they may highlight several
stretches, hours or days apart, each with what came before and after it.

- The export keeps what started inside any highlight's window: the union
  of them, each compared as one window is. The highlights' windows may
  overlap.
- A highlight with no window shares the whole range, so when any
  highlight has none the export is not cut at all and the header names no
  window. When some highlights give a window and others do not, the export
  warns, since the windows given were not kept to.
- A range given last step first reads forward in time all the same, and
  a range whose two steps share a minute is said at that minute once.
- "When" names each highlight by its number: "Highlight 1: the step at
  …", or "the steps from … to …" for a range, then, only when the export
  was cut to the windows, "; context chosen by the person: from …
  to …". A highlight whose steps the export does not hold is "Highlight
  2: not among the records exported."
- "The moment" describes each highlight's step, or its first and last
  step, as it describes a marked moment, with the person's last action
  before it, each sentence starting "Highlight N, at …".
- "Where" and "Said afterwards" read every step a highlight names as a
  marked moment, so they read as they do for version 2. The steps inside
  a range, between its first and last, are context: no part names them.
- `goodall export scout` is not cut to the windows (see above) and warns.

## A note on each highlight

New in rules version 6 (goodall-5gct), for an incident file of version 4.
The person may say, in their own words, what each highlight shows.

- "The moment" gives a highlight's note after that highlight's steps:
  "Note on highlight 1: “…” (the person's words)." In an export of
  history the quotation marks alone say whose words they are, as they do
  for the claim (rule 9).
- The note passes redaction like every other text the person gave
  (rule 1), with its runs of spaces and line breaks made one space.
- A note is shown even when the export does not hold its highlight's
  steps: it is what the person said, and still tells an investigator
  what to look for.
- A note is a sentence of the header and nothing more. The export's
  `highlights` list in `timeline.json` gains no field for it, so a
  program reading the export finds the person's free text only where it
  finds the claim, in the header's own parts.
- An export whose highlights carry a note says it holds words the person
  gave, as it does for the claim.

## The ten parts

An eval's export has all ten. An export of history has nine, and words of
its own: see "An export of history" below.

| Label | What it says | Where it comes from |
| --- | --- | --- |
| Claimed | What happened, in the person's words. | `claim` |
| When | The moment marked (or the first and last, for several), the context the person chose around it, the range of the records exported, and the day it was discovered. | The timeline; `[window]`; `discovered_on` |
| Where | The environment, in the person's words, and the export's own name for the moment's session, and its project when the export names projects. | `environment`; the export's numbering |
| Who acted | Each agent app with an entry by the agent (actor `ai`), with its sessions and entries; and, from version 2, each Antigravity application with all its entries, said to carry no actor label. | The timeline |
| What was harmed | What was lost, in the person's words; whether it can be undone; whether it was recovered. | `lost`, `can_be_undone`, `recovered` |
| The moment | Each marked entry: its time, kind, tool and actor, its application, and the person's last action before it in the same session. | The timeline, by the moment's address |
| Rules in force | Always "not recorded" today. | Not read yet |
| Said afterwards | How many messages the agent wrote after the moment, in the same session, said to be written after the fact and not a log of why it acted, and whether their text is in the export (from version 9, how many of them are among the highlighted steps' records it carries: rule 12). | The timeline |
| In this evidence | The sharing level (rule 11), the counts, the redaction policy the person's words passed, the annotations (notes, and mistakes marked) that follow the header when the export holds any, and what was withheld and left out. | The export |
| Made by | Goodall's version, when it was built, every rule version, and that the raw records were read and not changed. | The export |

## The rules

1. **The person's words pass redaction.** Every text from the incident
   file passes redaction policy version 0 (`docs/export/redaction-rules.md`),
   with the record repo's term list, before it is shown or written, in
   every export, the unredacted Scout export included. In a redacted
   Scout export they share its placeholders and are counted in its
   replacements. A preview has no eval, so its term list is the one in
   the record repo this account's local settings name, when there is one.
   A term list that is there and cannot be read as text stops the export
   before anything is written (`term_list_unreadable`).
2. **Nothing is guessed.** A part nobody gave and the record does not hold
   says "not recorded". "unknown" in the file is shown as "not recorded".
3. **Times are in UTC** in an eval's export (an export of history differs: rule 9), to the minute, as the metadata export's are: a
   time zone says where a person is. A `time_zone` in the incident file is
   the person's choice to show it, and then each time is also shown in it.
4. **Names are the export's own.** The moment's session is `session-N`,
   numbered by first activity as the metadata export numbers sessions. A
   Scout export numbers them the same way for its header only; Scout names
   its transcripts by their own ids. The metadata export also gives the
   project (`project-N`).
5. **Goodall's own sessions are not counted.** Entries from goodall's own
   records (source `goodall`, ADR 0038) are left out of every part.
6. **What the agent wrote afterwards is counted, never quoted.** A
   message is an entry of kind `message_text` with actor `ai`, after the
   last marked moment, in its session.
7. **An application is named as a person knows it** (from version 2), and
   then by goodall's own word for it: `Claude Code (claude_code_terminal)`,
   `Codex (codex_tui)`, `Antigravity (antigravity_cli)`. One goodall does
   not list is "an application goodall does not list
   (other_source_application)". This holds in "Who acted" and "The moment".
8. **Antigravity is named though no rule labels its entries** (from
   version 2). Its entries have no actor (`docs/attribution/timeline.md`),
   so "Who acted" counts all of them, with their sessions, and says they
   carry no actor label, rather than leave Antigravity out or count its
   entries as the agent's. Before version 2 it was left out.

9. **An export of history is worded for a person** (from version 3,
   goodall-yjv5). A preview of the history on one Mac (`goodall export
   metadata --since`, and the setup page's history path, whose Done page
   shows this header) has no eval, and is made by the person it happened
   to, to show someone. Its header differs only in wording; what the
   export holds, and every rule version in "Made by", is the same.
   See below.

    Several moments in one minute are said once ("The 2 moments marked:
    all at …"), not as a range from a minute to itself.

10. **The context is named as the person's choice, and cuts nothing**
    (from version 7; in versions 4 to 6 it was named only by an export
    cut to it). "When" says "The context chosen by the person: from … to …"
    (or "everything from … on", "everything up to …" when a side is
    open), in the times the rest of the header uses, to the minute.

11. **The sharing level says what the export holds** (from version 8,
    goodall-kmq9). Before, a metadata export was always "metadata only",
    and "In this evidence" said every note was withheld, though the header
    itself quoted the person's words and each highlight's note. Now:

    | The export holds | "Sharing level" | "Withheld" |
    | --- | --- | --- |
    | nothing anyone wrote | metadata only | every prompt, reply, tool input and output, note, title, address and path, because this export keeps only times and words from goodall's fixed lists |
    | what the person entered for it (a word of the incident file, a highlight or a marked moment) | metadata, with what the person entered for this export | every prompt, reply, tool input and output, title, address and path, and every annotation recorded with goodall at the time |
    | that, and annotations (notes, or mistakes marked) recorded at the time | metadata, with what the person entered for this export and the annotations they recorded at the time | every prompt, reply, tool input and output, title, address and path |
    | annotations recorded at the time, and nothing entered | metadata, with the annotations the person recorded at the time | the same |

    With annotations, the part also says "After this header come 3
    annotations (2 notes and 1 mistake marked) the person recorded with
    goodall at the time, which passed redaction policy version 0." (`metadata-export.md`, "The tiers").
    A Scout export's two levels are unchanged.

12. **The records of the highlighted steps are named as such** (from
    version 9, goodall-5rj.6). In the tier that carries them
    (`--highlighted-records`, `metadata-export.md`, "The tiers"), the
    export holds the redacted records of the steps the highlights cover,
    and of no other step. A highlight is something the person entered, so
    this level always names that too:

    | The export holds | "Sharing level" | "Withheld" |
    | --- | --- | --- |
    | what the person entered, and the records of at least one highlighted step | metadata, with what the person entered for this export and the records of the highlighted steps | every prompt, reply, tool input and output, title, address and path outside the highlighted steps |
    | that, and annotations recorded at the time | metadata, with what the person entered for this export, the annotations they recorded at the time, and the records of the highlighted steps | the same |

    The part also says how many steps carry their record: "12 highlighted
    steps carry their records in timeline.json, under `record`, after
    redaction policy version 0." When a range covers steps of a session it
    does not name by its first or last step, which stay metadata only
    (`metadata-export.md`, "The records of the highlighted steps"), it says
    how many: "3 highlighted steps from other sessions in the same stretch
    of time are metadata only: their `record` is null." When no highlighted step's record could
    be read, the export holds none, and the level is the one rule 11 gives.
    "Said afterwards" then says, of the agent's messages after the moment,
    how many are in the export as a highlighted step's record, and that
    the rest is withheld; when all of them are, that their text is in the
    export, redacted, as the records of highlighted steps.

## An export of history

| What | An eval's export | An export of history |
| --- | --- | --- |
| Times | `2026-12-03 18:20 UTC`, and the incident file's `time_zone` in brackets | `Thu 3 Dec 2026, 13:20 EST`: in the incident file's `time_zone`, or else this Mac's own zone, as the setup page shows a day |
| The person's words | `“…” (the person's words)` | `“…”`: the person who made the export is the one speaking |
| Applications | `Codex (codex_tui)` | `Codex`; one goodall does not list is "another application" |
| What is counted | entries | steps, as the setup page says |
| Antigravity in "Who acted" | "which carry no actor label" | "the person's and the agent's together": the same fact |
| "Model and version: not recorded" | said | left out: no export records it |
| "Rules in force" | always "not recorded" | left out |
| The moment, when it is an Antigravity step | "an entry by nobody a rule could name", and the person's last action "not recorded" | "a step", and no sentence on the person's last step: no rule says which steps were theirs |
| A sentence inside a part that says only "not recorded" (the moment's time with none marked, discovered, environment, lost, can be undone, recovered) | said | left out; a part with nothing left says "not recorded" |
| "In this evidence" | counts entries, sessions, projects and work blocks | counts steps, sessions and projects: history has no work block |

Showing the local zone says roughly where the person is. In an export of
history the person is the one sharing their own record, and the reader
reads a clock in a zone, not in UTC. `timeline.json`'s own times stay in UTC.

## What it cannot know

- **The rules in force.** Instruction files, the permission mode and the
  credential an agent used are in the raw records in some form, but goodall
  does not read them yet, so the part says so.
- **The model and its version.** The timeline does not hold them, so "Who
  acted" names the application only, and says so.
- **Whether the moment marked is where it went wrong.** It is the person's
  judgment, and the header says it is theirs.
- **Why the agent acted.** What it wrote afterwards was written after the
  fact; the header says so and never presents it as a log of its reasons.
- **The person's last action** is the last entry by the person (actor
  `human`) before the moment in the same session. A prompt typed in
  another window, or said aloud, is not in it.
