# Background storytelling context
Until this changes, keep this context in mind no matter what specific guidance I 
have given about a copy surface or editorial task. These particular words
do not necessarily have to be placed in a README or onboarding flow, but
they should provide a lens through which you consider all user-facing copy,
from UI to promotional collateral to 1:1 communication with first-party users, 
third-party researchers, and anyone learning about the project.

Goodall is a not for profit project which I hope to eventually fund by grants
from grantmakers in the AI safety and alignment community. For that reason
we want to project (and earn) trustworthiness. Where it's relevant, we will opt 
to speak plainly about incentives and constraints. 

We start from a place of alignment with the user whose information we aim
to protect, but at the core of this project is a belief, backed by calls for
action in the AI safety literature of 2025-2026 (sampled below), that real-world usage
data from a diversity of contexts is an essential pillar of understanding
whether AIs are, in fact, aligned with the overall project of deep human
flourishing. This means that a core responsibility of this project is to
make sure that any data sharing is the well-informed choice of the
first-party user. Furthermore, we plan to offer multiple levels of privacy
protection in our export formats, paired with sharing tactics that will
move along an axis where the most public sharing is paired with the most
redacted and obfuscated exports and the richest sharing is paired with
something like 1:1 secure sharing of rich but privacy-law compliant files 
with named researchers.

As of late 2026, this seems neglected and we suspect that
is because it's a delicate coordination problem to arrange
for this kind of data sharing relationship in a way that protects
everyone involved from very bad outcomes (e.g. identity theft) or
even a persistent sense of nervousness. The latter may seem minor
but we take it seriously and want our actions and our words to 
demonstrate that seriousness.

Goodall is very low tech compared to the extremely sophisticated benchmarks
and evals that have proliferated in 2024-2026, but we contend that those
same market-affecting benchmarks, impressive in many ways, are limited by 
sidestepping the hard coordination problem that we are stepping up to.

## Style guidance
I will offer very little style guidance for now. Write clearly, and only
go into technical detail when it matters.

Two rules hold for everything goodall shows or sends a person:

- **Every user-facing claim about the tool is true today.** Say what goodall does now, no
  more. A promise a careful person can catch out costs more trust than a
  modest promise. If we feel that making a claim would be important in the 
  context of a given surface, then suggest a feature request so that we can
  make it true. That said, do not over-specify every relevant fact in user-facing copy.
  It's usually sufficient to explain what is happening to the data or surface under
  discussion, rather than elaborating all its secondary implications, creating
  a wall of text that ends up being less informative overall.
- **Say what goodall records, not what agents will do.** Goodall is not
  concerned with explaining how agents work to people For agent activity, we record it
  faithfully but do not try to preempt it. When a sentence about what an
  agent can or cannot do is wrong, delete it; do not reword it.

## Background on the calls for action from the AI safety community

*In reverse chronological order. Emphasis mine.*

### [Patel, December 2, 2026, *Anthropic & OpenAI should release their secret internal models*](https://www.dwarkesh.com/p/no-internal-external-gap), Dwarkesh Podcast (blog post)

**Section "The real world is the only alignment eval we have", paragraph 4. The first line below is that section's heading.**

> **The real world is the only alignment eval we have.**
>
> [...]
>
> This plan to make superintelligent systems aligned through iterative deployment can’t work if we’re not actually deploying intermediate systems, testing them in the real world, and seeing whether they’re often dishonest, or score-seeking in malicious ways, or jaggedly incompetent at the kinds of fuzzy tasks needed to build an aligned successor. We just don’t have another way to tell how aligned modern systems are, short of using them in a bunch of different ways over a long period of time.

**For goodall:** The premise that alignment can only be judged from real use, in many settings, over a long time. Patel is arguing for the public release of models **so that researchers can learn from real-world usage.** A crowdsourced tool like goodall is one way to help make the most of that real-world usage.

### [Christiano, November 2026, *The Hinton Lectures 2026, Night 2: Oversight*](https://aisfoundation.ai/hinton-lectures-2026) (lecture)

**At 25:06, my transcription.**

