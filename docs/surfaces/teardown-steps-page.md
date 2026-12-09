# The teardown steps page

Opened by `goodall teardown --remove-setup --account-steps` (goodall-ayy.20),
after goodall has removed what it installed. It lists the steps of winding an
eval down that only the person can do, and for each one the person chooses
**I did this** or **Skip this**. Goodall writes what they chose into the
teardown record in the record repo (`account_steps`, see
[record-schemas.md](../capture/record-schemas.md)).

| Step | What it asks |
| --- | --- |
| Final export | Nothing to choose: the export is not built yet, and the page says so. Recorded as `not_built`. |
| Revoke secrets | Revoke the tokens and API keys the eval used, naming the variables in the env file. |
| Close paid accounts | Close or downgrade any paid account opened for the eval. |
| Delete the eval account | Delete the eval account, once its records are safe. |

How it works is ADR 0012 and ADR 0030: the terminal never asks, the page has
no server, and its Save button makes the browser save
`goodall-teardown-steps.toml` in `~/Downloads`, which the waiting command picks
up. The file holds only step names and choices, and is left where it was saved.
Goodall cannot check that a person did what they confirmed; the record says
only what they told it. When no choices arrive, teardown still succeeds, warns,
and leaves the steps as a printed list.

Hand checks the tests cannot make (no real browser is used): the radio buttons
read as "I did this" and "Skip this" within their step's group in VoiceOver,
Save with a step unchosen shows the problem and moves the focus to it, and the
download prompt appears once in Safari and Chrome.
