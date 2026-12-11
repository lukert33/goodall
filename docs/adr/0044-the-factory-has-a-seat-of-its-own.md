# The factory has a seat of its own

On 2026-12-10 the owner decided that the factory gets a seat, with the key `factory`. The factory is 27 of the 31 modules in `tools/`, and the foundations charter owned `tools/`, so every change to the factory waited behind the skeleton, the hooks, the dependencies and the rest of the repository's tooling. The owner expects the factory to need constant tuning, and a session that came to tune it and found foundations held was the signal ADR 0032 said an optional seat would hide: work that fits no charter well. This is an exception to ADR 0032's rejection of optional seats, made because a charter was missing, not because a seat is optional. We considered leaving the factory with foundations and relying on consulting sessions (ADR 0040) so that nobody collides; that spares the owner a seat but leaves the queue problem, since a consulting session cannot change the factory.

## Consequences

- Foundations keeps `core/`, `command_line/`, AGENTS.md, the glossary and ADRs as a whole, the charters and the seat command, the hooks and checks, the gates, dependencies and Beads health. Its charter says the factory is left to the new seat.
- A charter names directories, never single files (ADR 0032), and the factory's modules sit among foundations' in `tools/`. The factory charter therefore claims `docs/factory/` now, and goodall-g2j moves the modules into a directory of their own, which the charter then names.
- The seat is added wherever seats are listed: the seat command, the factory's model table and the tests that name every seat.
- Changes to the factory's settings and merge rule still wait for the owner (AGENTS.md, "Git"); the seat changes who tunes them, not who approves.
