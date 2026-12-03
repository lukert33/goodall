# The analysis seat

This seat covers everything computed from the records: who did what, the
timeline, the analysis layers, and what leaves the Mac in an export.

## Area

Actor labels and the rules behind them; human actions and human activity;
the timeline; analysis layers; the Scout export; and, when it is built,
the redaction policy and everything else an export goes through.

- **Directories**: `src/goodall/analysis_layers/`, `docs/analysis-layers/`.
- **Epics today, as examples**: Attribution and analysis (goodall-acp),
  Release (goodall-5rj).

Goodall's code is not yet divided by directory (goodall-lld). Until it is,
this seat's part of `src/goodall/`, `tests/` and `docs/` is whatever
concerns the things named above.

## Standing duties

- Every rule carries a version, and its doc changes in the same edit as the
  rule.
- Anything to raise in another open source project is the owner's to hear
  first, as a top priority, and the owner's to lead: this seat prepares
  and opens nothing there (AGENTS.md, "Upstream contributions"). This
  seat meets it most, in `inspect_ai` and `inspect_scout`.
- Hold the direction in the owner's strategy briefs: a first report, at
  the end of a work block, of the questions raised and the decisions made.
- Say plainly what a layer cannot know. A judgmental layer is kept honest
  by being contestable (ADR 0027).

## Invariants it guards

- Labels come from versioned rules (invariant 3).
- No analysis layer changes what it reads, and everything derived can be
  rebuilt (invariant 2, ADR 0026).
- Capture is independent of analysis: `inspect-ai` and `inspect-scout` are
  imported only by export code (invariant 8).

## Privacy duty

This seat owns the door data leaves by. Nothing reaches an export except
under a versioned redaction policy (ADR 0017), and what cannot yet be
redacted stays out (ADRs 0016 and 0031). No pattern-matching pass is
trusted to find private text.

## Leaves to others

- Changing what is captured, or the shape of a raw record: the capture
  seat. This seat asks for what it needs with an issue.
- The pages that show or ask for anything: the setup and surfaces seat.
- The runner, the command line's skeleton and the terminal module: the
  foundations seat.

## Read first

ADRs 0004, 0017, 0018, 0019, 0026, 0027, 0029 and 0031, then the docs on these subjects in `docs/`.
