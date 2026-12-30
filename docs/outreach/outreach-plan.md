# Outreach plan: grants, and sharing goodall in AI safety and professional networks

Drafted 2026-12-16 by the outreach seat for goodall-k8h.11. The owner reads
it in the pull request and decides what to do with it. **Nothing in it has
been sent, and nothing is agreed with anyone.** The repository is public, so
it names organizations, programs and published works only, never private
individuals; the owner holds the personal contacts and adds them off the
page. Every word goodall shows or sends a person follows
`docs/strategy-briefs/human-maintained/storytelling-context.md`: read it
before sending anything drawn from this plan.

## 1. What goodall can truthfully claim today

Checked against `README.md` and `docs/overview.md` on 2026-12-16. Use these
sentences, and no stronger ones.

| Claim | Why it is true today |
| --- | --- |
| Goodall is an early prototype: a macOS command-line program with a menu bar icon and pages it opens in the browser, installed from the repository. | README, first section. |
| It copies conversations from Claude Code, Codex and Antigravity, and can include ActivityWatch's window titles and addresses. | `docs/capture/source-applications.md` says how far each is built; link it, do not summarize it. |
| Goodall itself sends nothing off the Mac. A person makes an export and decides who gets it. | `docs/overview.md#privacy`, which names the three cases where another program uses the network on its behalf. |
| A metadata-only export holds times, counts and labels from fixed lists, no conversation text, and opens with the person's own account of what happened. | `docs/export/metadata-export.md`. |
| A redacted export exists for Claude Code conversations of recorded work; its pattern rules miss names and context, so the person reads it before sharing. | README, `docs/export/redaction-rules.md`. |
| The person can mark a mistake and add notes, and the record labels each entry `human`, `ai` or `harness`. | ADRs 0018 and 0039; `docs/overview.md`. Confirm the marking flow in the build before the first live demo. |

**Do not claim** (each is a plan, not a fact): GDPR compliance or ethics-review
readiness (`docs/overview.md` says it is where goodall is headed); data
enclaves or 1:1 sharing with named researchers; indirect-identifier redaction;
that a real eval has run on the eval-account setup (the setup checklist "has
not yet been followed from start to finish on a real Mac"); any number of
users or contributors; that any funder or researcher is interested.

## 2. The ask, in one paragraph

Goodall is a not-for-profit project. The case is the owner's own and sits in
`storytelling-context.md`: calls from 2025 and 2026 for real-world usage
data on how AI agents behave, and nobody yet making it safe for individuals
to contribute it. The order of the pitch is the order that brief uses: the
published call, what goodall records, what stays on the Mac, what is
unfinished. Say plainly that it is a prototype with one builder.

## 3. Funders to approach

Funder facts below came from a web search on 2026-12-16 and several rest on
aggregator pages, not the funder's own. **Treat every date and amount as a
lead: open the funder's own page and confirm before relying on it.** Order is
by fit and by whether a door is open now.

1. **Coefficient Giving (formerly Open Philanthropy), technical AI safety
   request for proposals.** Best fit for "real-world evidence about agent
   behavior". Its 2025 round began with a short expression of interest. A
   2026 round was reported by an aggregator with rounds closing late
   November 2026 and 1 March 2027; unconfirmed. Check whether a
   March 2027 stage is open to a first-time applicant.
2. **EA Funds, the Transformative AI Fund** (reported as replacing the
   Long-Term Future Fund, with rolling applications and rounds about every
   three months; unconfirmed). Suits a small first grant for one builder.
   Likely the first application to send.
3. **Survival and Flourishing Fund.** Its 2026 round was reported as run
   through fall 2026, so the next window needs checking; an annual process,
   so plan for the next one.
4. **UK AI Security Institute's Alignment Project.** Reported closed, with a
   reopening expected in 2026; unconfirmed. Goodall is not alignment theory,
   so ask whether its tracks include evidence and measurement work.
5. **Schmidt Sciences** (Science of Trustworthy AI; multi-agent safety
   programs). The two 2026 deadlines found have passed; watch for the next.
6. **AI Safety Fund (Frontier Model Forum).** Funded by model developers.
   Goodall's independence from developers is part of its pitch, so the owner
   should decide whether to apply at all.

For each application, prepare the same four attachments once: the
one-paragraph ask (section 2), the claims table (section 1), the demo video,
and a budget the owner writes. A budget is the owner's alone.

## 4. Where to share goodall

The audience is people who study how agents behave and people who have lost
work to an agent. Share only what is true today, and ask for feedback before
adoption.

1. **Authors of the works `storytelling-context.md` cites** (SWE-chat, the
   open-world evaluations paper, the agent-evaluation trends paper, the
   human-AI complementarity paper, and the autonomy measurement from
   Anthropic). These are the people whose questions goodall's records could
   serve. Send a short note linking the repository and the one document
   that answers their paper's question; ask what a useful export would hold.
   The owner knows which of them are reachable and sends these.
2. **AI safety community venues:** the Alignment Forum and LessWrong, the
   EA Forum, and the BlueDot community that the owner's project sprint came
   from. One post each, written by the owner, using the demo as its spine.
3. **Practitioner networks** for the person with an incident story: the
   communities where developers already post their agent incidents
   (developer forums, Hacker News, relevant subreddits). Lead with the
   demo's arc: you read an incident, you recognize it, you look back
   through your own history. Link the incident write-ups in
   `demo-news-stories.md` only when that file exists and its links are
   checked.
4. **Professional networks (LinkedIn and similar):** one announcement from
   the owner, with the demo video, the repository link and the feedback
   channel. No claims beyond section 1.

## 5. Order and timing

1. **Before anything goes out**: the owner reads this plan and the demo
   video. Confirm each claim in section 1 against the build the owner will
   demo, and the repository's feedback channel (goodall-xnjl, goodall-k58)
   so visitors have somewhere to answer.
2. **Week 1:** the EA Funds application; the Coefficient Giving expression
   of interest if a window is open; the announcement posts in section 4.
3. **Week 2 and after:** author notes (section 4, item 1), one at a time,
   each after reading that paper again. Answer feedback before sending more.
4. **Quarterly:** recheck each funder's page in section 3 and update this
   file with the date checked.

## 6. Open questions for the owner

1. Which funders in section 3 should be approached at all? Recommendation:
   1, 2 and 3; skip 6 unless the owner is comfortable with developer funding.
2. Should the site's domain (goodall-ep1) exist before applications go out?
   Recommendation: yes, a single page with the section 1 claims and a link to
   the repository, so applicants have something to point at.
3. Does the owner want the author notes sent by the owner only?
   Recommendation: yes; an agent opens no contact with a person or project
   (AGENTS.md, "Upstream contributions").
