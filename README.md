# Goodall

Goodall records what a person and their AI agents each did while doing real
work together, over weeks or months. It keeps that record private on the
person's own Mac, and lets them share a redacted or derived version of it with
researchers.

This version of the repository is for two groups of readers:

- **AI safety and evaluation researchers**, who want evidence about how people
  really delegate work to AI, and what comes of it.
- **Software and product practitioners**, who already work alongside agents
  every day and might record some of that work.

It is an early, working prototype, rebuilt in the open after a closed one.
Read it as a proposal with running code, not a product.

## The question

> How can we crowdsource the secure gathering of real-world data about how
> people delegate work to AI?

Several research groups have asked for this kind of data:

- **Independent access to real usage.** *Emerging Trends in AI Agent
  Evaluation* (Chen et al., 2026) lists, as an open research direction, how to
  "devise new crowdsourced alternatives, in a privacy-preserving manner" to
  developers' private usage data.
- **Open-world evaluations.** Kapoor et al. (2026) call for evaluations of
  long, messy, real-world tasks with a person involved. They ask that every
  human intervention be recorded, so that an agent's autonomy can be judged
  apart from the help it got.
- **Augmentation or displacement.** Kulveit et al. (2025), in *Gradual
  Disempowerment*, ask how to tell "beneficial AI augmentation of human
  capabilities" from "problematic displacement of human influence".
- **Data about real use is thin and partial.** SWE-chat (Baumann et al., 2026)
  and Anthropic's study of agent autonomy (2026) measure oversight in real use
  at scale. Both are about code. SWE-chat's data was captured only around
  commits, and the paper notes that sessions a person abandoned are likely
  missing from it.

Goodall's contribution is narrower than any of these. It is an **instrument**
for one person, or a small team, to keep a faithful record of their own work
with agents. That record covers all of the work, not only coding. It shows
who did what, which delegations led where, and where each mistake was caught.
What is checked and what is still unread in this literature is in
[docs/related-work.md](docs/related-work.md).

## What goodall records

A person runs an **eval**: a stretch of their real work, studied with a
**construct** written down beforehand. That is the question the eval is
meant to answer. They do the work in **work blocks**, each started and
stopped like a timer. Inside a work block, goodall keeps:

- **Each agent's own session files**, copied byte for byte. Today that is
  Claude Code, in a terminal or in the Claude desktop app's Code tab,
  including subagents and the backups Claude Code keeps of every file it
  edits.
- **What the person did outside any agent**: which app and window were in
  front, and which pages they read, through ActivityWatch.
- **What the person writes down**: **journal entries** (what was decided and
  why) and **interventions** (when they overrode, corrected or rescued an
  agent).

Outside a work block, nothing is recorded. In the recommended setup, an agent
refuses prompts until a work block starts, because unrecorded work is the
worse failure.

## How it is built

```
 the Mac, in an eval account                                 shared, later
┌──────────────────────────────────────────────────────┐
│ raw records          verbatim copies, never edited   │
│   └─ timeline        who did what and when; derived, │
│                      rebuilt at will, no private text│
│        └─ analysis   named layers that point into    │
│           layers     the timeline and never change it│──▶ redacted or
│                                                      │    derived exports,
│ record repo          eval config, construct, journal,│    stamped with
│                      interventions; a local git repo │    every rule version
└──────────────────────────────────────────────────────┘
```

- **Three layers of record** ([ADR 0003](docs/adr/0003-three-record-layers-with-raw-kept-verbatim.md)).
  - **Raw records** are copied as their source wrote them, and kept that
    way.
  - **Derived records** are computed from the raw records by documented,
    versioned rules, and can always be rebuilt. For example, whether an entry
    was written by the `human`, the `ai`, or the `harness` around the model.
  - **Redacted** exports are the only form that leaves the Mac.
- **The timeline**
  ([ADR 0019](docs/adr/0019-goodall-copies-each-source-applications-own-records-and-navigates-them-with-a-timeline.md))
  is a SQLite database listing every event in time order. It holds only
  times, counts, values from fixed lists and pointers back into the raw
  records, never a prompt, a window title or a page address.
- **Analysis layers**
  ([ADR 0026](docs/adr/0026-analysis-layers-are-named-overlays-that-point-into-the-timeline-and-never-change-it.md))
  are separate, swappable lenses on the same record. Each is named after its
  style of analysis and writes only to its own database. Each points at
  events by an address that survives rebuilds, so two layers that disagree
  can both be kept.
  - A **factual** layer measures things analysts with different views would
    all accept, and is rebuilt on every run.
  - A **judgmental** layer, including any that asks a model, keeps every run.
    It may be published, provided others can contest it
    ([ADR 0027](docs/adr/0027-judgmental-analysis-layers-may-be-published-and-are-kept-honest-by-contestability.md)).
- **Where mistakes are caught**
  ([ADR 0018](docs/adr/0018-goodall-records-where-mistakes-are-caught.md)) is
  the first analytic priority: at review, before the work left the person's
  hands, or downstream, after it had effects. Goodall's own output carries no
  "oversight score". Judging good and bad delegation is left to the
  researchers who use the data.

### Privacy is the precondition

