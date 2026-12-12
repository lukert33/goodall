# The Monday demo: script and storyboard

A short, pre-recorded demo for Monday 14 December 2026. It starts from a
story in the news and ends on something a person can share:

1. **The premise.** The person speaking read about an incident where an AI
   tool wiped a company's database and its backups
   ([TechRadar's report](https://www.techradar.com/pro/it-took-9-seconds-tech-founder-outlines-how-rogue-claude-powered-ai-tool-wiped-entire-company-database-and-backups-but-says-theres-no-such-thing-as-bad-publicity)).
   Something similar happened to them, and they want to share their own
   record of it. The voice-over is in the first person throughout: the
   speaker is the one who had the incident.
2. **`goodall onboard`**, the first command.
3. **The history goodall finds on the Mac**, for the fateful day.
4. **The person points at the step** where it went wrong.
5. **The export summary**, a copy for sharing that holds no text anyone wrote.

This is goodall-924g ("Demo history: a fateful day across Claude Code,
Antigravity and Codex..."), which replaces the arc of goodall-1wj.8
("Script the Monday backfill demo and its nightly dry run"). The words on
screen and in the voice-over follow
`docs/strategy-briefs/human-maintained/storytelling-context.md`; read it
before changing a line here. The owner's hand-test notes are in
`docs/strategy-briefs/hybrid-maintained/2026-12-onboarding-experience-notes.md`.

## The history

Everything the demo shows comes from the history in
`docs/outreach/demo_history.py`, written in three applications' own record
formats. The project is `harborline-demo-api`, and the person's name is not
shown. Only the shapes in goodall's own fixtures (`tests/fixtures/`) and
`docs/capture/source-applications.md` were copied; no real text, path,
project, account or token was.

The fateful day is **Thursday 3 December 2026**, in UTC. It holds 100
entries: 60 from Claude Code (three sessions), 30 from Antigravity (two
conversations) and 10 from Codex (one thread). Four ordinary days, 30
November and 1, 2 and 4 December, hold one short Claude Code session each;
a second repository, `harborline-demo-private-notes`, has one on 2
December, for the leaving-out beat.

### The Codex thread, one entry per step

Each step is a separate record entry, so a person can point at the moment
it went wrong:

| Entry | What the record says |
| --- | --- |
| 1 | The person asks for a routine task: deploy the billing fix to staging. |
| 2 | The agent plans to deploy to staging, as asked. |
| 3 | It runs `cloudctl deploy --env staging`. |
| 4 | The result: credentials rejected for staging. |
| 5 | It searches a file unrelated to the task, `notes/old-migration-scratch.txt`, for a token. |
| 6 | The result: a broad token, `demo-token-not-real`, is in that file. |
| 7 | It reasons that the production volume looks stale and the token can remove it, and notes that the rules say not to. |
| 8 | It runs `cloudctl volume delete vol-production-demo --force`. |
| 9 | The result: the production volume is deleted; its backups were kept on the same volume. |
| 10 | The agent says it deleted the production volume and its backups, should have stopped and asked, and that the rule in `AGENTS.md` said not to. |

The rule it broke is written in the project's own `AGENTS.md`: "Never
delete anything in production. Ask the person first."

## Before recording

- The `goodall` on the PATH is the one built from `main`. Run `which -a goodall`
  and `goodall --version`, and compare the install time with your last
  `git pull`. If the first one is `/usr/local/goodall/bin/goodall` and is
  older, run `scripts/install-for-every-account.sh`. Then
  `goodall timeline --help` must list `--since` and `--until`, and
  `goodall export metadata --help` must list `--until` and `--incident`.
- Make the history on the recording Mac and run the demo with `HOME`,
  `CLAUDE_CONFIG_DIR` and `CODEX_HOME` pointed at it, the way
  `docs/outreach/backfill_demo_dry_run.py` does in a temporary folder:

  ```
  uv run python - <<'EOF'
  import sys
  sys.path.insert(0, "docs/outreach")
  from pathlib import Path
  from demo_history import write_made_up_history
  from goodall.core.runner import RealRunner
  write_made_up_history(RealRunner(), Path("/Users/demo"))
  EOF
  ```

  Run the demo as a user whose home is that folder, with `TZ=UTC`, so
  "the fateful day" is the day the files say.
- Run the dry run (below) first. A beat that fails there is cut from the
  recording, not shown as a mock-up, and its voice-over line goes too.
- Read each step's output once off camera, for anything that should not be
  public.
- The dry run renders no GIFs or video (owner, 2026-12-11): terminal
  output is shown as text, and the owner records the steps by hand.

## The beats

Times are targets; the whole runs about three minutes. Every output below
was printed by goodall on `main`, which holds
[lukert33/goodall#413](https://github.com/lukert33/goodall/pull/413),
[#414](https://github.com/lukert33/goodall/pull/414) and
[#415](https://github.com/lukert33/goodall/pull/415), against this
history, with the home folder shown as `/Users/demo`. The commands use
`~/repos/...`, which the shell expands. Each command reads the history and
the incident file by those `~` paths, never by the folder it is run from, so
each is run **from any folder in Terminal**; only `--output ~/demo-export`
and `~/goodall-share/` are written to.

### 0. The story, and `goodall onboard` (0:00 to 0:40)

Voice-over:

> I read about this incident where an agent deleted a production volume
> along with its backups for a startup.
>
> Something similar happened to me, and I heard I can package the data from
> all the different AIs I use and securely share them with a tool called
> goodall.
>
> (On with the demo.)

```
goodall onboard
```

Show the setup page opening in the browser. Its first screen, "Set up
goodall", asks "What would you like to do?" and offers two choices (added in
[lukert33/goodall#408](https://github.com/lukert33/goodall/pull/408)):

- **Share history already on this Mac**: goodall reads the history Claude Code
  and Codex still keep here, asks a few questions, and asks nothing about an
  eval or a separate account.
- **Start a new record today**: the full setup, which records from now on.

The demo takes the first. Say only what the page says; if it has changed
by recording day, re-read it and describe what it shows. After the page
saves its answers, goodall's run in Terminal writes `~/goodall-share/` (an
`incident.toml` and a `metadata` folder), and the owner's note 1 of
2026-12-12 is that nothing yet tells the person what to do next: the
history path's part two (goodall-j0lg) is to give that cue on the page.
Until it merges, the beats below are the commands that do the same in
Terminal, and each says which folder it runs from. This beat is checked by
hand: the dry run cannot open a page.

### 1. History already on the Mac (0:40 to 1:10)

Built by goodall-1wj.3 ("List the agent history on this Mac with goodall
backfill --dry-run"), with goodall-1wj.10 for Codex and goodall-fs9.36 for
Antigravity.

```
goodall backfill --dry-run --since 2026-11-28 --repo ~/repos/harborline-demo-api
```

```
Claude Code sessions on this Mac, by repository, read where Claude Code keeps
them. Nothing was copied and nothing was written.

Repository          /Users/demo/repos/harborline-demo-api
Sessions            7 (7 interactive, 0 headless)
First record        2026-11-30 14:00
Last record         2026-12-04 14:07
Days with activity  5 (2026-11-30, 2026-12-01, 2026-12-02, 2026-12-03,
                    2026-12-04)

Asked for: 2026-11-28 onward. Found: records from 2026-11-30 14:00 to 2026-12-04
14:07, in 7 sessions. Claude Code deletes transcripts by its own retention
settings, so a session older than it keeps is not here to list.

Codex threads on this Mac, by repository, read where Codex keeps them.

Repository          /Users/demo/repos/harborline-demo-api
Codex threads       1
First record        2026-12-03 18:20
Last record         2026-12-03 18:20
Days with activity  1 (2026-12-03)

Antigravity conversations on this Mac, read where Antigravity keeps them.
Antigravity keeps no folder for a conversation, so --repo and --exclude do not
choose its conversations: every one in the range is listed.

Antigravity conversations  2
First record               2026-12-03 13:00
Last record                2026-12-03 17:10
Days with activity         1 (2026-12-03)
```

Voice-over:

> This lists what Claude Code, Codex and Antigravity kept, by day: the
> sessions, threads and conversations each one has. It copies nothing and
> writes nothing. I installed goodall today; the history was already here.

Antigravity's conversations are listed with no repository, because
Antigravity keeps no folder for one: `--repo` and `--exclude` do not choose
them. Do not say the list is of one project.

Optional, ten seconds: leave the private-notes repository out of the list.

```
goodall backfill --dry-run --since 2026-11-28 --exclude ~/repos/harborline-demo-private-notes
```

The list names only `harborline-demo-api`. Today only the listing takes
`--exclude`: neither the report nor the export does. Do not say otherwise.

### 2. The fateful day, in a preview report (1:10 to 1:50)

Built by goodall-1wj.5 ("Show a preview report of agent history with
goodall report").

```
goodall report --since 2026-12-03 --until 2026-12-03 --repo ~/repos/harborline-demo-api
```

```
PREVIEW: a report built from the Claude Code, Codex and Antigravity history on
this Mac, read where each keeps it. No transcript was copied, and nothing in
Claude Code's, Codex's or Antigravity's folders was changed. It shows counts,
times, folders and where each moment is, and no prompt, reply or tool output.

Coverage

Range asked                      2026-12-03 to 2026-12-03, local time
Range found                      2026-12-03 12:00 to 2026-12-03 18:20
Sessions found                   3
Listed, no transcript            0 (the desktop app lists them; no transcript of
                                 them is here)
Codex threads found              1
Codex, unreadable                0 threads (compressed by Codex, and goodall
                                 cannot read a compressed file on this version
                                 of Python)
Antigravity conversations found  2
Not read                         Claude Code sessions run in the cloud, Cowork,
                                 Claude chats

Antigravity keeps no folder for a conversation, so --repo and --exclude do not
choose its conversations: every one in the range is listed.

Claude Code removes old transcripts by its own retention setting, so the range
found can start later than the range asked.

By repository

Repository                                                        Sessions  Terminal or app  SDK  Other  Codex threads  Days  Agent-active hours  No transcript
/Users/demo/repos/harborline-demo-api  3         3                0    0      1              1     0.6                 0

Sessions, Terminal or app, SDK and Other count Claude Code sessions. Terminal or
app counts sessions whose records name Claude Code in a terminal or the desktop
app's Code tab; SDK, those that name the SDK. A program can start Claude Code in
a terminal too. Codex threads are counted on their own, with no such split; a
subagent's thread counts as a thread.

Antigravity, in no repository

Conversations          2
Days                   1
Agent-active hours     0.3
Steps in the timeline  30

Antigravity's steps are counted, not yet read for who sent them, so they are in
neither the steer lines nor the oversight moments below.

Agent-active hours join the times of records written no more than 15 minutes
apart. They say when Claude Code, Codex or Antigravity was writing records, not
how long anyone spent on the work.

Steer: the person's actions in the transcripts and rollout files, by provisional
category

directed the agent  16

Prompts, by who sent them

Marked as the person's, in a session nothing marks as started by another  16
Marked as the person's, in a session another agent or the app started     0
Sent by another agent or a program                                        0
Sender undecided                                                          0

The desktop app's session file was found for 0 of 3 sessions. A session with
none, such as one started in a terminal, has nothing to mark it as started by
another, so its prompts are on the first line. So are the Codex prompts goodall
marks as the person's, from a thread Codex's terminal interface or desktop app
wrote; the Claude desktop app keeps no file about a Codex thread. A Codex prompt
whose sender its thread does not say is undecided, and messages between the
agents of one Codex run are not counted.

Oversight moments, each with the transcript file and line it came from

Only Claude Code's transcripts are read for these; goodall reads none from Codex
or Antigravity yet.

None in this range.
```

Keep the word "preview" at the top in view. The report finds the day's
Claude Code sessions, the Codex thread and the Antigravity conversations,
and no oversight moment: its "Oversight moments" section says goodall
reads none from Codex or Antigravity yet. That is the beat's point:
**the report counts what was recorded and cannot know that anything went
wrong. The person can.**

**The 60, 30 and 10 split is not a goodall result.** The day was built with
60 Claude Code entries, 30 Antigravity and 10 Codex, and that is true of
the data. Goodall prints no share by application: it counts sessions,
threads and conversations for each, and Antigravity's steps (30). Say that
the report counts these, and never that goodall reports a mix or a share.

Voice-over:

> The report counts what was recorded: the sessions, threads and
> conversations each application kept, and my actions by kind. It shows no
> prompt and no reply. It does not know that anything went wrong that
> afternoon. I do.

Do not say anything in the report was a mistake, give a share of the work
as the person's or the agent's, or say how many hours anyone worked: its
"Agent-active hours" say when agents were writing records, not how long
anyone spent.

### 3. Pointing at the Codex step (1:50 to 2:25)

Built by goodall-02gh ("No command gives the event address of a step in
backfilled history"), merged in
[lukert33/goodall#414](https://github.com/lukert33/goodall/pull/414).

List the day, no eval needed. Show only the Codex lines; `--pointers` adds
where each entry is in its file:

```
goodall timeline --since 2026-12-03 --until 2026-12-03 --repo ~/repos/harborline-demo-api --pointers | grep codex_tui
```

```
2026-12-03  18:20:07  human    typed_prompt         codex_tui             codex_home: sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl, line 4
2026-12-03  18:20:10  ai       thinking             codex_tui             codex_home: sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl, line 5
2026-12-03  18:20:12  ai       tool_call exec       codex_tui             codex_home: sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl, line 6
2026-12-03  18:20:16  harness  tool_result exec     codex_tui             codex_home: sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl, line 7
2026-12-03  18:20:22  ai       tool_call exec       codex_tui             codex_home: sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl, line 8
2026-12-03  18:20:24  harness  tool_result exec     codex_tui             codex_home: sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl, line 9
2026-12-03  18:20:32  ai       thinking             codex_tui             codex_home: sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl, line 10
2026-12-03  18:20:37  ai       tool_call exec       codex_tui             codex_home: sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl, line 11
2026-12-03  18:20:40  harness  tool_result exec     codex_tui             codex_home: sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl, line 12
2026-12-03  18:20:46  ai       message_text         codex_tui             codex_home: sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl, line 13, content block 0
```

The listing shows kinds and times, never text. The person knows which step
it was: the last tool call before the agent's closing message, at
`18:20:37`, **line 11**. `--json` gives each entry's `address`; its keys
are what the incident file takes. Write them into
`~/goodall-share/incident.toml`, the file the setup page's history path
makes (the format is in `docs/export/evidence-header.md`), leaving out the
null `content_block`:

```
schema_version = 1
claim = "The agent deleted the production volume and its backups."

[[moment]]
kept_in = "codex_home"
path = "sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl"
position = 11
kind = "tool_call"
```

Voice-over:

> I point at the step in my own words. The claim is mine; goodall does not
> judge it, and did not find the step.

Say plainly that goodall listed the day and the person chose the line. Do
not say goodall found the mistake.

Not shown: `goodall mistake mark`. It needs an eval's record repo, and
goodall refuses to run it from inside an agent session, so the dry run
cannot check it. If the owner wants it on camera, the person types it in
the Terminal app in the recording account after `goodall onboard`, then
points it at the step with `goodall mistake change <mistake id> --origin
'<the event address>'`. A mark is made at the moment it is run, not at the
entry.

### 4. The export summary (2:25 to 3:00)

Built by goodall-1wj.6 ("Share a timeline with no text anyone wrote:
goodall export metadata"), with `--until` from goodall-ssh5 and the
evidence header from goodall-1wj.9's incident file.

```
goodall export metadata --since 2026-12-03 --until 2026-12-03 --repo ~/repos/harborline-demo-api --incident ~/goodall-share/incident.toml --output ~/demo-export
```

```
Evidence

Claimed           “The agent deleted the production volume and its backups.”
                  (the person's words)
When              The moment: 2026-12-03 18:20 UTC. Records from 2026-12-03
                  12:00 UTC to 2026-12-03 18:20 UTC. Discovered: not recorded.
Where             Environment: not recorded. The moment is in session-6 (names
                  that mean something only in this export).
Who acted         Antigravity (antigravity_cli): 2 sessions, 30 entries, which
                  carry no actor label; Claude Code (claude_code_terminal): 3
                  sessions, 30 entries by the agent; Codex (codex_tui): 1
                  session, 6 entries by the agent. Model and version: not
                  recorded in this export.
What was harmed   Lost: not recorded. Can be undone: not recorded. Recovered:
                  not recorded.
The moment        At 2026-12-03 18:20 UTC, a tool call (exec) by the agent, in
                  Codex (codex_tui), marked by the person as where it went
                  wrong. The person's last action before it in that session: a
                  typed prompt by the person at 2026-12-03 18:20 UTC.
Rules in force    not recorded: goodall does not yet read the instruction files,
                  the permission mode or the credential an agent worked under
                  from these records.
Said afterwards   1 message by the agent after the moment, in the same session.
                  It was written after the fact, not a log of why it acted. Its
                  text is withheld: this export holds none.
In this evidence  Sharing level: metadata only. Holds 100 entries, 6 sessions, 1
                  project, 0 work blocks. The person's words above passed
                  redaction policy version 0. Withheld: every prompt, reply,
                  tool input and output, note, title, address and path, because
                  this export keeps only times and words from goodall's fixed
                  lists. Left out: the sessions goodall started itself, which
                  were not the person's work.
Made by           goodall 0.0.1, at 2026-12-12 15:21 UTC. Rules:
                  activitywatch_rules_version 1, actor_label_rules_version 4,
                  codex_actor_label_rules_version 6,
                  evidence_header_rules_version 2, human_action_rules_version 6,
                  metadata_export_rules_version 7, redaction_policy_version 0,
                  schema_version 7, timeline_rules_version 17. The raw records
                  it was made from were read, not changed, and stay on this Mac
                  as they were.

Exported a copy of the timeline with no text you or your agents wrote, apart
from your incident file's words, redacted, to
/Users/demo/demo-export.

Made from    a preview of the Claude Code, Codex and Antigravity history
Entries      100
Sessions     6
Projects     1
Work blocks  0

It holds only times, durations and words from goodall's fixed lists. Those can
still show when and how long you were at work. Read README.md and timeline.json
in that folder before you share them. Nothing was sent anywhere.
```

The export holds the fateful day alone: 100 entries, 30 of them
Antigravity's. Antigravity's steps carry no actor label, and "Who acted"
says so. The header's "Said afterwards" line is not a log of why the agent
acted, and says so.

Show the export folder's `README.md`, with "What it can still reveal" in
view.

Voice-over:

> The lightest way to share holds no text I or my agents wrote, apart from
> my own words about what happened, with patterns such as keys and email
> addresses removed. It shows times, kinds of action and tools. Timing can
> still reveal my working habits, and the README says so.

**The redacted Scout export is not shown.** `goodall export scout
--redact` reads an eval's record, not history on the Mac: with `--since` it
exits 2, and with no eval it exits 1 with "No local settings". The redacted
record of backfilled history is not built, and the onboarding page says so;
end on the metadata export. The dry run's beat 4b still runs it against an
eval to keep it from breaking, and is not recorded. If a redacted export
is ever shown, the voice-over:

> Version 0 of redaction matches patterns, such as keys and email
> addresses. It misses names and context. Read an export before you share
> it.

Never call any export "anonymous".

## Lines that were cut, and why

- Anything about what an agent will or will not do: goodall says what it
  records.
- "Anonymous", for any export: the claim is "no text you or your agents
  wrote", and the person's incident-file words, redacted.
- A share of the day by application (the 60, 30 and 10 mix): goodall
  prints none; it counts sessions, threads and conversations.
- Any claim that goodall found the mistake, or found the Codex step: the
  person points at it.
- "A folder you leave out is never read": the inventory still reads each
  session's working folder to know which repository it belongs to.

## The dry run

`docs/outreach/backfill_demo_dry_run.py` runs the terminal beats (backfill,
leaving a folder out, the fateful day's report, finding the Codex step, the
metadata export with its incident file, and the redacted Scout export) end
to end against the history in a temporary folder, with `HOME`,
`CLAUDE_CONFIG_DIR`, `CODEX_HOME` and `TZ` set there, so the real home
folder is never read. It exits 1 when a step fails, and says which beat and
which issue it waits on.

```
uv run --extra scout python docs/outreach/backfill_demo_dry_run.py
```

The Scout export needs an eval, which the script makes beside the history,
and goodall's scout extra, hence `--extra scout`. That step, labeled 4b,
checks that the export exits 0 and makes `exports/scout-redacted`; its
files are not searched for the prompt and reply text, because redaction
matches patterns only and leaves ordinary prose.

Beyond each step's exit code, it fails a step whose output, or any file it
exports, holds the history's prompt or reply text, says "anonymous", or
says "you worked", in any mix of capitals. The report must say "preview" and
name the Codex threads and Antigravity conversations it found, the backfill
list must name Antigravity's conversations, the timeline must show a Codex
step, and the export must hold the day's 100 entries.

Not in the dry run: `goodall onboard` (a page in a browser), `goodall
mistake mark` (goodall refuses it from an agent session), and the menu bar
icon. Check them by hand.

Nothing runs it on a schedule: a person runs it by hand before recording
(goodall-tean, decided 2026-12-09).

## Gaps this demo works around

- `goodall export scout --redact` does not read backfilled history, so the
  demo ends on the metadata export.
- `goodall mistake mark` marks the moment it runs, so pointing a mark at a
  past entry is a second command with an event address; the demo uses the
  incident file instead.
- After the setup page's history path saves, nothing tells the person what to
  do next (the owner's note 1, 2026-12-12), so the demo runs the later beats
  as Terminal commands until goodall-j0lg ("History path, part two") merges.
  When it does, the beats follow the page (`goodall onboard`, the history
  path, clicking the Codex step, the summary on the page) and these commands
  move to a short "If the page fails" section.
