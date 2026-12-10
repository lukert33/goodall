# The work block page, and `goodall summary`

The **work block page** lists your work blocks and shows what happened in one
of them: what you asked, what your agents did and who did it, in time order,
with the notes you wrote and the mistakes you marked in it. It is the
factual part of a **work block summary** (`GLOSSARY.md`), built from the
record each time you open the page. You open it by choosing **Work
blocks…** in the menu bar icon ([menu-bar-icon.md](menu-bar-icon.md)), or
with a command:

```
goodall summary                      # the page, with your latest work block open
goodall summary 20261207T093000Z-ada-lovelace-7f3a9c2e   # that work block open first
```

Like the note form ([note-form.md](note-form.md)) it is one file goodall
writes and opens in your browser, with nothing listening behind it and
nothing loaded from the internet (ADR 0012, ADR 0030). Reading it needs
nothing from goodall. Editing a marked mistake does: the page's Save buttons
make your browser save one small file, and the command stays open, up to an
hour or until you press Control-C, to pick it up. It ends with exit code 0
either way.

## The retrospective: marked mistakes (ADR 0039)

Under the work block, **Marked mistakes** lists every marked mistake, newest
first (up to 100), and at a retrospective you can, for each:

- change **what went wrong** (your words), **how bad it was** (mistake
  impact), **who made it** and **where it was caught**;
- write its **postmortem summary**;
- point to **where it began** (its mistake origin) among the entries of the
  work block shown above, one or more, or leave it untraced. Goodall never
  suggests an origin: you trace and explain alone. An entry is pointed to by
  its event address (ADR 0026), so it survives a rebuild of the timeline;
- see **every saved version** and **restore** one, which saves it again as a
  new version: nothing is lost, and the first version always holds the
  moment you marked it and your first words;
- **mark a new mistake** from your words alone.

Each Save makes your browser save `goodall-mistake-edit.toml` into
`~/Downloads` (the first time it may ask whether the page may download a
file; allow it). The waiting `goodall summary` applies it with the code
behind `goodall mistake mark`, `change` and `restore`, so the same checks
apply (a secret or empty words are refused with a notification, and the
page stays open to correct), and the result is one commit in the record
repo. It then deletes the file and writes the page again: **reload to see
the change**. A file from another page is left alone. A mistake you mark
here is marked at the moment goodall picks the file up.

The file is TOML: `schema_version = 1`, `one_time_code`, `action` (`mark`,
`change`, `restore` or `summarize`), `mistake_id` and `version` where they apply, and
for a change only the fields you changed. A changed origin is
`set_mistake_origin = true` followed by one `[[mistake_origin]]` table per
event address; none means untraced.

## The part a model writes (ADR 0038)

Under the factual rows, **Written by a model** shows what a model wrote about
the work block you chose, labeled with the model (the one Claude Code
reports using, and the name you asked for when it differs) and when. It is
set apart from the factual part because the two are different kinds of
statement: the rows are what goodall can list from the record, and the
model's words are an aid that can be wrong, never goodall's research output.
Every earlier summary of the work block is kept and listed under **Earlier
summaries**; none is ever changed. With no summary yet, the page says so.

The control is shown whether use of a remote model provider is on or off.

- **Off** (the starting state): the button reads **Turn on and write the
  summary** and asks for the model's name. Pressing it is your word that
  goodall may do this: it turns the setting on, in local settings as
  `remote_model`, and writes the summary. The setting **stays on**; turn it
  off in `goodall settings` or by removing the line.
- **On**: the button reads **Ask <model> for a summary**.

Beside the button the page says exactly what is sent and to whom: goodall
starts your own Claude Code, with its tools off, and Claude Code sends the
work block to the company that runs the model: the words of every agent
conversation in it, whichever company's agent it was with, and your notes.
That company therefore sees what you asked your other agents too. Window
activity goes only as counts and application names, never titles or web
addresses, and marked mistakes are not sent. Goodall holds no key and opens
no connection itself. Off, goodall sends nothing anywhere.

Like a mistake's Save, the button makes your browser save
`goodall-mistake-edit.toml`, here with `action = "summarize"`,
`work_block_id` and, only when turning the setting on, `remote_model`. The
waiting `goodall summary` removes the file, has the model write the summary
(what `goodall analyze work_block_summary --work-block <id>` does, which
[work_block_summary.md](../analysis/analysis-layers/work_block_summary.md)
describes), shows a notification when it is done or could not be, and writes
the page again: reload to read it. The model can take a minute or two.

## What it shows

- **A list** of the latest 30 work blocks that have ended, newest first. Each
  is named by when it started, how long it ran, and its workstream. Choose
  one with the list at the top of the page: it is an ordinary list, so the
  keyboard (Tab, then the arrow keys) and a screen reader work as they do
  anywhere. Every work block's summary is in the page, so choosing another
  needs no server and no network.
