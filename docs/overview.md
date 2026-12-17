# How goodall works: what it records, the layers, and privacy

An overview for a reader new to goodall, moved here from the README on
2026-12-13 when the README was cut down to a short introduction. Each part
links to the page or decision that holds the detail, and each seat keeps
its own part true. Words used here are defined in
[GLOSSARY.md](../GLOSSARY.md).

## What it records

An eval is a stretch of someone's real work. Before it starts, they write
down a construct: the question the eval should answer. The work happens in
work blocks, started and stopped like a timer. During a work block goodall
keeps:

- Conversations with agents, copied byte for byte when the work block ends:
  Claude Code in the terminal or the desktop app's Code tab, Antigravity,
  and Codex. For Claude Code this includes subagents and the backups it
  makes of files it edits.
- The telemetry Claude Code sends about each conversation as it runs:
  events, measurements and timings.
- If the eval includes ActivityWatch, the title and web address of the
  window in front.
- Notes, written with the menu bar icon's **Add note…** or with
  `goodall annotate`: the person's own account of a
  moment in the work, such as a decision and who proposed it, or a time
  they stepped in on an agent's work. A note is never edited; a new note
  corrects the record.

Recording happens in work blocks, with two things to know. A conversation
continued during a work block is copied whole, including the part from
before. In an eval account, ActivityWatch records for as long as it runs
in the account, not only during a work block; in an account you also use
for other things, goodall copies only what ActivityWatch recorded during a
work block ([setup/setup-by-hand.md](setup/setup-by-hand.md), "Mixed
account mode"). In the recommended setup, Claude Code refuses prompts
until a work block is running, and again when recording ends without your
choosing it; after you pause or stop, your prompts go through unrecorded.

What is built for each application, and what each record is known to
lack, is in [capture/source-applications.md](capture/source-applications.md).

## The layers

```mermaid
flowchart LR
    subgraph mac["The person's Mac, in an eval account"]
        raw["Raw records<br/>agent sessions and ActivityWatch data,<br/>copied verbatim"]
        repo["Record repo<br/>construct, notes"]
        timeline["Timeline<br/>every event in order,<br/>no private text"]
        layers["Analysis layers<br/>one database each"]
        raw --> timeline
        repo --> timeline
        timeline --> layers
    end
    timeline --> export["Export,<br/>stamped with rule versions<br/>(pattern-based redaction, version 0)"]
    layers --> export
```

Raw records are kept exactly as their source wrote them
([ADR 0003](adr/0003-three-record-layers-with-raw-kept-verbatim.md)).
Everything else is derived from them by versioned rules and can be rebuilt.

The timeline
([ADR 0019](adr/0019-goodall-copies-each-source-applications-own-records-and-navigates-them-with-a-timeline.md))
is a SQLite database of every event in order. It holds times, counts, labels
from fixed lists and pointers into the raw records, and no prompt text,
window titles or URLs. Each entry is labeled `human`, `ai` or `harness`.

Each analysis layer
([ADR 0026](adr/0026-analysis-layers-are-named-overlays-that-point-into-the-timeline-and-never-change-it.md))
reads the timeline and writes to its own database, pointing at events by
addresses that survive rebuilds. Factual layers are rebuilt on every run.
Judgmental ones, including any that call a model, keep every run and can be
published if others can contest them
([ADR 0027](adr/0027-judgmental-analysis-layers-may-be-published-and-are-kept-honest-by-contestability.md)).

The first thing to analyze is where mistakes get caught: in review, before
the work leaves the person, or downstream after it has had effects
([ADR 0018](adr/0018-goodall-records-where-mistakes-are-caught.md)).
Goodall doesn't score oversight. Researchers using the data make that call.

## Privacy

People won't share a record of their working life unless they can check
what leaves their Mac. That record will include clients, payment details and
trade secrets.

- The recommended setup gives each eval its own standard macOS account.
  Goodall records the work done in that account, and not the work done in
  your own.
- Raw records stay on the Mac. The record repo is a local git repo that
  goodall never pushes
  ([ADR 0023](adr/0023-the-record-repo-is-local-and-never-pushed.md)),
  and goodall itself sends nothing off the Mac. Other programs use the
  network on its behalf in four cases. During setup, to install what you
  chose: uv downloads what goodall itself needs, and Homebrew downloads
  ActivityWatch if the eval includes it. When you run `goodall update`, git
  gets the newest version of goodall from GitHub and uv downloads what that
  version needs. Once a day, goodall uses git to ask GitHub whether a newer
  version of goodall exists. The request says nothing about you or your
  work, though GitHub can see your Mac's network address, as any website
  can. You can turn the check off in goodall's settings file
  (`check_for_updates = false`). And only if you turn on
  model-written summaries, which are off until you do, when you ask for a
  summary of a work block: goodall starts your own Claude Code, which sends
  that work block's conversations and your notes to the company that runs
  the model you named. The setup page says exactly what is sent
  ([ADR 0038](adr/0038-goodall-may-send-parts-of-the-record-to-a-remote-model-provider-the-person-chose-by-starting-their-own-agent-program.md)).
- Sharing is the person's choice, made by building an export. An export
  stays on the Mac until the person sends it somewhere. There are two:
  - `goodall export metadata` ([export/metadata-export.md](export/metadata-export.md))
    holds times, counts and labels from fixed lists, and none of the text
    of a conversation. It is made from an eval's timeline, or from the
    Claude Code, Codex and Antigravity history already on the Mac. The
    person's own statement of what happened, if they gave one, is at the
    top. Its `README.md` says what it can still reveal, such as working
    habits.
  - `goodall export scout` ([export/scout-export.md](export/scout-export.md))
    is a database for Inspect Scout, made from an eval's records. It holds
    the eval's Claude Code conversations in full and leaves out the words
    of the person's notes. `goodall export scout --redact` builds a second
    one with text that matches known patterns replaced
    ([export/redaction-rules.md](export/redaction-rules.md)). It misses
    names and context, so read an export before sharing it.
- An export is stamped with the version of every rule that produced it, so
  anyone can check whether two exports are comparable
  ([ADR 0017](adr/0017-raw-records-stay-local-and-every-export-carries-its-rule-versions.md)).
- API keys stay in 1Password. Files hold only references to them. A secret
  pasted into a conversation with an agent is in the copy of that
  conversation.

The goal is shared data that is GDPR-compliant and would pass an ethics
review, including review of what it reveals about people who never opted
in, such as a contributor's clients. That is where goodall is headed, not a
claim about today.

Related work is in [research/related-work.md](research/related-work.md), and
the packages goodall depends on are in [DEPENDENCIES.md](DEPENDENCIES.md).
