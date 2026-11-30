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
> - [Chen et al., October 2026, *Emerging Trends in AI Agent Evaluation*](https://rabanser.dev/assets/papers/emerging-trends-paper.pdf), Section 2d, research directions (p. 27)

> A really unfortunate aspect of the current situation is that most of the evidence necessary to know what you should expect over the next 3 months or 6 months is held as closely held proprietary information by AI developers. **So we are, right now, in a regime where it is extremely hard for someone to make a reasonable forecast based on public information**. \[...\] I think it is really unfortunate that we are in a place where people are trying to rely on three researchers \[who reviewed the data for METR's November 2026 report\] to review that data if it ends up being a really critical question about the future of the field.
>
> - [Christiano, November 2026, *The Hinton Lectures 2026, Night 2: Oversight*](https://aisfoundation.ai/hinton-lectures-2026) (lecture, my transcription, at 25:06)

> There is **growing recognition that the next frontier lies in evaluating agents on the collaborative workflows that characterize actual development. \[...\] Collecting real usage data in the wild is the only way to close this gap.**
>
> - [Baumann et al., October 2026, *SWE-chat*](https://arxiv.org/abs/2604.20779), Section 1

> These findings are not meant to be definitive. Rather, they are a starting point for **a broader research agenda around in-the-wild agent evaluation and human-agent interaction studies.**
>
> - [Baumann et al., October 2026, *SWE-chat*](https://arxiv.org/abs/2604.20779), Section 5

> \[Limitations:\] Some failed sessions may not be captured by our data. If the user abandons the agent’s output entirely, session logs are not committed and thus not captured by our data. This likely leads to an overestimation of session success rates and agent efficiency. \[...\] **our efficiency metrics capture only what is observable in the session logs and may not reflect the full picture.**
>
> - [Baumann et al., October 2026, *SWE-chat*](https://arxiv.org/abs/2604.20779), Appendix A

> Reliance calibration is a primary obstacle: Lee and See (2004) define *appropriate reliance* as calibrating trust to objective system capability; both overreliance and underreliance degrade team performance.
>
> - [Jain et al., June 2026, *Human-AI Complementarity*](https://arxiv.org/abs/2510.26518), Section 2.2

> \[Limitations\] Unfortunately, it will be **increasingly difficult to conduct realistic hybridization and rater assistant research**, since it will become harder to collect golden data from experts to evaluate how our techniques are improving rater quality. There might already be domains where currently we don’t have a good way of getting golden labels (e.g. on moral reasoning questions).
>
> - [Jain et al., June 2026, *Human-AI Complementarity*](https://arxiv.org/abs/2510.26518), Section 4.2

> Benchmark-based evaluation remains important for tracking frontier AI progress. But it can both overstate and understate deployed capability because it privileges tasks that can be precisely specified, automatically graded, easy to optimize for, and run with low budgets and short time horizons. **We advocate for a complementary class of evaluations, which we term open-world evaluations: long-horizon, messy, real-world tasks assessed through small-sample qualitative analysis** rather than benchmark-scale automation.
>
> - [Kapoor et al., May 2026, *Open-World Evaluations for Measuring Frontier AI Capabilities*](https://arxiv.org/abs/2605.20520), Abstract

> **Releasing logs publicly, such that a broader community can examine them**, partially mitigates this issue \[that a given analysis pass is unlikely to surface all noteworthy behaviors or errors\].
>
> - [Kapoor et al., May 2026, *Open-World Evaluations for Measuring Frontier AI Capabilities*](https://arxiv.org/abs/2605.20520), Section 2.4

> Recommendation 2 (Document interventions). Permit human intervention on incidental obstacles, but record precisely when, why, and how humans step in. \[...\] **Unlike benchmarks, open-world evaluations can accommodate human intervention, which enables elicitation of upper-bound capabilities. To preserve interpretability, the degree of agent autonomy must be assessable independent of interventions.**
>
> - [Kapoor et al., May 2026, *Open-World Evaluations for Measuring Frontier AI Capabilities*](https://arxiv.org/abs/2605.20520), Section 4, Recommendation 2

> Model and product developers should invest in post-deployment monitoring.\[...\] Beyond understanding a model’s capabilities, we must also understand how people interact with agents in practice. \[...\] **Developing these methods in a privacy-preserving way is an important area for cross-industry research and collaboration.**
>
> - [McCain et al., Anthropic, February 2026, *Measuring AI agent autonomy in practice*](https://www.anthropic.com/research/measuring-agent-autonomy), “Looking ahead”

> To effectively address gradual disempowerment, we need to be able to detect and quantify it. \[...\] Beyond traditional measures like labor share of GDP, we should also measure AI share of GDP, as a distinct category from either labor or capital. **We need metrics capturing human control over economic decisions. This could include tracking the fraction of major corporate decisions made primarily by AI systems.**
>
> - [Kulveit et al., January 2025, *Gradual Disempowerment*](https://arxiv.org/abs/2501.16946), Sections 6.2 and 6.2.1

> Several fundamental research questions need to be addressed. For example: **How can we distinguish between beneficial AI augmentation of human capabilities and problematic displacement of human influence?**
>
> - [Kulveit et al., January 2025, *Gradual Disempowerment*](https://arxiv.org/abs/2501.16946), Section 6.2.3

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
- Journal entries about decisions, and interventions, the times the person
  stepped in on an agent's work.

Nothing is recorded outside a work block. In the recommended setup, Claude
Code refuses prompts until one is running.

## How it's built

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
  and goodall makes no network calls.
- Only redacted or derived data is shared. It is stamped with the version of
  every rule that produced it, so anyone can check whether two exports are
  comparable
  ([ADR 0017](docs/adr/0017-raw-records-stay-local-and-every-export-carries-its-rule-versions.md)).
- Secrets stay in 1Password. Files hold only references to them.

The goal is data that is GDPR-compliant and would pass an ethics review,
including review of what it reveals about people who never opted in, such as
a contributor's clients.

## Status

Goodall isn't ready for a real eval yet. The first hand test is one work
block: picking and buying a domain name with Claude Code.

Working now, in a macOS account with Claude Code:

- `goodall start`, `pause` and `stop`. A menu bar icon does the same and has
  been tried by hand, but goodall doesn't install it yet.
- Copying Claude Code sessions and ActivityWatch data when a work block ends.
- `goodall journal` and `goodall intervene`.
- `goodall timeline`, which lists a work block's events with no private text.
- `goodall onboard` and `goodall settings`, which set up an eval account
  through a local setup page, and `goodall doctor`, which checks the setup
  without changing anything.
- A prompt gate in Claude Code's hooks.

In review: `document_fidelity`, the first analysis layer. It adapts
DELEGATE-52 (Laban, Schnabel and Neville, 2026), which measures how much of a
document survives delegation to a model, to real work where there is no
answer key. For each file edit an agent makes, it records the instruction
behind it, whether the edit replays exactly against Claude Code's backups,
and how much of the agent's text later survived, got reworked or got put
back. A summary says how much of the delegation the data can tie to an
outcome. Web research, shell commands and subagents can't be tied yet. The
layer exists to find out whether the data supports opinionated analysis
before more is built on it.

Next:

- Run the hand test and harvest scrubbed test fixtures from it.
- Copy Codex and Antigravity transcripts.
- Write the redaction policy and the export to Inspect Scout.
- Draft a report at the end of each work block listing the questions raised
  and decisions made, for the person to correct.

Longer term, goodall could become a pipeline for individuals and firms to
give safety researchers detailed usage data with little friction or risk.
Sharing could mean redacted timelines for anyone, or fuller access under
NDAs or data enclaves. Fuller access would need a new decision, since raw
records don't leave the Mac today. If goodall never catches on, the work
still feeds back into Inspect, Inspect Scout and ActivityWatch.

## Feedback wanted

Researchers: what would you ask of a record like this, and what would make it
unusable to you?

Practitioners: would you record a few weeks of your own work this way? What
would you need to see before sharing any of it?

Anyone: related work missing from
[docs/related-work.md](docs/related-work.md).

## Trying it

Needs macOS, Python 3.12 or newer, and [uv](https://docs.astral.sh/uv/)
0.13.4 or newer:

```
git clone https://github.com/lukert33/goodall.git
uv tool install ./goodall
goodall status
```

Setting up an eval account is still partly manual. Follow
[docs/setup-by-hand.md](docs/setup-by-hand.md), and
[docs/administrator-install.md](docs/administrator-install.md) to create the
account. `goodall doctor` checks the result.

## Docs

| Topic | File |
|---|---|
| Vocabulary | [GLOSSARY.md](GLOSSARY.md) |
| Decisions | [docs/adr/](docs/adr/) |
| The timeline | [docs/timeline.md](docs/timeline.md) |
| How each source is copied | [docs/source-applications.md](docs/source-applications.md) |
| Actor labels | [docs/actor-label-rules.md](docs/actor-label-rules.md), [docs/human-action-rules.md](docs/human-action-rules.md) |
| Record formats | [docs/record-schemas.md](docs/record-schemas.md) |
| Related work | [docs/related-work.md](docs/related-work.md) |
| Contributing | [AGENTS.md](AGENTS.md) |
| Dependencies | [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) |

MIT licensed ([LICENSE](LICENSE)).
