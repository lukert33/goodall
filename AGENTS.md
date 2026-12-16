# AGENTS.md

Goodall is an open-source tool for instrumenting open-world evals: it records
what a human and their AI agents each did while doing real work together, so
the record can be analyzed and published. It is being rebuilt from scratch;
most of what is described below does not exist in code yet.

This file is the single source of guidance for every agent and human
contributor.

## Where guidance lives

- **Conventions and invariants**: this file. A subdirectory that needs its own
  guidance gets its own `AGENTS.md`.
- **`CLAUDE.md` is a pointer.** In every directory it contains only an
  `@AGENTS.md` import. Put new guidance in `AGENTS.md`.
- **Decisions and their reasoning**: `docs/adr/`. Read the ADRs for an area
  before changing it. Record a new one, as a short paragraph, only when the
  decision is hard to reverse, surprising without context, and the result of
  a real trade-off.
  Take the next number only after checking the `docs/adr/` additions of open
  pull requests (`gh pr list --json number,files`): two pull requests that
  take one number each pass alone. `factory.py status` names such a pair, and
  `tests/repository/test_adr_numbers.py` fails the second merge.
- **Vocabulary**: `GLOSSARY.md`. Use its terms in code, tests, issues and
  prose.
- **Skills**: a new slash command goes in `.claude/skills/<name>/`, the one
  copy, with a relative symlink to it from `.agents/skills/<name>`
  (`ln -s ../../.claude/skills/<name> .agents/skills/<name>`), so Antigravity
  and Codex see it too. `tests/repository/test_skills_shared.py` fails when a
  skill is not linked.
- **Working notes and spike findings**: Beads memory (`bd memories <keyword>`,
  `bd remember "..."`). Memory holds notes, and preferences the owner stated
  in chat, quoted and dated. A rule an agent infers goes to the owner as a
  proposed edit to this file. Where memory and a version-controlled doc
  disagree, the doc wins.
- **Tasks**: `bd` (see the Beads sections below).
- **Seats**: every agent session that works on goodall, except a consulting
  session, holds one seat, the
  lasting role it works from (ADR 0032, and "Developing goodall" in
  `GLOSSARY.md`). `docs/seats/` holds each seat's charter.
  - In Claude Code a hook (`.claude/hooks/seat_wake.py`) tells you at the
    start which seat you hold, or that you are consulting. A session
    started without `GOODALL_SEAT` is a consulting session (ADR 0042): it
    takes no seat, whatever it is asked to do, until the owner says to. To
    launch a session as a seat, start it with `GOODALL_SEAT=<key>` set. In
    another tool, a session the owner has told to take a named seat runs
    `python3 tools/seat.py wake <key> --session <id>` with any text that
    stays the same for the length of your agent session; the roster is
    `python3 tools/seat.py roster`, and
    `python3 tools/seat.py read <key>` loads a seat's context without
    taking it.
    A session used as an interface to `factory.py` or `seat.py`, or only to
    answer a question, holds no seat, and hands one off if it took one by
    mistake.
  - The **coordinator** (ADR 0045) is a session the owner starts that holds
    no seat and is not consulting: it acts within the limits that ADR sets,
    and signs its commits `Seat: Coordinator (coordinator)`.
  - A **consulting session** (ADR 0040) also holds no seat, and the interface
    session above is one: it reads, reports, discusses and files issues,
    makes no commits and writes no handoff note. It labels what it files `seat:<key>` and
    `filed-by-consulting`, and leaves the assignee empty. Its first duty is
    keeping Beads current; a comment it writes on a seat's issue begins with
    the line `**Consulting session:**`.
  - Take an issue with `bd update <id> -a <seat's key> -s in_progress`, in
    place of the `--claim` shown in the Beads sections below, so the seat
    is its assignee.
  - Work queued for a seat carries the label `seat:<key>` and no assignee
    until the seat takes it: the label says whose queue it is in, the
    assignee who is working on it. List a queue with
    `bd list --status open --label seat:<key>`; `seat.py wake` shows it too.
    Moving work to another seat changes the label and says why in a comment
    (`docs/agents/triage-labels.md`).
  - End every commit message with `Seat: <your name> (<key>)`, above the
    Co-Authored-By trailer. A git hook (`.beads/hooks/commit-msg`) refuses
    an AI-authored commit without it, and a pull request check looks
    again (`tools/seat_trailer.py`).
  - An agent session ends with a handoff. The owner asks for one, or you
    ask the owner. In Claude Code, `/handoff` gives the steps
    (`.claude/skills/handoff/SKILL.md`); in another tool, read that file.
    It ends with `python3 tools/seat.py handoff <key> --session <id>
    --note-file <file>`, which keeps your handoff note and frees the seat.
    It stops once when the seat has work that is not committed or not
    pushed, and lists it: finish that work, or cover it in your note and
    hand off again with `--loose-ends-noted`.
  - A session that ends with no handoff has its seat freed by a hook
    (`.claude/hooks/seat_session_end.py`), and the seat's record says no
    note was left. After a crash, the owner frees a seat with
    `python3 tools/seat.py release <key>`.
