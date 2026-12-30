# How a work block ends

A work block is a logged stretch of one contributor's work on one workstream.
It begins when you run `goodall start`. This page says every way it can end,
including the ways goodall ends it for you, so that nothing about your record
is a surprise.

The short version: **goodall never ends a work block without telling you.**
It never ends one while you are working in it. When something other than
your own command starts or stops recording (signing in or out, a script or
schedule, or goodall closing a work block by itself), goodall shows a
notification saying so, with the reason and the workstream. A start or stop
you type, or choose from the menu bar icon, shows none, because you already
know. The one time goodall ends a work block you may still be working in is
when it reaches its time limit, which you set (see "The time limit" below).

Goodall closes a work block by itself only when it has been left idle, when
it has reached its time limit, or when it cannot read the block's marker,
and only at the moment a goodall command next runs: `goodall start`,
`goodall stop`, `goodall pause` or `goodall status`.

## The four ways

Every work block record carries an end state saying which of these happened.

| End state | What happened | When the block is counted as ending |
| --- | --- | --- |
| `clean` | You ran `goodall stop` or `goodall pause`. | The moment you ran it. |
| `inferred` | Nobody ran `goodall stop`, and the block sat idle for longer than the idle limit. Goodall closed it for you. | Its last heartbeat: the last moment goodall saw work in it. |
| `timed_out` | The block reached its time limit, and goodall stopped it (see "The time limit" below). | Its deadline: the moment the time limit ran out. |
| `abnormal` | Goodall could not read the block's marker, so it could not tell whether the block was still running. It recorded what it could recover, keeps the damaged marker, and, if the marker no longer said which workstream, records the workstream as `unknown` for you to fix (below). | Its last heartbeat, or failing that the last time the marker file changed. |

## When goodall closes a work block for you

Goodall closes a work block on your behalf in one situation only.

1. **You started a work block and did not stop it.** You closed the laptop,
   went home, or simply forgot.
2. **Nothing happened in it for more than three hours.** "Something happening"
   means a heartbeat: goodall records one each time you send a prompt in
   Claude Code, each time Claude uses a tool, and each time Claude finishes a
   reply. Three hours is the idle limit.
3. **A goodall command then runs: `goodall start`, `goodall stop`,
   `goodall pause`, `goodall status` or `goodall check-time-limit`**, typed
   by you, chosen from the menu bar icon, or run by a script. Before doing
   its own job, that command notices the idle block and closes it.
   `goodall check-time-limit` is made for the menu bar icon to run every
   minute, so that a block is closed within a minute of reaching the idle
   limit. The menu bar icon does run it every minute while it is running
   and goodall is set up; without it, a block is closed when one of these
   commands next runs.

The block is recorded as ending at its **last heartbeat**, not at the moment
you ran the command. A block you forgot at 5 pm and found the next morning is
recorded as ending at 5 pm, so the night is not counted as work. Its end state
is `inferred`.

Goodall tells you when it does this, in two places. The command that
noticed says, in words like these:

> Your work block on research, started Mon 16 Nov 2026, 14:05 GMT, was left
> running: nobody ran goodall stop, and nothing happened in it for more than
> 3 hours. Goodall closed it at its last heartbeat, Mon 16 Nov 2026, 17:02 GMT,
> so the time after that is not counted as work.

When `goodall check-time-limit` closed the block, nobody reads what it
prints, so it keeps these words, and the warnings of work the block's
timeline leaves out (`docs/attribution/timeline.md`), in
`work-blocks/held-closings/` in the log directory. The next
`goodall start`, `stop`, `pause` or `status` you run in a terminal says
them once, first. A command the menu bar icon runs, one run with
`--background`, and `goodall status --json` leave them for that one.

And a notification appears, because the command may have been run by the
menu bar icon or a script, where nobody reads what it prints:

> **Recording stopped**
> On research. Nothing happened for more than 3 hours, so goodall stopped
> recording at the last activity, Mon 16 Nov 2026, 17:02 GMT.

A work block closed because its marker could not be read (the `abnormal`
end state) shows a notification too.

## What this means for each command

