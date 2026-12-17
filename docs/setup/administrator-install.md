# The administrator install

The administrator install creates the **eval account** for you and stages
its **first sign-in setup**, so the person who will record never has to find
Users & Groups in System Settings or open a terminal in the new account
(ADR 0022). Words used here are defined in [GLOSSARY.md](../../GLOSSARY.md).

**This is a sketch until it has been run on a real Mac.** Everything below
is built and tested with goodall's fake runner only: no test creates an
account or installs anything. The last section is the checklist for the
owner's hand test (`goodall-ayy.11`).

It is three steps:

1. **In an administrator account**, install goodall for yourself from a
   clone, as the README shows: `uv tool install ./goodall`.
2. **In the same administrator account**, run `goodall onboard` and answer
   "Create it for me" on the setup page, or run `goodall onboard --answers`
   with an answers file that has an `[eval_account]` section. Goodall shows
   every change and command, then runs them: it installs goodall and the
   menu bar icon for every account if they are not there yet (section 1),
   stages the first sign-in setup and creates the eval account as a
   **standard** account.
3. **Sign in to the eval account.** After macOS's own setup screens, goodall
   finishes setting up the account by itself and starts recording. Every
   later sign-in starts recording too.

[setup-by-hand.md](setup-by-hand.md) is the checklist that runs these three
steps on a real Mac, with the by-hand steps around them. An eval account
made by hand in System Settings still works: run plain `goodall onboard` in
it and answer "I already made it" ([setup-page.md](../surfaces/setup-page.md)).

## 1. Goodall and the menu bar icon, for every account

The eval account runs goodall at every sign-in, from its Claude Code hooks
and from the menu bar icon, so goodall must be where every account can run
it and **only root can change it**: otherwise the eval account, or an agent
working in it, could change what records it.

Goodall goes in `/usr/local/goodall`, with its command at
`/usr/local/goodall/bin/goodall`. `/usr/local` is where an administrator
puts software for the whole Mac; on a Mac with an Apple chip Homebrew uses
`/opt/homebrew` instead, so `/usr/local` belongs to root. Goodall's own
folder keeps its Python and its whole environment together, owned by root,
and easy to remove.

**The administrator install does this itself** when goodall or the icon is
missing (`goodall.setup.every_account_install`). The goodall you installed with
`uv tool install ./goodall` is yours alone, in your home folder, where the
eval account cannot run it. It knows which clone it was installed from,
because uv records that beside it, and installs from the same clone. The
commands are the first in the plan, shown before any of them runs. Before
planning them goodall checks that it can find the clone, that `uv` is
0.13.4 or newer, and that Apple's Command Line Tools are installed
(`xcode-select --install`), and refuses with what to do next otherwise.

- A goodall already at `/usr/local/goodall`, or an icon already in
  `/Applications`, is left as it is and shown as unchanged.
- A goodall there that an account other than root can change is refused,
  not replaced.
- The goodall in your home folder stays. In the administrator account,
  typing `goodall` may run either one, depending on your PATH; both read
  the same files.
- **To update goodall later**, run `goodall update` for your own copy: it moves the clone to the newest tagged
  version and reinstalls, and stops while a work block is open. For the one every account runs (it changes
  nothing there), an administrator moves the clone to that tag and runs `scripts/install-for-every-account.sh`.
  By hand: run `git pull` in the clone, then
  `uv tool install --reinstall ./goodall` for your own copy and
  `scripts/install-for-every-account.sh` for the one every account runs.
  The script runs the same commands as below, whether or not goodall is
  already installed.
- **Two goodalls on one PATH.** `uv tool install` copies goodall, so each
  install keeps the commands of the day it was made. Both print
  `goodall 0.0.1`, but `goodall --version` also prints when that copy was
  installed, for example `goodall 0.0.1 (installed 2026-12-05 14:24)`. If
  `goodall <command>` answers "invalid choice" for a command you know is on
  `main`, run `which -a goodall`: the first line is the one that ran. When
  it is `/usr/local/goodall/bin/goodall` and its install time is older than
  your last `git pull`, run `scripts/install-for-every-account.sh` again.

