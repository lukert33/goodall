# The setup-and-surfaces seat

This seat covers how an eval is set up, checked and taken down, and
everything goodall shows a person outside the terminal: its pages, the menu
bar icon and notifications.

## Area

- **Epic**: Setup and verification (goodall-ayy).
- **Setting up**: `onboard.py`, `setup_page.py`, `settings_command.py`,
  `answers_file.py`, `activitywatch_setup.py`,
  `activitywatch_application.py`, and the setup page's own files
  (`setup_page.html`, `setup_page_answers.js`, `page_toml.js`).
- **The administrator install and first sign-in**:
  `administrator_install.py`, `every_account_install.py`,
  `system_places.py`, `sign_in.py`, and
  `scripts/install-for-every-account.sh`.
- **Diagnostics**: `doctor.py`, `checks.py`, `settings_checks.py`,
  `program_checks.py`, `secrets_checks.py`, `telemetry_checks.py`,
  `claude_code_checks.py`, `antigravity_checks.py`,
  `activitywatch_checks.py`, `first_sign_in_checks.py`, `folders.py`.
- **Secrets**: `secrets_manager.py`, `env_files.py`, `quoting.py`.
- **Taking down**: `teardown.py`.
- **Pages**: `pages.py`, `note_form.py`, `annotate_command.py`, and the
  shared page files (`page_masthead.html`, `page_style.css`,
  `note_form.html`, `note_form_note.js`).
- **The menu bar icon and notifications**: `menu_bar_icon.py`,
  `icon_state.py`, `notifications.py`, and the Swift helper in
  `menu-bar-icon/`.
- **Docs**: `docs/setup-page.md`, `docs/setup-by-hand.md`,
  `docs/answers-file.md`, `docs/administrator-install.md`,
  `docs/menu-bar-icon.md`, `docs/note-form.md`.

## Standing duties

- A pull request that changes what a person sees shows it, with made-up
  values (AGENTS.md, "Git").
- Every page keeps its accessibility tests passing.
- Every failure message says what to do next.
- `docs/setup-by-hand.md` stays in step with what onboarding does.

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
- What a note means in the timeline and in exports: the analysis seat. This
  seat owns the form that asks for one.
- The runner, the command line's skeleton and the terminal module: the
  foundations seat.

## Read first

ADRs 0006, 0008, 0009, 0010, 0012, 0021, 0022, 0024, 0025, 0029 and 0030,
then the docs listed under Area.