- **`goodall status`** is not a look-only command. If it finds an idle work
  block it closes it, and if a finished work block's record is still waiting
  on this Mac it writes that record into the record repo and commits it. It
  says so each time. If nothing needs tidying, it only reports. It also
  lists any of your work blocks still waiting for a workstream (see "Fixing
  an unknown workstream" below).
- **`goodall stop`** run the morning after a forgotten block closes that
  block as `inferred`, at its last heartbeat, and exits successfully. It does
  not record the block as ending when you typed the command.
- **`goodall start`** closes an idle block first, then starts a new one.

## Notifications

Goodall shows a notification whenever recording starts or stops without
your own command. Each says "Recording started" or "Recording stopped",
the workstream, and why:

| What happened | The notification says |
| --- | --- |
| You signed in, and recording started | Recording started. On research, because you signed in. |
| A script or schedule ran `goodall start --background script` | Recording started. On research, started by a script or schedule. |
| You signed out, and recording stopped | Recording stopped. On research, because you signed out. |
| A script or schedule ran `goodall stop --background script` (or `goodall pause --background script`) | Recording stopped. On research, stopped (or paused) by a script or schedule. |
| Goodall closed a work block left idle | Recording stopped. On research. Nothing happened for more than 3 hours, so goodall stopped recording at the last activity, … |
| Goodall closed a work block whose marker it could not read | Recording stopped. On research. goodall could not read what it was recording, so it stopped. … |

Nothing starts a work block at sign-in or stops one at sign-out yet; the
words are ready for when something does.

One more notification is not about a start or stop. When `goodall start`,
typed or chosen from the menu bar icon, leaves ActivityWatch not recording
in an eval that includes it, the work block still starts, and this appears
(ADR 0021, amended 2026-12-01):

| What happened | The notification says |
| --- | --- |
| `goodall start` could not get ActivityWatch recording | ActivityWatch is not recording. On research. Run goodall start in Terminal for details. |

Running `goodall start` in Terminal prints the warning with what went wrong
and what to do ([activitywatch-rules.md](../attribution/activitywatch-rules.md), "Making
sure it runs when a work block starts"). It appears only when something is
wrong: not when ActivityWatch is running, and not when goodall opened it
and it answered.

A notification never asks a question and has no buttons. It comes from the
menu bar icon's helper, under goodall's own name (ADR 0024,
[menu-bar-icon.md](../surfaces/menu-bar-icon.md)). macOS asks you once whether goodall
may show notifications, the first time the icon starts after goodall is set
up; that question and its words are macOS's own. If you dismiss it or do
not answer, macOS treats that as no, and only System Settings >
Notifications > goodall changes it.

A notification that could not be shown (notifications turned off, or the
menu bar icon not installed) is a warning printed by the command. It never
stops a work block from starting or ending: by the time goodall asks for
it, the work block has already started or ended.

### For scripts and schedules: `--background`

`goodall start`, `goodall stop` and `goodall pause` take
`--background <reason>`, which says that something other than you is
running the command:

| Command | Reasons it takes |
| --- | --- |
| `goodall start` | `sign-in`, `script` |
| `goodall stop` | `sign-out`, `script` |
| `goodall pause` | `script` |

A script or schedule that starts or stops recording must pass
`--background script`; otherwise you would not be told. The LaunchAgent
that will start a work block when you sign in will pass `sign-in`. A
`--background` start that finds a work block already running, or a
`--background` stop with nothing to stop, changes nothing and shows
nothing.

## What goodall does not do

- **Without the menu bar icon, nothing runs on a timer.** The icon runs
  `goodall check-time-limit` every minute, so an idle block is closed
  within about a minute of reaching the idle limit, or, after the Mac has
  slept, within a minute of waking. Goodall starts no background process
  of its own: if the icon is not running and you never run a goodall
  command again, an idle block is never closed and its record is never
  written. Run `goodall status` when you come back to a machine.
- **An idle block cannot be picked up again.** Once a block has been idle
  for more than three hours, sending a prompt does not revive it. Claude Code
  refuses the prompt and tells you to run `goodall start`, which closes the
  old block and begins a new one.
- **A break shorter than three hours changes nothing by itself.** The block
  stays open and the break is inside it. If a lunch break should not count,
  run `goodall pause` before it and `goodall start` after (see "Pausing"
  below).

## Pausing

`goodall pause` is for a break you mean to come back from. It ends the work
block exactly as `goodall stop` does: the end state is `clean`, the agent
sessions are copied, and the record is written. There is no paused state
inside a work block. While paused, goodall is simply not recording, and a
prompt you send goes through and is not recorded, in either account mode,
because you chose to pause (goodall-t2b1). The same holds after
`goodall stop`. Only when recording ended without your choosing it (the
time limit, the idle limit, signing out) does Claude Code refuse prompts in
dedicated account mode, so that you learn goodall has stopped
([claude-code-hooks.md](claude-code-hooks.md)).

What `goodall pause` adds is a small note in the log directory
(`work-blocks/pause.json`) saying which work block was paused. Then:

- **`goodall start`** begins a **new** work block. Its record names the
  paused one in the field `continues_work_block_id`
  (`docs/capture/record-schemas.md`), so analysis can read the two as one stretch
  of work with a gap. Without `--workstream` it is on the paused block's
  workstream; with `--workstream` it can be on another, and still names the
  paused block.
- **`goodall stop`** clears the pause. There is no work block to end, and
  it says so and exits successfully. The next work block continues nothing.
- **`goodall status`** says that goodall is not recording and that
  recording is paused, with the paused work block and its workstream. With
  `--json`, `paused` is `true` and `paused_work_block` holds its `id`,
  `workstream` and `paused_at`. The exit code is 1, as whenever no work
  block is active.

A pause does not expire: after a weekend, `goodall start` still continues
the block you paused on Friday. Run `goodall stop` if that is not what you
want.

`goodall pause` when recording is already paused changes nothing and exits
successfully. With no work block active and nothing paused it exits 1,
because there is nothing to continue. If the work block had been left idle
past the idle limit, goodall closes it at its last heartbeat (`inferred`,
as above) and still remembers the pause, so the next work block names it.

One thing a pause does not do: an agent session that runs across a pause is
still copied whole, because copies are byte for byte (ADR 0019 and
ADR 0021).

## If the record cannot be written

Ending a work block and writing its record are separate steps. If the record
repo cannot take the record (for example the folder is missing, or git
refuses the commit), the work block is still ended and its record waits in
the log directory on this Mac. The command says so plainly, and the next
`goodall start`, `goodall stop` or `goodall status` writes it. Nothing is
lost.

`goodall stop` exits `0` in this case and shows a warning rather than a
failure, because what you asked for (ending the work block) is done and the
record is safe. You do not need to run it again; running it again would only
say that no work block is active. Goodall exits `1` only when the thing you
asked for did not happen.

## Fixing an unknown workstream

Goodall would rather keep a work block with a gap in it than lose it. When
it cannot read a block's marker, it still records the block, with the end
state `abnormal`, and fills each gap with what it can honestly say: this
eval account's contributor, and the time the marker file last changed when
the start cannot be read. If the marker no longer says which workstream the
block was for, the record says `unknown`. `unknown` is reserved: no eval
may name a real workstream that. If not even a start time can be read,
nothing is recorded, because any time goodall wrote would be invented; the
damaged marker is kept and goodall asks you to tell the researcher.

`goodall status` then lists each of your work blocks waiting for its
workstream, with one command per workstream, ready to copy:

```
goodall fixblock 20261116T093000Z-ada-lovelace-7f3a9c2e --workstream research
```

Run the one that names the workstream the block was for, yourself in the
Terminal app: like `goodall annotate`, it refuses to run from inside Claude
Code, because which workstream your work was for is your own account. The
record is never changed (records are never rewritten); goodall writes a
small **work block fix** beside it in the record repo, naming the block and the
workstream, and analysis reads the two together. You can also use
`goodall fixblock` on a block recorded on the wrong workstream, and you can
fix a block again: every fix is kept, and the latest one counts. The
fix's file format is in `docs/capture/record-schemas.md`, and the reasons are in
ADR 0014.

## The time limit

A work block can have a time limit: a length after which goodall stops
recording by itself. It is a safeguard for an account you also use for
other things (mixed account mode, ADR 0021), so that a work block you
started this morning does not quietly record your afternoon.

- **Mixed account mode:** on, at two hours, unless you set otherwise.
- **Dedicated account mode** (an eval account): off, unless you set one.

Set it in local settings, in minutes, from 15 to 1440 (a day), or `0` to
turn it off:

```toml
work_block_time_limit_minutes = 90
```

The limit is counted from when the work block started, not from your last
activity, and a work block keeps the limit it started with: a change to
the setting applies from your next work block. Each time you choose to keep
recording, the limit is added again, so a two-hour block you keep once
ends after four hours. The record keeps the limit and each time you kept
recording (`time_limit_minutes` and `time_limit_extended_at`,
`docs/capture/record-schemas.md`).

At its deadline the work block stops being active, just as an idle one
does: the menu bar icon shows that goodall is not recording, and in an
eval account the prompt gate closes. The next `goodall start`, `stop`,
`pause`, `status` or `check-time-limit` ends it at the deadline, with the
end state `timed_out`, says so, and shows a notification:

> **Recording stopped**
> On research. The work block reached its time limit of 2 hours, so goodall
> stopped recording at Mon 16 Nov 2026, 11:30 GMT. Start a new work block
> to keep recording.

If the block was also left idle before its deadline, it is closed at its
last heartbeat as `inferred` instead, so idle time is never counted as
work.

`goodall check-time-limit` also warns, once for each deadline, when the
deadline is five minutes away or less:

> **Recording stops soon**
> On research. The work block reaches its time limit of 2 hours at Mon 16 Nov
> 2026, 11:30 GMT, and goodall stops recording then. To keep recording
> past it, choose Keep recording, or run goodall keep-recording.

It remembers which deadline it warned of in `work-blocks/time-limit-warning.json`
in the log directory, so a deadline that moves later is warned of again. A
warning that could not be shown (notifications turned off) is not
tried again.

### Keeping recording past the time limit

`goodall keep-recording`, run before the deadline, adds the time limit
again: a two-hour block kept at 1 hour and 55 minutes now stops at four hours. Run it
as often as you like. Each time is one line in
`work-blocks/time-limit-extensions/<work block id>.jsonl` in the log
directory, and the work block's record lists every one
(`time_limit_extended_at`). A line goodall cannot read is not counted.

It also counts as activity, as a prompt does, so a work block you keep is
not then ended as idle.

- **After the deadline, or once the block was left idle** past the idle
  limit, the work block has already stopped, so nothing is extended:
  goodall ends it at its deadline or its last activity, if nothing has
  yet, says so, and exits 1. Run `goodall start` to start a new work block.
- **`goodall keep-recording --until-stopped`** removes the time limit for
  this work block only, by your choice: it then records until you run
  `goodall stop`, and `check-time-limit` stops warning of a stop. It
  is one line in the same extensions file, and the record gets
  `time_limit_lifted_at`. The idle limit still applies: a work block with no
  activity for three hours still ends by itself. Run again, or with the
  plain form, it changes nothing and exits 0.
- **A work block with no time limit** that is still recording keeps
  recording until you stop it, so nothing is changed, and it exits 0.
- **Inside Claude Code** it is refused: keeping recording is your choice
  to go on being recorded, made in the Terminal app.

With `--json` it prints `extended`, `until_stopped` (true once the time limit
was removed, now or earlier), `work_block_id`, `time_limit_minutes`,
`deadline` (the new one, null after `--until-stopped`), `extended_at` (each moment, oldest first),
`stopped_at` (when the work block had already stopped, or null) and
`failures`, with the same keys whether or not anything was extended.

The menu bar icon shows the stop too, for a person whose notifications are
off or hidden by Focus: inside the same five minutes (one constant,
`WARNING_BEFORE`) a `⏱` sits beside the icon and the menu's first line says
"Stops at 10:30.", and a **Keep recording** submenu, in the menu whenever the
work block has a time limit, offers "For another 2 h, until 15:47", which runs
`goodall keep-recording --json`, and "Until I stop", which runs
`goodall keep-recording --until-stopped --json`
(`goodall icon-state --json` carries `time_limit` and `enabled.keep_recording`;
goodall-ec0k). The setup page and the answers file set the length
([work_block] `time_limit_minutes`).

## The idle limit

The idle limit is three hours for everyone. It is one constant,
`IDLE_LIMIT` in `src/goodall/capture/work_blocks.py`, and is not a setting. If your
eval needs a different value, raise it with the researcher who runs the eval,
because every contributor's records should be made by the same rule.
