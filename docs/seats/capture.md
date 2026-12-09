# The capture seat

This seat covers how goodall records work as it happens: the hooks, the work
block, the copies of each source application's own records, the telemetry,
and goodall's own records in the record repo.

## Area

Hooks and the prompt gate; the work block, from start to stop, and its
fixes and deletion; each source application and the verbatim copies of its
agent sessions; ActivityWatch while goodall is recording; the telemetry
receiver and its receipts; goodall's own records and the record repo.

- **Directories**: `src/goodall/capture/`, `tests/capture/`, `docs/capture/`.
- **Epics today, as examples**: Capture (goodall-fs9), Record repo
  (goodall-g1k), Antigravity family at parity with the Claude family
  (goodall-crf).

## Standing duties

- The words goodall's own commands print in the Terminal are this seat's
  for the commands it owns, and follow `storytelling-context.md` in the
  strategy briefs. When this seat changes a message it checks the words
  against that brief and `GLOSSARY.md`.
- When a source application's real behavior matters, test it by hand
  against the real application and save what held and what did not, dated,
  in Beads memory.
- Keep the hook and record docs true in the same change as the behavior.
- A change to the shape of a file goodall cannot rebuild raises its version,
  and older versions are upgraded on read (ADR 0028).
- Keep the prompt gate fast: it runs on every prompt.

## Invariants it guards

- Raw records stay verbatim (invariant 2).
- The record repo is local (invariant 6).
- The hook path is standard library only (invariant 7).
- Goodall holds no instance data (invariant 1).

## Privacy duty

Nothing is recorded outside the eval account, and inside it only work in a
work block. Capturing a new kind of data is a decision for the owner and an
ADR, never a side effect of another change. Raw records stay on the Mac.

## Leaves to others

- Setting capture up and checking that it is set up: the setup and surfaces
  seat. This seat says what must be true; that seat asks, installs and
  diagnoses.
- Everything computed from the records: labels, human actions, the
  timeline and exports are the attribution and export seat's, and the
  analysis layers are the analysis seat's.
- The runner, the command line's skeleton and the terminal module: the
  foundations seat.

## Read first

ADRs 0002, 0003, 0005, 0013, 0014, 0015, 0016, 0019, 0020, 0023 and 0028,
then the docs in `docs/capture/`.
