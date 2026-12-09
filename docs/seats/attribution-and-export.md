# The attribution-and-export seat

This seat covers who did what, and what leaves the Mac: the actor labels,
human actions and human activity, the timeline built from them, and the
exports made from the record.

## Area

Actor labels and the rules behind them; human actions and human activity;
the reading of what ActivityWatch recorded; the timeline and `goodall
timeline`; the Scout export; and, when it is built, the redaction policy
and everything else an export goes through on its way to release.

- **Directories**: `src/goodall/attribution/`, `src/goodall/export/`,
  `tests/attribution/`, `tests/export/`, `docs/attribution/`,
  `docs/export/`.
- **Epics today, as examples**: the labels, human actions and Scout export
  of Attribution and analysis (goodall-acp), Release (goodall-5rj).

## Standing duties

- The words goodall's own commands print in the Terminal are this seat's
  for the commands it owns, and follow `storytelling-context.md` in the
  strategy briefs. When this seat changes a message it checks the words
  against that brief and `GLOSSARY.md`.
- Every rule carries a version, and its doc changes in the same edit as the
  rule.
- Anything to raise in another open source project is the owner's to hear
  first, as a top priority, and the owner's to lead: this seat prepares
  and opens nothing there (AGENTS.md, "Upstream contributions"). This
  seat meets it in `inspect_scout`, which the Scout export is built on.
- Keep the timeline a steady footing for the analysis layers: a layer
  points into it by event address, so say in the pull request when a
  change alters what a layer reads.
- Say plainly what a label or an entry cannot know, in the rule's doc.

## Invariants it guards

- Labels come from versioned rules (invariant 3).
- Everything this seat computes from the raw records is derived and can be
  rebuilt, and changes nothing it reads (invariant 2).
- `attribution/` imports only the standard library, and neither `export/`
  nor `analysis/`; `export/` does not import `analysis/` (invariant 8,
  ADR 0033).

## Privacy duty

This seat owns the door data leaves by. Nothing reaches an export except
under a versioned redaction policy (ADR 0017), and what cannot yet be
redacted stays out (ADRs 0016 and 0031). No pattern-matching pass is
trusted to find private text.

## Leaves to others

- Changing what is captured, or the shape of a raw record: the capture
  seat. This seat asks for what it needs with an issue.
- The analysis layers and what they conclude: the analysis seat. This seat
  gives them the timeline and takes nothing from them.
- The pages that show or ask for anything: the setup and surfaces seat.
- The runner, the command line's skeleton and the terminal module: the
  foundations seat.

## Read first

ADRs 0004, 0016, 0017, 0018, 0019, 0029, 0031 and 0033, then the docs in
`docs/attribution/` and `docs/export/`.