- **For the chosen work block, in time order:**
  - what you asked: each prompt, with its words;
  - what the agent did: its replies, with their words, and its tool calls,
    one row for a run of them naming the tools it used and how many results
    were errors, with no words (tick or untick "Show the tools the agent
    used" to see them or not);
  - what you did: the application you were in, a tool call you approved or
    refused, a time you stopped the agent, with no words;
  - each note you wrote in it, with its words, and each mistake you marked
    in it, with its words and what you have said about it so far (the
    retrospective below completes it);
  - who did each: `human`, `ai` or `harness`, goodall's actor labels
    (`docs/attribution/actor-label-rules.md`), or `unknown` where no rule
    could say.
- A sentence of what the work block held (prompts, replies, tool calls,
  notes and marked mistakes), and of what the rows leave out.

## What it does not show

- **A work block still running.** Its agent sessions are not copied until it
  ends, so there is nothing to read its words from. It appears once it has
  ended; `goodall timeline` shows a running work block as it stands, without
  words. Beads issue `goodall-k8h.3` is about showing it here.
- **The agent's reasoning.** It is counted ("Not shown: 3 of the agent's
  reasoning") and left out.
- **Copies of another session's records.** A Claude fork's transcript
  begins with copies of its parent's lines, and a Codex subagent's rollout
  with its parent's history replayed. Each is shown once, where it was first
  recorded, and the copies are counted ("Not shown: 7 records copied from
  another session"). When goodall never copied the parent session, those
  words are only counted here; `goodall timeline --pointers` leads to them.
- **A tool's input or output.** Only the tool's name from goodall's list
  (`other_tool` is "another tool", an MCP tool "an MCP tool"), and whether it
  failed. `goodall timeline --pointers` leads to the raw record.
- **The Codex family's own folder, or Claude Code's, read in place.** Only
  copies goodall made in the log directory are read for words; a row that
  points elsewhere says so.

## Limits

- Each prompt, reply, note and mistake is cut after 1500 characters, and says
  so. A work block shows its first 1000 rows, and says how many it left
  out. A page holds the latest 30 work blocks and says so at the bottom.
  They keep the page small enough to open quickly: every summary is in it.
- Something the page cannot read (a transcript moved or deleted since) leaves
  its row without words and says why. Nothing is guessed, and the rest of the
  page is shown.
- The timeline is built again each time you run the command, so a note or a
  mistake written after a work block ended is in its summary. A build that
  fails is a warning if an earlier timeline can still be read.

## Who can see it

The page holds the words you and your agents wrote, so:

- It is written into `<log directory>/timeline/work-block-page/`, a folder
  only your macOS user account can open (mode 0700), as
  `goodall-work-blocks.html`, readable by your account only (mode 0600). It is
  never in the record repo, which would put it in git.
- Unlike the forms' pages, it is **not removed** when the command ends: your
  browser may load it a moment later, and you may reopen the tab. Goodall
  writes it again, in the same place, each time you open it. A tab you left
  open keeps showing what it was written with.
- It is in the timeline's folder on purpose: `goodall delete` removes that
  folder whole, so deleting a work block also removes its words from the
  page, and the page is rebuilt without them the next time.
- Goodall prints none of the page's words in the terminal.
- From inside Claude Code the command writes nothing and opens nothing: the
  page is for you to read, in your own browser. It says so, and says what
  to run in Terminal. `goodall timeline` is what an agent can use: who did
  what in a work block, with no words.
- The page's own text is put in with `textContent`, never as markup, so a
  prompt that holds `<script>` shows as text. It loads nothing, and its
  Content-Security-Policy lets it do nothing else.

## When it does not work

Each failure says what to do next. With no work block ended yet the command
says to run `goodall start` and `goodall stop`; with the id of a work block
that is running, deleted, or not among the latest 30, it says so and lists
the latest ids. With the id of a work block whose record file is there but
cannot be read, in the record repo or still waiting in the log directory,
it names the file and says how to look at it and put it back. If your Mac cannot open the page, the command warns, gives
the path, and still ends with exit code 0, as the page is written; open the
file by double-clicking it in Finder.

## Checking it by hand

The checks goodall's tests cannot make are in `docs/setup/setup-by-hand.md`:
choosing **Work blocks…**, reading a page of a real work block, choosing
another with the keyboard, and the file's and folder's modes.

## Where the code is

`src/goodall/surfaces/work_block_page.py` runs the command and writes the
page; `work_block_page.html` is the page and `work_block_page.js` its portable
script (tested in `tests/surfaces/test_work_block_page_script.py`).
`src/goodall/attribution/work_block_summary.py` builds each summary from the
timeline and reads the words from the raw records at each entry's pointer.