The commands do three things:

1. Installs goodall from the clone, with
   `sudo env UV_TOOL_DIR=/usr/local/goodall/tools UV_TOOL_BIN_DIR=/usr/local/goodall/bin UV_PYTHON_INSTALL_DIR=/usr/local/goodall/python uv tool install --managed-python --reinstall <clone>`.
   `--managed-python` and `UV_PYTHON_INSTALL_DIR` put the Python goodall
   runs on inside the same root-owned folder; a Python from Homebrew would
   be one the administrator account can change. The script names `uv` by its
   full path because `sudo` does not search Homebrew's folder.
2. Builds the menu bar icon with `menu-bar-icon/build.sh`, as the
   administrator, not root. It is built from the clone because the built
   icon is not shipped inside goodall's package (ADR 0024).
3. Copies it to `/Applications/goodall.app` with `sudo`, so root owns it.

`uv` downloads that Python and the packages goodall needs: with Homebrew
installing ActivityWatch, it is one of the two commands of the install that
use the network (ADR 0011, amended 2026-12-03). If a command fails, the
install stops there, before anything is staged and before the account is
created; running the same `goodall onboard` command again makes only what
is still missing.

## 2. Run the administrator install

The easy way: run plain `goodall onboard` in the administrator account,
choose an eval account and a new eval on the setup page, and answer "Create
it for me" with the new account's name ([setup-page.md](../surfaces/setup-page.md)).
The page writes the answers file below for you, and goodall runs this same
install when the file arrives.

Or write an answers file as [answers-file.md](answers-file.md) shows, for the
eval account (its folders are in the eval account's home, so write them
with `~/`; goodall refuses them otherwise), and add:

```toml
[eval_account]
create = true
name = "goodall-eval"
```

`account_mode` must be `"dedicated"` and `eval` must be `"new"`. Leave out
`[claude_code] goodall_program`, or set it to `/usr/local/goodall/bin/goodall`:
the eval account's hooks run the goodall installed for every account.

```
goodall onboard --answers ~/goodall-answers.toml --plan
goodall onboard --answers ~/goodall-answers.toml
```

Run in any account but the one the answers name, this does **not** set up
the account it runs in. Before changing anything it checks:

- this is an administrator account (`/usr/bin/id -Gn` lists `admin`);
- goodall is at `/usr/local/goodall/bin/goodall`, owned by root, and no
  other account can change it;
- `[claude_code] goodall_program`, if given, is that goodall;
- the menu bar icon is at `/Applications/goodall.app`;
- no account has the name: not in `/usr/bin/dscl . -list /Users` (which only
  reads), and no home folder `/Users/<name>` left by a deleted account.

Then it shows the table of changes and every command, and runs them in this order,
each with `sudo` and the terminal handed over to it, so macOS asks for the
passwords and goodall never sees one. One command is the exception, and
comes first when it is planned at all: installing ActivityWatch, below. With `name = "goodall-eval"`, run
from the administrator account `goodall-administrator`, and `<temporary>`
standing for a folder only that account can open, which goodall removes
afterwards:

```
/usr/bin/sudo /usr/bin/install -d -o root -g wheel -m 0755 '/Library/Application Support/goodall'
/usr/bin/sudo /usr/bin/install -o root -g wheel -m 0644 <temporary>/eval-account-answers.toml '/Library/Application Support/goodall/eval-account-answers.toml'
/usr/bin/sudo /usr/bin/install -o root -g wheel -m 0755 <temporary>/first-run '/Library/Application Support/goodall/first-run'
/usr/bin/sudo /usr/bin/install -o root -g wheel -m 0644 <temporary>/io.github.lukert33.goodall.first-run.plist /Library/LaunchAgents/io.github.lukert33.goodall.first-run.plist
/usr/bin/sudo /usr/bin/install -o root -g wheel -m 0644 <temporary>/io.github.lukert33.goodall.menu-bar-icon.plist /Library/LaunchAgents/io.github.lukert33.goodall.menu-bar-icon.plist
/usr/bin/sudo /usr/sbin/sysadminctl -addUser goodall-eval -password - -adminUser goodall-administrator -adminPassword -
```

