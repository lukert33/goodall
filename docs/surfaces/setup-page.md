# The setup page, and plain `goodall onboard`

`goodall onboard` asks its setup questions on a **setup page** in your
browser, never in the terminal (ADR 0012). Nothing is listening behind the
page, and it loads nothing from the internet. The whole exchange is one file
your browser saves.

The page may hold links to read more, such as ActivityWatch's own site,
so that a person can make an informed choice (the owner, 2026-12-03). A
link is only followed when you click it, opens in a new tab so your
answers stay on the page, and tells the site nothing about where you came
from.

```
goodall onboard          # opens the page, waits, then sets up
goodall onboard --plan   # the same, but only shows the changes
```

## The first screen: two choices

Plain `goodall onboard` opens on a first screen with two buttons (goodall-nbvm).
`goodall settings` has no first screen.

- **Share history already on this Mac** is a wizard of seven screens
  (goodall-j0lg), for a person whose agent did damage and who wants to show
  someone what happened. It asks nothing about an eval or a separate account.
- **Start a new record today** is the page below, unchanged.

The wizard's screens, in order:

1. **Start**: the two buttons.
2. **What happened**: a first and a last day, with date pickers that open on
   the day with the most steps (the last day not before the first; a range has no
   longest length, and every day with history can be chosen), and the incident in the person's words: what happened,
   where, what was harmed or lost, the day they found out, whether it can be
   undone and whether it was recovered.
3. **On this Mac**: Claude Code, Antigravity and Codex, each with its folders
   and how many sessions it has in those days. Every folder is ticked and the
   work goodall could not place is not. Each also has an "Include" box,
   ticked, that takes all of it or leaves it out of the export entirely:
   its folders then go from the list, and a folder another agent app worked
   in still goes for that one. Antigravity keeps no folder for a
   conversation, so that box is its only one.

   **ActivityWatch** (goodall-cw4m.2) is a card after the agent apps, only
   when goodall holds ActivityWatch data from inside an ended work block on
   the days chosen; with none, the card, the lane, the table's row and the
   lines on Review are all missing, and nothing says none was found. It
   follows the dates as they change. It gives the time at the keyboard, an
   "Include ActivityWatch" box, ticked to begin with, the number of
   applications, and the time in the three busiest; applications goodall has
   no name for in the export (`other_application`) are one line, "Other
   applications", never named. Unticked, the card stays and says "Left
   out", and the lane, the table's row and Review's "In the export" line
   are gone, and the export holds none of it. The figures are the export's:
   `history_share.activity_for_page` calls
   `work_block_activity.activity_recorded_on_this_mac`, the function
   `goodall export metadata --activity` uses, and rounds each day's seconds
   as the export does, so the page only adds the days chosen. ActivityWatch
   is not an agent app (it is not in `page_agent_apps.js`) and its time is
   not a step: it is not counted in steps, cannot be highlighted and is not
   found by the search.
4. **Mark areas of special concern**: the steps of those days at two levels
   at once (goodall-fxs6; see "The timeline at two levels" below). With
   ActivityWatch data in the days, the overview has a lane under the agents'
   lanes (time at the keyboard filled, time away outlined) and a chip, "Your
   own activity during your work blocks", that shows or hides it; the lane is
   not drawn when there are more than three days, where each row is one thin
   lane, and only hours the steps' rows show are drawn. The person
   reads and searches them and highlights what was part of what went wrong,
   or goes on without (goodall-2mw8). A highlight is a step or a range of
   steps, and a person makes as many as they need, which need not touch.
   Highlighting a step right next to a highlight grows that highlight (and
   joins two that now touch); highlighting the first or last step of a range
   again shortens it, and highlighting its only step, or a step inside it,
   removes the whole highlight. Highlights are numbered in the order made;
   the list at the bottom shows each with its own context, how far before its
   first step and after its last to share (5 minutes up to everything), which
   the person widens or narrows per highlight. Each highlight is written as a
   `[[highlight]]` (format below). The titles of the screens already
   completed in the line of steps go back to them. Each highlight in the list has
   an optional "Note (optional)" box, saved as `note` in its `[[highlight]]`
   (nothing is saved for an empty box) and shown on Review after "Your note:".
   A note that looks like a key or a secret reference, or runs past 1000
   characters, is a problem the page names under its box and blocks "Next", as
   the statement is. When two highlights join, both notes stay, the earlier first.
   Only the highlight being worked on is open in the list. The others are one
   line each, with their note and an Edit button that opens them instead.
