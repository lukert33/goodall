# The foundations seat

This seat covers what every other seat stands on: the gateways and the
command line's skeleton inside goodall, and the repository's own tooling
and ways of working around it.

## Area

- **Epic**: Foundations (goodall-yjt).
- **Gateways**: `runner.py`, `fake_runner.py`, `terminal.py`.
- **The command line's skeleton**: `cli.py`, `entry_point.py`,
  `exit_codes.py`, `caller.py`.
- **Config**: `eval_config.py`, `local_settings.py`, `toml_writer.py`.
- **Ways of working**: `AGENTS.md`, `GLOSSARY.md` as a whole, `docs/adr/`
  as a whole, `docs/agents/`, and the seats themselves (`docs/seats/`, the
  commands and hooks that wake a seat and hand it off).
- **Repository tooling**: `.claude/`, `.github/`, `pyproject.toml`,
  `uv.lock`, `docs/DEPENDENCIES.md`.
- **Beads housekeeping**: the health of the issue database and its push,
  not the issues of other seats.

## Standing duties

- Keep the four quality gates passing and quick.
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

- Every feature of goodall. This seat changes a feature's code only to
  keep a gateway or a gate working, and says so in the pull request.
- The owner's strategy briefs, which only the owner edits.
- Another seat's charter: it may propose a change, like any seat, in a
  pull request the owner merges.

## Read first

ADRs 0001, 0007, 0011 and 0032, then AGENTS.md from top to bottom.