Only `--plan` adds a paragraph of details for each change (who owns it, its
permissions); a run that makes the changes shows the table and the commands,
so what is printed after you save your settings stays short.

After the plan and before the first command, goodall says what the
`Password:` prompt is. `sudo` itself prints only that one word. Goodall
says that macOS is asking, for the password you sign in to this Mac with,
and that goodall never sees a password. The terminal never asks a question
(invariant 9), so that prompt is where you agree to the plan.

What goodall says about stopping depends on the first command:

- When the first command runs with `sudo`, Control-C at the prompt stops
  with nothing changed, and goodall says so.
- When it does not (building the menu bar icon, or Homebrew installing
  ActivityWatch), that step makes its changes before any prompt. Goodall
  names the step and says its changes stay in place.
- `sudo` asks nothing for a few minutes after a password was typed in the
  same Terminal window. Goodall says that the commands then start at once.
- When `Password:` appears again later, stopping then leaves in place the
  changes already made.

Each change is then named as a numbered step, `Step 3 of 7: First-run
script.`, before its commands run, so whatever a command prints or asks
has a heading. The last step says that macOS asks for two passwords: the
one you sign in to this Mac with, and a new one for the new account. It
says to choose one you use nowhere else and can type at the sign-in
screen, and to save it in your password manager. What the two
prompts print, and in which order, is not known until the hand test.


| What | Where | Owner | Permissions |
|---|---|---|---|
| Staging folder | `/Library/Application Support/goodall` | root:wheel | `0755` |
| Answers for the eval account, a byte-for-byte copy of your answers file | `/Library/Application Support/goodall/eval-account-answers.toml` | root:wheel | `0644` |
| First-run script | `/Library/Application Support/goodall/first-run` | root:wheel | `0755` |
| First-run LaunchAgent | `/Library/LaunchAgents/io.github.lukert33.goodall.first-run.plist` | root:wheel | `0644` |
| Menu bar icon LaunchAgent | `/Library/LaunchAgents/io.github.lukert33.goodall.menu-bar-icon.plist` | root:wheel | `0644` |
| goodall on every account's PATH, one line: `/usr/local/goodall/bin` | `/etc/paths.d/goodall` | root:wheel | `0644` |
| The eval account, a standard account | `/Users/goodall-eval` | the new account | macOS's own |

### Installing ActivityWatch

When the answers are for a new eval that includes ActivityWatch
(`activitywatch = true`) and `/Applications/ActivityWatch.app` is not
there, the first command in the plan has Homebrew install it:

```
/opt/homebrew/bin/brew install --cask activitywatch
```

- **Why goodall does this.** ActivityWatch is not installed with goodall,
  because a person first reads what it records and chooses it on the setup
  page. Once chosen, it is something goodall needs, so goodall installs it
  rather than sending the person away to do so (ADR 0011, amended
  2026-12-03).
- **What Homebrew does.** Its `activitywatch` cask downloads
  ActivityWatch's own disk image from its GitHub release, checks it
  against a checksum, and copies `ActivityWatch.app` into `/Applications`.
  ActivityWatch's downloads page lists the cask as a way to install it.
  Goodall itself downloads nothing.
- **Not with `sudo`.** Homebrew refuses to run as root, so the command
  runs as the administrator account, with the terminal handed over.
  Goodall looks for `brew` at `/opt/homebrew/bin/brew` (Apple silicon) and
  `/usr/local/bin/brew` (Intel).
- **First, and it stops the install if it fails.** Nothing is staged and
  no account is created. Fix what Homebrew reported, or install
  ActivityWatch by hand, and run the same command again.
