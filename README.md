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

> "it is extremely hard for someone to make a reasonable forecast based on
> public information"
>
> Christiano, November 2026, [*The Hinton Lectures 2026, Night 2: Oversight*](https://aisfoundation.ai/hinton-lectures-2026), at 25:06

> "taken together, the decisions [to delegate] could produce a world in which
> people have forfeited effective authority"
>
> Ball, OpenAI, November 2026, [*The Silent Consensus*](https://openai.com/index/the-silent-consensus/)

> "How can independent evaluators gain access to this [real-world usage] data
> at scale, or devise new crowdsourced alternatives, in a privacy-preserving
> manner?"
>
> Chen et al., October 2026, [*Emerging Trends in AI Agent Evaluation*](https://rabanser.dev/assets/papers/emerging-trends-paper.pdf), Section 2d

> "an agent is able to identify its presence in an evaluation context"
>
> Chen et al., October 2026, [*Emerging Trends in AI Agent Evaluation*](https://rabanser.dev/assets/papers/emerging-trends-paper.pdf), Section 2g

> "Collecting real usage data in the wild is the only way to close this gap."
>
> Baumann et al., October 2026, [*SWE-chat*](https://arxiv.org/abs/2604.20779), Section 1

> "a broader research agenda around in-the-wild agent evaluation and
> human-agent interaction studies"
>
> Baumann et al., October 2026, [*SWE-chat*](https://arxiv.org/abs/2604.20779), Section 5

> "If the user abandons the agent's output entirely, session logs are not
> committed and thus not captured by our data."
>
> Baumann et al., October 2026, [*SWE-chat*](https://arxiv.org/abs/2604.20779), Appendix A

> "both overreliance and underreliance degrade team performance"
>
> Jain et al., June 2026, [*Human-AI Complementarity*](https://arxiv.org/abs/2510.26518), Section 2.2

> "it will be increasingly difficult to conduct realistic hybridization and
> rater assistant research"
>
> Jain et al., June 2026, [*Human-AI Complementarity*](https://arxiv.org/abs/2510.26518), Section 4.2

> "We advocate for a complementary class of evaluations, which we term
> open-world evaluations: long-horizon, messy, real-world tasks assessed
> through small-sample qualitative analysis"
>
> Kapoor et al., May 2026, [*Open-World Evaluations for Measuring Frontier AI Capabilities*](https://arxiv.org/abs/2605.20520), Abstract

> "Releasing logs publicly, such that a broader community can examine them"
>
> Kapoor et al., May 2026, [*Open-World Evaluations for Measuring Frontier AI Capabilities*](https://arxiv.org/abs/2605.20520), Section 2.4

> "record precisely when, why, and how humans step in. [...] the degree of
> agent autonomy must be assessable independent of interventions."
>
> Kapoor et al., May 2026, [*Open-World Evaluations for Measuring Frontier AI Capabilities*](https://arxiv.org/abs/2605.20520), Section 4, Recommendation 2

> "Developing these methods in a privacy-preserving way is an important area
> for cross-industry research and collaboration."
>
> McCain et al., Anthropic, February 2026, [*Measuring AI agent autonomy in practice*](https://www.anthropic.com/research/measuring-agent-autonomy)

> "We need metrics capturing human control over economic decisions."
>
> Kulveit et al., January 2025, [*Gradual Disempowerment*](https://arxiv.org/abs/2501.16946), Section 6.2.1

> "How can we distinguish between beneficial AI augmentation of human
> capabilities and problematic displacement of human influence?"
>
> Kulveit et al., January 2025, [*Gradual Disempowerment*](https://arxiv.org/abs/2501.16946), Section 6.2.3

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
