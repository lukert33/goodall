# The answers file, and `goodall onboard --answers`

An **answers file** holds one person's answers to goodall's setup questions
(GLOSSARY.md). Plain `goodall onboard` opens the setup page, which saves one
when you press its Finish setup button ([setup-page.md](../surfaces/setup-page.md),
ADR 0012). For unattended setup, or to set up again from a file the page
saved, write or keep the answers file yourself and run:

```
goodall onboard --answers ~/goodall-answers.toml --plan
goodall onboard --answers ~/goodall-answers.toml
```

The first command shows every change the answers call for and makes none.
The second shows the same plan and then makes those changes, and nothing
else. Goodall never asks a question in the terminal, so **supplying the
answers file is the go-ahead**: look at the plan with `--plan` first.

`--json` prints the result as one JSON document instead (see the end of this
page).

## What goodall onboard sets up

Parts 4 and 5 of [setup-by-hand.md](setup-by-hand.md) check what it made.
In the order goodall does it:

| Change | What | For an existing eval |
|---|---|---|
| `record_repo` | The record repo folder, made a git repository with **no remote**. Goodall commits to it and never pushes (ADR 0023). | Must already be there, and be a git repository. |
| `eval_config` | `eval.toml` in the record repo, with you as the one contributor. | Left exactly as it is. You must already be in its roster. The one exception: names added in `[existing_eval]` (below) join its `workstreams` line. |
| `construct` | `CONSTRUCT.md` in the record repo, when the answers give a construct. | Not written. |
| `record_repo_commit` | One commit of `eval.toml` and `CONSTRUCT.md`, and nothing else. | No commit, unless a workstream was added: then one commit of `eval.toml` alone. |
| `log_directory` | The log directory, which only this macOS user account can open. | The same. |
| `env_file` | The env file, `.env` beside local settings, readable by this account only, holding secret references only. | The same. |
| `local_settings` | `local-settings.toml` in `~/.config/goodall/`. | The same. |
| `claude_code_hooks` | Goodall's five hooks in Claude Code's user settings, `~/.claude/settings.json`, beside anything already there ([claude-code-hooks.md](../capture/claude-code-hooks.md)). | The same. |
| `antigravity_hooks` | Goodall's entry in Antigravity's hooks file, `~/.gemini/config/hooks.json`, beside every other entry ([antigravity-hooks.md](../capture/antigravity-hooks.md)). Written whether or not Antigravity is installed yet. | The same; an entry turned off is turned on again. |
| `update_check_agent` | A LaunchAgent in this account, `~/Library/LaunchAgents/io.github.lukert33.goodall.update-check.plist`, that runs `goodall update --check` (the goodall the hooks run) once a day, at 12:00 or when the Mac next wakes after it. It asks GitHub for goodall's newest version number and sends nothing about you or your eval. launchd loads it at your next sign-in. `check_for_updates = false` in local settings turns the check off and leaves the file. In every account mode. | The same. |
| `activitywatch_server_settings` | Only when the eval includes ActivityWatch, in dedicated account mode: `port = "5610"` (or your `[activitywatch] port`) under `[server]` in ActivityWatch's server settings, `~/Library/Application Support/activitywatch/aw-server/aw-server.toml`. See "ActivityWatch" below. | The same. |
| `activitywatch_watcher_settings` | The same port in its watchers' settings, `.../activitywatch/aw-client/aw-client.toml`. | The same. |
| `activitywatch_launch_agent` | A LaunchAgent in this account, `~/Library/LaunchAgents/io.github.lukert33.goodall.activitywatch.plist`, that starts ActivityWatch at sign-in and again after a crash, but not after you quit it. Only when ActivityWatch is in `/Applications`. | The same. |
| `activitywatch_identifier` | `activitywatch_port` and `activitywatch_device_id` in local settings, from asking ActivityWatch, which is started first, through that LaunchAgent, if nothing answers. | The same. |

The hooks come after local settings: in dedicated account mode, once they
are in, Claude Code refuses prompts until you run `goodall start`.
ActivityWatch comes last, because it is the one step that can only warn.