People will share a record of their working life with researchers they have
never met only if they can verify what leaves their Mac. That record covers
their clients, their payment details, what they typed into web forms and
their trade secrets. So:

- **An eval account is the boundary.** The eval runs in a standard macOS user
  account used only for it. Nothing outside that account is recorded.
- **Raw records stay on the Mac.** The record repo is a local git repository
  that goodall never pushes
  ([ADR 0023](docs/adr/0023-the-record-repo-is-local-and-never-pushed.md)).
  Goodall makes no network calls of its own.
- **Only a redacted or derived layer is shared.** It is stamped with the
  version of every rule that produced it, so two people's exports can be
  compared, or refused as not comparable, without anyone seeing raw data
  ([ADR 0017](docs/adr/0017-raw-records-stay-local-and-every-export-carries-its-rule-versions.md)).
- **Secrets stay in the secrets manager.** Files hold only references into
  1Password.

The aim is data that is GDPR-compliant and would pass an ethics review. That
review includes what the record says about people and firms who never opted
in, such as a contributor's clients.

## Status

Goodall is not ready for a real eval. The first hand test is a single work
block: choosing and buying a domain name with Claude Code.

**Works today**, in a macOS account, with Claude Code:

- `goodall start`, `pause` and `stop` run work blocks. A menu bar icon,
  built and tried by hand but not yet installed by goodall, does the same
  and shows the state.
- Claude Code sessions are copied when a work block ends, and so is
  ActivityWatch's data.
- `goodall journal` and `goodall intervene` record the person's own notes.
- `goodall timeline` shows one work block in time order, with no private
  text.
- `goodall onboard` and `goodall settings` set up and change an eval account
  through a local setup page. `goodall doctor` checks the setup and changes
  nothing.
- A prompt gate in Claude Code's hooks refuses prompts while no work block is
  active.

**In review:** the first analysis layer, `document_fidelity`. It adapts
DELEGATE-52 (Laban, Schnabel and Neville, 2026), a benchmark of how much of a
document survives when work is delegated to a model, to real work, where
there is no correct answer to score against. For each file edit an agent
makes, it records:

- the instruction before it;
- whether the edit replays exactly against Claude Code's backups, or the file
  was also changed outside the agent;
- how much of the agent's writing later survived, was reworked, or was put
  back after the agent removed it.

It ends with a short sufficiency report. The report says how much of the
work's delegation the data can tie to an outcome, and how much it cannot,
such as web research, shell commands and subagents. Its purpose is to test
whether the data supports any opinionated analysis at all, before anything
more ambitious is built on it.

**Next:**

- Run the hand test, and harvest scrubbed test fixtures from it.
- Capture more agents: Codex and Antigravity keep transcripts goodall could
  copy as it does Claude Code's.
- The redaction policy and the export to Inspect Scout.
- A report at the end of each work block that drafts the questions raised and
  the decisions made, for the person to correct. A correction is itself a
  testimonial worth keeping.

**Where this could go.** At best, goodall becomes a trusted pipeline that
lets individuals and firms give AI safety researchers detailed usage data
without undue friction or risk. Sharing could take two forms: redacted
metadata timelines for anyone, and fuller access under agreements such as
NDAs or data enclaves. The second form would need a new decision, because
today raw records never leave the Mac. At the least, building it means
contributing upstream to the tools it stands on: Inspect, Inspect Scout and
ActivityWatch.

## What would help

- **Researchers:** which questions would you ask of a record like this? What
  would make a shared timeline usable in your work, or disqualify it?
- **Practitioners:** would you record a few weeks of your own work this way?
  What would you need to see before sharing any of it?
- **Everyone:** gaps in [docs/related-work.md](docs/related-work.md). These
  are studies or tools that already do part of this, or that argue against
  it.

## Trying it

Goodall runs on macOS with Python 3.12 or newer, installed with
[uv](https://docs.astral.sh/uv/), version 0.13.4 or newer:

```
git clone https://github.com/lukert33/goodall.git
uv tool install ./goodall
goodall status
```

Setting up an eval account is still partly by hand:
[docs/setup-by-hand.md](docs/setup-by-hand.md) is the checklist, and
[docs/administrator-install.md](docs/administrator-install.md) covers
creating the account from an administrator account. Check the setup with
`goodall doctor`.

## Reading further

| To learn | Read |
|---|---|
| The words used here | [GLOSSARY.md](GLOSSARY.md) |
| Every decision and why it was made | [docs/adr/](docs/adr/) |
| What the timeline holds | [docs/timeline.md](docs/timeline.md) |
| How each source is copied | [docs/source-applications.md](docs/source-applications.md) |
| How `human`, `ai` and `harness` are decided | [docs/actor-label-rules.md](docs/actor-label-rules.md), [docs/human-action-rules.md](docs/human-action-rules.md) |
| The formats of records goodall writes | [docs/record-schemas.md](docs/record-schemas.md) |
| Prior work, and what is checked | [docs/related-work.md](docs/related-work.md) |
| How to work on goodall, for people and agents | [AGENTS.md](AGENTS.md) |
| Each dependency and its checked facts | [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) |

Goodall is released under the MIT license ([LICENSE](LICENSE)).
