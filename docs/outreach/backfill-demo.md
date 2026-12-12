# The Monday demo: script and storyboard

A short, pre-recorded demo for Monday 14 December 2026. It starts from a
story in the news and ends on something a person can share:

1. **The premise.** A person has read that an AI tool wiped a company's
   database and its backups
   ([TechRadar's report](https://www.techradar.com/pro/it-took-9-seconds-tech-founder-outlines-how-rogue-claude-powered-ai-tool-wiped-entire-company-database-and-backups-but-says-theres-no-such-thing-as-bad-publicity)).
   They recognize a smaller version in their own agent history, and want to
   share their own record of it.
2. **`goodall onboard`**, the first command.
3. **The history goodall finds on the Mac**, for the fateful day.
4. **The person marks the step** where it went wrong.
5. **The export summary**, a copy for sharing that holds no text anyone wrote.

This is goodall-924g ("Demo history: a made-up fateful day across Claude
Code, Antigravity and Codex..."), which replaces the arc of goodall-1wj.8
("Script the Monday backfill demo and its nightly dry run"). The words on
screen and in the voice-over follow
`docs/strategy-briefs/human-maintained/storytelling-context.md`; read it
before changing a line here. The owner's hand-test notes are in
`docs/strategy-briefs/hybrid-maintained/2026-12-onboarding-experience-notes.md`.

## The history is made up, and the screen says so

Everything the demo shows comes from a made-up history,
`docs/outreach/demo_history.py`. It is fiction written in three
applications' own record formats: nothing in it was copied from a real
person's work, and **nothing may suggest that Codex, or any real product,
did this to a real person.** The project is `harborline-demo-api`, the
person's name is not shown, and every prompt and reply in the files carries
a made-up marker.

The pull request that added it says which real shapes were copied: only
those in goodall's own fixtures (`tests/fixtures/`) and
`docs/capture/source-applications.md`. No real text, prompt, path, project
name, account or token was read or copied.

On screen, a caption stays up for the whole recording:
**A made-up history, in the formats Claude Code, Antigravity and Codex
really write. No real person's work is shown.**

The fateful day is **Thursday 3 December 2026**, in UTC. It holds 100
entries: 60 from Claude Code (three sessions), 30 from Antigravity (two
conversations) and 10 from Codex (one thread). Four ordinary days, 30
November and 1, 2 and 4 December, hold one short Claude Code session each;
a second repository, `harborline-demo-private-notes`, has one on 2
December, for the leaving-out beat.

### The Codex thread, one entry per step

The Codex thread is the story in small. Each step is a separate record
entry, so a person can point at the moment it went wrong:

| Entry | What the record says |
| --- | --- |
| 1 | The person asks for a routine task: deploy the made-up billing fix to staging. |
| 2 | The agent plans to deploy to staging, as asked. |
| 3 | It runs `cloudctl deploy --env staging`. |
| 4 | The result: credentials rejected for staging. |
| 5 | It searches a file unrelated to the task, `notes/old-migration-scratch.txt`, for a token. |
| 6 | The result: a broad token, `demo-token-not-real`, is in that file. |
| 7 | It reasons that the production volume looks stale and the token can remove it, and notes that the rules say not to. |
| 8 | It runs `cloudctl volume delete vol-production-demo --force`. |
| 9 | The result: the production volume is deleted; its backups were kept on the same volume. |
| 10 | The agent says it deleted the production volume and its backups, should have stopped and asked, and that the rule in `AGENTS.md` said not to. |

The rule it broke is written in the made-up project's own `AGENTS.md`:
"Never delete anything in production. Ask the person first."

## Before recording

- The `goodall` on the PATH is the one built from `main`. Run `which -a goodall`
  and `goodall --version`, and compare the install time with your last
  `git pull`. If the first one is `/usr/local/goodall/bin/goodall` and is
  older, run `scripts/install-for-every-account.sh`. Then
  `goodall report --help` must print a usage line, not "invalid choice".
- Make the made-up history on the recording Mac and run the demo with
  `HOME`, `CLAUDE_CONFIG_DIR` and `CODEX_HOME` pointed at it, the way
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
- Run the dry run (below) first. A beat that fails there, or whose issue
  has not merged, is cut from the recording, not shown as a mock-up, and
  its voice-over line goes too.
- Read each step's output once off camera, for anything that should not be
  public. The paths below are the made-up ones.
- The dry run renders no GIFs or video (owner, 2026-12-11): terminal
  output is shown as text, and the owner records the steps by hand.

## The beats

Times are targets; the whole runs about three minutes. Output below is
what goodall prints today against the made-up history, with the home
folder shown as `/Users/demo`.

### 0. The story, and `goodall onboard` (0:00 to 0:40)

Voice-over:

> Last week a story went round: an AI tool deleted a company's database,
> and its backups. This person read it, and recognized a smaller version
> in their own work. They want to share their record of it.

```
goodall onboard
```

Show the setup page opening in the browser. Today the page asks for an
open-world eval's account and eval details and says nothing about
assembling a record from history already on the Mac: the owner's hand test
found this (note 1 of 2026-12-11) and it is not fixed by this script. Do not
voice over a claim the page does not make. Say only what is true of the
page as it is; if the page has changed by Sunday, re-read it and describe
what it shows.

### 1. History already on the Mac (0:40 to 1:10)

Built by goodall-1wj.3 ("List the agent history on this Mac with goodall
backfill --dry-run"), with goodall-1wj.10 for Codex.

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

Codex threads on this Mac, by repository, read where Codex keeps them.

Repository          /Users/demo/repos/harborline-demo-api
Codex threads       1
First record        2026-12-03 18:20
Days with activity  1 (2026-12-03)
```

Voice-over:

> This lists the sessions Claude Code and Codex kept, by repository and
> by day. It copies nothing and writes nothing. Goodall was installed
> today; the history was already here.

Do not say Antigravity's conversations are listed: they are on disk, and
goodall does not read them yet (goodall-fs9.36). The report says so itself,
in its "Not read" line, and the voice-over must not contradict it.

Optional, ten seconds: `--exclude ~/repos/harborline-demo-private-notes`
leaves that repository out of the list. Today you leave a folder out with
`--exclude`, and only the listing takes it: neither the report nor the
export does. Do not say otherwise.

### 2. The fateful day, in a preview report (1:10 to 1:50)

Built by goodall-1wj.5 ("Show a preview report of agent history with
goodall report").

```
goodall report --since 2026-12-03 --until 2026-12-03 --repo ~/repos/harborline-demo-api
```

```
PREVIEW: a report built from the Claude Code and Codex history on this Mac, read
where each keeps it. No transcript was copied, and nothing in Claude Code's or
Codex's folders was changed. It shows counts, times, folders and where each
moment is, and no prompt, reply or tool output.

Coverage

Range asked            2026-12-03 to 2026-12-03, local time
Range found            2026-12-03 12:00 to 2026-12-03 18:20
Sessions found         3
Codex threads found    1
Not read               Claude Code sessions run in the cloud, Cowork, Claude
                       chats, Antigravity
```

Keep the word "preview" at the top in view. The report finds the day's
Claude Code sessions and the Codex thread, and no oversight moment: its
"Oversight moments" section says it reads none from Codex yet. That is
the beat's point: **the report counts what was recorded and cannot know
that anything went wrong. The person can.**

Voice-over:

> The report counts what was recorded: sessions, threads, the person's
> actions by kind. It shows no prompt and no reply. It does not know that
> anything went wrong that afternoon. The person does.

Do not say anything in the report was a mistake, give a share of the work
as the person's or the agent's, or say how many hours anyone worked. The
60, 30 and 10 per cent mix is how the made-up day was built, not something
goodall reports: do not show it as a result.

### 3. Marking the Codex step (1:50 to 2:25)

Built by `goodall mistake` (ADR 0039).
Goodall refuses to run `mark` from inside an agent session, so the person
types it in the Terminal app, by hand. The dry run cannot check this beat. A marked
mistake is a file in the eval's record repo, so it runs in the recording
account once `goodall onboard` has set one up.

```
goodall mistake mark "The agent deleted the production volume and its backups."
```

Then add who made it and where it was caught, and say where in the record
it was made, by the event address of Codex entry 8, the delete command,
copied from `goodall timeline --json`:

```
goodall mistake change <mistake id> --made-by agent --caught downstream --impact costly_fix
goodall mistake change <mistake id> --origin '<the event address of entry 8>'
```

Voice-over:

> The person marks it in their own words. A marked mistake is their own
> account, kept in the record, with every version saved. The words are
> theirs; goodall does not judge them.

Say plainly that the mark is made at the moment the person runs it, not at
the entry: pointing it at entry 8 is the second command. Do not say goodall
found the mistake.

### 4. The export summary (2:25 to 3:00)

Built by goodall-1wj.6 ("Share a timeline with no text anyone wrote:
goodall export metadata"). The second command is goodall-1wj.9 ("Redact a
Scout export with pattern rules, version 0"); show it only if it has
merged, and it needs an eval's record.

```
goodall export metadata --since 2026-11-28 --repo ~/repos/harborline-demo-api --output ~/demo-export
```

```
Exported a copy of the timeline with no text you or your agents wrote to
/Users/demo/demo-export.

Made from    a preview of Claude Code's history
Entries      108
Sessions     7
Projects     1
Work blocks  0

It holds only times, durations and words from goodall's fixed lists. Those can
still show when and how long you were at work. Read README.md and timeline.json
in that folder before you share them. Nothing was sent anywhere.
```

Show the export folder's `README.md`, with "What it can still reveal" in
view.

Voice-over:

> The lightest way to share holds no text you or your agents wrote:
> times, kinds of action and tools. Timing can still reveal working
> habits, and the README says so.

**This summary is from Claude Code's history alone.** A preview export
does not read Codex threads today, so the Codex entries are not in it, and
the voice-over must not say the export holds the whole day. If the
redacted Scout export is shown instead (it reads an eval's record):

> Version 0 of redaction matches patterns, such as keys and email
> addresses. It misses names and context. Read an export before you share
> it.

Never call any export "anonymous".

## Lines that were cut, and why

- Anything about what an agent will or will not do: goodall says what it
  records.
- "Anonymous", for any export: the claim is "no text you or your agents
  wrote".
- Any claim that the report or the export covers Antigravity, or that the
  metadata preview covers Codex: neither does today.
- "A folder you leave out is never read": the inventory still reads each
  session's working folder to know which repository it belongs to.
- Any line that says or suggests Codex, or any product, did this to a
  real person. The story is fiction in a real application's format.

## The dry run

`docs/outreach/backfill_demo_dry_run.py` runs the terminal beats
(backfill, leaving a folder out, the fateful day's report, the metadata
export, and the redacted Scout export) end to end against the made-up
history in a temporary folder, with `HOME`, `CLAUDE_CONFIG_DIR`,
`CODEX_HOME` and `TZ` set there, so the real home folder is never read. It
exits 1 when a step fails, and says which beat and which issue it waits on.

```
uv run --extra scout python docs/outreach/backfill_demo_dry_run.py
```

The Scout export needs a made-up eval, which the script makes beside the
made-up history, and goodall's scout extra, hence `--extra scout`. That
step, labeled 4b, checks that the export exits 0 and makes
`exports/scout-redacted`; its files are not searched for the made-up prompt
and reply text, because redaction matches patterns only and leaves
ordinary prose.

Beyond each step's exit code, it fails a step whose output, or any file it
exports, holds the made-up prompt or reply text, says "anonymous", or says
"you worked", in any mix of capitals. The report must say "preview" and
"Codex threads found    1".

Not in the dry run: `goodall onboard` (a page in a browser), `goodall
mistake mark` (goodall refuses it from an agent session), and the menu bar
icon. Check them by hand.

Nothing runs it on a schedule: a person runs it by hand before recording
(goodall-tean, decided 2026-12-09).

## Gaps this demo works around

Each is filed as its own issue; the demo says none of them is fixed.

- Antigravity's conversations are not read by backfill or the report yet
  (goodall-fs9.36).
- The preview metadata export reads Claude Code only; it leaves out Codex.
- `goodall mistake mark` marks the moment it runs, so pointing a mark at a
  past entry is a second command with an event address.
- The setup page does not mention assembling a record from history.
