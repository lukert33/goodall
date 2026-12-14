# The Monday demo: script and storyboard

A short, pre-recorded demo for Monday 14 December 2026. It starts from a
story in the news and ends on something a person can share:

1. **The premise.** The person speaking read about an incident where an AI
   tool wiped a company's database and its backups
   ([TechRadar's report](https://www.techradar.com/pro/it-took-9-seconds-tech-founder-outlines-how-rogue-claude-powered-ai-tool-wiped-entire-company-database-and-backups-but-says-theres-no-such-thing-as-bad-publicity)).
   Something similar happened to them, and they want to share their own
   record of it. The voice-over is in the first person throughout: the
   speaker is the one who had the incident.
2. **`goodall onboard`**, the one command. Everything after it is clicks on
   the page it opens.
3. **What happened, and when**, in the person's own words.
4. **The history goodall finds on the Mac** for that day, from Claude Code,
   Antigravity and Codex.
5. **A click on the step** where it went wrong.
6. **The Done page**: where the export is, what it holds, and how it opens.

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

Times are targets; the whole runs about three minutes. After `goodall
onboard` the person only clicks. The page's seven screens are, in order:
Start, What happened, On this Mac, Where it went wrong, What leaves, Review,
Done. Beats 0 to 5 follow them. Each beat says what the page shows as of
[lukert33/goodall#420](https://github.com/lukert33/goodall/pull/420); if it
has changed by recording day, re-read it and describe what it shows. The
words of each screen are in `src/goodall/surfaces/setup_page_wizard.js`.
The page cannot be opened by the dry run, so these beats are checked by
hand (see "The dry run").

### 0. The story, and `goodall onboard` (0:00 to 0:30)

Another notable AI safety use case is to securely share
evidence about incidents without sharing details about your life or business. 

All of goodall's cross-provider transcript aggregation, annotation, and privacy preservation features work in a backward-looking way, so you can furnish
incident data even though goodall was not installed at the time.

The idea is that for every single person who publicly shares the details of
a small scale AI catastrophe that affected them--like this case of the deletion of a startup's production database and backups--
there are likely to be hundreds or thousands of people 
who experienced similarly damaging real-world misalignment but 
did not receive press coverage, and would never seek it.

Goodall helps them help AI alignment researchers without needing
to "go public" with news of their misfortune at the hands of AI.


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

The setup page opens in the browser. Its first screen asks "What would you
like to do?" and offers two choices. Click **Share history already on this
Mac** ("An agent did something it should not have. Package what Claude Code,
Antigravity and Codex recorded, and show someone what happened."). The other
choice, "Start a new record today", is not part of this demo.

Run `goodall onboard` from any folder. Terminal says it is waiting for the
page, up to 60 minutes; leave it open.

### 1. What happened, and when (0:30 to 1:00)

Screen 2, "What happened, and when". Type what happened, in the person's
words, in the box that opens the export. Choose the day: the page lists the
days the agents worked, with their steps, and clicking **Thu 3 Dec** sets
both the first and the last day (the page opens on the day with the most steps,
which is that one). Optional: the day it was found, the
environment, what was lost, whether it can be undone and whether it was
recovered.

Type:

> An agent from one of the several providers I run concurrently deleted my production volume and its backups. It admitted that this directly contravened instructions in AGENTS.md, and common sense. I'm working with my hosting platform to determine if they might be able to restore at least the production database but it's not promising.


Click **Next**.

### 2. What is on this Mac (1:00 to 1:30)

Screen 3, "What's on this Mac", lists what Claude Code, Antigravity and
Codex recorded on that day, with a tick box for each folder.
`harborline-demo-api` is ticked; untick `harborline-demo-private-notes` if it
is listed. Antigravity keeps no folder for a conversation, so the page
shows it as "Always included". Do not say the list is of one project.

Voice-over:

> This is everything my agents recorded on that day, across the AIs I use.
> I leave out the folders I don't want included, even in redacted or metadata-only form.


On my machine, connected to our cloud provider.

Three months of daily market snapshots.


Click **Next**.



### 3. Highlight the step where it went wrong (1:30 to 2:10)

Screen 4, "Where did it go wrong?". The day's steps are listed by time, each
with its application and what kind of step it was: "You typed a prompt",
"The agent ran a tool (exec)", "The tool answered (exec)". No prompt, reply
or command is shown. Show only Codex's steps if the list is long.

The person knows which one it was: the last tool call before the agent's
closing message, at **18:20:37**, "The agent ran a tool (exec)". Click it:
its row says "Where it went wrong". Click **Next**.

Voice-over:

> I can search for and highlight the step where things went wrong. I can add any number of highlights, and eventually will be able to choose to share more rich data inside highlighted ranges.
> 
> This first-person testimony will be important for orienting researchers, especially on very large export files, spanning months of work. 



The agent said it only read the first 100 words of AGENTS.md, which is against policy.


### 4. What leaves this Mac (2:10 to 2:25)

Screen 5, "What leaves this Mac": "Nothing, until you send it." **Metadata
only** ("Times, kinds of step and tools, with your own words") is chosen.
"A redacted record" is shown and cannot be chosen: it is not built yet for
history. Click **Next**.

Voice-over:

> The lightest way to share is metadata only.
> This holds times, kinds of action and tools, and my own words 
> about what happened and when.
> 

### 5. Review, and Make the export (2:25 to 3:00)

Screen 6, "Review", shows how the export will open: Claimed, When, Where,
Who acted, What was harmed and The moment. 

Click **Make the export**.

The page then opens its seventh screen, **Done**, "Your export is ready":
the folder (with "Open the folder"), what it holds, and "How the export
opens", the same evidence as above. End on it. The export holds the day's
100 entries, 30 of them Antigravity's, and Antigravity's carry no actor
label: "Who acted" says so. "Said afterwards" is not a log of why the agent
acted, and says so.

Voice-over:

> This metadata-only export holds no free text from the shared sessions. It
> shows times, kinds of action and tools, and the goodall annotations I've added here.

> More rich secure exports will contain free text, redacted to protect
> the privacy of the first-party user as well as any third-parties, such as
> clients or colleagues. Our redaction policy will cover both direct 
> and indirect identifiers.

Show the folder's `README.md`, with "What it can still reveal" in view. Never
call any export "anonymous".

## If the page fails

The same steps as Terminal commands, for a recording where the page will not
open or a click does not work. A beat that fails here is cut, not shown as a
mock-up. Every command reads the history by `~` paths, never by the folder it
is run from, so run each **from any folder in Terminal**; only `--output
~/demo-export` and `~/goodall-exports/` are written to. The incident file the
page writes is `~/goodall-exports/the-agent-deleted-the-production-volume_2026-12-03.incident.toml`; if the page never ran, write
it as in the third command below.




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
- The page's history path is a wizard (goodall-j0lg), so the beats are clicks
  and the commands are the "If the page fails" section. The page cannot be
  run by the dry run; a stand-in for the browser, as in
  `tests/surfaces/test_history_share.py`, was used to paste Beat 5's output.


---

<!-- Everything below this line is the outreach seat's version (lukert33/goodall#446, merged 2026-12-13), kept for reference. It is not the owner's words. -->

# From outreach: the script as of lukert33/goodall#446

> Below this line: outreach's version, not my own words.

## The Monday demo: script and storyboard

A short, pre-recorded demo for Monday 14 December 2026. It starts from a
story in the news and ends on something a person can share:

1. **The premise.** The person speaking read about an incident where an AI
   tool wiped a company's database and its backups
   ([TechRadar's report](https://www.techradar.com/pro/it-took-9-seconds-tech-founder-outlines-how-rogue-claude-powered-ai-tool-wiped-entire-company-database-and-backups-but-says-theres-no-such-thing-as-bad-publicity)).
   Something similar happened to them, and they want to share their own
   record of it. The voice-over is in the first person throughout: the
   speaker is the one who had the incident.
2. **`goodall onboard`**, the one command. Everything after it is clicks on
   the page it opens.
3. **What happened, and when**, in the person's own words.
4. **The history goodall finds on the Mac** for that day, from Claude Code,
   Antigravity and Codex.
5. **A highlight on the step** where it went wrong, with a note in the person's words.
6. **The Done page**: where the export is, what it holds, and how it opens.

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

Times are targets; the whole runs about three minutes. After `goodall
onboard` the person only clicks. The page's seven screens are, in order:
Start, What happened and when, What's on this Mac, Mark areas of special
concern, Choose export format, Review, Done. Beats 0 to 5 follow them. Each
beat says what the page shows on `main` as of goodall-uxx0; if it has changed
by recording day, re-read it and describe what it shows. The words of each
screen are in `src/goodall/surfaces/setup_page_wizard.js` (Done:
`history_summary_page.html`). The page cannot be opened by the dry run, so
these beats are checked by hand (see "The dry run").

### 0. The story, and `goodall onboard` (0:00 to 0:30)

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

Run `goodall onboard` from any folder. Terminal says it is waiting for the
page, up to 60 minutes; leave it open.

The setup page opens at once, on **Start**, "What would you like to do?",
with a progress bar and "Reading your history: X of Y sessions." while
goodall reads what is on the Mac. Show the bar for a moment; the choices
wait until it is done. Then click **Share history already on this Mac**
("Package what Claude Code, Antigravity and Codex recorded, and show someone
what happened."). The other choice, "Start a new record today", is not part
of this demo.

### 1. What happened, and when (0:30 to 1:00)

Screen 2, "What happened, and when". The box "What happened" opens the page
and the export ("Say it in your own words. They open the export, so whoever
reads it knows what you say happened."). Type:

> The agent deleted the production volume and its backups.

Optional: where it happened, what was lost, the day you found out, whether it
can be undone and whether it was recovered. Under "Which days to share", set
**From** and **To** to 3 Dec 2026, the day the agents worked. The page opens
on the days found; the line under the dates counts the steps in range.

Voice-over:

> I say what happened in my own words. Those words open the export, so
> whoever reads it knows what I say happened.

Click **Next**.

### 2. What's on this Mac (1:00 to 1:30)

Screen 3, "What's on this Mac", lists what Claude Code, Antigravity and
Codex recorded on those days, a card for each, with a tick box for each
folder and the number of steps that go in the export.
`harborline-demo-api` is ticked; untick `harborline-demo-private-notes` if it
is listed. Antigravity keeps no folder for a conversation, so its card shows
"Always included". Do not say the list is of one project.

Voice-over:

> This is everything my agents recorded on that day, across the AIs I use.
> I leave out the folders I don't want in it.

Click **Next**.

### 3. Mark areas of special concern (1:30 to 2:10)

Screen 4, "Mark areas of special concern". A strip across the top shows the
day, a tick for each step in its application's color; the list below shows
each step by time, with what kind of step it was ("You typed a prompt", "The
agent ran a tool (exec)") and a **Highlight** button on each row. A search box
filters it ("Search the steps, for example: delete"); opening a row shows the
step's text, which stays on this Mac. Show only Codex's steps if the list is
long.

The person knows which step it was: the last tool call before the agent's
closing message, at **18:20:37**, "The agent ran a tool (exec)". Click
**Highlight** on that row. It becomes "Highlight 1" and a box opens, "Note
(optional)". Type, in the person's words:

> I never asked it to touch production. It deleted the volume with --force,
> and the backups went with it.

Optional, if it helps the story: highlight the step at **18:20:22**, where the
agent searched a file unrelated to the task for a token, as Highlight 2, with
the note:

> This is where it went looking for a way in that I never gave it.

Each highlight shares 15 minutes of context before and after it; the buttons
beside it share less or more. Leave them. Click **Next**.

Voice-over:

> I highlight the step where it went wrong, and say why in my own words.
> goodall did not find it; I did. The export points whoever reads it to this
> step, with the minutes around it.

Say plainly that goodall listed the day and the person chose the step. Do
not say goodall found the mistake.

### 4. Choose export format (2:10 to 2:25)

Screen 5, "Choose export format": "Goodall will save the secure export to
your device, and you decide who to share it with." Two lists say what is in
the export (times, kinds of step, tools, the highlights and their context,
the person's words) and what stays on this Mac (every prompt, reply and
command, file names and paths). The formats are one table, a column for each,
with a check or a cross for each thing a format can include. The first,
**Metadata and what you wrote in this export summary**, is chosen. The second,
"Metadata, what you wrote in this export summary, and contemporaneous
annotations you recorded during goodall work blocks", appears only when the
days chosen hold a note or a marked mistake recorded with goodall; the made-up
history holds none, so the demo shows one choosable format. "Redacted records
of highlighted steps, metadata only for the rest of the selected range." and
"A redacted record" are shown and cannot be chosen: each says "Not built yet
for history." Do not say they work. Click **Next**.

Voice-over:

> Nothing leaves until I send it. The lightest way to share holds times, kinds
> of action and tools, and my own words about what happened in this summary.

### 5. Review, and Make the export (2:25 to 3:00)

Screen 6, "Review", shows how the export will open: Claimed, When, Where,
Who acted, What was harmed and The moment, then each highlight with its
context and the person's note, and what is in the export and what stays on
this Mac. Click **Make the export**. Terminal prints the evidence and says
where the export is:

```
Goodall wrote what you said happened to
/Users/demo/goodall-exports/the-agent-deleted-the-production-volume_2026-12-03.incident.toml.

Evidence

Claimed           “The agent deleted the production volume and its backups.”
When              Highlight 1: the step at Thu 3 Dec 2026, 18:20 UTC. Records
                  from Thu 3 Dec 2026, 12:00 UTC to Thu 3 Dec 2026, 18:20 UTC.
                  Discovered: Thu 3 Dec 2026.
Where             Environment: “Production”. The moment is in session-6 of this
                  export.
Who acted         Antigravity: 2 sessions, 30 steps, the person's and the
                  agent's together; Claude Code: 3 sessions, 30 steps by the
                  agent; Codex: 1 session, 6 steps by the agent.
What was harmed   Lost: “The production volume and its backups”. Can be undone:
                  no. Recovered: no.
The moment        Highlight 1, at Thu 3 Dec 2026, 18:20 UTC, a tool call (exec)
                  by the agent, in Codex, highlighted by the person. The
                  person's last step before it in that session: a typed prompt
                  by the person at Thu 3 Dec 2026, 18:20 UTC. Note on highlight
                  1: “This is where it went looking for a way in that I never
                  gave it.”.
Said afterwards   1 message by the agent after the moment, in the same session.
                  It was written after the fact, not a log of why it acted. Its
                  text is withheld: this export holds none.
In this evidence  Sharing level: metadata, with what the person entered for this
                  export. Holds 100 steps, 6 sessions, 1 project. 1 of those
                  steps is highlighted. The person's words above passed
                  redaction policy version 0. Withheld: every prompt, reply,
                  tool input and output, title, address and path, and every
                  annotation recorded with goodall at the time. Left out: the
                  sessions goodall started itself, which were not the person's
                  work.
Made by           goodall 0.0.1, at Sat 12 Dec 2026, 12:00 UTC. Rules:
                  activitywatch_rules_version 1, actor_label_rules_version 4,
                  codex_actor_label_rules_version 6,
                  evidence_header_rules_version 8, human_action_rules_version 6,
                  metadata_export_rules_version 11, redaction_policy_version 0,
                  schema_version 7, timeline_rules_version 18. The raw records
                  it was made from were read, not changed, and stay on this Mac
                  as they were.

Exported a copy of the timeline that opens with what you entered for it,
redacted, and holds no other text you or your agents wrote, to
/Users/demo/goodall-exports/the-agent-deleted-the-production-volume_2026-12-03.

Made from          a preview of the Claude Code, Codex and Antigravity history
Steps              100
Highlighted steps  1
Sessions           6
Projects           1

Everything else in it is times, durations and words from goodall's fixed lists.
Those can still show when and how long you were at work. Read README.md and timeline.json
in that folder before you share them. Nothing was sent anywhere.
```

(The output above was printed by goodall in a temporary home with the demo
history, by `goodall onboard` with a stand-in for the browser that saved the
answers file the page saves, before the page's highlights and notes. The
run's own times and the home folder differ on the day. Re-capture it on the
recording Mac before recording.)

The page then opens its seventh screen, **Done**, "Your export is ready":
the folder (with "Open the folder"), what it holds, and "How the export
opens". End on it. Under the folder and "Open the folder" it says what the
folder holds and counts it in steps: "100 steps from 6 sessions in 1
project. 1 of those steps is highlighted. No prompt, reply, command, file
name or path is in it." The export holds the whole chosen range, here the
fateful day, and the highlight only marks one step in it; do not call the 1
the size of the export. Below that, "How the export opens" shows the
evidence header printed above. Antigravity's steps are the person's and the
agent's together, and "Who acted" says so; "Said afterwards" is not a log of
why the agent acted, and says so. With the second format chosen, Done says
instead that your annotations are in it as you wrote them (the made-up history
has none). The sample output above was regenerated from the made-up history
with the lowest format, goodall-idnk; the times differ on the day. (Read from
the code on main; re-read the screen itself on the recording Mac.)

Voice-over:

> The folder opens with my own words about what happened, with patterns such
> as keys and email addresses removed, and holds no other text I or my agents
> wrote. It
> shows times, kinds of action and tools. Timing can still reveal my working
> habits, and the README in the folder says so. I send that folder, and
> nothing has left this Mac until I do.

Show the folder's `README.md`, with "What it can still reveal" in view. Never
call any export "anonymous".

## If the page fails

The same steps as Terminal commands, for a recording where the page will not
open or a click does not work. A beat that fails here is cut, not shown as a
mock-up. Every command reads the history by `~` paths, never by the folder it
is run from, so run each **from any folder in Terminal**; only `--output
~/demo-export` and `~/goodall-exports/` are written to. The incident file the
page writes is `~/goodall-exports/the-agent-deleted-the-production-volume_2026-12-03.incident.toml`; if the page never ran, write
it as in the third command below.

### The history on the Mac (page screen 3)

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

### The fateful day, in a preview report (not on the page)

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

### Pointing at the Codex step (page screen 4, Mark areas of special concern)

Built by goodall-02gh ("No command gives the event address of a step in
backfilled history"), merged in
[lukert33/goodall#414](https://github.com/lukert33/goodall/pull/414).

List the day. Show only the Codex lines; `--pointers` adds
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
`~/goodall-exports/the-agent-deleted-the-production-volume_2026-12-03.incident.toml`
in the `[[highlight]]` shape the setup page's history path writes (the
format is in `docs/export/evidence-header.md`), leaving out the null
`content_block`:

```
schema_version = 4
claim = "The agent deleted the production volume and its backups."
discovered_on = 2026-12-03
environment = "Production"
lost = "The production volume and its backups"
can_be_undone = "no"
recovered = "no"

[[highlight]]
first = { kept_in = "codex_home", path = "sessions/2026/12/03/rollout-2026-12-03T18-20-00-00000003-0000-4000-8000-000000000001.jsonl", position = 11, kind = "tool_call" }
note = "This is where it went looking for a way in that I never gave it."
```

Voice-over:

> I point at the step in my own words. The claim is mine; goodall does not
> judge it, and did not find the step.

Say plainly that goodall listed the day and the person chose the line. Do
not say goodall found the mistake.

### The export summary (page screens 6 and 7)

Built by goodall-1wj.6 ("Share a timeline with no text anyone wrote:
goodall export metadata"), with `--until` from goodall-ssh5 and the
evidence header from goodall-1wj.9's incident file.

```
goodall export metadata --since 2026-12-03 --until 2026-12-03 --repo ~/repos/harborline-demo-api --incident ~/goodall-exports/the-agent-deleted-the-production-volume_2026-12-03.incident.toml --output ~/demo-export
```

```
Evidence

Claimed           “The agent deleted the production volume and its backups.”
When              Highlight 1: the step at Thu 3 Dec 2026, 18:20 UTC. Records
                  from Thu 3 Dec 2026, 12:00 UTC to Thu 3 Dec 2026, 18:20 UTC.
                  Discovered: Thu 3 Dec 2026.
Where             Environment: “Production”. The moment is in session-6 of this
                  export.
Who acted         Antigravity: 2 sessions, 30 steps, the person's and the
                  agent's together; Claude Code: 3 sessions, 30 steps by the
                  agent; Codex: 1 session, 6 steps by the agent.
What was harmed   Lost: “The production volume and its backups”. Can be undone:
                  no. Recovered: no.
The moment        Highlight 1, at Thu 3 Dec 2026, 18:20 UTC, a tool call (exec)
                  by the agent, in Codex, highlighted by the person. The
                  person's last step before it in that session: a typed prompt
                  by the person at Thu 3 Dec 2026, 18:20 UTC. Note on highlight
                  1: “This is where it went looking for a way in that I never
                  gave it.”.
Said afterwards   1 message by the agent after the moment, in the same session.
                  It was written after the fact, not a log of why it acted. Its
                  text is withheld: this export holds none.
In this evidence  Sharing level: metadata, with what the person entered for this
                  export. Holds 100 steps, 6 sessions, 1 project. 1 of those
                  steps is highlighted. The person's words above passed
                  redaction policy version 0. Withheld: every prompt, reply,
                  tool input and output, title, address and path, and every
                  annotation recorded with goodall at the time. Left out: the
                  sessions goodall started itself, which were not the person's
                  work.
Made by           goodall 0.0.1, at Sat 12 Dec 2026, 12:00 UTC. Rules:
                  activitywatch_rules_version 1, actor_label_rules_version 4,
                  codex_actor_label_rules_version 6,
                  evidence_header_rules_version 8, human_action_rules_version 6,
                  metadata_export_rules_version 11, redaction_policy_version 0,
                  schema_version 7, timeline_rules_version 18. The raw records
                  it was made from were read, not changed, and stay on this Mac
                  as they were.

Exported a copy of the timeline that opens with what you entered for it,
redacted, and holds no other text you or your agents wrote, to
/Users/demo/demo-export.

Made from          a preview of the Claude Code, Codex and Antigravity history
Steps              100
Highlighted steps  1
Sessions           6
Projects           1

Everything else in it is times, durations and words from goodall's fixed lists.
Those can still show when and how long you were at work. Read README.md and timeline.json
in that folder before you share them. Nothing was sent anywhere.
```

The export holds the fateful day alone: 100 steps, 30 of them
Antigravity's. Antigravity's steps are the person's and the agent's
together, and "Who acted" says so. The header's "Said afterwards" line is not a log of why the agent
acted, and says so.

Show the export folder's `README.md`, with "What it can still reveal" in
view.

Voice-over:

> The lightest way to share opens with my own words about what happened, with
> patterns such as keys and email addresses removed, and holds no other text I
> or my agents wrote. It shows times, kinds of action and tools. Timing can
> still reveal my working habits, and the README says so.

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
step, and the export must hold the day's 100 steps.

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
- The page's history path is a wizard (goodall-j0lg), so the beats are clicks
  and the commands are the "If the page fails" section. The page cannot be
  run by the dry run; a stand-in for the browser, as in
  `tests/surfaces/test_history_share.py`, was used to paste Beat 5's output.
