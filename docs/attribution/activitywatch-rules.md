# ActivityWatch human-action rules, version 1

These are the rules `goodall.attribution.activitywatch` uses to find what the person did
outside any agent, in an ActivityWatch export. Each rule is a function in
`src/goodall/attribution/activitywatch.py`, named below. Change a rule, its function and
this page in the same commit, and raise `RULES_VERSION` (ADR 0004).

ActivityWatch is decided per eval, in the eval config (ADR 0016); goodall does
not depend on it. When a work block ends, goodall copies ActivityWatch's data
into the log directory; "Copies in the log directory" below says where and in
what shape. `parse_activitywatch_export` reads an ActivityWatch export, and
does not yet read those copies (Beads issue `goodall-fs9.32`). The timeline
does: `src/goodall/attribution/timeline_activitywatch.py` applies rules 2 to 6 below to
each copied event, and keeps none of the private text (`docs/attribution/timeline.md`).
`src/goodall/attribution/activitywatch_buckets.py` hands the window and AFK
buckets of every copy, as they are, to `goodall activity` and `goodall report`,
which add up time by application from them.

## Private text: read this first

**These actions carry some of the most private text goodall handles**: window
titles, page addresses and titles, file and project paths. They belong to the
**pre-redaction record**. Raw records are kept verbatim and redaction is a
later, separate step, so the parser keeps these values as they are. It never
puts them in a message, an error or a report: they are left out of each
record's printed form (`repr`), an unfamiliar record is described only by
bucket id, position and a reason, and an unreadable file is named by path
only. Anything that publishes or shares these actions must redact them first.

## Who did it

Every action here is labeled as done by a human, with no claim about which
human. ActivityWatch records what happened at one macOS user account; it does
not know who was at the keyboard. This follows the owner's direction that
humans are humans, harnesses are harnesses and agents are agents, whatever
the identity inside each.

## What comes back

`parse_activitywatch_export(path)` returns `actions`, oldest first across all
buckets, and `unfamiliar_records`. Every action has:

- `source`: always `activitywatch_export`.
- `kind` and `rule`: below.
- `bucket_id`, `hostname`, `event_index` (the event's position in its bucket
  as exported) and `event_id` (only the Rust server exports event ids): where
  it was found.
- `timestamp`: the event's start, as written (UTC).
- `duration_seconds`: the event's duration, as written.

| kind | rule | bucket type (watcher) | extra fields |
|---|---|---|---|
| `application_focus` | `application_focus_from_window_event` | `currentwindow` (aw-watcher-window) | `app`, `title`†, `url`† |
| `browser_page_focus` | `browser_page_focus_from_web_event` | `web.tab.current` (aw-watcher-web) | `url`†, `title`†, `audible`, `incognito`, `tab_count` |
| `editor_file_focus` | `editor_file_focus_from_editor_event` | `app.editor.activity` (aw-watcher-vscode and others) | `file`†, `project`†, `language`, `branch`† |
| `away_from_keyboard` | `keyboard_presence_from_afk_event` | `afkstatus` (aw-watcher-afk), `status: afk` | none |
| `active_at_keyboard` | `keyboard_presence_from_afk_event` | `afkstatus`, `status: not-afk` | none |

† private text, left out of the printed form.

## Rules

