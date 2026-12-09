# The setup-and-surfaces seat

This seat covers how an eval is set up, checked and taken down, and
everything goodall shows a person outside the terminal: its pages, the menu
bar icon and notifications.

## Area

Onboarding and the setup page; the answers file; the administrator install
and first sign-in setup; `goodall doctor` and every diagnostic check; the
secrets manager and the env files; teardown; goodall's own pages, the note
form among them; the menu bar icon; notifications.

- **Directories**: `src/goodall/setup/`, `src/goodall/surfaces/`,
  `tests/setup/`, `tests/surfaces/`, `docs/setup/`, `docs/surfaces/`,
  `menu-bar-icon/`, `scripts/`.
- **Epics today, as examples**: Setup and verification (goodall-ayy).

## Standing duties

- The words goodall's own commands print in the Terminal are this seat's
  for the commands it owns, and follow `storytelling-context.md` in the
  strategy briefs. When this seat changes a message it checks the words
  against that brief and `GLOSSARY.md`.
- A pull request that changes what a person sees shows it, with made-up
  values (AGENTS.md, "Git").
- Every page keeps its accessibility tests passing.
- Every failure message says what to do next.
- `docs/setup/setup-by-hand.md` stays in step with what onboarding does.

## Invariants it guards

- Diagnostics are read-only (invariant 5).
- Secrets stay in the secrets manager (invariant 4).
- The terminal never asks a question, and the menu bar icon holds no logic
  of its own (invariant 9, ADRs 0024 and 0030).

## Privacy duty

A page, a notification or the menu shows a person only what belongs to
their own account. Text a person wrote in a settings or env file is shown
back only when it cannot be a secret. Screenshots in pull requests are as
public as the repository.

## Leaves to others

- What is recorded and how: the capture seat. A check here may read what
  capture wrote; it does not change how it is written.
- What a note means in the timeline and in exports: the attribution and
  export seat. This seat owns the form that asks for one.
- The runner, the command line's skeleton and the terminal module: the
  foundations seat.

## Read first

ADRs 0006, 0008, 0009, 0010, 0012, 0021, 0022, 0024, 0025, 0029 and 0030,
then the docs in `docs/setup/` and `docs/surfaces/`.
