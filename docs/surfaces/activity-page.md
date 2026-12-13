# The activity page, and `goodall activity`

The **activity page** is one summary of what this account recorded: where
your time went by application, what you and your agents did in each tool,
and your work blocks with their notes and marked mistakes. From it you
continue to an export. You open it with one command:

```
goodall activity
```

Like the work block page ([work-block-page.md](work-block-page.md)) it is
one file goodall writes and opens in your browser, with nothing listening
behind it and nothing loaded from the internet (ADR 0012, ADR 0030).
Looking needs nothing more from goodall. Making an export does: the page's
**Make the export** button has your browser save one small file, and the
command stays open, up to an hour or until you press Control-C, to pick it
up.

## One page, two kinds of account

The same command shows the same page in either account mode (ADR 0021),
and each account reads only its own records. Goodall never reads across
macOS user accounts.

- In a **dedicated** account everything in the account is the eval's, and
  the page says so.
- In a **mixed** account goodall records only while a work block runs. The
  page adds a card, **Your work blocks and everything else**: on one side
  what the work blocks hold (their length, the agent sessions and steps in
  them, the time at the keyboard), on the other the agent sessions on this
  Mac that happened outside any work block. Goodall counts those sessions
  (how many, in which tool and project, on which days) from the
  applications' own folders, as `goodall backfill` finds them, and reads
  nothing in them. Time by application is never shown for anything outside
  a work block, because ActivityWatch's data is copied for work blocks
  only.

## What it shows

High level first: applications, tools, projects and time. A window title, a
note, a marked mistake or what you asked is drawn only when you open its
row.

- **Days.** The days with something recorded, as chips; the empty days
  between them are counted ("3 quiet days"), not listed. The page opens on
  the days the record covers, however few. Click a day to see it alone, or
  set From and To.
- **Time by application**, from the copies of ActivityWatch's data in the
  log directory ([../attribution/activitywatch-rules.md](../attribution/activitywatch-rules.md)):
  the window in front while you were at the keyboard, with idle time set
  apart and counted for no application. Open an application to see its days
  and window titles. An eval whose config leaves ActivityWatch out shows
  one line saying so and how to add it (`goodall activitywatch add`); the
  rest of the page works.
- **Agent sessions**, by tool (Claude Code, Codex, Antigravity): sessions,
  steps, and who acted, you or the agent. Open a tool to see its projects.
  A step is a prompt, a reply or a tool call; a tool's result and the
  harness's own lines are not steps.
- **Work blocks**, by day, each with its workstream and counts. Open one to
  see the mistakes you marked, your notes, and what you asked (the first
  five prompts). Each also gives the `goodall summary <work block id>`
  command that opens it on the work block page, where a marked mistake can
  be changed; the menu bar icon no longer opens that page directly.

Untick an application or a workstream to leave it out of the page's
numbers.

## Continue to export

Three more screens, like the history wizard's: **What to export**,
**Review** and **Done**.

- **Metadata only** makes what `goodall export metadata` makes: times,
  durations, who acted, and tool and application names, with no text you or
  your agents wrote.
- **Redacted record** makes what `goodall export scout --redact` makes. It
  needs goodall's optional analysis packages; without them the choice is
  disabled and says so.

**What you chose** lists each thing you narrowed on the first screen and
whether an export can follow it today:

| You chose | Metadata only | Redacted record |
| --- | --- | --- |
| Days | Yes, as `goodall export metadata --since … --until …`, which holds agent sessions only (in a mixed account, including those outside work blocks) | No: it always holds every work block |
| Applications | No | No |
| Workstreams | No | No |

What cannot be followed is shown disabled, with one line saying so. Nothing
is left out of an export silently, and nothing is promised that the export
does not do.

**Review** shows what will be made, where it goes and the command goodall
runs. **Make the export** then makes it:

| Export | Folder |
| --- | --- |
| Metadata, whole record | `<log directory>/exports/metadata` |
| Metadata, chosen days | `<log directory>/exports/metadata-days` |
| Redacted record | `<log directory>/exports/scout-redacted` |

and goodall opens the **Done** page, which names the folder and what it
holds. Nothing is sent anywhere: who gets the folder is up to you.

## Privacy

- The page is written into `<log directory>/timeline/activity-page/`, a
  folder only your account can open (the folder is `0700`, the file
  `0600`), and `goodall delete` removes it with the rest of the timeline
  folder.
- The terminal shows where the page is and nothing from it.
- Run inside Claude Code, `goodall activity` refuses: the page is your own
  reading of your record.

## Trying it with a made-up account

`docs/outreach/demo_activity.py` writes a made-up week (five work blocks on
three days) in a folder you name, in either account mode, and prints the
command to open the page for it:

```
uv run python docs/outreach/demo_activity.py /tmp/made-up-home mixed
```