1. **The file** (`parse_activitywatch_export`). A JSON object with
   `buckets`, either an object keyed by bucket id (what both servers write)
   or a list (what ActivityWatch's JSON schema describes). Anything else
   raises `ActivityWatchExportError`, whose message names the file and what
   to do, and quotes nothing from it. One bucket's export has the same
   wrapper as an export of all buckets.
2. **The bucket** (`actions_from_bucket`). Its `type` picks the rule
   (`RULES_BY_BUCKET_TYPE`); an unknown type is unfamiliar, and the bucket is
   skipped. Each event needs a `timestamp` that `datetime.fromisoformat` reads
   (both `Z` and `+00:00` are accepted; a time with no zone is taken as UTC)
   and a `data` object.
3. **Application focus** (`application_focus_from_window_event`). An event
   with a string `data.app`. `title` may be "excluded" (ActivityWatch's own
   filter), empty or missing; `url` appears only from the macOS watcher, only
   for a browser in front, and is left out (not written as null) otherwise.
   A `url` can come with an empty `title`.
4. **Browser page focus** (`browser_page_focus_from_web_event`). An event
   with a string `data.url`. The browser watcher records the active tab even
   while the browser is not in front; lining it up with application focus is
   a later step.
5. **Editor file focus** (`editor_file_focus_from_editor_event`). An event
   with a string `data.file`. The VS Code watcher writes "unknown" for any
   value it could not read.
6. **Keyboard presence** (`keyboard_presence_from_afk_event`). `data.status`
   "afk" is `away_from_keyboard` and "not-afk" is `active_at_keyboard`; any
   other status is unfamiliar. The AFK watcher decides from keyboard and
   mouse input only, so reading without touching either shows as away.

Durations are kept as written. Events that overlap (an application focus and
a browser page at the same time) are separate actions; nothing is merged.

## Giving it its own port, at onboarding

For an eval whose config says `activitywatch = true`, in dedicated account
mode only, `goodall onboard`, and so the first sign-in setup, sets up this
account's ActivityWatch (`src/goodall/setup/activitywatch_setup.py`, ADR 0016).
Each step is in the plan before it is made:

1. It sets `port = "5610"` (or the answers' `[activitywatch] port`) under
   `[server]` in ActivityWatch's two settings files,
   `~/Library/Application Support/activitywatch/aw-server/aw-server.toml`
   and `.../aw-client/aw-client.toml`. A missing file is written holding
   only that; in a file ActivityWatch wrote, only the commented-out port
   line under `[server]` changes. A file that already sets another port is
   left alone, and then so is the other file, with a warning.
2. It asks `/api/0/info` on that port, starting ActivityWatch if nothing
   answers, through the LaunchAgent it has just written ("Starting it at
   sign-in, and again after a crash", below), and waiting up to 15
   seconds, as `goodall start` does (below).
3. It records `activitywatch_port` and `activitywatch_device_id` in local
   settings, but only when the `device_id` in the answer is the one in this
   account's own `aw-server/device_id` file, which ActivityWatch's server
   writes the first time it is asked `/api/0/info`. Another account's
   server writes that file in its own account, so its answer is never
   recorded here.

Writing the files before ActivityWatch first starts is what keeps it off
5600: ActivityWatch writes its commented-out defaults only into a settings
file that is missing, and otherwise reads the file and lays it over its
defaults (`load_config_toml` in aw-core's `aw_core/config.py`, commit
`14dd37cc`, the aw-core of ActivityWatch v0.14.3). Read in its source on
2026-12-01, not yet run against a real ActivityWatch.

When ActivityWatch is not installed, does not answer in time, or is not
this account's, onboarding succeeds with a warning saying what to do, and
the two local settings stay missing; running onboarding again once that is
fixed records them. Once recorded, onboarding asks nothing. Installing
ActivityWatch and its macOS permissions stay by hand.

## Starting it at sign-in, and again after a crash

Between steps 1 and 2 above, onboarding writes a LaunchAgent in this
account, `~/Library/LaunchAgents/io.github.lukert33.goodall.activitywatch.plist`
(`src/goodall/capture/activitywatch_launch_agent.py`, ADR 0016). launchd loads
it at every sign-in to this account and no other. It runs ActivityWatch's
launcher, `/Applications/ActivityWatch.app/Contents/MacOS/aw-qt`, with
`RunAtLoad` and `KeepAlive` set to `SuccessfulExit` false:

- **At sign-in** launchd starts ActivityWatch.
- **After a crash** launchd starts it again, within about ten seconds.
- **After you quit it** from its menu-bar icon it stays quit: Quit
  ActivityWatch exits with status 0, which launchd leaves alone. The next
  `goodall start` starts it again (below), and so does the next sign-in.
- **When a work block ends** goodall quits it the same way (below), so it
  stays quit until the next work block starts.

Both facts were read in ActivityWatch's source for v0.14.3, not yet seen
on a real Mac: the launcher's place is `CFBundleExecutable` `MacOS/aw-qt`
in `aw.spec` (activitywatch, tag v0.14.3, commit `b1dbd358`), and Quit
ActivityWatch calls `QApplication.quit()`, after which `main` exits with
the event loop's 0 (aw-qt's `aw_qt/trayicon.py` and `aw_qt/main.py`,
commit `c31456c1`).

Two traps decide when goodall asks launchd to start it. A second
ActivityWatch launcher exits with status 1 as soon as it finds the first
one running (`_acquire_single_instance_lock` in `aw_qt/main.py`), which
launchd takes for a crash and repeats every ten seconds. And a launcher
that finds any ActivityWatch server on its port, another account's
included, silently uses that one. So launchd is asked only at the moment
goodall used to run `open`: nothing answers on the port and no `aw-qt`
runs in this account (`pgrep -x -U <uid> aw-qt`). Writing the file starts
nothing. When it changed, launchd reads the new one at the next sign-in,
so the ActivityWatch that is recording is never stopped for it.

When ActivityWatch is not in `/Applications`, no LaunchAgent is written,
with a warning: launchd would keep trying to start a program that is not
there. The next sign-in, or onboarding run again, tries once more.

ActivityWatch's own start-at-login option writes a LaunchAgent of its own,
`~/Library/LaunchAgents/net.activitywatch.aw-qt.plist`, which starts it at
sign-in only. With both, two copies start at every sign-in and one stops
at once. Goodall never changes or deletes that file, because it is
ActivityWatch's; onboarding and `goodall doctor` warn while it is there,
and say to turn off **Start at login** in ActivityWatch's menu-bar menu.

## Making sure it runs when a work block starts

ActivityWatch records only while it runs. Its history lets goodall copy
what it recorded at any later time, but minutes when it was not running are
never recorded at all. So for an eval whose config says
`activitywatch = true`, in dedicated account mode, every `goodall start`,
including the one the menu bar icon's **Record work block** runs, checks it
first (`src/goodall/capture/activitywatch_running.py`):

1. It asks `/api/0/info` on the port in local settings and compares the
   `device_id` with `activitywatch_device_id`. When they match, nothing
   more is done and nothing is said.
2. When nothing is listening on the port, it starts ActivityWatch, then
   asks again, trying once a second for up to 15 seconds. With goodall's
   LaunchAgent written, launchd starts it (`launchctl kickstart`, or
   `launchctl bootstrap` when launchd has not loaded the LaunchAgent yet),
   so a crash later in the work block is restarted; when ActivityWatch's
   launcher is already running, still starting after sign-in, nothing is
   started and goodall only waits. Without the LaunchAgent, it opens
   ActivityWatch with `open -g -a ActivityWatch`, which starts it without
   taking the keyboard. When it answers as this account's, `goodall start`
   says "ActivityWatch was not running, so goodall started it."
3. Anything else opens nothing: a different `device_id` (another account's
   ActivityWatch, or one whose data folder was reset), an answer that is not
   ActivityWatch's, or a server that answers too slowly. Something is
   already on the port, and opening ActivityWatch would not change that.

The work block starts either way. When ActivityWatch is still not
recording, `goodall start` exits 0 with a warning (`activitywatch_not_recording`)
that says why and what to do; running `goodall start` again checks once
more, even inside a work block that is already active. Because a start
from the menu bar icon shows no warnings, goodall also shows a
notification, "ActivityWatch is not recording", naming the workstream and
pointing to `goodall start` in Terminal (ADR 0021, amended 2026-12-01). It
is shown for typed starts too, and never when ActivityWatch is recording.
The check runs before `goodall start` takes any copy still wanted, so a
copy an earlier `goodall stop` could not take is taken as soon as
ActivityWatch is back.

If ActivityWatch crashes during a work block, launchd starts it again
(above). If a person quits it, it stays quit until the next `goodall
start`, which starts it again through launchd, or the next sign-in.

In mixed account mode the ActivityWatch is the person's own, and goodall
never starts it (ADR 0021, amended 2026-12-12). `goodall start` does step 1
only (`check_it_answers`): when nothing answers, or what answers is not
this account's, the same warning and notification say so, and the warning
says to open ActivityWatch. Starting it would leave a program that records
the whole account running after the work block, in an account also used
for other things.

## Quitting it when a work block ends

The setup page tells a person that Pause and Quit goodall in the menu bar do
the same to ActivityWatch. So `goodall stop` and `goodall pause`, including
the ones the menu bar icon runs (**Stop**, **Pause**, and **Quit goodall**
while a work block is recording or paused), quit ActivityWatch once its copy
is taken (`quit_activitywatch` in
`src/goodall/capture/activitywatch_launch_agent.py`):

1. The copy comes first, because a quit ActivityWatch answers nothing.
2. goodall sends the launcher a polite request to end,
   `pkill -TERM -x -U <this account's id> aw-qt`, which never reaches
   another account's ActivityWatch. The launcher ends its server and
   watchers and exits with status 0, as it does for Quit ActivityWatch in
   its own menu, so launchd leaves it quit.
3. goodall waits up to five seconds for the launcher to be gone. When it is
   still running, or `pkill` could not be run, the work block has ended all
   the same and goodall warns (`activitywatch_not_quit`), saying to choose
   Quit ActivityWatch in its own menu.

An ActivityWatch that was not running is not an error and nothing is said.
In mixed account mode goodall never quits it: it is the person's own.

Three things follow, and each is a known limit:

- A copy that failed at `goodall stop` is no longer retried by
  `goodall status`, because ActivityWatch is quit by then. The next
  `goodall start` takes it, after starting ActivityWatch.
- ActivityWatch still starts at every sign-in, before any work block. It
  records from sign-in until the first work block ends. goodall copies only
  the ranges of work blocks, so those minutes stay in ActivityWatch's own
  history and are never copied.
- That the launcher exits with status 0 on this request was read in its
  source and has not been seen on a real Mac (hand-test item 24 in
  `docs/setup/administrator-install.md`).

## Copies in the log directory

For an eval whose config says `activitywatch = true`, goodall copies what the
eval account's ActivityWatch server answers into the log directory
(`src/goodall/capture/activitywatch_copies.py`, ADR 0016). A copy is taken by
`goodall stop`, and by the next `goodall start` or `goodall status` for a work
block that ended without one or whose copy failed. Nothing is asked of
ActivityWatch while a work block simply runs, and never from a hook. Each
copy is of one work block and holds only what ActivityWatch recorded
inside it, in either account mode (goodall-g2g, ADR 0016 amended
2026-12-15); "Copies of one work block" below says how.

```
<log directory>/
  activitywatch/                          raw records, byte for byte as answered
    20261126T150405.123456Z/              one folder for each copy, named after its moment (UTC)
      info.json                           GET /api/0/info
      buckets.json                        GET /api/0/buckets/
      events/
        aw-watcher-window_<hostname>.json GET /api/0/buckets/<bucket id>/events?start=…&end=…
        aw-watcher-afk_<hostname>.json
  activitywatch-sync/                     goodall's own bookkeeping, never raw
    work-block-copies/<work block id>.json  what goodall asked for that work block's copy
    copies/20261126T150405.123456Z.json   an older goodall's note for a whole-account copy (see below)
    copy-wanted.json                      present while a work block has ended and no copy was taken since
    copy-in-progress/                     a copy being fetched; moved to activitywatch/ only when whole
```

Every folder is readable by the account only (mode 700) and every file too
(mode 600). No file name ends in `.jsonl`. Nothing from these files is ever
printed or written to the record repo.

What a reader of the copies needs to know:

- **Each events file is the server's answer, unchanged**: a JSON list, newest
  event first, each event with an integer `id`, a `timestamp` ending in
  `+00:00`, a `duration` in seconds and its `data`. The bucket's type is in
  `buckets.json`, under the bucket's id.
- **The file name is the bucket id, quoted** as in a web address
  (`urllib.parse.quote(bucket_id, safe="")`, undone by `unquote`), because a
  bucket id holds the Mac's hostname.
- **Copies taken before 2026-12-15 in dedicated account mode are not of
  one work block.** An older goodall copied everything since the last copy:
  a bucket's first copy held everything the bucket had, including events
  from before the eval's first work block, and a later copy held the events
  from ten minutes before the bucket's last copy to the moment of this one.
  So such a copy can hold time outside any work block. Its note is in
  `activitywatch-sync/copies/` and gives, for each bucket, the `start_at`
  and `end_at` goodall asked for (both null for a first copy), the events
  `file`, and the `device_id` the copy came from. A note is kept as
  written: one with `schema_version` 1 names the range `start` and `end`,
  and goodall reads it as version 2 without rewriting it (ADR 0028). These
  copies stay as they are (invariant 2).
- **Those older copies overlap, so the same event can be in two of them.**
  ActivityWatch lengthens its newest event while the same window stays in
  front, and the server cuts an event that crosses the start of a range to
  fit, keeping its `id`. So an event in a later copy can be a shortened
  piece of one in an earlier copy, or a longer version of it. Take events
  with one `id` in one bucket as one event, running from the earliest
  start to the latest end seen.
- **An `id` means something only within one `device_id`.** Bucket ids are the
  same in every macOS account's ActivityWatch, so two copies belong together
  only when their `info.json` files report the same `device_id`.
- **Whether a work block's events were copied is read from the notes**, not
  from the work block's record, which is written before a late copy can be
  taken. They were copied when `activitywatch-sync/work-block-copies/` has
  a note named after the work block, or when an older goodall's note in
  `activitywatch-sync/copies/` has a `copied_at` at or after the work
  block's `ended_at`: each of those copies ran on from the last, so that
  copy, with the ones before it, holds the whole work block. Goodall itself
  counts such a work block as copied and never copies it again. While
  `activitywatch-sync/copy-wanted.json` is there, a copy is still owed, and
  the next `goodall start`, `stop` or `status` takes it. An eval whose
  config leaves ActivityWatch out has no copy to look for.

### Copies of one work block

ActivityWatch records the whole account all the time, and goodall keeps
only what it recorded inside work blocks: in mixed account mode since ADR
0021 was amended on 2026-12-12, because the account is also used for
things that are not the eval; in dedicated account mode since the owner's
decision of 2026-12-15 (goodall-g2g, ADR 0016 as amended that day),
because a copy of everything since the last one took in the evening after
one work block and the minutes before the next:

- **Each copy is of one work block.** Every bucket is asked for
  `start=<the work block's start>&end=<its end>`, with no overlap. The
  server cuts an event that crosses either edge to fit, keeping its `id`,
  so nothing from before the start or after the end is copied. The copy
  has the layout above and is named after the moment it was taken.
- **Its note is `activitywatch-sync/work-block-copies/<work block id>.json`**:
  `schema_version` (1), `work_block_id`, the work block's `started_at` and
  `ended_at`, `copied_at`, `device_id`, the copy's `folder`, and for each
  bucket its `id`, `file`, `start_at` and `end_at`. A work block has its
  copy exactly when that file exists.
- **Every ended work block without a note gets a copy** whenever a copy is
  wanted (`copy_work_blocks`): at `goodall stop` and `pause`, and at the
  next `goodall start`, `stop` or `status` after one that failed. A copy
  taken late holds the same events, because ActivityWatch keeps its own
  history. Deleted work blocks, and another contributor's, are left out.
- **A work block an older goodall's whole-account copy already holds is
  passed over** (see "Whether a work block's events were copied" above),
  so the first copy by work block in a dedicated account does not copy the
  earlier work blocks a second time.
- **`goodall activitywatch add` fills in a mixed account's earlier work blocks** the same
  way: it offers every ended work block of the eval, so those recorded
  before ActivityWatch was included get what its server still holds for
  their time. It says how many it filled in, and running it again copies
  nothing twice. A work block from a time when ActivityWatch was not
  running gets a copy with no events.
- **An event that ran from one work block into the next is two pieces**,
  one in each copy, with the same `id`. The timeline keeps them as two
  entries unless they touch, so the time between is never claimed
  (`docs/attribution/timeline.md`, ActivityWatch copies, rule 2).
- **In mixed account mode goodall neither starts nor quits ActivityWatch**,
  and writes none of its settings: it is the person's own, on its own port,
  which may be 5600. The `device_id` check below is what keeps another
  account's out. In dedicated account mode goodall starts it and quits it
  as "Making sure it runs when a work block starts" and "Quitting it
  when a work block ends" above say.
- **`goodall delete` removes a work block's copy and note** with the rest
  of what it captured.
- **The timeline of a work block still running** asks for the range from
  its start to the moment asked, into its scratch folder.

Before anything is kept, goodall asks the server for `/api/0/info` and
compares its `device_id` with `activitywatch_device_id` in local settings. If
they differ, nothing is copied, `goodall stop` still succeeds, and a warning
says what to do. The same goes for an ActivityWatch that is not running: the
copy is taken by the next `goodall start`, `stop` or `status`, and holds the
same events, because ActivityWatch keeps its own history.

Checked only against a simulated server in goodall's tests, built to answer as
the hand test of 2026-11-26 found the real one does. Not yet run against a
real ActivityWatch: `curl --output` writing into a file goodall created first;
a first copy of a bucket holding months of events (the limit is two minutes
for each bucket); and whether a range's `end` cuts the newest event.

## What this was based on

The format was read on 2026-11-17 from the `master` branch of each repository below (commit
hashes could not be fetched), plus the documentation site.

- Documentation: https://docs.activitywatch.net/ , the "Buckets and events"
  page (`docs/src/buckets-and-events.rst`) and the REST API page
  (`docs/src/api/rest.rst`), which gives the per-bucket export shape
  `{"buckets": {<bucket_id>: {..., "events": [...]}}}`.
- `ActivityWatch/aw-server`: `aw_server/rest.py` and `aw_server/api.py`
  (`export_bucket`, `export_all`; event `id` is removed on export, and there
  is no `last_updated`).
- `ActivityWatch/aw-core`: `aw_core/models.py` (event `timestamp` as UTC
  ISO 8601, `duration` in seconds), `aw_datastore/storages/peewee.py`
  (bucket keys `id`, `created`, `name`, `type`, `client`, `hostname`,
  `data`), and `aw_core/schemas/export.json` (which describes `buckets` as a
  list).
- `ActivityWatch/aw-server-rust`: `aw-models/src/bucket.rs`, `export.rs`,
  `event.rs`, `duration.rs`, and `aw-datastore/src/export.rs` (bucket keys
  include `metadata` and `last_updated` and no `name`; events keep `id`;
  events newest first).
- `ActivityWatch/aw-watcher-window`: `aw_watcher_window/main.py`, `lib.py`,
  `config.py`, `macos.swift`, `macos_jxa.py` (type `currentwindow`, data
  `app`, `title`, and `url` on macOS).
- `ActivityWatch/aw-watcher-afk`: `aw_watcher_afk/afk.py` (type
  `afkstatus`, data `status` "afk" or "not-afk").
- `ActivityWatch/aw-watcher-web`: `src/background/heartbeat.ts`,
  `client.ts`, `helpers.ts` (type `web.tab.current`, data `url`, `title`,
  `audible`, `incognito`, `tabCount`, and sometimes `profile`, `tab_group`,
  `tab_group_color`, which are not kept).
- `ActivityWatch/aw-watcher-vscode`: `src/extension.ts` (type
  `app.editor.activity`, data `language`, `project`, `file`, `branch`).
- `ActivityWatch/aw-webui`: `src/views/Buckets.vue` (the Export button
  downloads the same endpoints' responses unchanged).

## Checked against a running ActivityWatch

On 2026-11-26 the hand test in Beads issue `goodall-fs9.19` ran ActivityWatch
0.14.3 on macOS 26, in a standard account, and confirmed:

- The Python server (`aw-server`) runs by default, not the Rust one.
- Its export is `{"buckets": {<bucket_id>: {...}}}`, an object keyed by
  bucket id, with bucket keys `client`, `created`, `data`, `events`,
  `hostname`, `id`, `name`, `type`. Exported events have no `id`.
- Timestamps are written `2026-11-26T15:04:05.123456+00:00`: six
  fractional digits and `+00:00`, never `Z`.
- Window events always have `app` and `title`. `title` can be empty (for
  example Safari with its Automation permission denied). `url` is left out,
  not written as null, when there is none. Safari and Chrome give a `url`
  once ActivityWatch has the Automation permission for them; Firefox gives
  one through Accessibility, with no prompt. Safari's private windows give
  a `url` too, and nothing in the event marks them private.
- AFK events have `status` only.

## Not confirmed

- The Rust server's export shape and exact timestamp text; `Z` and
  `+00:00` are both accepted.
- Older servers' export shapes.
- Chrome with its Automation permission denied (expected to match Safari:
  empty title, no `url`).
- Editor watchers other than VS Code's (vim, JetBrains, Neovim) and whether
  they write the same type and keys.
- Any watcher not listed here: its buckets are reported as unfamiliar.