Goodall onboard does **not** do these; they stay by-hand steps in
[setup-by-hand.md](setup-by-hand.md):

- Install anything for the whole Mac, goodall included (Part 1). Creating
  the eval account is done by the administrator install, from an
  administrator account ([administrator-install.md](administrator-install.md)).
- Install Claude Code in the eval account, and sign in to it (Part 2).
  Git's name and email are not needed: see "The record repo's git
  identity" below.
- Grant the macOS permissions ActivityWatch's window watcher needs
  (Part 3). Only the person can grant those. Installing it is part of
  Part 1; giving it its own port, starting it at sign-in and after a
  crash, and recording its identifier are done for you (see
  "ActivityWatch" below).
- Write the shared env file, `.env.shared`. What it should hold is not
  decided yet, so `goodall doctor` keeps warning that it is missing.

## Running it again

Running goodall onboard again is safe:

- **With the same answers, nothing changes**, and the plan says
  `unchanged` on every line.
- **With changed answers, only what differs changes.** In local settings and
  the env file, a setting that differs has its one line replaced, and a
  setting that is missing is added at the end under a comment saying goodall
  onboard added it. Every other line, your own comments included, stays as
  it was. The plan names each setting it changes, never a secret
  reference's value.
- **`eval.toml` and `CONSTRUCT.md` are never rewritten.** They are committed
  records you may have edited on purpose, such as adding a workstream. If
  one says something other than the answers, the plan warns, leaves it as
  it is, and the eval goes on using what the file says. To change one, edit
  it and commit the change with git in the record repo.
- **Claude Code's settings** keep every setting they had. Goodall adds each
  of its hooks that is missing, and replaces an older goodall hook (one
  that runs another goodall, say) rather than adding a second. The file is
  written back as indented JSON.
- A setting the answers leave out is left as it is in local settings. The
  ActivityWatch ones are the exception when they are missing: goodall asks
  ActivityWatch for them (below). Once recorded, they are not asked again.
- If a change fails part way, goodall stops there and says which changes it
  made. Fix what it names and run the same command again: it makes only
  what is still missing.

## The format

An answers file is TOML. The setup page writes exactly this format; it
leaves out `[activitywatch]` (goodall onboard finds what it needs, see
"ActivityWatch" below), never writes `[[new_eval.scope]]`, and writes `[claude_code]` only when the hooks
already run a goodall by its full path. Every value below is an example; use your own. Keys
not marked optional are required.

```toml
# A goodall answers file. Run: goodall onboard --answers <this file>
schema_version = 1

# "dedicated" for an eval account, used for this eval and nothing else (the
# recommended setup), or "mixed" for a macOS user account you also use for
# other things, the "Try it out" choice (ADR 0021).
account_mode = "dedicated"

# "new" to start a new eval in a new record repo, or "existing" to use the
# record repo, and its eval.toml, already on this Mac.
eval = "new"

# Only with eval = "existing", and optional: the eval's whole workstream
# list. Goodall adds the names eval.toml lacks to its workstreams line, in
# the order given after the ones already there, and commits that change in
# the record repo. It never removes or reorders one: a list that leaves out
# a workstream eval.toml has is refused. `goodall settings` saves this.
# [existing_eval]
# workstreams = ["engineering", "research", "go-to-market"]
# Optional: whether the eval includes ActivityWatch. `goodall settings`
# saves it and, when it differs from eval.toml, runs `goodall activitywatch
# add` or `remove`. `goodall onboard --answers` ignores it: run those
# commands yourself.
# activitywatch = true

# Only with eval = "new": what becomes eval.toml and CONSTRUCT.md.
[new_eval]
name = "goodall-pilot"
description = "Building a product to first recurring revenue with AI agents."
workstreams = ["engineering", "research", "go-to-market"]
# Optional; false when left out. In mixed account mode onboarding always
# writes false; goodall activitywatch add includes it afterwards. See
# "ActivityWatch" below.
activitywatch = false
# Optional. When given, goodall writes CONSTRUCT.md.
construct = """
Which parts of the work needed to reach first recurring revenue can be
delegated to AI agents, and which human interventions are indispensable?
"""

