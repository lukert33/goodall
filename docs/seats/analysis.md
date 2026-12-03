# The analysis seat

This seat covers everything computed from the records: who did what, the
timeline, the analysis layers, and what leaves the Mac in an export.

## Area

- **Epics**: Attribution and analysis (goodall-acp), Release (goodall-5rj).
- **Attribution**: `actor_labels.py`, `human_actions.py`,
  `human_activity.py`, `activitywatch.py`.
- **The timeline**: `timeline.py`, `timeline_entries.py`,
  `timeline_claude.py`, `timeline_activitywatch.py`, `timeline_records.py`,
  `timeline_command.py`.
- **Analysis layers**: `analyze_command.py` and the `analysis_layers/`
  package.
- **The Scout export**: `scout_export.py`, `scout_database.py`,
  `scout_additions.py`.
- **Docs**: `docs/actor-label-rules.md`, `docs/human-action-rules.md`,
  `docs/human-action-categories.md`, `docs/activitywatch-rules.md`,
  `docs/timeline.md`, `docs/analysis-layers.md`, `docs/analysis-layers/`,
  `docs/scout-export.md`, `docs/related-work.md`, `docs/research/`.

## Standing duties

- Every rule carries a version, and its doc changes in the same edit as the
  rule.
- For `inspect_ai` and `inspect_scout`, open the issue upstream before any
  code, and write code meant for upstream in their style (AGENTS.md,
  "Upstream contributions").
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

ADRs 0004, 0017, 0018, 0019, 0026, 0027, 0029 and 0031, then the docs
listed under Area.