- **The factory**: `python3 tools/factory.py` is what the owner starts and
  stops to route ready issues to seats and start a free seat on its queue
  (ADRs 0035 and 0036, and "Developing goodall" in `GLOSSARY.md`). In
  Claude Code, `/factory` gives the commands
  (`.claude/skills/factory/SKILL.md`). An agent session the factory starts
  works its seat's queue by its own judgment: it takes issues with
  `factory.py take`, does each one itself or gives it to a subagent, and
  hands off when it decides to, or when `factory.py next` says the owner or
  the factory has asked.
- **The owner's strategy briefs**: `docs/strategy-briefs/human-maintained/`.
  Read them to learn what goodall is for. `storytelling-context.md` there
  is the guidance for everything goodall shows or sends a person. Until the
  owner decides otherwise it is the only place rules for those words are
  written: point to it, and do not restate them. Only the owner edits that folder:
  an agent never changes, adds, moves or deletes a file there, and describes
  a change it would make in its reply or pull request description instead.
  A Claude Code hook (`.claude/hooks/human_maintained_docs.py`) refuses the
  edit, and a pull request check fails when a commit with a `Co-Authored-By`
  trailer touches the folder.

## Agent skills

### Issue tracker

Issues live in Beads, driven by the `bd` command; this repo does not use
GitHub Issues. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default triage labels, applied as Beads labels. See
`docs/agents/triage-labels.md`.

A seat that triages an issue needing a choice takes a default and says so,
instead of asking, unless the choice is the owner's alone: what the owner's
strategy briefs decide, anything in the "waits for the owner" list under
"Git", contributions to another project, and what a person sees or feels
directly (words shown on a screen or in a notification, what stops or starts
recording, and notifications themselves). It writes the default in its
triage, and `python3 tools/factory.py waiting` lists it under "Defaults taken
for you" until the owner runs `factory.py defaults-seen`. The coordinator
records its own defaults the same way (`factory.py default`). Details are in
`docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` at the repo root and ADRs in `docs/adr/`.
See `docs/agents/domain.md`.

## Two kinds of machine account

Goodall imposes strict rules on an **eval account**: a standard (non-admin)
macOS user account used only for one eval. Those rules are product behavior, to be
enforced by `goodall doctor` and `goodall onboard`.

Developing goodall happens in an ordinary **development account** and is
outside any eval. Eval-account restrictions apply to what goodall checks, and
the sections below are what apply to you while building it.

## Invariants

Each of these is a contract. A change that breaks one needs a new decision
first.

1. **Goodall holds no instance data.** An eval's config, construct and
   notes live in that eval's record repo; raw logs live in its
   log directory.
