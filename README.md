# Goodall

Goodall records what a person and their AI agents each do while working
together on real tasks, over weeks or months. The record stays on the
person's Mac. Sharing any of it with researchers is the person's choice,
made by building an export. An export can be redacted by pattern rules
(version 0), which miss names and context, so the person reads it first.

This version of the repository is written for AI safety and evaluation
researchers, and for software and product people who already work with
agents every day. It is an early prototype, rebuilt in the open after a
closed first version.

## The gap goodall fills

*Emphasis mine.*

> Research Directions: How can independent evaluators gain access to this \[real-world usage\] data at scale, or **devise new crowdsourced alternatives, in a privacy-preserving manner?**
>
> - [Chen et al., October 2026, *Emerging Trends in AI Agent Evaluation*](https://rabanser.dev/assets/papers/emerging-trends-paper.pdf)

> There is **growing recognition that the next frontier lies in evaluating agents on the collaborative workflows that characterize actual development. \[...\] Collecting real usage data in the wild is the only way to close this gap.**
>
> - [Baumann et al., October 2026, *SWE-chat*](https://arxiv.org/abs/2604.20779)

> Reliance calibration is a primary obstacle: Lee and See (2004) define *appropriate reliance* as calibrating trust to objective system capability; both overreliance and underreliance degrade team performance.
>
> - [Jain et al., June 2026, *Human-AI Complementarity*](https://arxiv.org/abs/2510.26518)

> Benchmark-based evaluation remains important for tracking frontier AI progress. But it can both overstate and understate deployed capability because it privileges tasks that can be precisely specified, automatically graded, easy to optimize for, and run with low budgets and short time horizons. **We advocate for a complementary class of evaluations, which we term open-world evaluations: long-horizon, messy, real-world tasks assessed through small-sample qualitative analysis** rather than benchmark-scale automation.
>
> - [Kapoor et al., May 2026, *Open-World Evaluations for Measuring Frontier AI Capabilities*](https://arxiv.org/abs/2605.20520)

> Model and product developers should invest in post-deployment monitoring.\[...\] Beyond understanding a model’s capabilities, we must also understand how people interact with agents in practice. \[...\] **Developing these methods in a privacy-preserving way is an important area for cross-industry research and collaboration.**
>
> - [McCain et al., Anthropic, February 2026, *Measuring AI agent autonomy in practice*](https://www.anthropic.com/research/measuring-agent-autonomy)

> Several fundamental research questions need to be addressed. For example: **How can we distinguish between beneficial AI augmentation of human capabilities and problematic displacement of human influence?**
>
> - [Kulveit et al., January 2025, *Gradual Disempowerment*](https://arxiv.org/abs/2501.16946)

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
before. ActivityWatch records for as long as it runs in the account, not
only during a work block. In the recommended setup, Claude Code refuses
prompts until a work block is running.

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
([ADR 0003](docs/adr/0003-three-record-layers-with-raw-kept-verbatim.md)).
Everything else is derived from them by versioned rules and can be rebuilt.

The timeline
([ADR 0019](docs/adr/0019-goodall-copies-each-source-applications-own-records-and-navigates-them-with-a-timeline.md))
is a SQLite database of every event in order. It holds times, counts, labels
from fixed lists and pointers into the raw records, and no prompt text,
window titles or URLs. Each entry is labeled `human`, `ai` or `harness`.

Each analysis layer
([ADR 0026](docs/adr/0026-analysis-layers-are-named-overlays-that-point-into-the-timeline-and-never-change-it.md))
reads the timeline and writes to its own database, pointing at events by
addresses that survive rebuilds. Factual layers are rebuilt on every run.
Judgmental ones, including any that call a model, keep every run and can be
published if others can contest them
([ADR 0027](docs/adr/0027-judgmental-analysis-layers-may-be-published-and-are-kept-honest-by-contestability.md)).

The first thing to analyze is where mistakes get caught: in review, before
the work leaves the person, or downstream after it has had effects
([ADR 0018](docs/adr/0018-goodall-records-where-mistakes-are-caught.md)).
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
  ([ADR 0023](docs/adr/0023-the-record-repo-is-local-and-never-pushed.md)),
  and goodall itself sends nothing off the Mac. Other programs use the
  network on its behalf in two cases. During setup, to install what you
  chose: uv downloads what goodall itself needs, and Homebrew downloads
  ActivityWatch if the eval includes it. And only if you turn on
  model-written summaries, which are off until you do, when you ask for a
  summary of a work block: goodall starts your own Claude Code, which sends
  that work block's conversations and your notes to the company that runs
  the model you named. The setup page says exactly what is sent
  ([ADR 0038](docs/adr/0038-goodall-may-send-parts-of-the-record-to-a-remote-model-provider-the-person-chose-by-starting-their-own-agent-program.md)).
- Sharing is the person's choice, made by building an export. The one
  export today, `goodall export scout`, is a database for Inspect Scout
  that stays on the Mac until the person sends it somewhere. It holds their
  Claude Code conversations in full and leaves out the words of their
  notes. `goodall export scout --redact` builds a second one with text that
  matches known patterns replaced. It misses names and context, so read an
  export before sharing it.
- An export is stamped with the version of every rule that produced it, so
  anyone can check whether two exports are comparable
  ([ADR 0017](docs/adr/0017-raw-records-stay-local-and-every-export-carries-its-rule-versions.md)).
- API keys stay in 1Password. Files hold only references to them. A secret
  pasted into a conversation with an agent is in the copy of that
  conversation.

The goal is shared data that is GDPR-compliant and would pass an ethics
review, including review of what it reveals about people who never opted
in, such as a contributor's clients. That is where goodall is headed, not a
claim about today.

## Feedback wanted

Researchers: what would you ask of a record like this, and what would make it
unusable to you?

Practitioners: would you record a few weeks of your own work this way? What
would you need to see before sharing any of it?

Anyone: related work missing from
[docs/research/related-work.md](docs/research/related-work.md).

## Installing it

Needs macOS, `git`, and [uv](https://docs.astral.sh/uv/) 0.13.4 or newer.
From an administrator account:

```
git clone https://github.com/lukert33/goodall.git
uv tool install ./goodall
goodall onboard
```

If Terminal says `command not found: goodall`, run `uv tool update-shell`,
open a new Terminal window, and run `goodall onboard` again. uv installed
goodall in a folder that Terminal does not search yet, and that command
adds it.

`goodall onboard` opens the setup page in your browser. It says what
goodall does with your work and what it never does, and asks how you want
to record:

- **An eval account (recommended).** A standard macOS user account used
  for this eval and nothing else. Goodall shows every change it is about
  to make, then installs itself for every account on the Mac, creates the
  eval account, and finishes setting it up the first time you sign in to
  it. macOS asks for the password you sign in to this Mac with; goodall
  does not see it.
- **Try it out.** Record in the account you are in, which you also use for
  other things. Nothing is copied until a work block ends. Then goodall
  copies each conversation with an agent that you used during it, whole,
  including any part from before the work block.

### Installing a tool in the eval account

The eval account is not an administrator on purpose, so `sudo` there ends
with "is not in the sudoers file", and Homebrew refuses to run under `sudo`
in any account. Homebrew belongs to the administrator account, and
`/opt/homebrew/bin` can be run from every account, so in the eval account's
Terminal ask the administrator account to install for you:

```
su - <administrator account name> -c "/opt/homebrew/bin/brew install <tool>"
```

It asks for the administrator's password, which goodall does not see. If
Terminal cannot find a tool Homebrew installed, run it by its full path,
such as `/opt/homebrew/bin/gh`. Goodall does not record or run these
installs.

A few steps are yours, such as signing in to Claude and allowing macOS
permissions. Goodall tells you each one when it comes up, and
`goodall doctor` checks the result.

## Docs

| Topic | File |
|---|---|
| Vocabulary | [GLOSSARY.md](GLOSSARY.md) |
| Decisions | [docs/adr/](docs/adr/) |
| The timeline | [docs/attribution/timeline.md](docs/attribution/timeline.md) |
| Analysis layers and `goodall analyze` | [docs/analysis/analysis-layers.md](docs/analysis/analysis-layers.md) |
| How each source is copied | [docs/capture/source-applications.md](docs/capture/source-applications.md) |
| Actor labels | [docs/attribution/actor-label-rules.md](docs/attribution/actor-label-rules.md), [docs/attribution/human-action-rules.md](docs/attribution/human-action-rules.md) |
| Record formats | [docs/capture/record-schemas.md](docs/capture/record-schemas.md) |
| Related work | [docs/research/related-work.md](docs/research/related-work.md) |
| Contributing | [AGENTS.md](AGENTS.md) |
| Dependencies | [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) |

MIT licensed ([LICENSE](LICENSE)).
