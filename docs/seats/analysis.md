# The analysis seat

This seat covers the analysis layers: each one style of analysis run over
an eval's record, and `goodall analyze`, which runs them.

## Area

The analysis layers, factual and judgmental; the databases they keep
their conclusions in; `goodall analyze`; and what a person from another
field needs in order to write a layer of their own.

- **Directories**: `src/goodall/analysis/`, `tests/analysis/`, `docs/analysis/`.
- **Epics today, as examples**: the analysis layers of Attribution and
  analysis (goodall-acp).

## Standing duties

- The words goodall's own commands print in the Terminal are this seat's
  for the commands it owns, and follow `storytelling-context.md` in the
  strategy briefs. When this seat changes a message it checks the words
  against that brief and `GLOSSARY.md`.
- Every layer's rules carry a version, and its doc changes in the same edit
  as the rule.
- Keep a layer something a newcomer can add: the page that walks through
  writing one stays true in the same change as the code it describes.
- Anything to raise in another open source project is the owner's to hear
  first, as a top priority, and the owner's to lead: this seat prepares
  and opens nothing there (AGENTS.md, "Upstream contributions"). A layer
  may meet it in `inspect_ai`.
- Hold the direction in the owner's strategy briefs: a first report, at
  the end of a work block, of the questions raised and the decisions made.
- Say plainly what a layer cannot know. A judgmental layer is kept honest
  by being contestable (ADR 0027).

## Invariants it guards

- No analysis layer changes what it reads, and everything derived can be
  rebuilt, except a judgmental layer's runs, which are kept (invariant 2,
  ADR 0026).
- Capture is independent of analysis: `capture/` and `core/` never import
  `analysis/`, and a package a layer brings with it is imported only here
  (invariant 8, ADR 0033).

## Privacy duty

A layer's database stays in the log directory, on the Mac. A layer's
conclusions leave only through an export, which is the attribution and
export seat's door, and a published judgmental layer names its theory and
its author (ADR 0027). A layer that sends anything to a model does so only
by a decision of the owner's.

## Leaves to others

- Actor labels, human actions, the timeline and exports: the attribution
  and export seat. A layer reads the timeline and never changes it; this
  seat asks for what it needs with an issue.
- Changing what is captured, or the shape of a raw record: the capture
  seat.
- The pages that show or ask for anything: the setup and surfaces seat.
- The runner, the command line's skeleton and the terminal module: the
  foundations seat.

## Read first

ADRs 0018, 0019, 0026, 0027 and 0033, then the docs in `docs/analysis/`.