> A really unfortunate aspect of the current situation is that most of the evidence necessary to know what you should expect over the next 3 months or 6 months is held as closely held proprietary information by AI developers. **So we are, right now, in a regime where it is extremely hard for someone to make a reasonable forecast based on public information**. [...] I think it is really unfortunate that we are in a place where people are trying to rely on three researchers [who reviewed the data for METR's November 2026 report] to review that data if it ends up being a really critical question about the future of the field.

**For goodall:** The evidence about what AI can do is held by its developers. A goodall record is made and held by the person doing the work, and sharing it is their choice, so it can become evidence the public has.

### [Ball, OpenAI, November 2026, *The Silent Consensus*](https://openai.com/index/the-silent-consensus/)

> Each decision to delegate can make sense on its own terms. Yet taken together, the decisions could produce a world in which people have forfeited effective authority over much of our civilization. Even if we make extraordinary progress on the bedeviling questions of AI safety and alignment, we could still find ourselves having submitted to a new kind of machine entity.

**For goodall:** Why delegation is the thing to record. Each handoff is small and reasonable; only a record kept over weeks or months shows what they add up to.

### [Chen et al., October 2026, *Emerging Trends in AI Agent Evaluation*](https://rabanser.dev/assets/papers/emerging-trends-paper.pdf)

**Section 2d, research directions (p. 27).**

> Research Directions: How can independent evaluators gain access to this [real-world usage] data at scale, or **devise new crowdsourced alternatives, in a privacy-preserving manner?**

**Section 2g (p. 30).**

> A further challenge for evaluation is that of evaluation awareness, a particular iteration of “situational awareness”, in which an agent is able to identify its presence in an evaluation context. [...] Evaluation awareness by itself does not imply that an agent will engage in deceptive behavior. However, conditioned on active evaluation awareness, if an agent modifies its behavior, it creates a new host of challenges around measurement.

**For goodall:** Section 2d is the explicit call goodall answers: real-world usage data, crowdsourced, privacy-preserving, in the hands of independent evaluators. Section 2g is one reason to record real work and not a test: an agent may behave differently when it can tell it is being evaluated.

### [Baumann et al., October 2026, *SWE-chat*](https://arxiv.org/abs/2604.20779)

**Section 1.**

> There is **growing recognition that the next frontier lies in evaluating agents on the collaborative workflows that characterize actual development. [...] Collecting real usage data in the wild is the only way to close this gap.**

**Section 5.**

> These findings are not meant to be definitive. Rather, they are a starting point for **a broader research agenda around in-the-wild agent evaluation and human-agent interaction studies.**

**Appendix A.**

> [Limitations:] Some failed sessions may not be captured by our data. If the user abandons the agent’s output entirely, session logs are not committed and thus not captured by our data. This likely leads to an overestimation of session success rates and agent efficiency. [...] **our efficiency metrics capture only what is observable in the session logs and may not reflect the full picture.**

**For goodall:** The closest prior work, and it asks for more of the same. Its stated limit is that a conversation the person threw away never reached its data. Goodall copies every conversation held in a work block, kept or not.

### [Jain et al., June 2026, *Human-AI Complementarity*](https://arxiv.org/abs/2510.26518)

**Section 2.2.**

> Reliance calibration is a primary obstacle: Lee and See (2004) define *appropriate reliance* as calibrating trust to objective system capability; both overreliance and underreliance degrade team performance.

**Section 4.2.**

> [Limitations] Unfortunately, it will be **increasingly difficult to conduct realistic hybridization and rater assistant research**, since it will become harder to collect golden data from experts to evaluate how our techniques are improving rater quality. There might already be domains where currently we don’t have a good way of getting golden labels (e.g. on moral reasoning questions).

**For goodall:** A question a goodall record lets someone study: where a person relied on an agent too much or too little. And a warning that expert human judgment is getting harder to collect, which is part of why a record of experts' real work is worth having.

### [Kapoor et al., May 2026, *Open-World Evaluations for Measuring Frontier AI Capabilities*](https://arxiv.org/abs/2605.20520)

**Abstract.**

> Benchmark-based evaluation remains important for tracking frontier AI progress. But it can both overstate and understate deployed capability because it privileges tasks that can be precisely specified, automatically graded, easy to optimize for, and run with low budgets and short time horizons. **We advocate for a complementary class of evaluations, which we term open-world evaluations: long-horizon, messy, real-world tasks assessed through small-sample qualitative analysis** rather than benchmark-scale automation.

**Section 2.4.**

> **Releasing logs publicly, such that a broader community can examine them**, partially mitigates this issue [that a given analysis pass is unlikely to surface all noteworthy behaviors or errors].

**Section 4, Recommendation 2.**

> Recommendation 2 (Document interventions). Permit human intervention on incidental obstacles, but record precisely when, why, and how humans step in. [...] **Unlike benchmarks, open-world evaluations can accommodate human intervention, which enables elicitation of upper-bound capabilities. To preserve interpretability, the degree of agent autonomy must be assessable independent of interventions.**

**For goodall:** The paper goodall takes its kind of eval from: open-world evals. Recommendation 2 is what goodall's actor labels are for (who stepped in, when, human or agent). Section 2.4 is the reason exports exist: more people reading a record find more in it.

### [McCain et al., Anthropic, February 2026, *Measuring AI agent autonomy in practice*](https://www.anthropic.com/research/measuring-agent-autonomy)

**“Looking ahead”.**

> Model and product developers should invest in post-deployment monitoring.[...] Beyond understanding a model’s capabilities, we must also understand how people interact with agents in practice. [...] **Developing these methods in a privacy-preserving way is an important area for cross-industry research and collaboration.**

**For goodall:** A model developer saying that how people use agents in practice must be understood, and that privacy-preserving ways to do it are an open area. Goodall is one such way, built outside a developer.

### [Kulveit et al., January 2025, *Gradual Disempowerment*](https://arxiv.org/abs/2501.16946)

**Sections 6.2 and 6.2.1.**

> To effectively address gradual disempowerment, we need to be able to detect and quantify it. [...] Beyond traditional measures like labor share of GDP, we should also measure AI share of GDP, as a distinct category from either labor or capital. **We need metrics capturing human control over economic decisions. This could include tracking the fraction of major corporate decisions made primarily by AI systems.**

**Section 6.2.3.**

> Several fundamental research questions need to be addressed. For example: **How can we distinguish between beneficial AI augmentation of human capabilities and problematic displacement of human influence?**

**For goodall:** The question a goodall record is raw material for: which delegations extended a person, and which displaced them. Answering it starts with knowing who did what, which is what goodall records.
