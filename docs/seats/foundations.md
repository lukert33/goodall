# The foundations seat

This seat covers what every other seat stands on: the gateways and the
command line's skeleton inside goodall, and the repository's own tooling
and ways of working around it.

## Area

Inside goodall: the runner and its fake, the terminal module, the command
line's skeleton and exit codes, and the reading of eval config and local
settings. Around it: AGENTS.md, the glossary and the ADRs as a whole, the
seats themselves, the hooks and checks that guard the repository,
dependencies, and the health of the Beads database (not the issues of
other seats). The factory, whose modules are in `tools/factory/`, belongs to
the factory seat (ADR 0044); this seat keeps `tools/factory.py`, the front
door that runs it.

- **Directories**: `src/goodall/core/`, `src/goodall/command_line/`,
  `tests/core/`, `tests/command_line/`, `tests/repository/`, `.beads/`,
  `.claude/`, `.github/`, `tools/`, `docs/adr/`, `docs/agents/`,
  `docs/seats/`.
- **Epics today, as examples**: Foundations (goodall-yjt).

## Standing duties

- Keep the four quality gates passing and quick.
- Keep the terminal module, which prints every message, and keep the words
  across seats consistent: a term that several seats' messages share is
  defined once in `GLOSSARY.md`. The words of a message belong to the seat
  whose command prints it; this seat sweeps them only for the foundations
  commands (`goodall hook`'s skeleton, exit codes, config errors).
- Prepare each dependency request with the facts AGENTS.md asks for,
  checked the same day.
- Notice where the code's shape strains the division into seats, and
  propose either the refactor or the change of charter.
- Keep the glossary and the ADRs consistent with each other. Each seat
  writes the terms and decisions of its own area; this seat looks after the
  whole.
- When work fits no charter, say so: that is a charter to amend.

## Invariants it guards

- One gateway each: one runner, one terminal module, no network calls of
  goodall's own (invariant 9, ADR 0011).
- Goodall holds no instance data (invariant 1).
- The list of invariants itself: a change that breaks one needs a new
  decision first.

## Privacy duty

The repository and its Beads database are public. Keep secrets, personal
details and anything about people outside the project out of issues,
memory, handoff notes and pull requests. The owner's private guidance is
imported, never copied.

## Leaves to others

- The factory: the factory seat. This seat keeps the factory's modules
  importable and its gates passing, and says so in the pull request.
- Every feature of goodall. This seat changes a feature's code only to
  keep a gateway or a gate working, and says so in the pull request.
- The owner's strategy briefs, which only the owner edits.
- Another seat's charter: it may propose a change, like any seat, in a
  pull request the owner merges.

## Read first

ADRs 0001, 0007, 0011, 0032 and 0033, then AGENTS.md from top to bottom.
