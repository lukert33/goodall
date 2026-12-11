# Judgmental analysis layers may be published, and are kept honest by contestability

ADR 0018 kept judgments such as amplification, disempowerment, over-reliance and oversight scores out of what goodall publishes as research, for two reasons. Any such judgment needs a theory of good oversight. And the first eval's subject is also the toolmaker, who would be marking their own work. ADR 0026 answers the first reason. A theory becomes a judgmental analysis layer under its own name, whose labels point at events in the shared record without changing it, so analysts with different theories can each publish a layer over the same events. Some judgmental layers are an aid for the person who recorded the eval, and some are for the research community; both are allowed. We answer the second reason with **contestability**. A published judgmental layer ships with its rules (for a model, its prompts and model version), and its labels point at event addresses inside the same export. Any reader can then judge the same events with their own layer and publish where they disagree. We rejected a rule that the eval's subject may not write a judgmental layer: it would leave the first eval with no judgmental analysis at all, and the sprint brief asks for some. We also rejected making pre-registration of a layer's rules a requirement. It is encouraged, but it shows only that the rules were fixed early, not that they are right.

## Consequences

- Goodall's own output is still factual: the timeline and the factual layers. Where each mistake was caught is still the first analysis (ADR 0018).
- A judgmental layer is presented as its theory's reading of the record and names its author. It is never called a goodall finding, and it never sets the defaults of a goodall command.
- The terms `GLOSSARY.md` tells us to avoid stay avoided in goodall's own code, factual layers and docs. A judgmental layer may use its theory's own terms within its namespace, provided its docs page defines them.
- Contestability needs event addresses that survive redaction. A release replaces paths and ids (ADR 0019), so it must replace them the same way everywhere in one export. Labels and events still join inside it, while nothing joins to the raw record outside it.
- A judgmental layer used only as the person's own aid is never exported unless the person asks for it.
- ADR 0018 is amended to point here.
- Amended 2026-12-10, following ADR 0043: how a person asks for a judgmental layer in an export, what of it may leave, and what its stamp carries are set there.