- **Without Homebrew** goodall plans nothing for ActivityWatch, warns with
  where to download it, and makes the rest of the install. Goodall does
  not install Homebrew. The eval account's first sign-in copes with a
  missing ActivityWatch, and each later sign-in tries again.
- **An ActivityWatch already there is left alone.**
- **The version.** Goodall was tested with ActivityWatch 0.14.3. It reads
  the installed version from the application and warns when it is another
  one; it never refuses.
- **An existing eval.** Whether an existing eval includes ActivityWatch is
  in its record repo, which the administrator account does not have, so
  goodall installs nothing: install ActivityWatch by hand first.

- **Never `/Users/Shared`**: every account can write there.
- **No password is on any command line**, where any program on the Mac
  could read it. `-password -` makes `sysadminctl` ask for the new
  account's password; `-adminPassword -` makes it ask for yours. `sudo`
  asks for yours first.
- **No secure token on a Mac with FileVault.** The account this makes gets
  no secure token (seen on a real Mac, 2026-12-16), and `sysadminctl` warns
  "No clear text password or interactive option was specified (adduser,
  change/reset password will not allow user to use FDE)". After a restart,
  unlock the disk with your own account, then sign in to the eval account.
  goodall-nxxw works out whether the install can give it a token.
- **A standard account**: `sysadminctl` makes an administrator only with
  `-admin`, which goodall never passes.
- **Every staged file is readable by every account.** The answers file holds
  no secret (goodall refuses one), but it does hold your secret
  *references*, which name vaults and items in 1Password.
- **The files come first and the account last.** If creating the account
  fails, for example after a mistyped password, run the same command again:
  it creates only the account. Run again once everything is in place, it
  says `Nothing to change`.

What the staged files say:

- The **PATH file** is one line, `/usr/local/goodall/bin`. macOS's
  `path_helper` reads every file in `/etc/paths.d` for each account's login
  shell, so a new Terminal window in any account, the eval account included,
  finds `goodall` (`goodall annotate`, `goodall status`). A shell profile
  would reach only the account it belongs to, and the account could change
  it; this file is root's alone.
- The **first-run script** is a few lines of comment and one command,
  `exec "/usr/local/goodall/bin/goodall" sign-in`. Every decision is in
  `goodall sign-in`, in Python.
- The **first-run LaunchAgent** runs the script at every sign-in to every
  account (`RunAtLoad`, `LimitLoadToSessionType` Aqua).
- The **menu bar icon LaunchAgent** runs
  `/Applications/goodall.app/Contents/MacOS/goodall-menu-bar-icon` at every
  sign-in to every account, with `GOODALL_COMMAND` set to
  `/usr/local/goodall/bin/goodall` ([menu-bar-icon.md](../surfaces/menu-bar-icon.md)),
  and `KeepAlive` with `SuccessfulExit` false: it brings the icon back if
  it crashes, but not after **Quit goodall**, which exits cleanly. In an
  account where goodall is not set up, the icon says so in its menu.

## 3. The first sign-in, and every sign-in after

The first-run script runs `goodall sign-in` at every sign-in to every
account:

- **In any other account** it stops at once, having read the eval
  account's name from the staged answers file and changed nothing.
- **In the eval account, the first time**, it sets the account up from the
  staged answers file, exactly as `goodall onboard --answers` would, showing
  each change before making it. It refuses the staged file unless root owns
  it and no other account can change it. When setup succeeds it notes so in
  `~/.config/goodall/first-sign-in-done`, and no later sign-in repeats a
  setup step. When setup fails, nothing is noted and the next sign-in tries
  again.
- **In the eval account, at every later sign-in**, if the eval includes
  ActivityWatch and its port or identifier is still missing from local
  settings (it was not installed yet at the first sign-in, or did not
  answer in time), or the LaunchAgent that starts it is not written (an
  account set up before goodall wrote one), goodall finishes
  ActivityWatch's part of setup, as onboarding does. Only that part of
  setup runs again, never the rest:
  the staged answers may be older than the account's own files. A warning
  there never stops the sign-in, and the next sign-in tries again.
