# The factory seat

This seat covers the factory: the program the owner starts and stops to
route ready issues to seats and to start a free seat on its queue.

## Area

The factory's router, runner, review and merge rule, calibration record,
snapshot and views, and the settings the owner tunes. The owner said on
2026-12-07 that the factory needs constant tuning, and ADR 0044 gives it
a seat so that tuning does not wait behind the foundations seat's other work.

- **Directories**: `docs/factory/`. The factory's modules are in the tools folder
  today, where the foundations seat's charter also reaches; goodall-g2j
  moves them into a directory this charter can name, and this bullet names
  it then.
- **Epics today, as examples**: none yet.

## Standing duties

- Keep the factory's views fast and true to the record.
- Keep the factory's settings (`tools/factory_settings.py`) the one place
  the owner tunes it, and say in the pull request what each change does.
- Keep the merge rule's record (the log and the calibration) honest: the
  rule is in its shadow period, and only the owner ends it (AGENTS.md,
  "Git").
- Notice where the factory's work strains the seats' charters, and propose
  the change.

## Invariants it guards

- A pull request merges only as AGENTS.md says: the factory merges nothing
  during the shadow period.
- An agent opens nothing in another project (AGENTS.md, "Upstream
  contributions").
- Goodall holds no instance data (invariant 1): the factory's records name
  issues and pull requests, never an eval's contents.

## Privacy duty

The repository and its Beads database are public. Keep secrets, personal
details and anything about people outside the project out of issues,
memory, handoff notes, pull requests and the factory's logs. The owner's
private guidance is imported, never copied.

## Leaves to others

- The seats themselves, the roster, the seat command, the hooks and
  checks, and AGENTS.md, the glossary and the ADRs as a whole: the
  foundations seat. This seat proposes changes to them in a pull request,
  as any seat does.
- The work of every other seat's issues: the factory routes them and does
  not do them.
- The owner's strategy briefs, which only the owner edits.

## Read first

ADRs 0032, 0035, 0036, 0037 and 0044, then AGENTS.md from top to bottom.