# Optional, and never written by the setup page: the repositories the
# eval's work is in, by identity. Nothing in goodall reads them yet;
# recording takes every agent session in a work block, whatever folder it
# ran in.
[[new_eval.scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]

[contributor]
id = "ada-lovelace"
# Only with eval = "new": the name shown beside your work in the roster.
display_name = "Ada Lovelace"
main_workstream = "research"

[folders]
record_repo = "~/evals/goodall-pilot-records"
log_directory = "~/evals/goodall-pilot-logs.noindex"

# Optional. Leave it out for an eval that uses no secrets.
[secrets]
manager = "1password"   # optional; 1password is the only one supported

[secrets.references]
ANTHROPIC_API_KEY_RESEARCH = "op://goodall-eval/anthropic-research/credential"

# Optional: this account's own ActivityWatch. Both are usually left out:
# goodall onboard uses port 5610 and asks ActivityWatch for its device_id.
[activitywatch]
port = 5610
device_id = "8d3f2c1e-4b5a-4c6d-9e7f-0a1b2c3d4e5f"

# Optional: the goodall the Claude Code hooks run, as command -v goodall
# prints it. Left out, goodall uses the goodall it finds on the PATH.
[claude_code]
goodall_program = "/Users/ada/.local/bin/goodall"

# Optional: use of a remote model provider (ADR 0038). use = true needs the
# model Claude Code should use; use = false removes the setting. Left out,
# the setting stays as it is. The setup page always writes it.
[remote_model]
use = true
model = "sonnet"

# Optional: the longest a work block may run, in minutes, from 15 to 1440 (a
# day); 0 turns the time limit off. Left out, local settings stay as they are:
# 120 minutes in mixed account mode and off in dedicated, on a first setup
# (docs/capture/work-block-endings.md, "The time limit"). Written to local
# settings as work_block_time_limit_minutes.
[work_block]
time_limit_minutes = 120

# Optional, and only in an administrator account: create the eval account and
# stage its first sign-in setup (administrator-install.md). Needs
# account_mode = "dedicated" and eval = "new".
[eval_account]
create = true            # false, or leaving the section out, creates nothing
name = "goodall-eval"    # only with create = true
```

The rules, which are those of the files the answers become, so that goodall
onboard can never write a file that `goodall status` or `goodall doctor`
would refuse:

- Names (the eval's `name`, `id` and workstreams) are
  lowercase letters, digits and hyphens, such as `go-to-market`.
  `unknown` is not a workstream: goodall keeps it for itself.
- `main_workstream` must be one of the eval's workstreams.
- Folders are full paths, starting with `/` or `~/`. The record repo and
  the log directory are two separate folders, neither inside the other,
  because the log directory holds every transcript and must never be
  committed. For a new eval, the record repo folder must not exist yet, or
  be empty, or already be a git repository; goodall does not turn a folder
  of your files into a repository. The log directory's name should end in
  `.noindex`, so Spotlight leaves goodall's copies out of your searches
  (ADR 0019); the plan warns when it does not.
- A scope `repository`, when one is written, is `host/owner/name`, never a path or a web address,
  and `paths` are patterns inside it.
- `[existing_eval]` is the only way an answers file changes an eval.toml
  goodall did not write, and it changes one line of it, the workstreams
  (docs/surfaces/setup-page.md, "Settings"). Goodall refuses it when eval.toml has
  uncommitted edits, so its commit never carries yours, and when the
  workstreams are not written as one whole line, in which case it says to
  add the name by hand.
- Nothing in `[new_eval]` or `display_name` may be an email address: the
  eval config is made to be published as it stands (ADR 0009).
- `activitywatch` `port` may not be 5600, ActivityWatch's default (ADR 0016).
- `[eval_account]` `name` is the new account's short name: a lowercase
  letter, then lowercase letters, digits and single hyphens. Goodall checks
  that no account on the Mac has it before creating anything. A name with
  `create = false` is refused, because it would have no effect.

### ActivityWatch

When the eval includes ActivityWatch (`activitywatch = true`), in dedicated
account mode only, goodall onboard gives this account's ActivityWatch a port
of its own and records the identifier it reports (ADR 0016). In mixed
account mode onboarding sets up no ActivityWatch and touches none of its
files: the ActivityWatch there is the person's own, and
`goodall activitywatch add` includes it afterwards, kept to work blocks
(ADR 0021, amended 2026-12-12; [setup-by-hand.md](setup-by-hand.md), "Mixed
account mode").

1. **The port.** `[activitywatch] port` if the answers give one, else the
   port local settings already record, else 5610. Never 5600: ports are
   shared by every account on the Mac, and ActivityWatch may join, without saying so, a
   copy of itself already answering on its port.
2. **ActivityWatch's two settings files**, in
   `~/Library/Application Support/activitywatch/`: `aw-server/aw-server.toml`
   (its server) and `aw-client/aw-client.toml` (its watchers). Each gets
   `port = "5610"` under `[server]`, quoted as ActivityWatch's own defaults
   write it. These files are ActivityWatch's, so goodall changes one line:
   - A missing file is written holding only that, and ActivityWatch keeps
     its own defaults for everything else. Goodall writes them before
     ActivityWatch first starts in the account, so it never starts on 5600.
   - In a file ActivityWatch wrote, the commented-out `#port = "5600"` under
     `[server]` becomes `port = "5610"`. Every other line stays as it was.
   - A file that already sets another port, or that goodall cannot read, is
     left alone. Goodall then changes neither file and records nothing, and
     a warning says what to do: the server and its watchers must agree.
3. **A LaunchAgent that starts it.** Goodall writes
   `~/Library/LaunchAgents/io.github.lukert33.goodall.activitywatch.plist`
   in this account. launchd loads it at each sign-in: it starts
   ActivityWatch, and starts it again if it crashes. Quitting ActivityWatch
   from its menu-bar icon is not undone; the next `goodall start` starts it
   again. Writing the file starts nothing by itself. Goodall writes it only
   when ActivityWatch is in `/Applications`, and warns otherwise. If
   ActivityWatch's own start-at-login option is on
   (`~/Library/LaunchAgents/net.activitywatch.aw-qt.plist`), goodall leaves
   that file alone and warns: turn off **Start at login** in ActivityWatch's
   menu-bar menu, or two copies start at every sign-in
   ([activitywatch-rules.md](../attribution/activitywatch-rules.md), "Starting it at
   sign-in, and again after a crash").
4. **The identifier.** Goodall asks `http://127.0.0.1:5610/api/0/info`, a
   credential-free request to this Mac (ADR 0011). If nothing answers, it
   starts ActivityWatch, through the LaunchAgent (`launchctl bootstrap`),
   or with `open -g -a ActivityWatch` when there is none, and waits up to
   15 seconds. It records `activitywatch_port` and `activitywatch_device_id` in
   local settings only when the identifier ActivityWatch reports is the one
   in this account's own ActivityWatch folder (`aw-server/device_id`), so an
   answer from another account's ActivityWatch is never recorded. Once
   recorded, a later run asks nothing.

If ActivityWatch is not installed, does not answer in time, or is not this
account's, onboarding still succeeds, with a warning that says what to do,
and local settings are left without the two settings (`goodall doctor`
reports them missing). Usually the fix is to install or restart
ActivityWatch and run goodall onboard again with the same answers file: the
settings files already name the port, so only the identifier step runs.

Still by hand: installing ActivityWatch (Part 1 of
[setup-by-hand.md](setup-by-hand.md)), and its macOS Accessibility and
Automation permissions (Part 3). Goodall sets up ActivityWatch's
Python server, the one macOS runs by default; its Rust server keeps its
settings elsewhere and is not set up.

### `[eval_account]`: the administrator install

With `create = true`, `goodall onboard --answers <file>` run in an
**administrator account** does not set up that account. It runs the
administrator install instead: it creates the eval account and stages the
same answers file for the eval account's first sign-in, where goodall sets
up the eval account from it by itself.
[administrator-install.md](administrator-install.md) says what it changes
and what is not yet confirmed on a real Mac. Run in the eval account itself
(the account the name names), the same file sets up that account as usual.

With `create = true`, the record repo and the log directory must be written
starting with `~/`: the file is used at the new account's first sign-in,
where `~/` means that account's home folder, and a folder written any other
way would be in another account's home or somewhere every account shares.

The setup page asks this question for a new eval in an eval account ("Create
it for me", [setup-page.md](../surfaces/setup-page.md)) and writes the table for you. An
eval account made by hand needs no table.

### No secrets, only references

**An answers file never holds a secret.** Each line under
`[secrets.references]` names an environment variable and gives a
**secret reference** into 1Password (`op://vault/item/field`), never the key
itself. Goodall writes those lines into the env file, readable by this
account only, and nowhere else (ADR 0010).

Goodall refuses the whole answers file, and changes nothing, when:

- a value under `[secrets.references]` is not a well-formed reference;
- any value anywhere in the file looks like a key in a format goodall
  recognizes (an Anthropic, OpenAI, GitHub, AWS, Slack or Google key, a
  1Password service account token, a private key or a JSON Web Token);
- a secret reference appears anywhere other than `[secrets.references]`;
- `[secrets.references]` sets `OP_SERVICE_ACCOUNT_TOKEN`, which can never be
  a reference.

Goodall never repeats a refused value in what it prints. If you did paste a
real key, replace it with whoever issued it.

### The record repo's git identity

Every commit in the record repo names who made it, so git needs a name and
an email. Goodall never asks for an email address. When git has no
`user.name` or no `user.email` for the record repo (a new eval account has
neither), goodall sets the missing ones in **that repository's own
settings** (`git config --local`), and shows it in the plan as **Record
repo git identity**:

- `user.name` is your `display_name`;
- `user.email` is your contributor id at `goodall.invalid`, such as
  `ada-lovelace@goodall.invalid`. `.invalid` is reserved for names that can
  never exist, so the address reaches nobody.

The record repo is local and never pushed (ADR 0023), so this only labels
its local history, and every later goodall commit uses it too. Goodall sets
only what git lacks: an identity git already has, even only a name, is never
overridden, and your global git settings are never touched. It does this
only for a record repo it makes, or one with no commits yet; a repository
that already has history and no identity is refused, with the
`git config` commands that give it one.

### The one-time code

The setup page writes a `one_time_code` line into the answers file it
saves, so the waiting `goodall onboard` uses only the file from the page it
opened ([setup-page.md](../surfaces/setup-page.md)). `goodall onboard --answers` expects no code: a `one_time_code` line
is accepted and ignored, so a file the page saved can also be used
unattended.

## `--json`

With `--json`, standard output carries one JSON document and nothing else.
`--json` needs `--answers`: plain `goodall onboard` opens a page for a
person, so with `--json` and no answers file it is a usage error (exit 2).

```json
{
  "answers_file": "/Users/ada/goodall-answers.toml",
  "plan_only": false,
  "outcome": "applied",
  "changes": [
    {
      "id": "local_settings",
      "what": "Local settings",
      "path": "/Users/ada/.config/goodall/local-settings.toml",
      "action": "create",
      "details": ["contributor ada-lovelace, in dedicated account mode"],
      "done": true
    }
  ],
  "warnings": [],
  "failures": []
}
```

- `outcome` is `applied` (changes made), `nothing_to_change`, `planned`
  (`--plan`), `rejected` (the answers or the machine stopped it before
  anything changed) or `stopped` (a change failed part way).
- Each change's `id` is one of the ids in the table above, `action` is
  `create`, `change` or `unchanged`, and `done` says whether this run made
  it.
- `warnings` and `failures` are goodall's usual failures: `kind`,
  `what_happened`, `why`, `what_to_do_next`, and sometimes
  `commands_to_try`.

The exit code is 0 when the changes were made, or there was nothing to
change, or `--plan` showed the plan; 1 when the answers were refused or a
change failed; 2 for a mistake on the command line.
