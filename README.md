# Goodall

> "the next frontier lies in evaluating agents on the collaborative workflows that characterize actual development. \[...\] Collecting real usage data in the wild is the only way to close this gap."\
> — Baumann et al., [*SWE-chat*](https://arxiv.org/abs/2604.20779), §1 (Oct. 2026)

> "How can independent evaluators gain access to \[real-world usage\] data at scale, or devise new crowdsourced alternatives, in a privacy-preserving manner?"\
> — Chen et al., [*Emerging Trends in AI Agent Evaluation*](https://rabanser.dev/assets/papers/emerging-trends-paper.pdf), §2d, p. 27 (Oct. 2026)

> "The real world is the only alignment eval we have."\
> — Patel, ["Anthropic & OpenAI should release their secret internal models"](https://www.dwarkesh.com/p/no-internal-external-gap), Dwarkesh Podcast blog (Dec. 2, 2026)

Goodall is a slim macOS app that allows independent researchers and
incident investigators to crowdsource the gathering of real-world data
about AI misalignment. Today it is an early prototype: a command-line
program with a menu bar icon and pages it opens in your browser, installed
from this repository. Goodall itself sends nothing off the Mac
([Privacy](docs/overview.md#privacy) names the three cases where another
program does, on its behalf). A person makes an export on their own Mac and
decides who receives it.

Goodall aggregates user testimony, transcripts from multiple LLM providers,
and metadata about user behavior outside of AI sessions into a rich data
timeline that can represent months of work on real projects. Today it reads
Claude Code, Codex and Antigravity
([how far each is built](docs/capture/source-applications.md)), and the
behavior outside of AI sessions comes from ActivityWatch, if you choose to
include it.

Goodall's exports can be metadata-only (the most privacy-preserving), or
include redacted free text. Today the redacted export covers the Claude
Code conversations of work recorded with goodall, and its pattern rules
miss names and context, so read it before sharing it. An export of history
that was already on the Mac holds metadata and what you write about the
incident when you make it, and, if you choose, the annotations you
recorded with goodall at the time; it holds no text from your sessions. We
plan for future versions to facilitate 1:1 sharing via data enclaves.

For every single person who publicly shares the details of a small scale AI
catastrophe that affected them, like
[this case of the deletion of a startup's production database and backups](https://www.techradar.com/pro/it-took-9-seconds-tech-founder-outlines-how-rogue-claude-powered-ai-tool-wiped-entire-company-database-and-backups-but-says-theres-no-such-thing-as-bad-publicity),
there will likely be hundreds or thousands of people who experienced
similarly damaging real-world misalignment but did not receive press
coverage, and would never seek it.

With goodall, any individual with a Mac is empowered to contribute to the
body of knowledge about AI misalignment in the wild without needing to "go
public" with news of their misfortune at the hands of AI.

More of the calls for this kind of data are in
[storytelling-context.md](docs/strategy-briefs/human-maintained/storytelling-context.md).

## What's next

Build redaction layers to scrub direct personal identifiers from free text,
and to elicit a project-local policy for also scrubbing indirect
identifiers, to preserve the contextual privacy of anyone mentioned in the
free text.

## Installing it

Needs macOS, `git`, and [uv](https://docs.astral.sh/uv/) 0.13.4 or newer.
To check, run `git --version` and `uv --version`. If uv is missing, uv's
[installation page](https://docs.astral.sh/uv/getting-started/installation/)
gives this command for a Mac (or `brew install uv` with Homebrew):

```
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then open a new Terminal window. If the Mac has no `git`, macOS offers to
install Apple's Command Line Tools the first time you run it; that offer has
not been tried for this README.

```
git clone https://github.com/lukert33/goodall.git
uv tool install ./goodall
goodall report
```

`goodall report` is the quickest thing to try. It needs no account and no
setup: it reads the Claude Code, Codex and Antigravity history already on
this Mac, changes none of it, and shows a summary of your sessions without
any prompt or reply. For Claude Code it also shows the moments you stepped
in; Codex and Antigravity history is summarized, but has no such moments.
Add `--since 2026-11-24` to choose the days. What it reads and shows is in
[docs/analysis/preview-report.md](docs/analysis/preview-report.md).

To set goodall up for real, run:

```
goodall onboard
```

If Terminal says `command not found: goodall`, run `uv tool update-shell`,
open a new Terminal window, and run the command again.

`goodall onboard` opens a page in your browser with two choices:

- **Share history already on this Mac.** For a person whose agent did
  damage and who wants to show someone what happened. It makes an export
  of the days you choose: metadata, opening with what you write about what
  happened.
- **Start a new record today.** Record your work from now on, in an eval
  account (a standard macOS account used for nothing else, which is the
  recommended setup) or in the account you are in. For an eval account,
  run the commands above from an administrator account, with Apple's
  Command Line Tools installed (`xcode-select --install`), and follow
  [docs/setup/setup-by-hand.md](docs/setup/setup-by-hand.md). That checklist
  has not yet been followed from start to finish on a real Mac.

## Telling us what went wrong

Goodall is an early prototype, so a bug or an idea from you helps a great
deal. [Send it through this form](https://github.com/lukert33/goodall/issues/new).
It asks what you were trying to do, what happened, and how much it got in
your way, which tells us what to fix first. The page is public, so describe
what happened in your own words and leave out transcripts, prompts, file
contents and secrets.

## Finding your way around

- [docs/overview.md](docs/overview.md): what goodall records, how the record
  is layered, and what leaves the Mac.
- [AGENTS.md](AGENTS.md): guidance for every contributor, human or agent.
- [GLOSSARY.md](GLOSSARY.md): the vocabulary used in code, docs and issues.
- [docs/adr/](docs/adr/): decisions and their reasoning.
- Docs by area, under the names the code in `src/goodall/` uses:
  [capture](docs/capture/), [setup](docs/setup/),
  [surfaces](docs/surfaces/), [attribution](docs/attribution/),
  [export](docs/export/) and [analysis](docs/analysis/).
- The four quality gates, which pass before a change is handed over:
  `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy`.
- Project work is tracked in Beads, driven by the `bd` command; GitHub
  Issues takes feedback from people outside the project:
  [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md).
- MIT licensed: [LICENSE](LICENSE).