5. **Choose export format**: one table, "How much to share" (goodall-kmq9;
   `docs/export/metadata-export.md`, "The tiers"). Each format is a column,
   lowest first, headed by its radio and its name; each thing a format can
   include is a row, marked ✓ or ✗ under each format (the marks read
   "Included" and "Not included" to a screen reader), so nothing a later
   format shares with an earlier one is said twice.
   "Metadata with export notes" is chosen to start with. "Metadata with
   export notes and contemporaneous notes you added during work blocks" is
   a column only when the days chosen hold a note or a marked mistake
   recorded with goodall, and its row says how many ("The 3 annotations (2
   notes and 1 mistake marked) you recorded on the days selected, redacted
   to protect privacy.": the days choose them, not the folders ticked). With none, as for
   history from before goodall was installed, neither the column nor the
   row is shown, and a person who had chosen it is back on the first
   format. The page is given each annotation's kind and day
   (`notes_and_mistakes` in the history written beside the page) and never
   its words. "Redacted records of highlighted steps, metadata only for the
   rest of the selected range." (goodall-q55e, goodall-3upe) makes the
   export with `--highlighted-records`, which also holds the annotations,
   and is a problem on this screen until a step is highlighted ("Highlight
   the step where it went wrong, or choose another format: this one shares
   only the records of the steps you highlight."). "A redacted record" is a
   column whose radio cannot be chosen ("Not built yet for history."),
   because `goodall export scout --redact` reads an eval's records. With
   ActivityWatch data in the days, and it not left out, a row after the first
   reads "Your own activity from ActivityWatch during your work blocks: which
   application was in front, and when you were away.", ✓ under every format.
6. **Review**: the evidence header as far as the answers say it, what goes
   and what stays, and the Make the export button, which cannot be pressed
   again while the export is being made and can be when it could not be.
   "In the export" starts
   with "What you wrote in this export summary, first in the export", then
   the metadata in one line, counted from the answers ("Metadata about 100
   steps across 3 agent apps"). The annotations of the days chosen are
   listed there when their format is chosen. Otherwise "Excluded from the
   export" names notes and mistakes, whether or not these days hold any.
   With ActivityWatch data in the days, "In the export" also says "Your own
   activity from ActivityWatch during your work blocks: 5 h 10 min in 3
   applications and others" and "Excluded from the export" says "Window
   titles and web addresses from ActivityWatch"; with it left out, "Left out:
   ActivityWatch" is among what was left out instead. The evidence header's
   "Who acted" is unchanged: the export's header does not mention activity.
7. **Done**: a page goodall writes once the export is made, at
   `~/goodall-exports/<folder name>.summary.html`: where the export is, a link that
   opens its folder, and what it holds. How the export opens is in its README
   and is not repeated here. When the export holds annotations, they follow under "Annotations you
   recorded during goodall work blocks", each as the export has it,
   redacted, labeled "Note, written at the time" or "Mistake marked at the
   time".

Nothing is listening behind the page, and reading the history takes a minute
or more, so the page opens first (goodall-kei4). The first screen shows a
progress bar and words ("Reading your history: 412 of 1,987 sessions.") inside
the choice to share history, which can be chosen at once: it then shows that it is
chosen and loading, and opens by itself when the history arrives. Meanwhile `goodall onboard` reads on a
thread of its own (`history_reading.py`), and keeps two script files in the
page's private folder, `goodall-history-progress.js` and `goodall-history.js`,
and the page loads them again every second or so, because a page opened from
a file can load a file beside it and hear nothing else. If the files cannot be loaded five times running,
or the reading fails, the page says so in an
error line and offers the other choice. The
page's Content-Security-Policy then allows script files from disk (`file:`,
which a browser matches by scheme alone) and still loads nothing from a
network. After Make the export the same files say when the export is being
made and when it is made, so the answers file the browser saves is not taken
for the result.

Everything screens 3 and 4 show is written into the second file: each session, thread and conversation of the
history on this Mac with its folder and active days, and each day's steps, read the
way `goodall timeline --since --until` reads them (at most 3000 steps; the
page says when there are more), each with its contents. The clicks stay in
the browser until Make the export saves an answers file with
`starting_point = "history"` (format below). Goodall writes the incident file
(`docs/export/evidence-header.md`, version 4), with each highlight as a
`[[highlight]]`, its note as its `note`, and its context as its
`[highlight.window]`, and runs
`goodall export metadata` with the ticked folders as `--repo`, the days as
`--since` and `--until`, and the incident file. The export holds every
step of the range chosen; the highlights and their windows mark the
steps to look at and cut nothing (goodall-5cxp). The highlights screen,
What leaves and the Done page each say how many steps go in the export
and how many of them are highlighted. Terminal shows the summary,
evidence header first, then where the export is; the Done page opens and
says the same.

Everything goes in `~/goodall-exports/` (goodall-q55e). The export is a
folder of its own, named from a few safe characters of the person's words
and the days, such as
`the-agent-deleted-the-staging-database_2026-12-02_to_2026-12-03`: the
folder to zip and send, which holds the export alone. Beside it are the
incident file, `<folder name>.incident.toml`, and the Done page,
`<folder name>.summary.html`. The incident file stays out of the folder
because it holds the person's words before redaction and the records'
paths, which hold project folder names. Running again with the same words
and days replaces that export.

The metadata export can include folders but not leave them out, so unticked
folders are simply not passed; ticking the work goodall could not place needs
every folder ticked. Both are about the agent apps that go: the folders of
one left out are not asked about. A file that asks for the redacted record
writes the incident file, shares nothing, exits 1 and says to choose a
format that can be chosen; one that asks for the redacted records of the
highlighted steps and highlights none does the same, and says to highlight
a step or choose another format. With that format, the Done page says how
many steps' records the export holds, and no longer says that no prompt or
reply is in it.
`goodall onboard --answers` does not take a history file.

The history answers file:

```toml
schema_version = 1
one_time_code = "..."
starting_point = "history"
since = 2026-12-03
until = 2026-12-03                # optional: left out, every day to now
sharing_level = "metadata"        # or "notes_and_mistakes" or "redacted_highlights"; "redacted" is not built yet

[folders]
include = ["/Users/example/code/garden-planner"]
include_unplaced = false
agent_apps_left_out = []          # optional: any of "claude", "antigravity" and "codex", but not all three

# Written only when the days chosen hold ActivityWatch data inside work blocks. An older file has none: false.
[activity]
include = true                    # true or false

[incident]
statement = "The agent deleted the staging database and its backups."
discovered_on = 2026-12-03        # optional
environment = "A staging copy of a small web app"   # optional
lost = "Three days of test orders"                  # optional
can_be_undone = "no"              # yes, no or unknown
recovered = "partly"              # yes, no, partly or unknown

# Optional, and as many as were made (at most 50), in the order they were
# made: a step, or a range of steps, highlighted, each by its event address,
# with the context to share around it. Either time may be left out, for the
# whole of the days chosen on that side.
[[highlight]]
first = { kept_in = "codex_home", path = "sessions/2026/12/03/rollout-2026-12-03T14-00-00-example.jsonl", position = 11, kind = "tool_call" }
last = { kept_in = "codex_home", path = "sessions/2026/12/03/rollout-2026-12-03T14-00-00-example.jsonl", position = 15 }   # optional: for a range
note = "Here it ran the migration against staging."   # optional: the person's own words about this highlight, at most 1000 characters
[highlight.window]
started_at = 2026-12-03T18:05:37Z
ended_at = 2026-12-03T18:35:37Z
```

The page as it was before highlights saves, in place of `[[highlight]]`,
marked steps and one window around them all. Goodall reads each marked
step as a highlight with that window. A file gives one shape or the
other, never both:

```toml
[[moment]]
kept_in = "codex_home"
path = "sessions/2026/12/03/rollout-2026-12-03T14-00-00-example.jsonl"
position = 11
kind = "tool_call"

# Optional: the context to share around the marked steps. Either time may be
# left out, for the whole of the days chosen on that side.
[window]
started_at = 2026-12-03T18:05:37Z
ended_at = 2026-12-03T18:35:37Z
```

### The timeline at two levels

Screen 4 shows the same steps twice, linked (goodall-fxs6):

- **The overview**, which stays at the top of the window: the whole range as
  a strip, one row for each day on the same clock, each step a tick in its
  application's color, so a busy stretch reads as a dense one. With up to
  three days each application has a lane of its own; with more, a row is one
  thin lane. A dot with a line marks each step the search matches, a numbered pin
  each highlight, a shaded band each highlight's context, and a box the part of
  the list now on screen. Clicking or dragging on a row moves the list to
  the nearest step at that time.
- **The list**: the steps in stretches of one application. A step opens to
  show its contents, read from its raw record when the page was written and
  cut to 1500 characters with a line saying it is shown in part
  (`history_step_contents.py`). Each has a Highlight button, which says
  "Highlight 2" once the step is in highlight 2.
- **Search** is over the text in the page: a step matches when its contents,
  what it was or its application hold every word typed, in any case. The
  steps that match are opened with the words marked, and each run of steps
  between them is folded into one line. Highlighted steps stay listed.
- **The tray**, which stays at the bottom: the numbered highlights, each with
  a button that shows it in the list, one that removes it, and its own
  **context to share**: how far before its first step and after its last,
  each stepped through 5, 15 and 30 minutes, 1, 3 and 6 hours, and everything
  in the days chosen. A new highlight opens at 15 minutes each side. The
  steps inside a highlight's context are tinted in the list, with a line
  where it starts and where it ends that says which highlight it belongs to.
  Each highlight has a look of its own (`highlight-look-1` to `-4` in
  `setup_page.html`, then again from the first): the same color on its steps,
  its context, its pin and its line in the tray, always beside its number. With no highlight there is no window,
  and the whole of the days chosen goes. Review lists each highlight with
  its context.

The page holds transcript text, where before it held only times and kinds
of step. It is the person's own history on their own Mac, in a page only
their account can read, in a folder that is deleted when `goodall onboard`
ends, and never in `~/goodall-exports`. The export gains none of it:
the answers file carries addresses and times, and `goodall export metadata`
keeps no text.

The code is `src/goodall/surfaces/history_share.py` and
`history_summary_page.py`, and in the page `setup_page_history.js` (the
counts, the checks and the answers file) and `setup_page_wizard.js` (the
screens). Tests: `tests/surfaces/test_history_share.py`,
`test_history_share_script.py` and the wizard's screens in
`test_setup_page_accessibility.py`. Check by hand: both buttons, Back and Next
on every screen, a key typed into "What happened" is refused, a day chip
changes the range, unticking a folder drops its steps from screen 4, a
search opens the steps that match, a click on the overview moves the list,
the context steppers move the band, and the
Done page's link opens the folder.

## What happens

1. Goodall writes the page, with a **one-time code** in it, into a new
   folder only your macOS user account can open, and opens it with `open`,
   so it appears in your default browser.
2. You answer on the page and press **Finish setup**. The page checks your
   answers as you type, but it cannot look at your Mac, so it cannot tell
   whether a folder exists.
3. Your browser saves your answers as `goodall-answers.toml` in your
   **Downloads folder**, `~/Downloads`. The file holds no secrets: only
   references into 1Password ([answers-file.md](../setup/answers-file.md)).
4. The waiting `goodall onboard` finds the file, checks it carries the
   page's one-time code, shows every change it will make and makes them,
   exactly as `goodall onboard --answers` does. It reports in the terminal;
   the page cannot show the result.

Goodall removes the page and its folder when it ends. It leaves the answers
file where your browser saved it: it is yours. Keep it to set up the same way
again with `goodall onboard --answers`, or delete it.

## While it waits

- It looks in `~/Downloads` once a second, for up to 60 minutes, and says
  every 10 minutes that it is still waiting. Then it stops, changes
  nothing, and says what to do next.
- **Control-C** stops it at any moment. While it is still waiting, nothing
  has changed. If you press it while goodall is making changes, each change
  is made in one step, and running `goodall onboard` again is safe.
- If goodall **refuses the answers** (a record repo folder that already
  holds files, say), it says why and keeps waiting. The page is still open
  with every answer in it: change the one answer and press Finish setup
  again. Your browser saves the second file as `goodall-answers (1).toml` or
  `goodall-answers-2.toml`, and goodall finds that too.
- If a run **stops part way** (a mistyped password, say, or Control-C
  while a command runs), goodall ends and gives one command:
  `goodall onboard --answers '<the saved file>'`. It carries on with the
  answers your browser already saved, so you do not fill in the page
  again. Plain `goodall onboard` would open a new page. That page would be
  empty when the answers were for an eval account that does not exist yet.
- **An answers file from an earlier run** lying in `~/Downloads` carries
  another code, so goodall leaves it alone, and says so once.

## If your browser saves somewhere else

A page opened from a file can only hand the browser a download; no browser
lets it choose the folder (the File System Access API that could is missing
from Safari and Firefox). Safari, Chrome and Firefox save to `~/Downloads`
unless you changed that, or they ask each time. If yours asks, choose
Downloads. If it saved the file somewhere else, either move it into
`~/Downloads` while goodall waits, or stop goodall with Control-C and run:

```
goodall onboard --answers ~/Desktop/goodall-answers.toml
```

An answers file given with `--answers` needs no one-time code.

## Running it again

Onboarding is safe to run again. The page opens with what is already set up
on this Mac filled in: your account mode, contributor id, main workstream,
folders, the secret references in the env file, and the eval already on this
Mac. Pressing Finish setup without changing anything leaves every file
unchanged, and goodall says "Nothing to change". `goodall settings` (below)
reopens the same page with your current answers.

## Settings: `goodall settings`

```
goodall settings          # opens the page with your current answers, waits, applies what changed
goodall settings --plan   # the same, but only shows the changes
```

This is what the menu bar icon's **Settings…** item runs
([menu-bar-icon.md](menu-bar-icon.md)). It opens the same page with this
account's current answers filled in, waits for the file the page saves,
and applies it exactly as `goodall onboard` does, including the one-time
code and the plan shown first. The page is a little different: it has no
"new eval" choice and no steps to do before the page, its first section is
**Workstreams**, and its button says **Save settings**. Its first use is
registering a new workstream.

**What a settings run may change.** It is `goodall onboard` with the eval
already on this Mac, plus one thing it may do to `eval.toml`, which
onboarding otherwise never writes for an existing eval:

- It may **add workstreams** to the eval config's `workstreams` line, and
  nothing else in `eval.toml`. Every other line, comment and blank line stays
  byte for byte as written, and a comment at the end of the workstreams line
  stays too. New names go at the end, in the order you added them.
- It **never removes or reorders** a workstream: work blocks already
  recorded name theirs, and the eval config is published with the record.
  The page gives no way to remove one, and goodall refuses answers that leave
  one out. To retire a workstream, edit `eval.toml` by hand and commit.
- It **commits** that change in the record repo, as its own commit touching
  only `eval.toml`, with a message naming the workstream. It never adds a
  remote and never pushes (ADR 0023). If `eval.toml` has uncommitted edits
  of yours, goodall refuses, so its commit never carries them; commit or
  undo them and run it again.
- If the workstreams are not one whole line above the first `[table]` (a
  list spread over several lines, say), goodall leaves the file alone and
  says to add the name by hand.
- It may **add or remove ActivityWatch** (goodall-jc2b), under its own
  heading, **ActivityWatch**, in a separate account and in Try it out
  alike (ADR 0021, amended 2026-12-12, and the owner's word of 2026-12-13).
  In Try it out the words say that goodall keeps only what ActivityWatch
  recorded inside work blocks and that the person keeps ActivityWatch open,
  because goodall starts and stops none there. The page shows the same
  words the setup page shows for the question, what it records and how to
  pause it, with
  the checkbox set as the eval config has it. It does not edit the eval
  config itself. When the saved choice differs from the eval config, goodall,
  after applying the rest of the answers, runs `goodall activitywatch add`
  or `goodall activitywatch remove` (`src/goodall/surfaces/settings_activitywatch.py`)
  and shows what that command shows. A choice that matches the eval config
  runs nothing, and `goodall settings --plan` says which command it would
  run and runs none. The commands' own rules hold: one commit touching only
  `eval.toml`, a refusal when it has uncommitted edits, and `remove` leaves
  everything ActivityWatch recorded alone. A failed command exits `1` and
  names the same next step it does when run by hand; running `goodall
  settings` again is safe.
- Everything else (local settings, the env file, the hooks) follows the
  answers as `goodall onboard` does, and an unchanged one is reported
  "unchanged". Saving without a change says "Nothing to change". The new
  workstream can be your main workstream in the same save.

The page carries the full list as an `[existing_eval]` section of the
answers file ([answers-file.md](../setup/answers-file.md)), so the same change works
from `goodall onboard --answers`. The ActivityWatch choice is saved there too, as
`activitywatch = true` or `false`, but only `goodall settings` acts on it:
`goodall onboard --answers` ignores it, so by hand run `goodall activitywatch add`
or `goodall activitywatch remove`.

**Not set up yet.** `goodall settings` in an account where goodall is not
set up (no local settings, or an eval config it cannot read) opens nothing,
says to run `goodall onboard`, and exits `1`.

**No terminal in sight.** From the menu bar there is no Terminal window:
what goodall prints goes to the icon's log
(`~/Library/Logs/goodall/menu-bar-icon.log`) when the command ends, which
for a command that is still waiting is later. So after you press **Save
settings** the page itself says what happens: goodall applies the file
within a second or two, there is nothing more to do, choosing Settings…
again shows what is saved, and answers goodall refuses keep it waiting for a
corrected file. The page cannot show goodall's result; it has no server
behind it (ADR 0012).

## What the page says before it asks

A new person decides on this page whether to let goodall record their
work. So above the first question it says what goodall does with that work
and what it never does:

- It records during a work block, which the page explains, and the menu
  bar icon shows when. A conversation with an agent that is continued in
  one is copied whole, including the part from before. That is the one way
  something from outside a work block reaches the record (ADR 0034).
- It keeps conversations with agents, Claude Code's telemetry and notes,
  and the title and web address of the window in front only with
  ActivityWatch, which records for as long as it runs.
- The record stays on this Mac. Setup commands that download software are
  listed first, and agents still talk to their providers. One exception,
  off until the person turns it on under "Model-written summaries": when
  they ask for a summary of a work block, goodall has their own Claude Code
  send that work block's conversations and notes to the company that runs
  the model they named (ADR 0038).
  An export holds Claude Code conversations in full. Redaction is by
  pattern, only when asked for, and misses names and context
  (`docs/export/redaction-rules.md`), so the page says to look through an
  export before sharing it.
- It never asks for a password or a key. A secret pasted into a
  conversation is in the copy of that conversation.
- `goodall delete` and `goodall teardown` undo it.

`tests/surfaces/test_setup_page_promises.py` names the invariant, ADR or
command behind each line: change a line only together with the behavior.

The eval account choice says what the account is and what goodall records
there: the work done in that account, and not the work done in your own.
It says nothing about what an agent in the account can or cannot read.

The rules these words follow are in
`docs/strategy-briefs/human-maintained/storytelling-context.md`, under
"Style guidance".

`goodall settings` leaves the block out.

## What the page asks

The page asks a new person only what they must decide, in words they know
(the owner's onboarding pass of 2026-12-04, goodall-ayy.38 and
goodall-ayy.39). On the page an eval is a **project**, or a **recorded
project** where that is clearer; the eval account is "a separate account"
or "the account for this project"; the construct is "what you want to
learn"; and the record repo is "the record". This document, the code and
`GLOSSARY.md` keep the terms. `tests/surfaces/test_setup_page_asks_less.py`
holds the page to it.

- **How you will record**: an eval account (dedicated account mode, the
  recommended one) or **Try it out** (mixed account mode) in an account you
  also use for other things (ADR 0021).
- **A new eval, or the one already on this Mac.** There is no "join": the
  record repo is local to this Mac and never pushed (ADR 0023).
- For a new eval in an eval account: **whether goodall creates the eval
  account**. "Create it for me", with the new account's short name, is
  for a page opened from an administrator account; "I already made it, and
  am signed in to it" is for a page opened from an eval account made by
  hand. Goodall asks which kind of account it is running in (`id -Gn`, as
  the administrator install does) and writes it into the page's starting
  answers: an administrator account starts on "Create it for me", a standard
  account on "I already made it", and the page says why. The other choice
  stays possible but shows a note, and so does "Try it out" in an
  administrator account (as `goodall doctor` warns, ADR 0021). When goodall
  cannot tell, the page asks, as it did before. See below.
- For a new eval: its name, a one-sentence description, its workstreams,
  its construct, and, in an eval account, whether it includes
  ActivityWatch. It does not ask which repositories the work is in:
  whatever is cloned or made in the account is recorded.
- About you: your display name, contributor id and main workstream. A new
  eval starts with three workstreams and the first, engineering, already
  chosen as yours, so the page does not open with that answer missing.
- **Model-written summaries** (ADR 0038): whether a model may write a
  summary of a work block when you ask for one, and which model. Off until
  turned on. Its text says what is sent and to whom: the words of every
  agent conversation in the work block, whichever company's agent it was
  with, and your notes, to the company that runs the model, through your
  own Claude Code; so that company sees what you asked your other agents
  too. Window activity goes as counts and application names only. It is
  saved as `[remote_model]` in the answers file
  ([answers-file.md](../setup/answers-file.md)) and, in local settings, as
  `remote_model`. The work blocks page asks the same question when you ask
  for a summary while it is off.
- **Time limit for a work block**: the longest a work block may run, in
  minutes, from 15 to 1440 (a day), or 0 for no time limit
  ([work-block-endings.md](../capture/work-block-endings.md), "The time
  limit"). A text box labeled "Longest a work block may run, in minutes".
  Left empty it is saved as nothing, so the setting stays as it is: 120
  minutes in mixed account mode, off in dedicated; the help text under the
  box says which. A length is saved as `[work_block] time_limit_minutes` in
  the answers file and, in local settings, as
  `work_block_time_limit_minutes`; the box shows the length already there.
  A length outside the range, or not a whole number, shows a problem line
  and holds Finish setup back.
- For the eval already on this Mac: where its record repo and log
  directory are.

It does not ask, for a new eval:

- **Where the record repo and the log directory go.** The answers file it
  saves names `~/evals/<name>-records` and `~/evals/<name>-logs.noindex`,
  and goodall makes both. An answers file written by hand can name other
  places, such as an external drive.
- **API keys.** A person on a subscription needs none. `goodall settings`
  asks, later, and starts with one key, not one for each workstream.
- **To tick off steps done elsewhere.** A reminder is plain text; a
  checkbox is only for an answer that changes what goodall does.

`goodall settings` shows the about-you, where, and API keys questions and
the workstreams of the eval already here.

It does not ask ActivityWatch's own port: goodall onboard gives the
account's ActivityWatch port 5610 and records the identifier it reports, by
itself ([answers-file.md](../setup/answers-file.md), "ActivityWatch"). When
ActivityWatch is not on the Mac, the administrator install has Homebrew
install it ([administrator-install.md](../setup/administrator-install.md),
"Installing ActivityWatch"); its macOS permissions are still granted by the
person. An eval's choice of ActivityWatch can be changed after setup with
`goodall activitywatch add` and `goodall activitywatch remove`, which ask
nothing in the terminal; a choice on the settings page is not built yet
(goodall-jc2b).

### "Create it for me": the eval account that does not exist yet

With "Create it for me", the page is answered in the administrator account,
and the answers file it saves gains an `[eval_account]` section
([answers-file.md](../setup/answers-file.md)). `goodall onboard` then runs the
**administrator install** ([administrator-install.md](../setup/administrator-install.md))
instead of setting up the account the page is open in. What changes on the
page:

- **Which answers are about which account.** The new account's short name
  is about the administrator install. Everything else (the eval, you, the
  folders, the secret references) is about the new eval account, whose
  first sign-in sets itself up from a copy of these answers.
- **Folders are written with `~/`.** The record repo and the log directory
  go in the new account's home folder, and `~/` means that home at its
  first sign-in. The page, and goodall, refuse a folder written any other
  way.
- **The hooks run the goodall installed for every account**, so the page
  leaves out this account's own goodall.
- **The page lists no files.** Under "When you finish" it says that
  goodall lists every change and every command in Terminal before it runs
  one, and that nothing is set up in the account the page is open in. The
  plan in Terminal is the one a person agrees to (ADR 0022).
- **What happens next**, as the page says after Finish setup, in numbered
  steps it scrolls into view:
  1. Terminal lists every change and every command before it runs one. If
     it shows nothing new, the browser saved the file somewhere else.
  2. `Password:` there is macOS asking for the password you sign in to
     this Mac with. Terminal says, just above the prompt, whether anything
     has changed by then.
  3. The last step asks for two passwords: that one, and a new one for the
     new account, with advice on choosing it.
  4. Then sign out and sign in to the new account. After macOS's own setup
     screens, goodall finishes setting it up by itself, opens a log of
     what it did, and starts recording.

  If a step fails, Terminal or that log says what to do next. None of this
  has been tried on a real Mac yet (administrator-install.md lists what to
  check).
- If goodall refuses the install before changing anything (this is not an
  administrator account, say, or an account already has the name), it says
  why and keeps waiting, as for any refused answers.

## Checking the page by hand

The tests run the page's answers-and-checks code with the JavaScript macOS
comes with, and read what it would save back through goodall's own reader
(`tests/surfaces/test_setup_page_script.py`). They cannot see the page drawn or a
browser saving the file. **Not yet confirmed** in a real browser; to check,
in a scratch macOS user account or with `HOME` pointed at a scratch folder:

- [ ] Run `goodall onboard`. The page opens in Safari and in Chrome, with
      the binoculars and the khaki and forest colors, light and dark.
- [ ] Fill in a new eval and press Finish setup. The file arrives in
      `~/Downloads` named `goodall-answers.toml`, not
      `goodall-answers.toml.txt`, and the terminal picks it up within a
      second or two.
- [ ] Press Finish setup a second time. Note whether the browser asks to
      allow a second download.
- [ ] The browser's developer console shows no errors and no blocked
      requests.
- [ ] With VoiceOver on (Command-F5), each field is announced by its
      title and help text: the account mode choices as "An eval account"
      and "Try it out", not "dedicated" and "mixed"; checkboxes by their
      sentence, not "on"; text boxes by their title, not their placeholder.
      `tests/surfaces/test_setup_page_accessibility.py` checks the names in the HTML
      the page draws, but not what a screen reader makes of them.
