# The menu bar icon

Goodall puts one icon in the Mac's menu bar (ADR 0024). It is the recording
indicator: it shows, for as long as you are signed in, whether goodall is
recording. Its menu is the way to start, pause and stop a work block, and to
write a note, without a terminal.

This page describes the first version: what it shows, the command it reads
its state from, how to build and try it by hand, and what is not built yet.
**It is not installed by anything yet.** Until onboarding installs it, the
only way to see it is to build it yourself, as below.

## What it shows

| Look | Meaning |
| --- | --- |
| Orange binoculars with a filled dot in each lens | Goodall is recording. |
| Binoculars with an upright bar in each lens | Recording is paused. Goodall is not recording. |
| Binoculars with empty lenses | Goodall is not recording. |

The icon shows no running time. Hold the pointer over it, or open the menu,
to read which workstream is being recorded and since when.

A `!` beside the icon means the last thing you chose from the menu did not
work. It goes away when you open the menu.

A `⏱` beside the icon means the work block's time limit is five minutes away
or less: recording stops soon. The first line of the menu then names the stop
time, such as "Recording research since 09:30. Stops at 10:30." It goes away
once you choose either choice under **Keep recording** (the first moves the
stop a whole time limit later, the second removes it) or the work block ends. It is there for a person who turned goodall's
notifications off, or whose Focus mode hides them.

A gray line under the status line, "Goodall's hooks are turned off. To turn
them back on, delete ~/.config/goodall/hooks-off.", means the hooks-off file
turns every goodall hook off: nothing checks your prompts, and a work block
hears of no activity. It appears within a minute of the file being made, and
goes when it is deleted.

## The menu

| Item | The one command it runs |
| --- | --- |
| A gray status line, such as "Recording research since 09:30" | none |
| **Record work block** ▸ one item per workstream, your main workstream first | `goodall start --workstream NAME` |
| **Pause** | `goodall pause` |
| **Stop recording** | `goodall stop` |
| **Keep recording** ▸ **For another 2 h, until 15:47** and **Until I stop**, only while the work block has a time limit | `goodall keep-recording --json`, or `goodall keep-recording --until-stopped --json` |
| **Add note…** | `goodall annotate --page` |
| **Mark mistake…** | `goodall mistake mark --page` |
| **Activity…** | `goodall activity` |
| **Settings…** | `goodall settings` |
| **Update goodall to 0.2.0**, only while a newer version exists and goodall is in your home folder | `goodall update` |
| **Update available…**, only while a newer version exists and goodall is installed for every account | `goodall update --page` |
| **Quit goodall** | `goodall stop` if goodall is recording or paused, then the icon leaves |

- Items that make no sense right now are gray: you cannot pause when nothing
  is recording, or record while a work block is already active.