2. **Raw records stay verbatim.** Captured transcripts and collector output
   are copied, kept in their original layout, and left unmodified. Everything
   computed from them (labels, a Scout database) is derived and regenerable,
   except a judgmental analysis layer's runs, which are kept because they
   cannot be rebuilt byte for byte (ADR 0026). No analysis layer changes
   what it reads.
3. **Labels come from versioned rules.** Actor labels (`human`, `ai`,
   `harness`) are computed from raw data by documented rules that carry a
   version.
4. **Secrets stay in the secrets manager.** Files hold only references into
   it (1Password's `op://` references are the one kind supported today); raw
   secret values given as input are rejected.
5. **Diagnostics are read-only.** `goodall doctor` and its checks leave files,
   credentials and remote state untouched.
6. **The record repo is local.** Goodall commits to the record repo and never
   pushes, fetches or adds a remote (ADR 0023). A person shares an eval only
   by making an export.
7. **The hook path is standard library only.** Every module in
   `src/goodall/capture/` and `src/goodall/core/`, which hold all the code a
   Claude Code hook runs, imports nothing third-party, because the prompt
   gate runs on every prompt.
8. **Capture is independent of what is computed from the records.**
   `capture/` and `core/` never import `attribution/`, `export/` or
   `analysis/`, so recording works when a package one of them needs is
   missing or broken. `export/` and `analysis/` are the only directories
   that import a third-party package (ADR 0033); `inspect-ai` and
   `inspect-scout` are an optional extra.
9. **One gateway each.** All subprocess calls go through one runner module
   with a fake for tests, and goodall makes no network calls of its own,
   except credential-free requests to a local server on the same Mac
   (ADR 0011). What an eval recorded reaches a remotely hosted model only
   when the person asked for it, through an agent program of their own that
   goodall starts with the runner (ADR 0038). All terminal output goes
   through one UI module. The terminal never asks a question: goodall asks a
   person for answers only on its own pages
   (ADR 0030), and unattended setup reads an answers file. The menu bar icon
   takes commands and shows state; it asks nothing and holds no logic of its
   own (ADR 0024).

## Where code goes

`src/goodall/` holds eight directories and no modules of its own (ADR 0033).
A module goes where what it does belongs, not where the tool it is about
belongs: ActivityWatch's code is in three of them.

- `core/`: what the others stand on. The runner and its fake, the terminal
  module, exit codes, and the reading of eval config and local settings.
- `command_line/`: where `goodall` starts, and the one place that imports
  every subcommand.
- `capture/`: recording work as it happens. A subcommand's module lives in
  the directory of its area, so `goodall start` is here.
- `setup/`: onboarding, `goodall doctor` and its checks, secrets, teardown.
- `surfaces/`: everything shown to a person outside the terminal.
- `attribution/`: who did what. Actor labels, human actions and human
  activity, and the timeline built from them. Standard library only.
- `export/`: what leaves the Mac. The Scout export today; redaction and
  release when they are built. It may import `attribution/`.
- `analysis/`: the analysis layers and `goodall analyze`. It may import
  `attribution/` and `export/`, and neither imports it.

`tests/` and `docs/` use the same names, and `tests/repository/` holds the
tests of the repository's own tooling. Each directory belongs to one seat,
named in its charter. A new directory under any of the three needs a seat,
or the owner's word that it is shared; `tests/repository/` has the tests
that hold these rules.

## Command-line conventions

- One command, `goodall`, with subcommands.
- Commands that agents call offer `--json` with a stable shape.
- Exit codes: `0` success, `1` error, `2` usage error, `3` the prompt gate is
  closed. `goodall hook` is the exception: it speaks Claude Code's codes, so it
  refuses a prompt with `2` and never returns `3` (docs/capture/claude-code-hooks.md).
- Exit `0` when what was asked is done and nothing is lost, even if goodall
  still has delivery to finish (shown as a warning); exit `1` only when it
  did not happen and has to be redone or fixed first.
- Every failure message says what to do next.
- Until goodall reaches version 0.9, a message may point at a command that is not
  built yet, provided that command's stub says how to do the same step by hand.

## Code style

The reader is a researcher who writes analysis scripts and has never shipped
production software. They should be able to read any file top to bottom and
understand why each function exists.

- Plain loops over dense one-liners; a comprehension only when it has a single
  simple clause.
- Names written out in full: `command_result`, `exit_code`,
  `for check in checks`. Accepted short forms are `id`, `url`, `api`, `env`,
  `yml`.
- Module docstring first: what the file is for, who calls it, and any design
  decision a reader would otherwise reverse-engineer.
- Docstrings and comments give the reason and the trap, and are updated in the
  same edit as the behavior they describe.
- Spell in American English everywhere: code, docs, messages, issues
  (`analyze`, `labeled`, `license`, `behavior`).
- Type hints on every signature, `@dataclass` for records, `pathlib.Path` for
  paths, `yaml.safe_load` for YAML.
- One obvious path: add an abstraction when a second real case exists.

## Conventions from Rails, where nothing stronger applies

When a choice has no stronger standard from a tool goodall uses, goodall
follows Rails' conventions. A web interface, for example, would use RESTful
routes. Today this covers goodall's SQLite databases:

- Table names are plural nouns: `entries`, `work_blocks`.
- Every table's primary key is `id`.
- A reference to one row of another table is `<table in the singular>_id`:
  `raw_record_id`, `work_block_id`.
- A reference that may point at rows of more than one table is a pair of
  columns with the same stem, usually ending in "able": `<name>able_type`
  (which table) and `<name>able_id`. A `_type` column with no matching
  `_id` is not a reference, and is fine when its name says what is being
  typed: `line_type` is the type of the transcript line an entry came from.
- Times end in `_at`: `started_at`, `built_at`.
- Facts about a database file itself go in a `metadata` table, with `key`
  and `value` columns, like Rails' own `ar_internal_metadata`.
- A derived database assigns its `id`s when it is built, and they mean
  something only inside that file. Anything outside the file refers to a row
  by a lasting address (ADR 0026's event address), never by its `id`.

The same reference names apply to JSON records and `--json` output. A
file goodall cannot rebuild keeps the shape it was written in: a change of
shape raises its version, and readers upgrade older versions in memory,
never rewriting the file (ADR 0028).

## Testing

- **Test first, outside-in.** Begin every change with a failing test, starting
  from the outside: first a test that drives `goodall` the way a person or a
  hook would, then a failing unit test for each piece needed to make it pass.
  Run each test and watch it fail for the right reason before writing the code
  that satisfies it. This is the project owner's strong preference for every
  agent.
- The quality gates, all of which pass before a change is handed over:
  `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy`.
- CI (`.github/workflows/quality-gates.yml`) runs the same four gates on every
  pull request.
- Tests use the fake runner and `tmp_path`; the real network, the real
  1Password sign-in (`op`) and the user's real files stay out of reach.
- Real `git` is used in tests, because git behavior is what they verify.
- Test names state the behavior protected:
  `test_tracked_env_fails_even_when_ignored`.
- A bug fix arrives with a test that fails without it.

## Dependencies

Standard library first. To add a package, give the human a request containing
its maintainer, repository, advisory history, license and dependency count,
each checked live today, plus anything you could not verify. Add it only after
approval, together with its row in `docs/DEPENDENCIES.md` and the updated
`uv.lock`. A recommendation from a model is a lead to check, and the checked
facts are the provenance.

## Git

- **Commit, push and open a pull request freely in a git context you own.**
  An agent working on a branch or in a worktree created for its own task
  commits there, pushes that branch, and opens its pull request without
  asking. Open the pull request as a draft (`gh pr create --draft`) while the
  work is unfinished or a quality gate fails, and mark it ready when it is
  done; if GitHub refuses a draft, prefix the title with `[DRAFT]` instead.
  An agent may also rebase such a branch and force-push it, always with
  `git push --force-with-lease` so that a commit it has not seen is never
  overwritten. A branch stops being yours alone once someone else has
  committed to it or stacked a branch on it. This repository rule takes
  precedence over the default in the Beads sections below. Committing to
  `main` and pushing to a branch someone else is working on still wait for
  the owner's go-ahead.
- **Merging a pull request waits for the owner.** The factory merges nothing
  yet: its merge rule is in its shadow period (ADR 0035), in which seats
  post verdicts and the owner merges as before. Only the owner changes this
  paragraph. When the shadow period is over, a pull request may merge
  without the owner if the author's seat and two other seats each post a
  yes, and every assumption they name is held with high confidence. Even
  then, a pull request that touches any of these always waits for the
  owner, and the owner expects this list to change:
  - `AGENTS.md`, the ADRs, the charters and the glossary;
  - the hooks, and what switches them on: `.claude/hooks/`,
    `.claude/settings.json`, `.beads/hooks/`, and the pull request check
    that protects the owner's strategy briefs
    (`.github/scripts/human_maintained_commits.py`);
  - the factory's settings (the permission mode, each model, the router's
    confidence threshold and the labels it may apply), in
    `tools/factory/factory_settings.py`;
  - the merge rule and the record it is judged by:
    `tools/factory/factory_review.py`, `tools/factory/factory_calibration.py` and
    `tools/factory/factory_log.py`;
  - dependencies: `pyproject.toml`, `uv.lock` and `docs/DEPENDENCIES.md`;
  - anything upstream (see "Upstream contributions");
  - any change to what goodall copies, exports or promises about privacy.
- **A seat keeps its open pull requests mergeable.** When one conflicts
  with its base, the seat gives the fix to a subagent at once, ahead of new
  work, including while the pull request waits for review: a conflict left
  waiting blocks a whole feature.
- **A merged branch is finished.** Once a branch's pull request is merged,
  further work starts on a new branch from `origin/main`. Claude Code hooks
  (`.claude/hooks/branch_merge_status.py`) report a merged branch when a Claude
  session starts and on each prompt, and refuse `git commit` and `git push`
  there. In other tools, check with `gh pr list --head <branch> --state all`
  before committing.
- **An issue stays in progress until its pull request merges into main.**
  When you open the pull request, link it:
  `bd update <id> --external-ref <pull request URL>`. A Claude Code hook
  (`.claude/hooks/pull_request_status.py`) closes the issue once it merges.
- Prefer smaller commits: one logical change each, made as soon as that change
  passes the quality gates. Imperative subject; the body gives the reason.
- AI-authored commits keep their `Co-Authored-By` trailer, and branches are
  merged with merge commits so authorship survives.
- Pull request descriptions fill in every heading of
  `.github/pull_request_template.md`, in its order.
  The first, "What the owner needs to decide", holds every request for the
  owner's attention, in plain words with a recommendation, or says "Nothing".
  Never leave a question for the owner further down.
- **A pull request that changes what a person sees shows it.** That covers
  the setup page, the menu bar icon and its menu, notifications, and any
  other window or page goodall shows. Its description includes screenshots
  from before and after the change, or after alone when the screen is new.
  When getting there takes more than one step, also show each state along
  the way: a form being filled in, a menu while a command runs, an error
  and what the person does next. Terminal output is text, so show it as
  text: the output before and after, in code blocks.
  - Screenshots are as public as the repository. Use made-up values, as the
    docs' examples do; never a real account's names, window titles, page
    addresses or secrets.
  - `gh` cannot attach an image to a pull request. Commit the images to a
    branch of their own that is never merged, named `screenshots-` plus your
    branch's name with each `/` made `-`. Make it with `git switch --orphan`
    and link each image by its raw address:
    `https://github.com/lukert33/goodall/raw/screenshots-claude-my-change/menu-while-stopping.png`.
  - When you cannot take a screenshot (no display, for example), say so
    under "How was it verified?", and say what the owner should look at.
- Wherever a person will read it (a message, a pull request description, a
  comment, a hand-off), a pull request or GitHub issue is a full link,
  `[lukert33/goodall#93](https://github.com/lukert33/goodall/pull/93)`,
  never a bare `#93`. A Beads issue is named by its id and its title,
  such as `goodall-ayy.36` ("Check the folders above a protected file, and
  its access control list"). An id alone tells the reader nothing without a
  `bd show`. A title may be shortened if its meaning survives. This holds
  for replies, pull request descriptions, comments, handoff notes and issue
  bodies, and for the text goodall's own tools write for a person.
- A pull request that needs another one's unmerged work is stacked on it:
  its base is that pull request's branch, not `main`. When it needs two or
  more, stack those in a single line too, each on the one before, rather
  than combining them on a branch with no pull request of its own. Then
  each merge moves the next pull request onto `main` by itself, and its
  diff shows only its own changes. To bring a stack up to date, merge each
  base into the branch above it, from the bottom up.
- A list of pull requests that depend on one another gives them in the
  order they must merge, oldest base first, and says which of them can
  merge in any order.
- **Work in the worktree of the issue you are working on,** and never edit
  files in another issue's worktree. For an agent session the factory
  started, a Claude Code hook (`.claude/hooks/factory_worktree.py`) refuses
  an edit or a commit outside the folder the session started in and the
  worktrees of the issues it took. In any other session or tool, check with
  `git rev-parse --show-toplevel` and `git branch --show-current` before
  you edit or commit.
- **The gates pass before a push.** A Claude Code hook
  (`.claude/hooks/gates_before_push.py`) runs `ruff check`,
  `ruff format --check` and `mypy` on every `git push` and refuses it when
  one fails. It does not run `uv run pytest`, which takes minutes: run that
  yourself, and never push known failures for CI to catch. In other tools,
  run all four gates (see "Testing") first.

## Beads sync

This section takes precedence over the Beads sections below.

- **The Beads database is backed up by `bd dolt push`,** which stores it on
  the git remote under `refs/dolt/data`, apart from every branch. That push is
  the only off-machine copy of issues and memories. Recover on a new machine
  with `bd bootstrap`.
- **Claude Code pushes for you.** A hook (`.claude/hooks/beads_push.py`) runs
  `bd dolt push` after any command that claims an issue, closes one, or saves
  a memory. If it reports that the push failed, carry on, run `bd dolt push`
  before you finish, and say so in your hand-off.
- **In other tools, push by hand** after claiming or closing an issue or
  saving a memory, and again before you finish.
- **A Claude Code cloud session cannot push the Beads database.** Its
  proxy lets a session push branches only (`refs/heads/*`), so
  `bd dolt push`, which writes `refs/dolt/data`, is refused with an HTTP 403
  however often it is retried. `bd bootstrap` and `bd dolt pull` work there.
  An issue or memory made or changed in a cloud session therefore exists
  only in that session's container, which is deleted when the session ends.
  The hook's report of a failed push is expected there. Do not look for a
  way around the proxy. What to do instead depends on whether the owner's
  machine is attached to the session:
  - **Attached:** run every `bd` command that changes something on that
    machine, in the owner's clone, starting with `bd dolt pull` and ending
    with `bd dolt push`. That database is the one that reaches the backup,
    so leave the container's copy unchanged; read from it if you like. The
    push hook does not run for commands sent to the owner's machine, so the
    push is yours to run.
  - **Not attached:** tell the owner so the first time you change Beads,
    and for every change give them the `bd` command that makes the same
    change, to run on their own machine.
  - **To attach:** the owner turns on both "Let your phone and claude.ai
    start sessions here" and "Let cloud sessions run commands here in auto
    mode" in the Claude desktop app (Settings, Code, Remote Control), with
    the clone in its folder list. The second switch lets cloud sessions run
    commands anywhere on that machine, so it is the owner's to decide.
    Attaching is refused while the session has a reminder or scheduled task
    pending.
- **The repository is public, and so is what you push.** Keep secrets,
  personal details and anything about people outside the project out of
  issues and memories.
- **`.beads/issues.jsonl` is a readable snapshot, not the sync channel.** It
  no longer changes by itself. Leave it out of ordinary commits; refresh it
  with `bd export -o .beads/issues.jsonl` only when the owner asks for a
  snapshot.
  
  ### 'File a bead' means file, not fix
  When the user agrees with an idea in a consulting or Q&A session (e.g. 'Yes, add tolerance'), file a Beads issue with `bd` by default. Only change code if the user explicitly asks you to implement it. Also treat `status --json` keys and other CLI output schemas as public contracts: never rename them without asking.

## Upstream contributions

When work turns up something to raise in another open source project (a
bug, a gap, a question for its maintainers), raise it to the owner as a top
priority: say so first in your reply, and file it in Beads at priority 0.

The owner leads every contribution to another project. An agent opens no
issue, pull request, comment or discussion there; the owner decides when it
is opened, how, and what it says. Many maintainers are worn down by AI-led
contributions, even well-made ones, so the owner speaks for goodall and
makes sure what it offers is explained at the right depth. An agent's part
is to prepare: the evidence, a small reproduction, and a draft for the
owner to edit.

`inspect_ai` and `inspect_scout` close pull requests that lack a
maintainer-accepted issue. The issue comes first, and code intended for
upstream is written in their style from the start.

## Shell

Pass non-interactive flags (`cp -f`, `mv -f`, `rm -f`, `ssh -o BatchMode=yes`)
so a command never waits on a prompt.

A Claude Code hook (`.claude/hooks/shell_hygiene.py`) refuses an in-place
`sed` whose script spans lines and a `cat` with nothing to read, and says
what to use instead; avoid both in other tools too. For long waits, use the
background or Monitor tools, not `sleep`.

## The owner's ways of working across projects

The line below imports the owner's private notes on how they like to work
with agents in every project. The notes live in a separate private
repository, cloned at `~/repos/workways`, so they are never copied into this
public one. Where they disagree with a section above, the section above wins:
it was written for goodall.

@~/repos/workways/AGENTS.md

- Claude Code reads the import by itself. In a tool that does not follow
  `@` imports, read that file yourself before starting work.
- When the file is not on this machine, a Claude Code hook
  (`.claude/hooks/shared_guidance.py`) says so at the start of the session.
  Carry on with this file alone, and tell the person.
- Never quote or copy those notes into this repository, an issue, a commit
  message or a pull request: they are private, and all of those are public.

## The Beads sections below are generated

Everything from here down is written by `bd` and replaced when it updates.
Where it disagrees with a section above, the section above wins. In
particular, its "do not commit or push unless explicitly asked" is replaced by
the Git section, and its "close finished work" by the rule that an issue stays
in progress until its pull request merges into `main`.

<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:46cd31e7 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for persistent knowledge — do NOT use MEMORY.md files

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/core-concepts/sync-concepts.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:
   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   bd dolt push
   git push
   git status
   ```
5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**
- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->

<!-- BEGIN BEADS CODEX SETUP: generated by bd setup codex -->
## Beads Issue Tracker

Use Beads (`bd`) for durable task tracking in repositories that include it. Use the `beads` skill at `.agents/skills/beads/SKILL.md` (project install) or `~/.agents/skills/beads/SKILL.md` (global install) for Beads workflow guidance, then use the `bd` CLI for issue operations.

### Quick Reference

```bash
bd ready                # Find available work
bd show <id>            # View issue details
bd update <id> --claim  # Claim work
bd close <id>           # Complete work
bd prime                # Refresh Beads context
```

### Rules

- Use `bd` for all task tracking; do not create markdown TODO lists.
- Run `bd prime` when Beads context is missing or stale. Codex 0.129.0+ can load Beads context automatically through native hooks; use `/hooks` to inspect or toggle them.
- Keep persistent project memory in Beads via `bd remember`; do not create ad hoc memory files.

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/core-concepts/sync-concepts.md for details and anti-patterns.
<!-- END BEADS CODEX SETUP -->