- **In the eval account, every time**, it starts a work block on your main
  workstream, as a background start, with a notification saying recording
  started because you signed in. If a work block is already active it
  starts nothing.

launchd shows a program's output to nobody, so in the eval account
everything `goodall sign-in` prints also goes to
`~/Library/Logs/goodall/sign-in.log`, readable by that account only. After
the first sign-in, and whenever setup fails, goodall opens that log in
your text editor, so you can read what it did and what to do next.

When the eval includes ActivityWatch, first sign-in setup also gives this
account's ActivityWatch a port of its own and records the identifier it
reports, which the staged answers cannot carry because the account did not
exist when they were written: it sets the port in ActivityWatch's two
settings files before ActivityWatch first starts in the account, writes a
LaunchAgent in the eval account's own `~/Library/LaunchAgents` that
starts ActivityWatch at each sign-in and again after a crash, starts it
through that LaunchAgent, and records its port and identifier in local
settings ([answers-file.md](answers-file.md), "ActivityWatch"). The
LaunchAgent is the eval account's alone, not one the administrator
install places in `/Library/LaunchAgents`, so ActivityWatch never starts
in any other account. If ActivityWatch is not installed or does not
answer within 15 seconds, setup still finishes, and the log says what to
do; each later sign-in finishes ActivityWatch's part once it can.
The administrator install has Homebrew install ActivityWatch when it can
("Installing ActivityWatch" above); the macOS permissions its window
watcher needs stay by hand.

First sign-in setup, like `goodall onboard` in any account, also writes a
LaunchAgent in the eval account's own `~/Library/LaunchAgents` that runs
`goodall update --check` once a day, at noon or when the Mac next wakes
after it ([setup-by-hand.md](setup-by-hand.md)). It is per account, not in
`/Library/LaunchAgents`, so the administrator install itself writes no
LaunchAgent for it. `check_for_updates = false` in local settings turns the
check off.

