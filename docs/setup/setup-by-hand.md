# Setting up an eval account

This checklist sets up an eval account on a real Mac and checks, along the
way, every part of goodall that can be checked there. It uses goodall's own
automation for every step goodall can do, so that the setup is also a test
of that automation:

- the **administrator install** creates the eval account and stages its
  first sign-in setup ([administrator-install.md](administrator-install.md));
- the **first sign-in setup** writes the record repo, the log directory,
  local settings and the Claude Code and Antigravity hooks, and starts
  recording;
- the **menu bar icon** starts, pauses and stops work blocks, and opens
  Settings ([menu-bar-icon.md](../surfaces/menu-bar-icon.md)).

**When an automated step fails, stop there.** Do not do the same thing by
hand instead. Note what you did, what you saw and the time, keep any log the
step names, and we fix it before you go on.

A step is done by hand only when goodall cannot do it yet or should not do
it. Each one says which: a step goodall cannot do yet names the Beads issue
that would automate it, and a step goodall should not do says why, usually
to keep a security boundary. [What stays by hand, and why](#what-stays-by-hand-and-why)
lists them all.

This checklist was rewritten on 2026-12-01 to lean on automation, and **has
not yet been followed from start to finish on a real Mac**. Nor has the
administrator install. Steps marked **Not yet confirmed** are the ones most
likely to be wrong; please note what really happened beside each.

Words used here are defined in [GLOSSARY.md](../../GLOSSARY.md). An **eval
account** is a standard (non-admin) macOS user account used for one eval and
nothing else.

Two rules while you work:

- **Never paste a secret, a window title or a page address** into a note, an
  issue or a chat. Note structure and counts only: "the watcher recorded a
  page address", not the address.
- **Every example value below is made up.** Use your own.

## Installing a tool in the eval account later

The eval account is standard on purpose, so `sudo` there is refused and
Homebrew will not run under `sudo`. From the eval account's Terminal, ask the
administrator account to run it, with your own account name and tool:

```
su - <administrator account name> -c "/opt/homebrew/bin/brew install <tool>"
```

This asks for the administrator's password. Run a Homebrew-installed tool
by its full path, such as `/opt/homebrew/bin/gh`, if the eval account's
`PATH` lacks `/opt/homebrew/bin`. **Not yet confirmed** on a Mac with a
fresh eval account.

## Before you start: removing an earlier install

Skip this on a Mac that has never had goodall or ActivityWatch. `goodall
teardown` removes what goodall installed or added; the records,
ActivityWatch and the old eval account stay by hand, below. To start again
from nothing, do these in this order. Nothing here touches your Claude,
Antigravity or Codex sign-ins.

- [ ] **Keep or delete the old records first.** An old eval's record repo
      and log directory are its records; goodall never deletes them, and
      `goodall teardown` prints where they are. Move them somewhere safe, or
      delete them, before anything else.
- [ ] **In each macOS user account that ran goodall**, see what teardown
      would remove, then remove it:

      ```
      goodall teardown
      goodall teardown --remove-setup
      ```

      It ends any work block, quits the menu bar icon, unloads and removes
      goodall's LaunchAgents for ActivityWatch and for the daily update
      check, takes goodall's hooks
      out of Claude Code's and Antigravity's settings (every other hook
      stays), and removes goodall's local settings and env file. Until the
      hooks are gone, Claude Code refuses every prompt in that account. It
      commits a note of what it removed to the record repo, if that is
      still there. In an eval account it also warns that the administrator
      install's files are left, and keeps the first sign-in marker until
      they are gone; the administrator step below removes them. Then, if
      that account had a goodall of its own from `uv tool install`, remove
      it with `uv tool uninstall goodall`.

      If `goodall teardown` says it is not built yet, that goodall is older
      than teardown. Do its part by hand instead: quit goodall from the
      menu bar icon; in `~/.claude/settings.json`, delete each entry whose
      command runs `goodall hook`; in `~/.gemini/config/hooks.json`, delete
      the entry named `goodall`; then `rm -rf ~/.config/goodall`, and
      `launchctl bootout gui/$(id -u)/io.github.lukert33.goodall.activitywatch`
      followed by `rm -f ~/Library/LaunchAgents/io.github.lukert33.goodall.activitywatch.plist`
      if that file is there, and the same two commands with
      `io.github.lukert33.goodall.update-check` in place of
      `io.github.lukert33.goodall.activitywatch`.

- [ ] **In each macOS user account that ran ActivityWatch:** turn off its
      start-at-login option in its menu-bar menu, then quit it from there.
      Then remove its settings, its recorded data and its logs. This
      deletes everything it recorded in that account:

      ```
      rm -rf ~/Library/Application\ Support/activitywatch ~/Library/Caches/activitywatch ~/Library/Logs/activitywatch
      rm -f ~/Library/LaunchAgents/net.activitywatch.aw-qt.plist
      ```

- [ ] **From an administrator account, last:** remove what the
      administrator install staged, goodall itself and the menu bar icon,
      and goodall's setup in this account too:

      ```
      goodall teardown --include-installed-goodall
      goodall teardown --remove-setup --include-installed-goodall
      ```

      It shows every `sudo` command before running it, and hands each the
      terminal, so macOS asks for your password; goodall never sees it.
      Without `--include-installed-goodall` it leaves `/usr/local/goodall`
      and `/Applications/goodall.app`, which every account that still uses
      goodall runs. If that goodall is older than teardown, remove the same
      files by hand:

      ```
      sudo rm -rf /usr/local/goodall '/Library/Application Support/goodall' /Applications/goodall.app
      sudo rm -f /Library/LaunchAgents/io.github.lukert33.goodall.first-run.plist /Library/LaunchAgents/io.github.lukert33.goodall.menu-bar-icon.plist /etc/paths.d/goodall
      ```

      Then, by hand: move `/Applications/ActivityWatch.app` to the Trash,
      and in System Settings, Privacy & Security, Accessibility, select
      ActivityWatch and remove it with the minus button.

- [ ] **The steps that are yours** (a final export, revoking the tokens and
      API keys the eval used, closing paid accounts) are not done by
      goodall. `goodall teardown --remove-setup --account-steps` removes
      what goodall installed, then opens a page where you choose, for each
      step, "I did this" or "Skip this", and writes your choices into the
      teardown record in the record repo. The final export is not built
      yet, and the page says so: copy the record repo and the log directory
      somewhere safe by hand. If you skip the flag, or no choices arrive,
      the same steps are printed for you to do by hand, and the record has
      no account steps.

- [ ] **An old eval account** can be deleted in System Settings, Users &
      Groups, which also deletes its home folder. A fresh account is
      cleaner than reusing one: ActivityWatch's first copy into a new eval
      takes everything it holds, so an old account's earlier windows and
      pages would arrive in the new eval's first work block.

## Part 1: From an administrator macOS user account

An eval account cannot install software for the whole Mac, and goodall
installs none of the programs below for you, so those installs come first,
by hand. Then goodall installs itself for every account, creates the eval
account, and installs ActivityWatch if the eval includes it.

- [ ] Install, for every account on the Mac: `git` and `uv` (0.13.4 or
      newer). Install the agent apps the eval will use: the Claude
      desktop app, Antigravity, the Codex desktop app (it installs as
      `ChatGPT.app`). Install 1Password and its `op` command only if the
      eval will use secrets. *By hand, on purpose:* installing for every
      account needs an administrator, and these are yours to choose.
- [ ] Do **not** install ActivityWatch by hand if this Mac has Homebrew
      (`ls /opt/homebrew/bin/brew` finds it): when the eval includes
      ActivityWatch, `goodall onboard` below has Homebrew install it
      ([administrator-install.md](administrator-install.md), "Installing
      ActivityWatch"). **Not yet confirmed.** Without Homebrew, download
      ActivityWatch 0.14.3 from <https://activitywatch.net/downloads/> and
      drag it into the Applications folder now.
- [ ] Install goodall for yourself, from a clone, as the README shows.
      Keep the clone: goodall installs itself for every account from it
      in the next step, and builds the menu bar icon from it, which needs
      Apple's Command Line Tools (`xcode-select --install` if
      `xcode-select -p` prints nothing).

      ```
      git clone https://github.com/lukert33/goodall.git
      uv tool install ./goodall
      ```

- [ ] Run:

      ```
      goodall onboard
      ```

      It opens the setup page in your browser
      ([setup-page.md](../surfaces/setup-page.md)). Choose an eval account and a new
      eval, answer **Create it for me** with the new account's short name,
      and fill in the rest: the eval's name, workstreams, construct, and
      whether it includes ActivityWatch. Press **Finish setup**. Goodall
      shows every change and command, then runs them with `sudo`, so macOS
      asks for your password and the new account's; goodall never sees
      either. The first commands install goodall for every account, where
      only root can change it, so that neither the eval account nor an
      agent working in it can change what records it, and build the menu
      bar icon and copy it to `/Applications`
      ([administrator-install.md](administrator-install.md), section 1):
      watch that they are listed before they run. **Not yet confirmed.**
      If the eval includes ActivityWatch and it is not installed,
      the next command is `brew install --cask activitywatch`, without
      `sudo`: watch that it is listed before it runs, and that
      `/Applications/ActivityWatch.app` is there afterwards. **Not yet
      confirmed.** Tick items 1 to 6, 16, 22 and 23 of the hand
      test in [administrator-install.md](administrator-install.md) as you
      go.
- [ ] Open a new Terminal window. `cat /etc/paths.d/goodall` should print
      `/usr/local/goodall/bin`: the install put goodall on every account's
      PATH. In this account `command -v goodall` may still print the copy
      in your home folder, which is fine.
- [ ] Run `goodall doctor` in this administrator account. It says this
      is not the eval account and names the one that is, and shows only
      **First sign-in**, where every check should pass: goodall, the
      staged files, both LaunchAgents and the PATH file are owned by root
      and no other account can change them.
- [ ] Sign out of the administrator account. Leaving it signed in also
      works, but its own ActivityWatch then keeps running.

## Part 2: The first sign-in to the eval account

Sign in to the Mac as the eval account for everything from here on. Goodall
sets the account up by itself (administrator-install.md, section 3).

- [ ] After macOS's own setup screens, expect, without doing anything:
      - the sign-in log, `~/Library/Logs/goodall/sign-in.log`, opening in
        TextEdit, saying first sign-in setup is done;
      - goodall's binoculars in the menu bar, orange: a work block started
        on your main workstream because you signed in;
      - a notification saying so, under goodall's name. macOS may first ask
        whether goodall may send notifications: allow it.
      - if the eval includes ActivityWatch, its icon in the menu bar, and
        no "ActivityWatch is not recording" notification. The sign-in log
        says goodall gave it its own port and recorded its identifier.
        macOS may ask for permissions for it; Part 3 covers them.

      Tick items 7 to 13, and 18 if the eval includes ActivityWatch, of the
      administrator install's hand test. If setup failed, or the log has a
      warning about ActivityWatch (not installed, or no answer in 15
      seconds), the log says what to do; stop there. Once the cause is
      fixed, signing out and in again retries ActivityWatch's part of setup,
      and only that part.
- [ ] Choose **Stop recording** from the menu bar icon. This first work
      block holds only setup. The binoculars' lenses go empty.
- [ ] Open Terminal. `command -v goodall` should print
      `/usr/local/goodall/bin/goodall`, and `goodall status` should say no
      work block is active.
- [ ] Install Claude Code for the terminal in this account, with the
      installer from Claude Code's own documentation, then open a new
      Terminal window and run `claude --version`. *By hand, on purpose:*
      goodall makes no network calls of its own (ADR 0011), and has a
      package manager install only what you chose on the setup page. Its installer puts it in this account's home
      folder, so a copy installed in another account is not on this PATH.

      ```
      curl -fsSL https://claude.ai/install.sh | bash
      ```

- [ ] Sign in to each agent app: Claude (the desktop app and Claude
      Code), and Antigravity or Codex if the eval uses them. If the eval
      uses secrets, sign in to 1Password. *By hand, on purpose:* goodall
      never holds a password or a sign-in; secrets stay in the secrets
      manager (invariant 4).

Nothing to do about git's name and email: setup gave the record repo an
identity of its own, your display name and an address that reaches nobody,
and left this account's global git settings alone
([answers-file.md](answers-file.md), "The record repo's git identity").

## Part 3: ActivityWatch

Skip this part for an eval without ActivityWatch.

ActivityWatch may join, without saying so, a copy of itself already answering
on its port, including one in another macOS user account, so the eval account's copy
must use a port of its own (ADR 0016). The first sign-in setup gave it one
before ActivityWatch ever started in this account: it wrote `port = "5610"`
under `[server]` in `~/Library/Application Support/activitywatch/aw-server/aw-server.toml`
and `aw-client/aw-client.toml`, started ActivityWatch, and recorded
`activitywatch_port` and `activitywatch_device_id` in local settings
([answers-file.md](answers-file.md), "ActivityWatch"). **Not yet confirmed**
against a real ActivityWatch (item 18 of the administrator install's hand
test). The checks below were first written for a hand test on 2026-11-26
with ActivityWatch 0.14.3 on macOS 26 in a standard account
(goodall-fs9.19).

- [ ] 1. Confirm the server answers on its own port, and that it is this
      account's. Use `127.0.0.1`, not `localhost`: the server listens only
      there. This should print the same `device_id` as
      `activitywatch_device_id` in `~/.config/goodall/local-settings.toml`:

      ```
      curl -s http://127.0.0.1:5610/api/0/info | jq -r .device_id
      ```

      If a settings file already set another port, setup changed neither
      file and recorded nothing, and its warning in the sign-in log says
      what to do: change the port line, or set `[activitywatch] port` in
      the answers, then run onboarding again. Stop there.
- [ ] 2. Confirm the window watcher and the away-from-keyboard watcher are
      sending to its own port. The trailing `/` is needed: without it the
      server answers with a redirect, not the list.

      ```
      curl -s http://127.0.0.1:5610/api/0/buckets/ | jq '[.[] | {type, last_updated}]'
      ```

      It should list a `currentwindow` and an `afkstatus` bucket, each
      updated in the last minute.
- [ ] 3. Allow the permissions the window watcher needs. *By hand, on
      purpose:* only the person can grant these, in System Settings. Every
      entry is named **ActivityWatch**:
      - **Accessibility** (System Settings, Privacy & Security). It applies
        to every account on the Mac, so it may already be on from an
        administrator account; if it is not listed, add ActivityWatch
        there. It gives window titles, and page addresses in Firefox.
      - **Automation**, for Safari and for Chrome. macOS asks the first
        time each browser is in front ("ActivityWatch" wants access to
        control ...). Allow it. This is per account. Without it, Safari's
        windows are recorded with no title and no address.
      - Screen Recording is not needed.
- [ ] 4. Check that goodall starts it at sign-in and again after a crash.
      Setup wrote a LaunchAgent in this account that does both, and that
      leaves ActivityWatch quit when you quit it from its menu-bar icon
      (`docs/attribution/activitywatch-rules.md`, "Starting it at sign-in, and again
      after a crash"). This should print one line naming
      `/Applications/ActivityWatch.app/Contents/MacOS/aw-qt`:

      ```
      plutil -extract ProgramArguments.0 raw ~/Library/LaunchAgents/io.github.lukert33.goodall.activitywatch.plist
      ```

      Leave ActivityWatch's own **Start at login** option, in its menu-bar
      menu, turned off: with it on, two copies start at every sign-in, and
      setup and `goodall doctor` warn. macOS may show a notice about
      background activity for goodall's LaunchAgent; note under whose name.
      Then tick item 19 of the administrator install's hand test, which
      crashes ActivityWatch on purpose and checks that it comes back.
- [ ] 5. If another account on the Mac runs ActivityWatch on 5600, check the
      two stay apart. This should print `different`:

      ```
      [ "$(curl -s http://127.0.0.1:5610/api/0/info | jq -r .device_id)" = "$(curl -s http://127.0.0.1:5600/api/0/info | jq -r .device_id)" ] && echo same || echo different
      ```

      Both accounts' buckets have the same names, because the names come
      from the Mac's name, so the `device_id` is the only thing that tells
      them apart.
- [ ] 6. Do **not** install the ActivityWatch browser extension. It can only
      send to port 5600.

Know what ActivityWatch records before you rely on it:

- **It records everything in the account**, including Safari's private
  windows, with their titles and addresses and nothing marking them
  private.
- **Any account on the Mac can read it.** ActivityWatch's server asks for
  no password, so anyone signed in to another account who knows the port
  can read the eval account's data.
- **Time spent in another account looks like work.** While another account
  is in front, the eval account's copy keeps lengthening its last window
  and does not record the person as away.

When a work block ends, goodall copies ActivityWatch's data into the
`activitywatch` folder of the log directory
(`docs/attribution/activitywatch-rules.md`, "Copies in the log directory"). **Not yet
confirmed against a real ActivityWatch:** Part 6 checks it.

### Adding ActivityWatch to an eval account later, or removing it

`goodall activitywatch add` and `goodall activitywatch remove` (both take
`--json`, ask nothing and can be run again) change an eval account that is
already set up. By hand, in the eval account:

- [ ] **Add.** Install ActivityWatch 0.14.3 into `/Applications` if it is not
      there. Make Part 3's settings: `port = "5610"` (or the port already in
      local settings) under `[server]` in both settings files. Set
      `activitywatch = true` in the record repo's `eval.toml` and commit it
      alone (`git commit eval.toml`). Run `goodall onboard` again with the
      answers file, which writes the LaunchAgent, starts ActivityWatch and
      records its port and identifier; or open ActivityWatch by hand and
      copy the two settings in as Part 3 describes.
- [ ] **Remove.** Quit ActivityWatch from its menu bar icon. Then
      `launchctl bootout gui/$(id -u)/io.github.lukert33.goodall.activitywatch`
      and `rm -f ~/Library/LaunchAgents/io.github.lukert33.goodall.activitywatch.plist`.
      Set `activitywatch = false` in `eval.toml` and commit it alone. Leave
      `~/Library/Application Support/activitywatch`, the application and
      local settings as they are: what ActivityWatch recorded is kept.
      Adding it again finds the same port.

In an account in mixed account mode the same two commands do something
else, because the ActivityWatch there is yours (ADR 0021, amended
2026-12-12; "Mixed account mode" below says what you see):

- **Add** changes nothing of ActivityWatch's. It finds your ActivityWatch
  on the port its own settings name (5600 unless you set another), checks
  that the identifier it reports is the one in this account's
  `~/Library/Application Support/activitywatch/aw-server/device_id`, sets
  `activitywatch = true` in `eval.toml` and commits it alone, records
  `activitywatch_port` and `activitywatch_device_id` in local settings, and
  copies, for each work block that has already ended, what ActivityWatch
  holds for that work block's time. With `--json` the count is
  `work_blocks_filled_in`. When ActivityWatch is not running, or the one
  answering is another account's, it changes nothing and says to open
  yours and run it again.
- **Remove** sets `activitywatch = false` in `eval.toml`, commits it alone,
  and leaves your ActivityWatch running.

## Part 4: Check what setup made

The first sign-in setup did what [answers-file.md](answers-file.md), "What
goodall onboard sets up", lists. Check it; change nothing.

- [ ] Run `goodall doctor`. It changes nothing. Every check should pass. An
      eval that uses no secrets passes the shared env file check with no
      `.env.shared` in the record repo; one that has an env file warns until
      the record repo has a `.env.shared`. Anything else it reports is a
      failure of setup: stop there.
- [ ] In the record repo you named on the setup page, `git log` starts
      with one commit of `eval.toml` and `CONSTRUCT.md`, followed by the
      first work block's record. Every commit is by your display name at
      `<contributor id>@goodall.invalid`. `git remote` prints nothing, and
      `ls ~/.gitconfig` finds no file (item 11 of the administrator
      install's hand test).
- [ ] `ls -ld` on the log directory shows `drwx------`: only this account
      can open it.
- [ ] `plutil -p ~/Library/LaunchAgents/io.github.lukert33.goodall.update-check.plist`
      shows a LaunchAgent that runs `/usr/local/goodall/bin/goodall update
      --check` at 12:00 each day. It asks GitHub for goodall's newest
      version number and sends nothing about you or your eval; launchd
      loads it at the next sign-in, and runs a check missed while the Mac
      slept when it wakes. `goodall doctor` shows when it last found an
      answer, under **Updates**. To turn it off, add
      `check_for_updates = false` to `~/.config/goodall/local-settings.toml`:
      the LaunchAgent stays, and asks nothing. While goodall cannot read
      or parse that file, the check asks nothing either, in case the file
      turns it off, and `goodall doctor` says why. A goodall installed with
      `uv tool install` alone, never set up with `goodall onboard`, has no
      daily check; `goodall update --check` still works by hand. In an
      eval account made by the administrator install, the check most
      likely asks nothing yet
      ([administrator-install.md](administrator-install.md), goodall-50mu).
- [ ] Spotlight leaves the log directory alone. Its name ends in `.noindex`
      (ADR 0019), and `goodall doctor` asks Spotlight, with `mdfind`,
      whether it can find anything inside it. The `.noindex` name works on
      macOS 26.6.2 (goodall-5300). To check by hand, put a file with an unusual name inside it, wait a minute, and
      search for that name in Spotlight; it should not be found. If it is,
      add the folder to Spotlight's Search Privacy list (System Settings,
      then Spotlight).
      The test and its results: [spotlight-exclusion-findings.md](spotlight-exclusion-findings.md).

## Part 5: Check the hooks and the prompt gate

The prompt gate runs from hooks that setup added: Claude Code's in
`~/.claude/settings.json` ([claude-code-hooks.md](../capture/claude-code-hooks.md))
and Antigravity's in `~/.gemini/config/hooks.json`
([antigravity-hooks.md](../capture/antigravity-hooks.md)). `goodall doctor` checks
both; for Antigravity it warns rather than fails.

- [ ] Before your first work block, send any prompt in Claude Code in a
      terminal. (After you pause or stop, prompts go through unrecorded
      instead; see [claude-code-hooks.md](../capture/claude-code-hooks.md).) It should be refused with a message telling you to run
      `goodall start`.
- [ ] Do the same in the Claude desktop app's Code tab. **Not yet
      confirmed:** that the Code tab runs these hooks the same way. Note
      whether it is refused.
- [ ] If the eval uses Antigravity, do the same there, with a prompt you
      would not mind leaving the Mac: Antigravity names a new conversation
      from its first prompt, with a model, even when the hook refuses it. It
      should be refused with a message telling you to run `goodall start`.
      If goodall cannot run, the prompt goes through at once with nothing
      recorded. Note which of the two you saw.

Goodall has no hooks in Codex yet (goodall-fs9.46), so there is nothing to
set up for it. Goodall does not stop a Codex prompt sent while it is not
recording, and that work is not in the record. Codex agent sessions, which
Codex calls threads, are copied when a work block ends.

`goodall timeline` asked about a running work block also copies them, for
that moment only, into a scratch folder it deletes afterward
([claude-code-hooks.md](../capture/claude-code-hooks.md)).

## Part 6: Check recording

From here on, start, pause and stop work blocks **only from the menu bar
icon**, never with `goodall start`, `goodall pause` or `goodall stop` in
Terminal. If a menu item does not work, stop there and do not do the same
thing in Terminal instead. Signs that it did not work:

- a `!` beside the icon;
- gray lines in the menu naming the item that failed;
- the icon showing a state that `goodall status` in Terminal disagrees with.

Note what you chose, what you saw and the time, and keep
`~/Library/Logs/goodall/menu-bar-icon.log`. We fix it, then you go on.

Write notes with **Add note…** in the menu: it opens a note form in your
browser that asks for the note and the moment it is about
([note-form.md](../surfaces/note-form.md)). `goodall annotate` in the Terminal app does
the same. Neither works inside Claude Code: a note is your own account, so
goodall refuses to take one from an agent. A note is never edited: to
correct the record, add a new note. The menu has no item for the timeline
or analysis yet, so those stay in Terminal.

If the note form does not work, treat it like any menu item that does not
work: stop there and report it, and do not write that note in Terminal
instead. Signs that it did not work, besides those above: the form does not
open; a "Note not saved" notification you cannot account for; or, a few
seconds after **Save note**, `goodall-note.toml` still in `~/Downloads`, or
no new file in the record repo's `notes/` folder.

- [ ] Add a workstream from the menu. Choose **Settings…**: the setup page
      opens with your current answers. Add a workstream named `rehearsal`
      and press **Save settings**. The **Record work block** submenu should
      now list it, and `git log` in the record repo should show one new
      commit changing `eval.toml`.
- [ ] From the menu, choose **Record work block** ▸ **rehearsal**. The
      binoculars turn orange, and the menu's first line says what is being
      recorded and since when. Send a prompt in Claude Code in a terminal
      and in the Code tab, then choose **Stop recording**. The lenses go
      empty again. The menu shows no message when a command works, so the
      checks below look at what it left behind. Telemetry is not recorded
      yet: Claude Code sends it only when it is started with goodall's
      settings, and nothing starts it that way yet. The transcripts are
      still copied.
- [ ] Check that the log directory's `transcripts/` folder holds a copy of
      each session, and that the record repo's `work-blocks/` folder holds
      one new file. `goodall dry-run` checks these for you: see
      "Checking a work block with `goodall dry-run`" below.
- [ ] If the eval uses Antigravity, record one more work block from the menu
      and send a prompt in a **new** Antigravity conversation (a refused
      prompt stays in its conversation, and the model reads it with the
      next one). It should go through. After **Stop recording**, the log
      directory's `gemini/` folder should hold a copy of the conversation,
      and the work block's record should list it under
      `antigravity_conversation_ids`.
- [ ] Check each menu item against `goodall status`. Choose **Record work
      block** and a workstream, then **Pause**, then **Record work block**
      again, then **Stop recording**. After each, run `goodall status` in
      Terminal and check that it agrees with the icon. While a command runs,
      the first line says what it is doing and every item is gray.
- [ ] Inside a work block started from the menu, choose **Add note…**. The
      note form opens in your browser with the text box ready for typing,
      and the menu shows "A note form is open in your browser." with **Add
      note…** gray. Type `Rehearsal: a note from the form about now.` and
      press **Save note** (or ⌘+Return). If the browser asks whether the
      page may download a file, allow it. Within a few seconds
      `goodall-note.toml` should appear in `~/Downloads` and be gone again,
      the record repo's `notes/` folder should hold one new file, committed
      (`git log -1` in the record repo), and **Add note…** should be back.
- [ ] Choose **Add note…** again, press **5 min earlier**, and check that
      the line under the moment says five minutes before you opened the
      form. Type `Rehearsal: a note about five minutes ago.` and press
      **Save note**. The new file in `notes/` should have an `occurred_at`
      five minutes before its `written_at`, and name the work block.
- [ ] Try the form's checks once: choose **Add note…**, type
      `Rehearsal: the key was sk-ant-xxxxxxxxxxxxxxxxxxxxxxxxx` (a made-up
      key in the shape goodall refuses), and press **Save note**. The form
      should say to take out what looks like a secret, and save nothing.
      Change it to `Rehearsal: I asked someone@example.org.` and press
      **Save note**: it is recorded as before, email address included,
      because a note's prose may hold one (ADR 0031). Close each form's
      tab once it is recorded. A form closed
      without saving does not block the item: choose **Add note…** again
      and a new form opens, and the earlier command ends by itself
      (**Mark mistake…** works the same way).
- [ ] Inside a work block started from the menu, choose **Mark mistake…**.
      The mistake form opens with the text box ready for typing and, under
      it, the moment you chose the item. Wait a minute, type `Rehearsal: a
      made-up mistake from the form.` and press **Save mistake**. Within a
      few seconds `goodall-mistake.toml` should be gone from `~/Downloads`,
      and `goodall mistake list` should show the mistake, marked at the
      moment you chose the item (not when you saved), naming the work block,
      with its impact, who made it and where it was caught unknown.
- [ ] After a work block has ended, choose **Work blocks…**. A page opens
      in your browser listing your latest work blocks that have ended,
      newest first, with the newest open. Read its prompts and replies,
      then pick the one before it in the list with the keyboard (Tab to the
      list, arrow keys, Return) and check the rows change. The note and
      the mistake you marked above should be in the work block they fall in.
      In Terminal, `ls -l` on the page
      (`<log directory>/timeline/work-block-page/goodall-work-blocks.html`)
      should show `-rw-------`, and `ls -ld` on its folder `drwx------`.
- [ ] On that page, under **Written by a model**, check that it says use of a
      remote model provider is off and that goodall has sent nothing. Type
      `sonnet` (or a model you have) and press **Turn on and write the
      summary**. Within a minute or two a notification says the summary is
      written; reload the page and read it, labeled with the model, apart
      from the rows. `remote_model = "sonnet"` should now be in
      `~/.config/goodall/local-settings.toml`, and the page should offer
      **Ask sonnet for a summary**. `goodall settings` shows the same
      setting under **Model-written summaries**, where unticking it removes
      the line.
- [ ] On the setup page (or `goodall settings`), under **Time limit for a
      work block**, type `90`. After you finish, `~/.config/goodall/local-settings.toml`
      should hold `work_block_time_limit_minutes = 90`; by hand, add that
      line yourself. `0` turns the time limit off, and a box left empty
      writes nothing (120 minutes in mixed account mode, off in dedicated).
      Typing `10` or `two hours` should show a problem line under the box.
- [ ] Inside a work block started from the menu, also try `goodall annotate`
      twice in Terminal: once about now, and once about a moment a few
      minutes earlier, with `--at`:

      ```
      goodall annotate "Rehearsal: a note about now."
      goodall annotate --at 14:05 "Rehearsal: a note about 14:05."
      ```

      Use a time a few minutes ago instead of 14:05. Both should say they
      are committed and name the work block, and the record repo's `notes/`
      folder should hold two new files.
- [ ] Correct a work block's workstream. Take the id of a rehearsal work
      block from the file names in the record repo's `work-blocks/` folder,
      and record that it was really for your main workstream:

      ```
      goodall fixblock <work block id> --workstream research
      ```

      A fix file appears in the record repo's `work-block-fixes/` folder,
      and the work block's own record is left unchanged.
- [ ] Delete one rehearsal work block's captured data. Run
      `goodall delete <work block id>` to see what it would delete, then
      the same with `--delete-captured-data`. Its raw copies and anything
      derived from them go; a record saying it was deleted stays. Delete
      only a rehearsal block.
- [ ] Quit and restart the icon. Choose **Quit goodall**: the icon goes, and
      does not come back by itself, because quitting is not a crash. Sign
      out and sign in again: the icon comes back, a work block starts on
      your main workstream with a notification, as at the first sign-in,
      and no setup step repeats. Note whether signing out stopped the work
      block that was running, if one was (item 15 of the administrator
      install's hand test). Choose **Stop recording**.
- [ ] If the eval includes ActivityWatch, check its copy. **Stop recording**
      shows nothing when it works, so look at the files it left, in the log
      directory (these commands print counts and file names only, never a
      title or an address; the file names hold the Mac's name):

      ```
      cd ~/evals/domain-test-logs.noindex
      ls -l activitywatch/*/ activitywatch/*/events/
      for f in activitywatch/*/events/*.json; do jq length "$f"; done
      jq '{started_at, ended_at, asked: [.buckets[] | {start_at, end_at}]}' activitywatch-sync/work-block-copies/*.json
      ```

      Expect one folder for each stop, holding `info.json`, `buckets.json`
      and one events file for each bucket; every file `-rw-------`; a count
      of events above zero for each; and one note for each work block, in
      which every bucket's `start_at` and `end_at` are the work block's own
      `started_at` and `ended_at`, because a copy holds only what
      ActivityWatch recorded inside its work block.
- [ ] See for yourself what ActivityWatch recorded of your browsing. This
      prints, for each window that had a page address, the time (in UTC), how many
      seconds it was in front, the app, the window title and the address.
      It is the raw record, so it shows what you searched for and which
      pages you read. **Read it on your own screen only; never paste it
      anywhere.**

      ```
      cd ~/evals/domain-test-logs.noindex
      jq -r '.[] | select(.data.url != null) | [.timestamp[11:19], (.duration | floor), .data.app, .data.title, .data.url] | @tsv' activitywatch/*/events/*window*.json | sort | less -S
      ```

      What to look for: a search shows up as the search page's address,
      with the search words in it, and usually in its title too. Only the
      window in front is recorded, about once a second, so a page that was
      in front for under a second may be missing, and a background tab
      never appears. Safari's private windows appear like any other.
      Without the Automation permission from Part 3, step 3, Safari's
      windows appear with no title and no address, and this prints nothing
      for them. `goodall timeline` lists the same moments as
      `application_focus` lines naming only the app.
- [ ] See goodall start ActivityWatch. Quit ActivityWatch from its own
      menu-bar icon, then choose **Record work block** from goodall's.
      Expect a few seconds with the menu's items gray while goodall waits
      for ActivityWatch to answer. Then ActivityWatch's icon should come
      back without taking the keyboard, goodall's binoculars turn orange,
      and no `!` appears. goodall says that it started ActivityWatch only in
      Terminal, so nothing else appears on screen. If goodall could not get
      ActivityWatch recording, the work block still starts, and a
      notification says "ActivityWatch is not recording"; write down that
      it appeared, and run `goodall start` in Terminal to see why. Choose
      **Stop recording**.
- [ ] See what happens when ActivityWatch quits during a work block. Choose
      **Record work block**, quit ActivityWatch from its own menu-bar icon,
      then choose **Stop recording**. The stop should still work: the
      lenses go empty and no `!` appears. goodall treats the missing copy as
      a warning, and the menu shows only failures, so expect nothing on
      screen to say the data was not copied. Write down whether anything
      did. Then choose **Record work block** again: goodall should start
      ActivityWatch again, and take the copy the stop could not. Check with
      `goodall status` in Terminal that no warning about ActivityWatch is
      left, and that a new folder is in `activitywatch/` in the log
      directory. Choose **Stop recording**.
- [ ] Read the timeline. **Stop recording** builds it. Run:

      ```
      goodall timeline
      ```

      Expect the work block you just stopped, one line for each thing that
      happened, in time order: `human typed_prompt` for each prompt you
      sent, `ai tool_call` and `harness tool_result` lines for what the
      agent did, `human note` for each note you wrote, at the moment it is
      about, and, if the eval includes ActivityWatch, `human
      application_focus` lines naming the application that was in front.
      Expect no text of yours on any line: no prompt, no window title, no
      page address, no note. An application or tool goodall has no name for shows as
      `other_application` or `other_tool`.
- [ ] Follow one pointer. Run `goodall timeline --pointers`, pick a
      `typed_prompt` line, and note its file and line number. This prints
      the start of that line of the raw record, which should be the prompt
      you typed:

      ```
      cd ~/evals/domain-test-logs.noindex
      sed -n '<line number>p' '<path after "log_directory: ">' | cut -c1-300
      ```

- [ ] Check that the timeline holds none of your words. Pick a word that was
      in a prompt, a window title or a page address during the work block
      (the name of the site you visited will do). This should print `0`:

      ```
      grep -c '<the word>' timeline/timeline.sqlite3
      ```

      The same search over `transcripts/` and `activitywatch/` will find it:
      those are the raw records, which keep everything. That includes
      anything typed into a web form that ends up in a page's address or
      title, such as a search.
- [ ] Check that it can be rebuilt. `ls -l timeline/` should show one file,
      `-rw-------`. Delete it with `rm -f timeline/timeline.sqlite3`, run
      `goodall timeline` again, and expect the same lines.
- [ ] Run the first analysis layer, after **Stop recording**:

      ```
      goodall analyze document_fidelity
      ```

      It reads the timeline and the raw records and changes neither
      (`docs/analysis/analysis-layers/document_fidelity.md`). Expect a few counts,
      then a short headline:
      - how many delegated edits there were (the agent's Edit, MultiEdit,
        Write and NotebookEdit calls), and what share are analyzable;
      - of those, what share of the agent's lines survived, were reworked or
        were restored;
      - how many other delegation events (web research, shell, subagents)
        the layer cannot tie to an outcome;
      - what it could not see.

      Your words appear nowhere in it. Write down the headline: it is the
      first answer to whether the data is good enough to analyze. The layer
      has edits to measure only if the agent edited files during the work
      block. Don't add files to the work only to give it some: Part 7 says
      why. A file the agent created counts as analyzable only from its
      second edit on, until goodall-acp.11.6 is built; the raw records keep
      the first edit, so it will be counted when the layer runs again.
- [ ] Check the layer's output. `ls -l analyses/document_fidelity/` should
      show one file, `-rw-------`. The same word as in the timeline check
      should print `0` here too:

      ```
      grep -c '<the word>' analyses/document_fidelity/document_fidelity.sqlite3
      ```

## Part 7: During the trial work block

Parts 1 to 6 check that goodall records. This part is for the trial itself:
the real work block, such as choosing and buying a domain name with Claude
Code. Everything goodall computes can be computed again from the raw
records, but what you write down while you work cannot be added afterwards.
Your own account of the work is the only record of where you caught a
mistake (ADR 0018), and later analysis is checked against it.

- [ ] Before you first choose **Record work block**, add to `CONSTRUCT.md`
      what you would count as a delegation that went well and one that went
      badly in this task, and what you expect the trial to show: roughly how
      much of the work you will hand to the agent, and where you expect to
      step in. Commit it in the record repo, so its commit time shows it was
      written first. Signing in starts a work block, so stop that one from
      the menu first if this is a fresh sign-in.
- [ ] Start, pause and stop only from the menu bar icon, as in Part 6. Use
      **Pause** for a break you will come back from, and **Stop recording**
      at the end. If a menu item does not work, stop the trial there, as
      Part 6 says, rather than carrying on in Terminal.
- [ ] Work as you normally would. Don't change how you work to give goodall
      something to measure: an open-world eval is only worth something if
      the work is real. If you would keep a shortlist in a file anyway, keep
      it there; if not, don't.
- [ ] Write each note with **Add note…** in the menu: write it on the note
      form and press **Save note**. The form starts at the moment you chose
      **Add note…**; if you write the note a little later, move the moment
      back with its buttons, so the note is tied to the moment it is about.
      `goodall annotate` in Terminal is the alternative, for example when
      the browser is in the way; the examples below show it. If the note
      form does not work, stop the trial there and report it, as Part 6
      says for menu items.
- [ ] Each time you step in on the agent's work, write a note saying what
      the agent did, what you did about it and why. Stepping in includes
      correcting it in a prompt, refusing a tool call, stopping it
      mid-reply, redoing what it did, and doing a step it could not:

      ```
      goodall annotate "I stepped in: it listed names already taken, so I told it to check availability first."
      ```

      If stopping would break your flow, note the time and write the note
      later, moving the moment back on the form, or with `--at 14:05` in
      Terminal, so it is tied to the moment you stepped in.
- [ ] At each decision, write a note saying what was decided and who
      proposed what, you or the agent:

      ```
      goodall annotate "Narrowed to three names; the agent proposed two, I added one."
      ```

- [ ] When you buy the domain, write a note that names it and says who
      first proposed it. This is the trial's outcome, the one point later
      analysis ties the agent's research to (goodall-acp.15):

      ```
      goodall annotate "Bought example.com. The agent first suggested it."
      ```

- [ ] A note is never edited. If one is wrong, write a new note that
      corrects it, rather than changing the file.

- [ ] If Claude Code compacts the conversation (it says so, or you run
      `/compact`), write down the time somewhere outside the eval. It goes
      into goodall-fs9.10, which asks what compaction does to the
      transcript.
- [ ] After **Stop recording**, run the timeline and analysis checks from
      Part 6 on this work block, and write down the `goodall analyze
      document_fidelity` headline.
- [ ] Compare the times you stepped in with what goodall found by itself.
      In `goodall timeline`, find each `human note` line for a note that
      describes stepping in, and look at what comes just before it. Note whether goodall also found that moment
      as a human action of its own (a `tool_call_rejection`, an
      `interruption`, a `permission_prompt_dismissal`), shows it only as an
      ordinary `typed_prompt`, or shows nothing. Write down the three counts.
      They are the first measure of how much of your oversight goodall can
      see without your help.
- [ ] Keep everything. goodall-acp.14 turns this work block's records into
      test fixtures, so don't delete it with `goodall delete`.

## What stays by hand, and why

| Step | Why by hand | Until |
|---|---|---|
| Removing an earlier install: the old records, ActivityWatch and the old eval account | On purpose: `goodall teardown` removes only what goodall installed or added, never records or another application's data. Deleting the eval account and revoking its keys are to become guided steps | goodall-ayy.4 |
| Installing git, uv, the agent apps and 1Password | On purpose: it needs an administrator, and they are the person's to choose | |
| Installing ActivityWatch on a Mac without Homebrew | goodall installs it only through Homebrew, and does not install Homebrew (ADR 0011) | |
| Cloning goodall and running `uv tool install ./goodall` | On purpose: goodall cannot install itself before it is there. Installing it for every account is then the administrator install's first change | |
| Installing Claude Code in the eval account | On purpose: goodall makes no network calls of its own (ADR 0011), and its installer is not a package manager's | |
| Signing in to Claude, Antigravity, Codex and 1Password | On purpose: goodall never holds a password or a sign-in (invariant 4) | |
| ActivityWatch's Accessibility and Automation permissions | On purpose: only the person can grant them | |
| Turning off ActivityWatch's own Start at login, if it is on (setup now starts ActivityWatch at sign-in and after a crash; Part 3, step 4) | On purpose: it is ActivityWatch's setting, and goodall never changes ActivityWatch's files | |
| Writing notes in Terminal | The menu's **Add note…** form is not built yet (ADR 0030) | goodall-fs9.38 |
| Reading the timeline and analysis in Terminal | On purpose: they are checks, and the menu holds no logic of its own (ADR 0024) | |

## Mixed account mode: trying goodall in an account you also use for other things

Everything above sets up **dedicated account mode**: an eval account, where
signing in means recording. That is the recommended setup. **Mixed account
mode** is a second choice, for trying goodall out on your own work in a
macOS user account you also use for other things (ADR 0021). To use it,
install goodall in that account (`uv tool install`, as [README.md](../../README.md)
shows), run `goodall onboard` there, and choose **Try it out** on the setup
page. Then do Parts 4 to 6 in that account, and skip Parts 2 and 3. The
answers file line is `account_mode = "mixed"`; the other value is
`"dedicated"`, which is also what leaving the line out means.

What changes in mixed account mode:

- **The prompt gate is off.** Your prompts are never refused for want of a
  work block. Nothing is recorded unless you start a work block, and work
  outside one is left alone.
- **Any agent conversation held during a work block is copied, whatever it
  was about.** If any part of a conversation with an agent happens while a
  work block is active, goodall copies that whole conversation when the
  work block ends, including the parts from before you started and anything
  personal in it. Stop recording before you turn to something that is not
  for the eval, and start a new conversation for it.
- **ActivityWatch is yours, and is kept to work blocks** (ADR 0021,
  amended 2026-12-12). Onboarding sets none up. If you run ActivityWatch
  in this account and want its time by application in the eval, open it
  and run `goodall activitywatch add`. From then on, when a work block
  ends, goodall copies what ActivityWatch recorded between that work
  block's start and its end, and nothing from the rest of your day. The
  same command fills in your earlier work blocks from what ActivityWatch
  still holds for their times, and says how many it filled in; running it
  again is safe. Goodall does not install ActivityWatch, start it, quit it
  or change its settings here, so keep it running while you record:
  `goodall start` warns when it is not. Until you run `add`, goodall asks
  it nothing, even when `eval.toml` says `activitywatch = true`.
  `goodall activitywatch remove` stops the copying and keeps the copies
  made; `goodall delete` removes a work block's copy with the work block.
- **Nothing starts at sign-in.** The daily update check is the same as in
  an eval account (Part 4), with the goodall this account's hooks run.
- **`goodall doctor` warns, and does not fail,** when the account is an
  administrator account. An eval account is still the recommended setup.
- Every work block record says which mode it was recorded in
  (`account_mode`), and `goodall status` shows the mode.

The menu bar icon and the notifications work as in an eval account. The
time limit is on in this mode, at 120 minutes unless you set another
(`work_block_time_limit_minutes` in local settings, or the setup page's
"Time limit for a work block"; 0 turns it off). The warning before it, and
the menu bar icon checking it every minute, are not built yet
(goodall-fs9.30.1 and goodall-fs9.30.2), so goodall ends a work block at its
deadline only when a goodall command next runs; glance at the icon, or run
`goodall status`, when unsure.

## What goodall records today, and what it does not

| Source | Recorded today? |
|---|---|
| Claude Code in a terminal | Yes: transcripts, and the prompt gate applies |
| Claude desktop app, Code tab | Expected to be the same; Part 5 confirms |
| Claude desktop app, Cowork and chat | No. Their sessions are kept in your Claude account, not on the Mac (ADR 0019) |
| Antigravity (the app, `agy` and the IDE) | Yes: conversations copied when a work block ends, and the prompt gate applies, though it lets prompts through if goodall cannot run ([antigravity-hooks.md](../capture/antigravity-hooks.md)). Not yet in the timeline (goodall-fs9.36) |
| Codex (the ChatGPT app and `codex`) | Yes: threads copied when a work block ends ([source-applications.md](../capture/source-applications.md)). No prompt gate (goodall-fs9.46). In the timeline. Not yet tried with the desktop window (goodall-fs9.43) |
| ActivityWatch (apps, windows, page addresses) | Yes, copied when a work block ends, if the eval config says `activitywatch = true`. Not yet confirmed on a real eval account. The timeline lists the copies |
| Notes (`goodall annotate`) | Yes |

"Copied when a work block ends" is when the log directory's own copies are
made. `goodall timeline` asked about a running work block also copies agent
sessions and fetches ActivityWatch's window activity, for that moment only,
into a scratch folder in the log directory that it deletes afterward
([claude-code-hooks.md](../capture/claude-code-hooks.md)).

### Checking a work block with `goodall dry-run`

After a real work block has ended, run `goodall dry-run` in the eval
account. It looks at the last finished work block and prints one line per
piece, `pass`, `FAIL` or `skip`, with what to do next under each failure.
It starts no work block, uses no model and writes nothing, so it is safe to
run at any time. Record a short real work block first (`goodall start`, a
minute of work in Claude Code, `goodall stop`).

| Line | It passes when |
|---|---|
| A finished work block is on record to check | A work block has ended in this eval (a deleted one does not count) |
| Its record is committed in the record repo | `work-blocks/<id>.json` is in the record repo and git has it committed |
| No agent session copy is waiting to be made | Nothing is left under `transcript-sync/work-blocks-to-copy/` |
| One line per app family (Claude, Antigravity, Codex) | Every agent session of that family with a record inside the work block has a copy in the log directory. A family with none passes, with a note saying so. A session you deleted with `goodall delete`, and one goodall started itself, is not expected |
| Telemetry that arrived has a sound receipt log | The receipt log names every telemetry line stored. A work block with no telemetry passes, with a note saying so |

A note is not required: notes are optional. A line that fails makes the
lines that need it `skip`, so one broken piece shows as one failure.
`goodall dry-run --json` prints the same results as one JSON document, and
the exit code is `1` when any line failed, otherwise `0`. By hand, the same
checks are: look in the record repo's `work-blocks/` folder and run `git
log` on the file; look for files in the log directory's
`transcript-sync/work-blocks-to-copy/`; look in `transcripts/` for each
session; and, for telemetry, run `goodall logs <work block id>`.

`goodall timeline` shows a work block in time order (`docs/attribution/timeline.md`);
it has not been run in a real eval account yet, and neither has `goodall
analyze document_fidelity` (`docs/analysis/analysis-layers.md`). Run `goodall
dry-run` after your first real work block (above).
