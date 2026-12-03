# Goodall

Goodall records what a person and their AI agents each do while working
together on real tasks, over weeks or months. The record stays on the
person's Mac. They can share redacted or derived versions of it with
researchers.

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

- Claude Code's session files, copied byte for byte, from the terminal or
  the desktop app's Code tab. This includes subagents and the backups Claude
  Code makes of files it edits.
- Which app and window were in front and which pages were open, from
  ActivityWatch.
- Notes, written with the menu bar icon's **Add note…** or with
  `goodall annotate`: the person's own account of a
  moment in the work, such as a decision and who proposed it, or a time
  they stepped in on an agent's work. A note is never edited; a new note
  corrects the record.

Nothing is recorded outside a work block. In the recommended setup, Claude
Code refuses prompts until one is running.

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
    timeline --> export["Redacted or derived export,<br/>stamped with rule versions"]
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

- Each eval runs in its own standard macOS account, and nothing outside it
  is recorded.
- Raw records stay on the Mac. The record repo is a local git repo that
  goodall never pushes
  ([ADR 0023](docs/adr/0023-the-record-repo-is-local-and-never-pushed.md)),
  and goodall makes no network calls of its own. The one time it has
  another program use the network is during setup, when you choose
  ActivityWatch and goodall has Homebrew install it.
- Only redacted or derived data is shared. It is stamped with the version of
  every rule that produced it, so anyone can check whether two exports are
  comparable
  ([ADR 0017](docs/adr/0017-raw-records-stay-local-and-every-export-carries-its-rule-versions.md)).
- Secrets stay in 1Password. Files hold only references to them.

The goal is data that is GDPR-compliant and would pass an ethics review,
including review of what it reveals about people who never opted in, such as
a contributor's clients.

## Feedback wanted

Researchers: what would you ask of a record like this, and what would make it
unusable to you?

Practitioners: would you record a few weeks of your own work this way? What
would you need to see before sharing any of it?

Anyone: related work missing from
[docs/related-work.md](docs/related-work.md).

## Installing it

Needs macOS, `git`, and [uv](https://docs.astral.sh/uv/) 0.13.4 or newer.
There are two ways to install goodall, and they put it in different places.
Choose one; do not do both in the same account.

### To record in an eval account (recommended)

An eval account is a standard macOS user account used for one eval and
nothing else. From an **administrator** account, which also needs Apple's
Command Line Tools (`xcode-select --install`):

```
git clone https://github.com/lukert33/goodall.git ~/goodall-source
~/goodall-source/scripts/install-for-every-account.sh
/usr/local/goodall/bin/goodall onboard
```

- The script installs goodall and its menu bar icon for every account on
  the Mac, owned by root, so that neither the eval account nor an agent
  working in it can change what records it. `sudo` asks for your password.
- `goodall onboard` opens the setup page in your browser. Choose **An eval
  account** and **Create it for me**: goodall creates the account and sets
  it up the first time you sign in to it.
- [docs/setup-by-hand.md](docs/setup-by-hand.md) is the full checklist,
  including the steps that are still by hand, and why
  ([docs/administrator-install.md](docs/administrator-install.md) describes
  what the install changes). `goodall doctor` checks the result.

### To try it in an account you also use for other things

```
git clone https://github.com/lukert33/goodall.git
uv tool install ./goodall
goodall onboard
```

- This installs goodall for your own account only, in `~/.local/bin`.
- On the setup page, choose **Try it out**. Nothing is recorded until you
  start a work block
  ([docs/setup-by-hand.md](docs/setup-by-hand.md#mixed-account-mode-trying-goodall-in-an-account-you-also-use-for-other-things)
  says what changes in this mode).
- This goodall cannot set up an eval account: the administrator install
  refuses a goodall that an ordinary account can change. To move to an eval
  account later, run `uv tool uninstall goodall` and follow the steps above.

## Docs

| Topic | File |
|---|---|
| Vocabulary | [GLOSSARY.md](GLOSSARY.md) |
| Decisions | [docs/adr/](docs/adr/) |
| The timeline | [docs/timeline.md](docs/timeline.md) |
| Analysis layers and `goodall analyze` | [docs/analysis-layers.md](docs/analysis-layers.md) |
| How each source is copied | [docs/source-applications.md](docs/source-applications.md) |
| Actor labels | [docs/actor-label-rules.md](docs/actor-label-rules.md), [docs/human-action-rules.md](docs/human-action-rules.md) |
| Record formats | [docs/record-schemas.md](docs/record-schemas.md) |
| Related work | [docs/related-work.md](docs/related-work.md) |
| Contributing | [AGENTS.md](AGENTS.md) |
| Dependencies | [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) |

MIT licensed ([LICENSE](LICENSE)).