- While a command runs, the first line says what it is doing ("Preparing to
  record…", "Pausing…", "Stopping…") and every item is gray, so a second
  click starts nothing. **Add note…**, **Mark mistake…**, **Activity…**
  and **Settings…** are the exceptions, below. An open menu changes to the new state as soon as goodall has said
  what the command changed.
- The menu never asks a question, and it never opens a window or a dialog.
  The three items that need answers each open one of goodall's own pages in
  your browser instead (ADR 0030), and **Activity…** opens a fourth page,
  where you look back over your record and can continue to an export.
- **Keep recording** opens two choices, in the menu whenever recording a work
  block that has a time limit, not only inside the five minutes: a person
  who sees the limit coming may extend early. **For another 2 h, until
  15:47** adds the time limit again, as the button on the warning
  notification does; its words are the work block's own limit and the new
  stop time in local time. **Until I stop** removes the time limit for this
  work block only, so it records until you choose **Stop recording**; the
  idle limit (three hours with no activity) still ends it by itself. Either
  choice holds the menu while it runs ("Keeping recording…"), and a failure
  shows the usual `!` and log line. Once you choose **Until I stop**, the
  item leaves the menu, because there is no time limit left to extend.
  Each choice adds the full time limit, with no cap.
- **Quit goodall** stops any recording cleanly, exactly as **Stop recording**
  would, and then removes the icon. If stopping fails the icon stays, because
  goodall would still be recording with nothing on screen to say so. The
  icon comes back when you next run `goodall start`, and, once onboarding
  installs its LaunchAgent, when you next sign in.
- **Settings…** opens the setup page in your browser with your current
  answers filled in, which is how you add a workstream
  ([setup-page.md](setup-page.md), "Settings"). The command keeps waiting for
  the answers file the page saves, for up to 60 minutes, but the menu does
  not wait with it: Record work block, Pause, Stop recording and Quit goodall
  go on working, and the status line goes on showing goodall's state. Only
  Settings… itself is gray, under a gray line saying "Settings… is open in
  your browser.", until that command ends: a second click opens no second
  page and starts no second waiting command. If you closed the page without
  saving, the item comes back when the wait runs out; until then, run
  `goodall settings` in Terminal. The page says what to expect, because no
  Terminal window is open. If goodall is not set up in
  this account, the command stops at once, and counts as one that did not
  work: its message, which says to run `goodall onboard`, is in the log file
  named below.
- **Add note…** opens the **note form** in your browser, which asks for a
  note and the moment it is about ([note-form.md](note-form.md)). It is
  offered whenever goodall is set up in this account, whether or not a work
  block is running, because a note may be about a moment outside any work
  block. It behaves as **Settings…** does: the command waits up to 60
  minutes for the note the form saves, the rest of the menu goes on
  working, and only **Add note…** is gray, under a gray line saying "A note
  form is open in your browser.", until the command ends. A note form and
  the settings page can be open at the same time, each with its line. When
  the note is recorded the item simply comes back; nothing says so in the
  menu, because a command that works shows nothing. Whenever a note the
  form saved is not recorded, a notification, "Note not saved", says why,
  and the form stays good for a corrected note when the fix is in the note. If the wait runs out with nothing saved, the item
  comes back and counts as one that did not work, and the log says that no
  note was recorded. So a form closed without saving keeps **Add note…**
  gray for up to an hour; until then, run `goodall annotate` in Terminal.
- **Mark mistake…** opens the **mistake form** in your browser, which asks
  only for your words about what went wrong
  ([mistake-form.md](mistake-form.md)). The mistake is marked at the moment
  you chose the item; everything else about it starts as unknown, for
  `goodall mistake change` later (ADR 0039). It is offered whenever goodall
  is set up in this account, whether or not a work block is running: a
  mistake marked during one names it, and one may be marked outside any
  work block too. It behaves as **Add note…** does: it waits up to 60
  minutes without holding the menu, only **Mark mistake…** is gray, under
  a gray line saying "A mistake form is open in your browser.", and a
  mistake form, a note form and the settings page can be open at once.
  Whenever a mistake the form saved is not marked, a notification,
  "Mistake not saved", says why. An edit saved from the work block page that
  is not applied gets "Edit not saved", which names that page's own buttons.
- **Activity…** opens the **activity page** in your browser: time by
  application, agent sessions by tool, and your work blocks by day, with the
  notes and marked mistakes of each one you open
  ([activity-page.md](activity-page.md)). It is the one item for looking back
  over your record, in place of a separate Work blocks… item; the page of
  one work block's words and its mistake edits is still `goodall summary`
  ([work-block-page.md](work-block-page.md)). It is offered whenever goodall
  is set up in this account. The page continues to an export, so like the
  forms the command stays open, up to an hour, listening for the export it
  asks for; goodall builds the page first, which takes a few seconds for a
  long record. It does not hold the menu meanwhile, as **Settings…** does
  not: only **Activity…** is gray, under a gray line saying "Your activity
  page is open in your browser.", so a second click opens no second page. If
  it does not work, the menu says so as for any command, and
  `goodall activity` in Terminal gives the reason and the next step.

### Updating goodall

The item sits between **Settings…** and **Quit goodall**, with no separator of its own, and is not in the menu
while no newer version exists. There is no badge, no notification and no "Check for updates…" item: the daily check
(`goodall update --check`) keeps its answer in `update-check.json`, and `goodall icon-state` reads that file.

- **A home-folder install** shows "Update goodall to 0.2.0", with the real version. It runs `goodall update`, which
  holds the menu like Pause: the first line says "Updating goodall…" and every item is gray. It is gray while a
  work block is recording, because `goodall update` refuses then, and works while paused, because pausing ends the
  work block. When it works nothing is said and the item goes, because the next `icon-state` answer comes from the
  new goodall and finds the installed version equal to the newest one (`update-check.json` itself is not
  rewritten by `goodall update`, so its `update_available` is not trusted). When it does not work the menu shows the
  usual `!` and two gray lines, the item stays, and the log says why (a work block open, a clone with changes of
  your own). A clone already past the newest tag (someone pulled `main` and did not reinstall) is not moved back:
  goodall is reinstalled from where it stands, so the item does not come back.
- **An every-account install** shows "Update available…", which stays enabled while recording because it changes
  nothing. It runs `goodall update --page`, which opens a page, `update-page.html` in goodall's settings folder,
  headed "Goodall 0.2.0 is out", saying an administrator has to update goodall and giving, one to a line, the
  commands to run in the clone they installed from: `git fetch --tags`, `git switch --detach v0.2.0` and
  `scripts/install-for-every-account.sh`. When the browser does not open, the command exits 1, so the menu shows
  the `!`, and the log names the page's file. In a home-folder install `goodall update --page` refuses and says to
  run `goodall update`, since the page's words would not be true there.
- `goodall update` finds `uv` in its usual install places (`~/.local/bin`, `~/.cargo/bin`, Homebrew's folder,
  `/usr/local/bin`) as well as on the `PATH`, because the icon starts goodall with almost none. `git` is
  `/usr/bin/git`, which a program started with no `PATH` still finds.
- `goodall update` does not replace the icon program itself, `/Applications/goodall.app`, which only an
  administrator can change. The icon only runs goodall commands, so it keeps working with the new goodall; the
  administrator's script rebuilds it.

### When a command does not work

Nothing pops up. The menu gains two gray lines: which item did not work, and
where the details are. The icon shows a `!` until you open the menu. Everything
goodall printed is added to the log file
`~/Library/Logs/goodall/menu-bar-icon.log`, readable by your macOS user
account only. Goodall's own message is not shown in the menu because the menu
has room for a line, not a paragraph, and because those messages use words
the menu must not (ADR 0021). Running the same command in a terminal shows
the full message with its next step.

## Where the logic is

The icon is a small program written in Swift, because an icon in the menu
bar cannot be made with Python's standard library. Its source is two
commented files, written to be read by someone who does not know Swift:
[`menu-bar-icon/MenuModel.swift`](../../menu-bar-icon/MenuModel.swift) decides
what to show, and [`menu-bar-icon/main.swift`](../../menu-bar-icon/main.swift)
draws it and runs goodall (ADR 0025).

It decides as little as it can. It runs `goodall icon-state --json`, draws
what the answer says, and runs one goodall command per menu item. The words
of the status line, which items are enabled, the list of workstreams and
which is the main one all come from the Python (`src/goodall/surfaces/icon_state.py`).
To change what the icon says, change the Python. What the helper does
decide (the line shown while a command runs, the line shown while a page
waits for the person, when a failure shows, what Quit goodall does first,
and asking for notification permission only once per run) is in
`MenuModel.swift`, and
`tests/surfaces/test_menu_bar_icon_model.py` tests it by running it.

It asks goodall for the state:

- when it starts;
- whenever the folder named in `watch_folder` changes, which is how a
  `goodall start` typed in a terminal shows in the icon within a second;
- after every menu command;
- once a minute, in case a change was missed, and so that a work block left
  idle past the idle limit stops showing as recording.

Each minute, just before it asks, it also runs `goodall check-time-limit`
when the last answer said setup is usable. That command ends a work block
that reached its time limit or was left idle, and warns before the time
limit ([work-block-endings.md](../capture/work-block-endings.md)); the icon
decides nothing about it, and a failure goes only in the log.

Killing the helper ends nothing: a work block is a file in the log
directory, and goodall's telemetry receiver is a separate program.

## `goodall icon-state`

`goodall icon-state --json` prints one JSON document saying what the icon
should show. Without `--json` it prints the status line as text.

It is a command of its own, and the icon does not use `goodall status`,
because `goodall status` settles what earlier work blocks left behind: it
can close a forgotten work block, commit to the record repo and copy agent
sessions. The icon asks every minute without anyone asking it to, so its
command **only reads**. It writes no file, starts no program, and closes
nothing. A flag on `goodall status` would have given one command two
promises, two exit code rules and two documents.

Exit code: `0` when goodall can be used in this account, `1` when it cannot.
The document is printed either way.

```json
{
  "schema_version": 1,
  "state": "recording",
  "status_line": "Recording research since 09:30",
  "account_mode": "dedicated",
  "work_block": {
    "id": "20261116T093000Z-ada-lovelace-1a2b3c4d",
    "workstream": "research",
    "started_at": "2026-11-16T09:30:00Z"
  },
  "paused_work_block": null,
  "workstreams": [
    {"name": "research", "main": true},
    {"name": "engineering", "main": false}
  ],
  "enabled": {"record_work_block": false, "pause": true, "stop_recording": true, "add_note": true, "mark_mistake": true, "work_blocks": true, "keep_recording": true, "update": false},
  "time_limit": {"stops_at": "2026-11-16T10:30:00Z", "near": false},
  "setup": {"usable": true, "reason": null},
  "watch_folder": "/Volumes/EvalLogs/goodall-pilot/work-blocks",
  "ask_notification_permission": true,
  "hooks_off": false,
  "hooks_off_line": null,
  "update": null
}
```

| Key | What it holds |
| --- | --- |
| `schema_version` | `1`. Raised when a key changes meaning or goes away. |
| `state` | `recording`, `paused` or `not_recording`. A work block left idle past the idle limit is `not_recording`, as it is for the prompt gate; this command leaves it for the next `goodall start`, `stop` or `status` to close. |
| `status_line` | The first line of the menu, in words for a person. Times are in this Mac's local time. |
| `account_mode` | `dedicated` or `mixed`, from local settings. `null` when setup is not usable. |
| `work_block` | While recording: the active work block's `id`, `workstream` and `started_at` (UTC). Otherwise `null`. |
| `paused_work_block` | While paused: the paused work block's `id`, `workstream` and `paused_at` (UTC). Otherwise `null`. |
| `workstreams` | Every workstream in the eval config, as `name` and `main`. The contributor's main workstream is first and is the only one with `main` true. Empty when setup is not usable. |
| `enabled` | Which menu items make sense now: `record_work_block`, `pause`, `stop_recording`, `add_note`, `mark_mistake`, `work_blocks`, `keep_recording`. `keep_recording` is true while recording a work block that has a time limit you have not removed. `add_note`, `mark_mistake` and `work_blocks` are true whenever setup is usable, recording or not. All false when setup is not usable. |
| `time_limit` | While recording a work block that has a time limit: `stops_at` (UTC, the deadline as it stands, moved by each Keep recording), `near`, true when that is within the five minutes the warning notification uses (one constant, `WARNING_BEFORE`), and `keep_for_label`, the words for the first Keep recording choice, such as "For another 2 h, until 15:47". Otherwise `null`; a paused work block has none, and neither has one whose time limit you removed with **Until I stop**. When `near`, `status_line` ends "Stops at 10:30." in local time. |
| `setup` | `usable` is false when goodall cannot record in this account at all, for example with no local settings or an unreachable log directory. `reason` is then one sentence for a person, which points at `goodall status`; otherwise `null`. |
| `watch_folder` | The folder whose changes mean "ask again": the one holding `active-work-block.json` and `pause.json`, or, before the first work block has made that folder, the log directory it will appear in. `null` when setup is not usable. |
| `ask_notification_permission` | `true` when setup is usable, `false` otherwise. The first time the helper reads `true` in a run, it asks macOS whether goodall may show notifications (see "Notifications" below). |
| `hooks_off` | `true` while the hooks-off file (`~/.config/goodall/hooks-off`) exists, so goodall's hooks do nothing: no prompt is checked and no heartbeat is left (docs/capture/claude-code-hooks.md). Read whether or not setup is usable. |
| `update` | `null` while no newer version is known; otherwise `{"newest_version": "0.2.0", "install": "home_folder", "label": "Update goodall to 0.2.0"}`. `install` is `home_folder` (the item runs `goodall update`) or `every_account` (it runs `goodall update --page`, and `label` is "Update available…"). `enabled.update` is false while recording in a home-folder install, and true otherwise. Read whether or not setup is usable. |
| `hooks_off_line` | While `hooks_off`, the gray line the menu shows under the status line, such as "Goodall's hooks are turned off. To turn them back on, delete ~/.config/goodall/hooks-off."; otherwise `null`. |

Nothing in `status_line` or `setup.reason` says "eval": the icon shows them
as they are.

## Notifications

The helper also shows goodall's notifications, under goodall's own name.
Goodall shows one whenever recording starts or stops without the person's
own command: signing in or out, a script or schedule, or goodall closing a
work block by itself ([work-block-endings.md](../capture/work-block-endings.md) lists
each and its words). A menu item is the person's own command, so starting
or stopping from the menu never causes one, with one exception: when
**Record work block** leaves ActivityWatch not recording, goodall shows
"ActivityWatch is not recording", because the menu shows only commands that
failed and this one succeeded (ADR 0021, amended 2026-12-01). Two more are
about a note, not a work block: whenever a note the note form saved is
not recorded, for any reason, it shows "Note not saved" with the reason in a
few words and what to do next, because nothing else would reach the person
while the command waits (owner decision on lukert33/goodall#119); and "Note
not committed" when git would not commit one, because that note is in the
record repo and "not saved" would lead the person to write it twice
([note-form.md](note-form.md)). "Mistake not saved" and "Mistake not
committed" do the same for the mistake form
([mistake-form.md](mistake-form.md)). Goodall never uses `osascript`, whose notifications come
from Script Editor and are often dropped (ADR 0024).

**How goodall hands one over.** Goodall runs the helper's own program a
second time, through its runner:

```sh
/Applications/goodall.app/Contents/MacOS/goodall-menu-bar-icon --notify "Recording started" "On research, because you signed in."
```

That second process posts the notification and exits at once. It draws no
icon, so it works the same whether or not the icon is running, and macOS
counts it as the same application, so the permission is goodall.app's
alone. The words are goodall's (`src/goodall/surfaces/notifications.py`); the
helper only passes them on. The time limit warning, "Recording stops soon",
adds a third argument, `keep-recording`, which puts a **Keep recording**
button on the notification. The button is answered by the running icon, not
by the second process, which has left: the icon runs
`goodall keep-recording --json`, as a menu command would, so a failure shows
the same "!" and log line. It runs without `CLAUDECODE` in its environment,
because goodall refuses to keep recording inside Claude Code. Every goodall
the helper runs has `GOODALL_RUN_BY=menu-bar-icon` in its environment, so
goodall knows nobody will read what it prints, and keeps what
`check-time-limit` held about a work block it closed for a command a person
runs in a terminal (`src/goodall/capture/held_closings.py`). It shows no
notification of its own on success. Its exit code tells goodall what
happened:

| Exit code | Meaning | What goodall does |
| --- | --- | --- |
| `0` | Shown | nothing more |
| `1` | macOS did not answer, or refused the notification | a warning with the reason |
| `2` | Not given exactly a title and a body | a warning (a mistake in goodall) |
| `3` | macOS is not letting goodall show notifications | a warning pointing at System Settings > Notifications > goodall |
| `4` | macOS has not asked yet | a warning saying to bring the icon back with `goodall start` and choose Allow |

A notification that is not shown is never more than a warning: the work
block has started or ended by then.

Two other ways were compared on 2026-11-27 and set aside:

- `open -g /Applications/goodall.app --args --notify ...`. `open` passes
  `--args` only to an instance it launches; one already running gets
  nothing (seen on this Mac). `open -n` does launch a second instance with
  the arguments, but `open` exits 0 before the helper has tried, so goodall
  could not warn when a notification failed. It is the fallback if a
  directly run helper turns out not to be allowed to post.
- A file in the folder the icon watches. It reaches nobody while the icon
  is not running, which is exactly when a sign-in start happens, and the
  helper would need logic to read, show and delete files.

**When macOS asks for permission.** The question is macOS's own; goodall
adds no dialog of its own. macOS asks only once: a question dismissed or
left unanswered counts as no, and only System Settings > Notifications >
goodall changes it (spike `goodall-fs9.29`). So the helper asks when the
icon starts and `goodall icon-state` first says `ask_notification_permission`
is true, which is once goodall is set up in the account: the setup page
can say beforehand that the question is coming, and the person is at the
screen. It never asks from `--notify`, because a background moment is
exactly when nobody may be watching. When macOS already has an answer,
asking again shows nothing.

**Known gaps.**

- Not seen on a Mac yet: the Keep recording button on a notification (goodall-cbdy). Built
  without a display; check by hand that the button shows (macOS hides
  buttons on a banner until it is hovered or expanded), that choosing it
  extends the work block, and that it works when the icon was restarted
  after the notification was shown.
- Not seen on a Mac yet: a notification shown by a directly run helper.
  On 2026-11-27 a build in a scratch folder, run directly and through
  `open -n`, both reported that macOS had not asked yet (exit code 4);
  posting one needs a person to answer macOS's question first.
- Untested: `/Applications`, a standard account, and whether an ad-hoc
  signed rebuild keeps the permission given to the build before it.
- Clicking a notification opens goodall.app. With the icon running, that
  is the running icon. With no icon running, macOS starts a new one
  without `GOODALL_COMMAND`, which uses the goodall installed for every
  account (below).

## How the helper finds goodall

Whoever starts the helper tells it where goodall is, in the environment
variable `GOODALL_COMMAND`: the full path of the `goodall` program. The
helper is started by `open` or by launchd, which give it almost no `PATH`,
so it cannot look goodall up, and it never searches.

- `goodall start` sets the variable when it brings the icon back: it names
  the `goodall` beside the Python that is running it, or failing that the
  one on its `PATH`.
- The LaunchAgent that starts the icon at sign-in sets it too, in its
  `EnvironmentVariables`, to `/usr/local/goodall/bin/goodall`. The
  administrator install stages it ([administrator-install.md](../setup/administrator-install.md)).

A helper started without the variable uses
`/usr/local/goodall/bin/goodall`, where the administrator install puts
goodall and only an administrator can change it. That is what happens when
a person opens goodall.app from Spotlight or Finder, which the owner did on
2026-12-07 to get the icon back after **Quit goodall**. It is one fixed
place, not a search. Only when no goodall is there either does the menu
say that the icon was not told where goodall is, and offer only
**Quit goodall**; that is the case for a goodall installed with
`uv tool install` alone. The menu's first next step is to choose **Quit
goodall** and sign out and in again, because sign-in starts the icon from
the LaunchAgent, which does say where goodall is, and a dedicated account
has no shell profile; running `goodall start` in Terminal comes second.

## Where it is installed

`/Applications/goodall.app`, the folder the whole Mac shares. One copy
serves every macOS user account, in both account modes. Only an
administrator can change what is in that folder, so an eval account, and
the agents working in it, cannot swap the recording indicator for one that
shows something else. The administrator install will put it there
(ADR 0022). A copy in `~/Applications` is not looked for.

The place also has to be stable: macOS remembers notification permission by
where an application is, and the spike was refused permission from a
temporary folder. The spike was given permission from `~/Applications`;
`/Applications` has not been tried yet.

`goodall start` looks for the helper there. If it finds it, it runs
`open -g --env GOODALL_COMMAND=... /Applications/goodall.app`, which starts
the helper without taking the keyboard, and does nothing to one that is
already running. If it does not find it, it starts no program at all, so
`goodall start` is no slower on a Mac without the helper. A helper that
cannot be started is a warning; the work block has started regardless.

## The application icon

macOS shows an application's icon beside its notifications, in the question
it asks about them, and in System Settings. Without one it draws a blank
grid, which is what the owner saw at a first sign-in on 2026-12-05. So
goodall.app carries an icon: the binoculars from the masthead of goodall's
own pages, in the same forest and khaki.

- `menu-bar-icon/application-icon.svg` is the drawing.
- `menu-bar-icon/application-icon.png` is that drawing at 1024 by 1024, and
  is committed, because a Mac has no tool of its own that draws an SVG.
  After changing the drawing, open it in a browser at that size, save the
  picture with a clear background, and commit both.
- `build.sh` makes every smaller size from the picture with `sips` and packs
  them with `iconutil` into `Contents/Resources/goodall.icns`, which the
  Info.plist names.

This is not the icon in the menu bar. The helper draws that one itself, so
it can change color while goodall records.

macOS keeps the icons it has shown. After installing a goodall.app with a
new icon over an old one, the old picture, or the blank grid, can stay
beside notifications until the next sign-in. Not yet seen on a real Mac.

## Build it and try it by hand

Building needs Apple's Command Line Tools (`xcode-select --install`), not
Xcode, and a Mac with an Apple chip.

```sh
menu-bar-icon/build.sh
```

This compiles `menu-bar-icon/main.swift` into
`menu-bar-icon/build/goodall.app` and signs it on this Mac. The `build`
folder is ignored by git; no compiled program is committed.

To try it against the eval this account is set up for, without installing
anything:

```sh
GOODALL_COMMAND="$(command -v goodall)" \
    menu-bar-icon/build/goodall.app/Contents/MacOS/goodall-menu-bar-icon
```

The icon appears and the terminal stays busy; press Control-C, or choose
**Quit goodall**, to end it. Run `goodall start` and `goodall stop` in
another terminal and watch the icon follow.

Trap: in an account where goodall is set up, the icon asks macOS for
notification permission when it starts, and macOS remembers the answer
under the bundle identifier, which every build shares. Dismissing the
question from a test build counts as no for the installed one too. Answer
it, or try the icon in an account where goodall is not set up.

To try a notification by hand, run the second process goodall runs; it
prints why and exits non-zero if macOS would not show it:

```sh
menu-bar-icon/build/goodall.app/Contents/MacOS/goodall-menu-bar-icon \
    --notify "goodall test" "A test notification. Nothing is recording."
echo $?
```

To try it the way `goodall start` will find it, from an administrator
account:

```sh
cp -R menu-bar-icon/build/goodall.app /Applications/
goodall start
```

Remove it again with `rm -rf /Applications/goodall.app` after choosing
**Quit goodall**.

## What is not built yet

- **Installing.** Nothing copies goodall.app to `/Applications`; an
  administrator does, by hand. The LaunchAgent that starts it at sign-in
  and brings it back if it dies (`KeepAlive` with `SuccessfulExit` false,
  so **Quit goodall** is not undone) is staged by the administrator install
  ([administrator-install.md](../setup/administrator-install.md)), and has not been
  run on a real Mac yet.
- **Shipping.** How the built helper travels inside goodall's package, and
  what that does to the package's platform tag, is not decided (ADR 0024).
- **Stopping at sign-out.** The notifications for a sign-in start and a
  sign-out stop are built (`--background sign-in`, `--background
  sign-out`). `goodall sign-in` passes the first at every sign-in to the
  eval account; nothing passes the second yet.
- **The timeout** for mixed account mode, and its "Keep recording"
  notification.
- **Settings…** needs the setup page, which should also say, before the
  icon first starts, that macOS is about to ask about notifications.
- **`goodall doctor`** does not check the helper yet, nor whether goodall
  may show notifications.
- **Tried by a person once.** On 2026-11-27 every menu item was clicked
  against a throwaway eval, in light and dark menu bars, from a development
  account. It has not been run in a standard account or from a LaunchAgent.
  What the menu shows after each event is tested automatically (ADR 0025);
  what AppKit does with it is not. After changing `main.swift`, check by
  hand that an open menu changes when a command finishes, and that the
  three looks are right in light and dark menu bars.
