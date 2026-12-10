# Related work

What already exists that does part of what goodall does, what goodall adds,
and what we have and have not checked. Read this before claiming anything is
new.

Facts below were checked on **2026-11-19** against the pages named, apart
from the section "Transcript-analysis and provenance tools (checked
2026-12-10)", which was checked on **2026-12-10**. Where a page was read
only in part, or a claim came from a summary, it says so.

## A correction

An earlier survey for this project (7 November 2026) said that no public tool
captures logs, interventions and human-versus-AI attribution during a live
run. **That is wrong for coding sessions.** Entire and the SWE-chat dataset
built on it do this at scale, and Anthropic has published measurements of
human oversight in real agent use. The survey itself is not in this
repository; wherever its claim is repeated, it should be replaced with the
statement under "What goodall adds" below.

## Entire

[entireio/cli](https://github.com/entireio/cli) is an open-source
command-line tool that hooks into git and into coding agents to record agent
sessions alongside the commits they led to.

Checked from the repository and its README:

- MIT license; written in Go; created 2026-01-02; about 5,300 stars; newest
  release v0.13.4 on 2026-11-13; several active contributors; two published
  security advisories (not yet read).
- `entire enable` installs the agent's hooks and Entire's own git hooks.
  No account is needed to capture. Signing in is for its hosted features.
- Sessions are stored as checkpoints under their own git refs
  (`refs/entire/checkpoints/...`) and **pushed to the repository's git remote
  alongside the code**. If the repository is public, anyone can read them.
- The README lists Claude Code, Codex, Cursor, Copilot CLI and Pi, "and
  more". The SWE-chat paper also lists Gemini CLI, OpenCode and Factory
  Droid.

Checked by running it, on 2026-11-25 and 2026-11-26: Entire v0.13.4 with
Claude Code, Codex and the Antigravity desktop app, in throwaway repos with
fake secrets, pushing only to a bare repo on the same Mac. Each agent's own
session files were compared with Entire's copies.

- **Capture is tied to commits.** A checkpoint is made when a commit follows
  agent work, and the commit gets an `Entire-Checkpoint:` trailer. Turns that
  no commit follows stay in a local working folder and never reach a
  checkpoint. Of an interrupted turn, Entire kept the prompt text at most.
- **A checkpoint is an edited copy, not the agent's record.** For Claude Code
  and Codex the system prompt is blanked and the text of instruction files
  is removed. Codex's encrypted reasoning is removed, and Claude Code's
  subagent transcripts are absent. For Antigravity the copy matches line for
  line, but Antigravity's own record already lacks the system prompt and the
  instruction files.
- **Redaction is always on, and uneven.** Token-shaped secrets were replaced.
  An AWS key ID, a plain password, an email address and a phone number
  survived the default settings; a setting for personal details exists.
  Turning every scanner off makes Entire's settings fail to load, and it
  then captures nothing without saying so. The local working copy, before a
  commit, is not redacted.
- **It can fail silently.** Until the project was trusted inside Codex, Codex
  ignored Entire's hooks: no trailer, no checkpoint, no message from Entire.
- **It can change the session it records.** With Codex, Entire's
  session-start hook adds a message telling the agent to run
  `entire agent-help`, and Codex did so before starting on the prompt.
- **Checkpoints can be kept local.** Uploading on `git push` is the default.
  A manual mode and a `--skip-push-sessions` option keep them on the Mac.
- **Attribution is per commit, not per line.** `entire blame` labels each
  line with the agent of the checkpoint attached to that line's commit, and
  says itself that this is not necessarily who wrote the line. We found no
  record of which lines the person wrote and which the agent wrote.

Not tested: Cursor, Copilot CLI, Pi and the other agents; a command the
person refuses, with Codex or Antigravity (neither asked for permission).
The two security advisories are still unread.

**Decision (owner, 2026-11-19): evaluate building goodall on top of Entire's
session logging and attribution, not from scratch.** This was an evaluation,
not an adoption. It had two things to settle:

1. **Entire pushes session transcripts to the git remote by default.**
   Goodall's rule is that raw records stay on the Mac (ADR 0017). Settled:
   Entire can keep checkpoints local.
2. **Entire would be a program goodall runs**, in the eval account, with the
   account's access. It needs the same provenance check as git or `op`
   before it is adopted (`docs/DEPENDENCIES.md`), including reading its two
   advisories. Not done, because Entire was not adopted.

**Outcome (owner, 2026-11-26): goodall keeps its own capture and is not
built on Entire.** Goodall's rule is that raw records stay verbatim, and
Entire's checkpoints are edited copies that miss whatever no commit follows.
Goodall's copy of a Claude Code session was byte for byte the agent's own
files, subagent transcripts included. Two uses of Entire stay open: as an
extra raw source for agents goodall does not yet capture, with uploading
turned off and after the provenance check above; and its redaction layers
as a reference for `goodall release`.

## SWE-chat

[SWE-chat](https://arxiv.org/abs/2604.20779) (Baumann, Padmakumar, Li, Yang,
Yang and Koyejo, Stanford; version 2 of 1 October 2026; accepted at COLM
2026) is a dataset of real coding-agent sessions collected from public
repositories whose developers opted in to Entire's logging.

Checked from the abstract and the first part of the paper:

- Almost 18,000 sessions, more than 229,000 user prompts, 2 million agent
  tool calls. Claude Code is about 69% of the data.
- "Only 59% of all agent-produced code survives into user commits" (abstract).
- Users push back in 50% of turns (abstract); the introduction gives 45.7%
  pushback and 4.5% interruptions per turn.
- Vibe-coded code has roughly 3.8 times more security vulnerabilities per
  committed line than code people write themselves.
- Section 5 is titled "Autonomy is outpacing oversight". Its body was not
  read.

Not confirmed: that version 1 reported 44% where version 2 reports 59%. A
summary of the unread part suggests the two figures may measure different
things. Do not quote the comparison until the paper has been read in full.

The part read is entirely about code. Whether it says anything about prose or
business documents kept in git was not found.

## DELEGATE-52: LLMs corrupt documents when you delegate

[LLMs Corrupt Your Documents When You Delegate](https://arxiv.org/abs/2604.15597)
(Laban, Schnabel and Neville, Microsoft Research, 17 April 2026) is a
synthetic benchmark, not a study of real work. A model makes a reversible
edit to a real document in one of 52 professional domains, a second call
undoes it, and a domain-aware parser scores how much of the original came
back. Up to 20 interactions are chained. Code (MIT):
<https://github.com/microsoft/DELEGATE52>; data: `microsoft/delegate52` on
Hugging Face.

Read from the HTML version on 2026-11-30, apart from its last appendix
sections and references:

- Frontier models lose about 25% of a document over 20 interactions; across
  the 19 models tested, about 50%.
- The loss comes in rare, large drops: drops of 10 or more account for
  80–98% of it. The paper says "10%" in one place and "10 points" in another.
- Weaker models mostly delete content; frontier models mostly corrupt it,
  keeping about the right amount while changing what it says.
- Prose degrades more than repetitive, numeric or structured documents.
- A basic tool-using harness made the loss slightly worse.

Goodall's first analysis layer, `document_fidelity` (ADR 0026), adapts these
measures to real work. There is no ground-truth target in real work, so it
measures what became of an agent's edits instead: whether later versions
keep them, restore what they removed, or rework what they wrote.

## Anthropic: measuring agent autonomy in practice

[Measuring AI agent autonomy in practice](https://www.anthropic.com/research/measuring-agent-autonomy)
(Anthropic, 18 February 2026) reports on human oversight in real use of
Claude Code and the API. Among its figures: new users run with full
auto-approve in roughly 20% of sessions, rising to over 40% by 750 sessions;
experienced users interrupt more often (about 9% of turns) than new ones
(about 5%).

## Davidson: a skeptic's reading of gradual disempowerment

[Thoughts on Gradual Disempowerment](https://alignmentforum.org/posts/ct6SMDuexe9uBwDoL/thoughts-on-gradual-disempowerment)
(Tom Davidson, AI Alignment Forum, 15 August 2025) is a critique of the
gradual disempowerment paper, marked by its author as very rough notes. Read
in full on 2026-11-20 from a PDF of the post.

- It makes no call for data collection. It argues the opposite of urgency: a
  gradual risk can be studied as it unfolds, so work on it can wait. Do not
  cite it as support for "better data is needed".
- It treats thin oversight as the competitive default and not as harm in
  itself: an owner can let their AIs act with no checking in and still keep
  the gains, and handing decisions to well-aligned AI could be good. This is
  a reason goodall's research output records where mistakes are caught and
  carries no oversight score (ADR 0018).
- Its main complaint is that the paper stays abstract and never shows how
  strong the competitive pressure is. A firm-level record is the kind of
  concrete evidence it says is missing, though it does not ask for one.

## Transcript-analysis and provenance tools (checked 2026-12-10)

Six groups of tools named in a consulting survey of 2026-12-10, each checked
that day against its own page. The fetch tool returns an answer to a question
about a page, not the page itself, so "read" below means that answer; no page
was read in full unless it says so. Anything the page did not confirm is
marked **unverified** and should not be cited.

### Inspect Scout and Transect

- [Inspect Scout](https://github.com/meridianlabs-ai/inspect_scout) is
  published by the `meridianlabs-ai` GitHub organization (not by the UK AI
  Security Institute, as the survey had it), MIT license, described as
  "In-depth analysis of AI agent transcripts". Its
  [documentation](https://meridianlabs-ai.github.io/inspect_scout/) lists
  transcript sources: Inspect, Arize Phoenix, LangSmith, Logfire, MLflow,
  W&B Weave, Claude Code and Harbor. The page on database importing says
  Phoenix, LangSmith, Logfire, Weave and Claude Code import with
  `inspect_scout.sources` (for example `claude_code()`), and MLflow through
  a separate `inspect-mlflow` package. Transcript databases use Parquet
  ([transcripts page](https://meridianlabs-ai.github.io/inspect_scout/transcripts.html)).
  **Unverified:** DuckDB; no page I read mentions it.
- [Transect](https://github.com/AI-Safety-Institute/transect) (MIT license;
  the repository is under the `AI-Safety-Institute` organization) says it is
  "built on Inspect Scout". It places a long-horizon run on one turn-based
  timeline with layers: phase labels from judge models, token use, context
  compactions, human interventions and sub-agent activity, shown in an HTML
  report. It has no releases listed. Read from the README only.
- **How goodall relates.** Both analyze transcripts a tool already wrote.
  Goodall's Scout export feeds Scout; it does not compete with it. What
  goodall adds is on the capture side: sources beyond one agent, the person's
  off-agent activity (ActivityWatch), work blocks, actor labels computed by
  versioned rules, and the verbatim raw records behind them. Transect shows
  that human interventions inside a transcript are already a layer others
  draw; goodall's interventions outside the transcript are not.

### Docent and Kura

- [Docent](https://github.com/TransluceAI/docent) (Transluce): "an AI agent
  analysis platform". Its LICENSE file is Apache License 2.0, copyright
  Clarity AI Research Inc. (Transluce), read from the raw file. Its
  [docs](https://docs.transluce.org) say it explains "what failure modes or
  environment issues are driving your team's evaluation results". **Unverified:**
  "clustering", DQL and "Reading Plans"; none of the pages I read named them.
- [Kura](https://github.com/jxnl/kura) (MIT license): a Python library that
  clusters conversations to surface patterns; the repository calls itself a
  "simple reproduction of the CLIO paper". It claims privacy-first design;
  the README does not say how that is verified, so treat it as the project's
  own claim. Release date and last commit were not shown.

### Anthropic Insights external researcher pilot

[Anthropic's post](https://www.anthropic.com/news/enabling-independent-research)
(26 August 2026): three groups (Stanford SALT Lab, Oxford's Human
Information Processing Lab, METR) each analyzed roughly 250,000
"Claude.ai or Claude Code conversations from April-May 2026" through
Anthropic Insights. "Researchers never accessed raw conversations"; they saw
aggregated outputs, and Anthropic is releasing the aggregate data. An
Imperial College London audit checked the privacy protections. METR used
Claude Code conversations. A search summary said each group used about
250,000 conversations from a mix of consumer and Claude Code data; the post's
per-group split was not confirmed. Contrast with goodall: the data holder
keeps the raw record and releases only aggregates, where goodall's
contributor keeps the raw record and chooses what leaves in an export.

### Claude Code /insights and local self-reflection tools

- [`/insights`](https://code.claude.com/docs/en/costs.md) (the "Analyze your
  usage patterns" section, read 2026-12-10): analyzes up to 200 recent
  sessions on this machine, writes an HTML report to
  `~/.claude/usage-data/report.html`, and runs "through the same provider and
  account as your regular sessions". **Unverified:** the survey's claim of
  Haiku and Sonnet facet extraction; the page names no models.
- [ccusage](https://github.com/ryoppippi/ccusage) (MIT): token use and cost
  from local data of many coding-agent CLIs.
- [SpecStory](https://github.com/specstoryai/getspecstory) (Apache-2.0): saves
  sessions locally in `.specstory/history/`; optional cloud sync after
  sign-in.
- AgentsView and cass: **not checked.**
- These show a developer their own use. None records verbatim raw files
  or the person's off-agent activity, or produces an export for an
  independent researcher. This comparison rests on the descriptions read
  above, not on running them.

### git-ai and Agent Trace

- [git-ai](https://github.com/git-ai-project/git-ai) (Apache 2.0): records
  line-level AI attribution (agent, model, session) in Git Notes, and says
  attribution is preserved across `git rebase`. The page did not name the
  ref `refs/notes/ai`; it shows `git log --show-notes="ai"`.
- [Agent Trace](https://agent-trace.dev): an RFC-stage open specification,
  version 0.1.0, January 2026, for recording AI contributions alongside human
  authorship, per file and line range with a contributor type of human, ai,
  mixed or unknown. Storage is left to implementations. The page thanks Amp,
  Amplitude, Cline, Cloudflare, Cognition, git-ai, Jules, OpenCode, Tapes and
  Vercel. **Not confirmed:** that Cursor sponsors it (it is hosted in
  Cursor's GitHub repository) or that Google is a backer.
- Goodall's attribution is built on top of git blame style tools and does not
  try to rebuild rebase-safe line attribution. Agent Trace records are a
  possible future input; nothing is decided.

### Data donation and redaction

- [OSD2F](https://github.com/uvacw/osd2f) (AGPL-3.0): a web framework for
  collecting participants' platform data exports under GDPR rights. **The
  repository was archived on 2024-05-20.** The page mentions PORT only as a
  separate tool at datadonation.eu. It does not say whether processing is
  client-side.
- **AI-TRACE: unverified.** A search found nothing under that name. Nearby
  work found: the Zurich [Data Donation Lab](https://www.datadonation.uzh.ch/)
  and University of Amsterdam papers on data donation packages and Port.
- Redaction references: [TruffleHog](https://github.com/trufflesecurity/trufflehog)
  (AGPL-3.0); [Presidio](https://github.com/microsoft/presidio) (MIT);
  [RedAct](https://arxiv.org/pdf/2606.10813) (arXiv 2606.10813, June 2026),
  a protected trace-release framework, known only from a search summary;
  [LLM-Redactor](https://arxiv.org/pdf/2604.12064) (arXiv 2604.12064), which
  per its title evaluates techniques for privacy-preserving LLM requests, and
  is not about traces. betterleaks has a repository at
  <https://github.com/betterleaks/betterleaks> that was not fetched; it is
  described only in search results. "GLiNER-PII" names at least three
  different models (NVIDIA, Knowledgator, Fastino); none was read, and
  licenses differ. **Unverified:** that SWE-chat used Presidio.
  All of these are leads for `goodall release`, not decisions.

## What goodall adds

Goodall is **not the first measurement of human oversight of AI agents in
real work**. SWE-chat and Anthropic's study both do that, at a scale one
person cannot match. What is new in goodall:

- **Work beyond coding.** Strategy documents and other business writing kept
  in git, so that line attribution covers them too. SWE-chat's data is code.
- **Off-agent activity.** What the person did outside any agent session:
  searching, reading, writing instructions for agents. Captured with
  ActivityWatch (ADR 0016).
- **Capture rather than analysis.** Inspect Scout and Transect analyze
  transcripts that an agent or tracing tool already wrote, and Scout can
  import Claude Code's own logs. Goodall keeps verbatim raw records and
  what the person did outside any agent, and exports to Scout.
- **Mistakes under real stakes.** Where each mistake was caught: before it
  left the person's hands, or after it had effects (ADR 0018).
- **One eval, start to finish, with a pre-registered construct**, in the
  CRUX sense of an open-world eval.

## Limits to say out loud

- **One kind of user so far.** A technical founder who keeps strategy in git
  is not a typical founder. Other people running goodall, especially outside
  coding, is part of the plan, and the first group is not yet named.
- **Goodall is an instrument.** It records delegation and where mistakes were
  caught. It does not claim a framework for telling amplification from
  disempowerment; that analysis belongs to whoever uses the data.

## Not yet checked

Cited in project notes but not opened, or read only in summary. Do not cite
them in anything published until they have been read.

- Drago and Laine, "The Intelligence Curse": not opened.
- Kulveit and others, "Gradual Disempowerment" (2025): sections 1 to 4 read
  directly on 2026-11-17; sections 5 to 8, including its proposed metrics, in
  summary only.
- Jain and others, "Human-AI Complementarity: A Goal for Amplified Oversight"
  (2025, revised 2026): first part read directly; the rest in summary.