**In an eval account the daily check most likely asks nothing yet.** This
is read from the code and not yet tried on a Mac. Goodall finds the
repository it came from in the clone it was installed from, which is in
the administrator's home folder, and git run as the eval account refuses
a clone another account owns. The check then asks nothing and keeps no
answer, the menu bar shows no newer version, and after three days
`goodall doctor` warns that goodall has never found out whether one
exists. Until Beads issue goodall-50mu ("goodall update --check in the
eval account cannot read the administrator's clone") is fixed, run
`goodall update --check` from the administrator account instead.

Setup commits the record repo's first files, so git needs a name and email,
and a new account has none. Goodall sets them in the record repo's own
settings only: your display name, and your contributor id at
`goodall.invalid`, an address that reaches nobody. The eval account's global
git settings are left alone ([answers-file.md](answers-file.md), "The record
repo's git identity").

### Turning off recording at sign-in

Starting a work block at sign-in is on by default in an eval account: the
account is the consent boundary, so signing in means recording (ADR 0021).
To turn it off, add this line to `~/.config/goodall/local-settings.toml` in
the eval account:

```toml
start_at_sign_in = false
```

Leave it out, or write `true`, to turn it back on. Nothing ever starts at
sign-in in mixed account mode.

### Signing out

Signing out should stop the work block as a background stop. The stop is
built: `goodall stop --background sign-out` ends it and shows a notification
saying so. **What runs it at sign-out is not built**, because whether macOS
lets anything run dependably at sign-out is unknown until the hand test.
Until then a work block nobody stopped is closed by the three-hour idle
rule at its last activity. Switching to another account, and closing the
lid, do not stop it, on purpose: agents keep working there (ADR 0021).

## What goodall doctor checks

In any account, `goodall doctor` checks, and only checks, under
**First sign-in**:

- goodall at `/usr/local/goodall/bin/goodall` is owned by root and no other
  account can change it;
- the staging folder, the first-run script and the staged answers file are
  owned by root and no other account can change them;
- both LaunchAgents are owned by root, no other account can change them, and
  they still run the first-run script and the menu bar icon, with
  `GOODALL_COMMAND` and `KeepAlive` as above;
- `/etc/paths.d/goodall` is owned by root, no other account can change it,
  and it holds the one line `/usr/local/goodall/bin`.

"No other account can change it" covers more than the file's own permissions.
Each of these files counts as protected only when every folder above it, up
to `/`, is owned by root and cannot be written by group or others (a sticky
folder such as `/tmp` is the exception: there an account may delete only what
it owns), and when no access control list on the file or those folders allows
a write. Doctor reads the lists with `ls -lde`, which only looks. A listing it
cannot read counts as a failure. By hand, `ls -lde` on the file and each
folder above it shows the same.

**In the account that ran the administrator install**, these four are the
whole report. Nothing of goodall's is set up there, on purpose, so the
checks of an eval account's own setup would only fail or be skipped.
Doctor says which account is the eval account, checks what the install put
on the Mac, and says to sign in to the eval account and run `goodall
doctor` there for the rest. `--json` then has
`eval_account_checked_elsewhere`, the eval account's name.

Every other account gets every check. That is the eval account itself, an
account with goodall settings of its own, and a standard account, so a
second eval account that is not set up yet is not told all is well. It is
also any account when no account on this Mac has the name the staged
answers give, as after the eval account was deleted.

On a Mac with none of these files, all four pass with a note. A failure
gives the `sudo chown` and `sudo chmod` commands to fix it from an
administrator account, or says to run the administrator install again,
which writes each file back exactly.

Not built yet: anything that runs at sign-out.

## Removing it again: goodall teardown

`goodall teardown` shows everything it would remove, with every command,
and changes nothing; `goodall teardown --remove-setup` removes it. It never
touches the record repo, the log directory or ActivityWatch's data, and
prints where they are.

- **In any account** it ends a work block that is recording, as Quit goodall
  does, quits the menu bar icon (`launchctl bootout` when its LaunchAgent
  started it, so it is not started again until the next sign-in), unloads
  and removes the LaunchAgent onboarding wrote for ActivityWatch (which
  ends the ActivityWatch it started, and leaves ActivityWatch and its data
  alone), unloads and removes the LaunchAgent onboarding wrote to run
  `goodall update --check` once a day
  (`~/Library/LaunchAgents/io.github.lukert33.goodall.update-check.plist`),
  takes goodall's hooks out of Claude Code's and Antigravity's settings,
  and removes the update check's last answer, local settings, the env file
  and the first sign-in marker. It commits a teardown record to the record
  repo ([record-schemas.md](../capture/record-schemas.md)), which leaves out
  the update check: it is about goodall, not the eval.
- **From an administrator account** it also removes, each with `sudo` and
  the terminal handed over, both LaunchAgents, `/etc/paths.d/goodall`, the
  staged answers file and the first-run script, then the staging folder
  (with `rmdir`, so a folder holding anything goodall did not put there is
  left, with a warning). With `--include-installed-goodall` it then removes
  `/usr/local/goodall` and `/Applications/goodall.app`. Every account that
  still uses goodall runs those, so do that last.
- **In the eval account**, which is a standard account, it leaves the
  administrator install's files and says to run it from an administrator
  account. It keeps the first sign-in marker until they are gone: without
  the marker, the next sign-in would set the account up again.

Deleting the eval account, revoking its tokens and API keys, and a final
export stay by hand; teardown lists them and does none (goodall-ayy.4).

## Not yet confirmed: the hand test checklist

Everything above was built without running any of it on a Mac. Tick each
item during the hand test (`goodall-ayy.11`), in a throwaway account, and
note what really happened. The same list is a comment on that issue.

- [ ] 1. `sudo env UV_TOOL_DIR=... UV_TOOL_BIN_DIR=... UV_PYTHON_INSTALL_DIR=... uv tool install --managed-python` installs goodall at `/usr/local/goodall/bin/goodall`, with its Python under `/usr/local/goodall/python`, every file owned by root and not writable by others, and a standard account can run it.
- [ ] 2. `/usr/sbin/sysadminctl -addUser <name> -password - -adminUser <administrator> -adminPassword -`, run with `sudo` and the terminal handed over, asks in the terminal for the administrator's password and for the new account's password (once or twice?), and creates the account. Note exactly what it prints. If it does not, try `interactive` in place of `-adminUser ... -adminPassword -`.
- [ ] 3. The account it creates is a standard account (`id -Gn <name>` has no `admin`), with its home folder at `/Users/<name>`.
- [x] 4. On a Mac with FileVault: `sysadminctl -secureTokenStatus <name>` says whether the new account has a secure token (Q79). Answered 2026-12-16 on a real Mac: it has none, so it cannot unlock the disk at startup (goodall-nxxw).
- [ ] 5. `sudo` asks for the password once and remembers it for the six `install` commands and `sysadminctl`, so the administrator is asked at most three times in all.
- [ ] 6. `/usr/bin/install -o root -g wheel -m <mode>` leaves each staged file owned by root:wheel with that mode, and `install -d` makes `/Library/Application Support/goodall` the same way.
- [ ] 7. What macOS shows at the new account's first sign-in (its own setup screens), and whether the first-run LaunchAgent runs only after them.
- [ ] 8. A LaunchAgent in `/Library/LaunchAgents`, owned by root, runs the root-owned first-run script at sign-in for a standard account, with `HOME` set to that account's home folder.
- [ ] 9. In every other account, the first-run script runs and changes nothing: no `~/Library/Logs/goodall/sign-in.log` appears there.
- [ ] 10. `open -t` from the first-run LaunchAgent opens the sign-in log in TextEdit in front of the person, after macOS's setup screens.
- [ ] 11. The first sign-in, in an account with no git settings, finishes setup; `git log` in the record repo shows the display name and `<contributor id>@goodall.invalid`, and `~/.gitconfig` was not created.
- [ ] 12. The menu bar icon's LaunchAgent starts the helper at sign-in in a standard account, the helper finds goodall through `GOODALL_COMMAND`, and Quit goodall (exit 0) is not undone while a crash is.
- [ ] 13. The notification at a sign-in start appears under goodall's name, and whether the helper's notification permission question appears first (ADR 0024, Q80).
- [ ] 14. In an administrator account, and any other account where goodall is not set up, the menu bar icon's menu says goodall is not set up there, and nothing else happens.
- [ ] 15. Whether anything runs dependably at sign-out, so `goodall stop --background sign-out` can be triggered; what fast user switching and closing the lid do to a work block started at sign-in (Q81).
- [ ] 16. `dscl . -list /Users` lists every local account, and a home folder left by a deleted account is found at `/Users/<name>`.
- [ ] 17. A new Terminal window in the eval account finds goodall: `command -v goodall` prints `/usr/local/goodall/bin/goodall`, and so does a new window in the administrator account.
- [ ] 18. For an eval that includes ActivityWatch, with ActivityWatch installed and never run in the new account: first sign-in setup writes `~/Library/Application Support/activitywatch/aw-server/aw-server.toml` and `aw-client/aw-client.toml` holding `port = "5610"`, `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/io.github.lukert33.goodall.activitywatch.plist` starts it on 5610 without a macOS dialog (note any that appears, and whether it answers within 15 seconds), local settings gain `activitywatch_port` and `activitywatch_device_id`, and no "ActivityWatch is not recording" notification follows. ActivityWatch keeps its own defaults for every other setting (its source says so: `load_config_toml` in aw-core). With another account's ActivityWatch on 5600 meanwhile, `curl -s http://127.0.0.1:5600/api/0/info` and the same on 5610 report different `device_id`s.
- [ ] 19. For an eval that includes ActivityWatch: goodall's LaunchAgent restarts ActivityWatch after a crash and not after a quit, and starts it at sign-in alone. With ActivityWatch running, `launchctl print gui/$(id -u)/io.github.lukert33.goodall.activitywatch` shows it loaded with the aw-qt process's pid, and `pgrep -x -U $(id -u) aw-qt` prints that pid. `kill -9` that pid: within about ten seconds ActivityWatch's icon is back, and `curl -s http://127.0.0.1:5610/api/0/info` answers with the same `device_id`; note whether its watchers were started twice (`ps -U $(id -u) -o pid,command | grep aw-watcher`). Then choose Quit ActivityWatch from its icon: it stays quit for a minute, and the next **Record work block** brings it back with `launchctl kickstart`. Note what macOS shows about background items for this LaunchAgent, and under whose name. Turn on ActivityWatch's own Start at login, sign out and in, and note what happens with two launchers (expected: one aw-qt, and `goodall doctor` warns); turn it off again.
- [ ] 20. `goodall teardown --remove-setup` in an account where the menu bar icon was started at sign-in: `pgrep -U <uid> -f /Applications/goodall.app/Contents/MacOS/goodall-menu-bar-icon` finds the helper, `launchctl print gui/<uid>/io.github.lukert33.goodall.menu-bar-icon` succeeds without `sudo`, and `launchctl bootout` on the same name removes the icon and it does not come back. After **Quit goodall** and `goodall start`, which opens it with `open`, `pkill` with the same `-U` and `-f` ends it.
- [ ] 21. `goodall teardown --remove-setup --include-installed-goodall`, run from the administrator account with `/usr/local/goodall/bin/goodall`, removes that folder and `/Applications/goodall.app` last and still prints its whole report, although its own program is gone by then.
- [ ] 22. For a new eval that includes ActivityWatch, with Homebrew installed and no `/Applications/ActivityWatch.app`: the plan lists `/opt/homebrew/bin/brew install --cask activitywatch` first, and it runs before any `sudo` command. Note whether Homebrew asks for a password, whether it works from an administrator account other than the one that installed Homebrew, and which version it installs (a warning follows when it is not 0.14.3). Afterwards `/Applications/ActivityWatch.app/Contents/MacOS/aw-qt` is there. At the eval account's first sign-in, note what macOS shows when goodall's LaunchAgent first starts an ActivityWatch that Homebrew downloaded (a "downloaded from the internet" question, or nothing), and whether ActivityWatch answers within 15 seconds. Run the same `goodall onboard` again: the plan shows ActivityWatch as unchanged and runs no Homebrew command. On a Mac without Homebrew: the install warns with the downloads address and still creates the account.
- [ ] 23. From a goodall installed with `uv tool install ./goodall` and nothing in `/usr/local/goodall` or `/Applications/goodall.app`: the plan lists the `uv tool install` command first, then the icon's build and copy; `sudo` asks for the password once for all of them; uv, run with `sudo` from your home folder, can read the clone and leaves nothing owned by root in it or in `~/.cache/uv` that later gets in your way; the build runs as you; and afterwards `goodall doctor` passes **First sign-in**. Note how long uv takes and what it prints.
- [ ] 24. For an eval that includes ActivityWatch, with a work block recording and ActivityWatch's icon showing: choose **Pause** in goodall's menu. ActivityWatch's icon goes within about five seconds, `pgrep -x -U $(id -u) aw-qt` prints nothing, no `aw-server` or `aw-watcher` process of this account is left (`ps -U $(id -u) -o pid,command | grep aw-`), and it stays gone for a minute (launchd does not restart it: note the last exit status in `launchctl print gui/$(id -u)/io.github.lukert33.goodall.activitywatch`, expected 0). **Record work block** brings it back, and the copy taken at the next **Stop** has events from after the restart. Do the same with **Stop**, and with **Quit goodall** while recording. Note anything goodall prints about ActivityWatch still running.
