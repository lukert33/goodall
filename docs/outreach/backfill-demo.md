# The Monday backfill demo: script and storyboard

A two-minute, pre-recorded demo for Monday 14 December 2026, recorded on
Sunday 13 December on goodall's own public repository. It shows one thing:
a person who has worked with Claude Code for weeks installs goodall today,
points it at the folders where that work happened and a date range, and
goodall shows what history is on the Mac, a preview report of it, and a
copy for sharing that holds no text anyone wrote. Each step until the last
only reads, and none of them copies a transcript.

This is goodall-1wj.8 ("Script the Monday backfill demo and its nightly dry
run"), part of the epic goodall-1wj ("Backfill demo for Monday 14 Dec").
The words on screen and in the voice-over follow
`docs/strategy-briefs/human-maintained/storytelling-context.md`; read it
before changing a line here.

## Before recording

- Every beat below names the issue that builds it. On Saturday 12
  December, run the dry run (below). A beat whose step fails there, or
  whose issue has not merged, is cut from the recording, not shown as a
  mock-up: the voice-over line for it goes too.
- The `goodall` on the PATH is the one built from `main`. Run `which -a goodall`
  and `goodall --version`, and compare the install time with your last
  `git pull`. If the first one is `/usr/local/goodall/bin/goodall` and is
  older, run `scripts/install-for-every-account.sh`. Then
  `goodall report --help` must print a usage line, not "invalid choice".
- The recording shows the owner's real history, so the screen shows real
  folder paths, including the account's user name. Before recording,
  run each terminal step once off camera and read its output for anything
  that should not be public. The commands print no transcript text, but
  folder and repository names are shown as they are.
- The live close (beat 5) needs an eval set up on the recording account
  (`goodall onboard`, then `goodall doctor` passing). Beats 1 to 4 do not.
- No recording tool is installed for this yet (vhs waits for the owner's
  approval as a dependency). The terminal beats are written as exact
  commands so one can be added later.

## The beats

Times are targets; the whole runs about two minutes.

### 1. History already on the Mac (0:00 to 0:30)

Built by goodall-1wj.3 ("List the agent history on this Mac with goodall
backfill --dry-run"), with goodall-1wj.2 ("Say which repository each Claude
session worked in").

On screen, a caption: **Installed today. Claude Code used here for weeks.**

```
goodall backfill --dry-run --since <14 days before recording> --repo ~/repos/goodall
```

Voice-over:

> Goodall was installed on this Mac today. Claude Code was used here for
> weeks before that. This lists the sessions Claude Code kept, by
> repository and by day. It copies nothing and writes nothing.

Point at the coverage line: the range asked against the range found.

> Claude Code deletes old transcripts by its own retention settings.
> Goodall says what it found, and what is already gone.

Do not say how many hours anyone worked.

### 2. Leaving a folder out (0:30 to 0:50)

Built by goodall-1wj.3 (`--exclude`) and goodall-1wj.7 ("Stub page for
choosing which projects a backfill leaves out").

```
goodall backfill --dry-run --since <same date> --exclude <a folder to leave out>
```

No `--repo` here: with it, the left-out folder would be missing from the
list whether or not `--exclude` worked, and the beat would show nothing.

Then show the tick-box page, with its label in view:
"Not built yet: ticking does nothing. Use `goodall backfill --exclude
<folder>` today."

Voice-over:

> A folder you leave out is left out of the list. Today you leave it
> out with --exclude. The page you see is a sketch of where this is
> going, and it says so.

Do not say the report or the export leave it out too: neither takes
`--exclude` in its issue today.

### 3. A preview report (0:50 to 1:20)

Built by goodall-1wj.5 ("Show a preview report of agent history with
goodall report") on goodall-1wj.4 ("Build a preview timeline straight from
Claude Code's projects folder"), with goodall-1wj.11 ("Count each
transcript entry once, and recognise side-session and relayed prompts").

```
goodall report --since <same date> --repo ~/repos/goodall
```

Keep the word "preview" at the top of the output in view. Scroll to the
oversight moments, pick one interruption, and open the file its pointer
names at the line it names.

Voice-over:

> The report counts what was recorded: hours with agent activity, the
> person's actions by kind, and moments of oversight, such as an
> interruption or a rejected tool call. Each moment points to the file and
> line it came from, so anyone can check it. The report shows no prompt and
> no reply.

Do not say that anything in it was a mistake, give a single share of the
work as the person's or the agent's, or say how many hours anyone worked.

### 4. Sharing, at the level you choose (1:20 to 1:45)

Built by goodall-1wj.6 ("Share a timeline with no text anyone wrote:
goodall export metadata"). The second command is built by goodall-1wj.9
("Redact a Scout export with pattern rules, version 0"); show it only if
it has merged, and it needs an eval's record.

```
goodall export metadata --since <same date> --repo ~/repos/goodall --output <a folder>
goodall export scout --redact
```

goodall-1wj.6 names no flags yet, so `--output` is a guess; check it when
that issue merges.

Show the export's README, with the line about timing patterns in view.

Voice-over:

> The lightest way to share holds no text you or your agents wrote: times,
> kinds of action and tools, with projects renamed. Timing can still
> reveal working habits, and the README says so.

If the redacted export is shown:

> Version 0 of redaction matches patterns, such as keys and email
> addresses. It misses names and context. Read an export before you share
> it.

Never call any export "anonymous".

### 5. Recording from now on (1:45 to 2:00)

Built today: the menu bar icon's Start, Add note… and Stop.

On screen: click the icon, Start; type one prompt in Claude Code; Add
note…, a short note; Stop.

Voice-over:

> From today, goodall records as you work: start, a note when you want
> one, stop. What it records stays on this Mac until you choose to share
> it.

## Lines that were cut, and why

- Anything about what an agent will or will not do: goodall says what it
  records.
- "Anonymous", for any export: the claim is "no text you or your agents
  wrote".
- "A folder you leave out is never read": the inventory still reads each
  session's working folder to know which repository it belongs to.
- "Nothing is written" for the report: building the preview writes a
  timeline file of its own (goodall-1wj.4), though it copies no transcript.

## The dry run

`docs/outreach/backfill_demo_dry_run.py` runs beats 1 to 4's terminal
steps, and the redacted Scout export of beat 4, end to end against a made-up Claude Code history in a temporary
folder, with HOME and CLAUDE_CONFIG_DIR pointed there, so the real home
folder is never read. It exits 1 when a step fails, and says which beat
and which issue it waits on.

```
uv run --extra scout python docs/outreach/backfill_demo_dry_run.py
```

The Scout export needs a made-up eval, which the script makes beside the
made-up history, and goodall's scout extra, hence `--extra scout`. That
step, labeled 4b, checks that the export exits 0 and makes
`exports/scout-redacted`; its files are not searched for the made-up prompt
and reply text, because redaction matches patterns only and leaves ordinary
prose. If the go/no-go on Sat 12 Dec drops redaction from the video, the
step stays in the script and is only marked as not recorded.

Beyond each step's exit code, it fails a step whose output, or any file
it exports, holds the made-up prompt or reply text, says "anonymous", or
says "you worked", in any mix of capitals. The report must say "preview",
also in any mix of capitals.

### The tapes

`docs/outreach/tapes/` holds one VHS tape per beat (`1-history-inventory`,
`2-leaving-a-folder-out`, `3-preview-report`, `4-no-text-share`,
`4b-redacted-scout-export`), each 1280 by 720 except 4b, which is 1280 by
1000 so its whole redaction summary fits in the last frame (scale the clip when
editing), typing the beat's command and
pausing on the result. The dry run renders each to a GIF in a new temporary
folder, whose address it prints, and lists the tapes that failed; rendered
files are never committed. Rendering needs `vhs` and `ttyd`
(`brew install vhs ttyd`); without them every tape fails and says so. Pass
`--skip-render` to run the beats alone. A test checks that each tape types
the same command as its beat. The tapes read `DEMO_*` variables that only the
dry run sets, so run them through it, not with `vhs` alone.

Nothing runs it on a schedule: a person runs it by hand before recording
(goodall-tean, decided 2026-12-09), and a failing run is expected until the
sprint's pieces merge.

Until the sprint's pieces merge it fails at the first beat that is not
built; that is expected. The commands for beats 2 to 4 are written from
their issues before those are built: when one merges, check its flags
here and in the script. The live close (beat 5) is not in the dry run: it needs an eval set
up and the menu bar icon.
