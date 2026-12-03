# Goodall records where mistakes are caught

Goodall is an instrument first: it records who did what and where each mistake was caught. The first thing its derived layers must answer is where a mistake was caught: at review, before the work left the person's hands, or downstream, after it had effects. Goodall may also offer the person using it judgments about their own work, because a tool that only lists facts is hard to use. Those judgments are an aid to that person and are not presented as research findings. What goodall publishes as research labels nothing amplification, disempowerment, over-reliance or good oversight, and carries no oversight score: any such score needs a theory of what good oversight is, and the subject of the first eval is also the toolmaker, so a framework of their own would be marking their own work. Where a mistake was caught is a fact about the record that two analysts with different theories can both use.

Amended 2026-11-30 (owner): judgmental analysis layers, which may use the labels this ADR keeps out of goodall's own output, may be published under their own names and authors, kept honest by contestability rather than by a rule against the subject marking their own work. Goodall's own output stays factual, and where mistakes are caught is still the first analysis (ADR 0026, ADR 0027).

## Consequences

- Where mistakes are caught comes before every other analysis in priority, including the cost-of-labor layer.
- The word is "mistake", not "error", which in computing already means a failed program or command. A mistake has three subtypes by who made it: agent mistake, human mistake and hybrid mistake (see `GLOSSARY.md`).
- Candidate signals, each to become a versioned rule: agent-authored lines later reverted or fixed, found through line attribution; the person's corrections in later prompts; and downstream reports of a mistake, such as an email from a customer or supplier.
- "Caught at review" and "caught downstream" are the only two values. A signal that cannot say which is recorded as unknown, not guessed.
- Sent email is treated as an outcome record: what went out, compared with what an agent drafted. Email lives outside git, and how to capture it is undecided.
- Goodall makes no claim to be the first measurement of human oversight of agents in real work (see `docs/research/related-work.md`).
- Later research layers follow the same rule. The cost-of-labor layer reports a range and its assumptions, and draws no conclusion about concentration of power.
