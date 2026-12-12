# Triage Labels

The skills speak in terms of five canonical triage roles. The owner decided
on 2026-12-07 (goodall-msy) what goodall's own triage labels are; this file
maps the five roles onto them. A label says who acts next on an issue.

| Label                          | Who acts next                                                                                                                   |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------- |
| `ready-for-agent`              | An agent builds it as written. The issue is fully specified.                                                                    |
| `needs-agent-triage`           | A seat's session works the issue out with subagents and relabels it with `factory.py triaged` (ADR 0037).               |
| `needs-human-hands`            | The owner runs through something an agent cannot do with the right fidelity.                                                    |
| `needs-human-input`            | The owner gives specific input that unblocks one unit of work: a decision, details, a design or copy review, a pull request.    |
| `needs-human-factory-judgment` | The owner gives judgment on the factory as a whole: routing calibration, new seats, rule changes. It is assigned to no seat.    |
| `wontfix`                      | Nobody. The owner's only, and the issue is closed.                                                                              |

| Role in mattpocock/skills | Label in our tracker                                                                  |
| ------------------------- | ------------------------------------------------------------------------------------- |
| `needs-triage`            | `needs-agent-triage`; an issue with no triage label at all is untriaged               |
| `needs-info`              | `needs-human-input`                                                                   |
| `ready-for-agent`         | `ready-for-agent`                                                                     |
| `ready-for-human`         | `needs-human-hands` when a person must do it by hand, else `needs-human-input`        |
| `wontfix`                 | `wontfix`                                                                             |

Retired on 2026-12-07: `ready-for-human`, `needs-triage`, `needs-info` and
`human-only`. When a skill mentions a role, use the label from the second
table, applied with `bd label add <id> <label>`. The factory's calibration
log still names the old labels in its older entries; it is never rewritten
(ADR 0028), so a reader maps an old label to its new one.

Who may apply what:

- **The router** (`tools/factory/factory_router.py`) applies `ready-for-agent`,
  `needs-agent-triage` and `needs-human-hands`. A `ready-for-agent` under its
  confidence threshold becomes `needs-agent-triage`.
- **`needs-human-input` comes from a seat**, which writes the question and the
  options in a comment, or from the factory when it parks an issue.
- **A choice that is not the owner's alone gets a default, not a question**
  (goodall-0oup, decided by the owner on 2026-12-10). When a seat triages an
  issue that needs a choice not on AGENTS.md's owner-only list, it writes the
  choice it recommends as `default` in its triage file and labels the issue
  `ready-for-agent`, not `needs-human-input`. The default is a comment on the
  issue ("Default taken for the owner") and is listed under "Defaults taken
  for you" in `python3 tools/factory.py waiting` and `watch` until the owner
  runs `python3 tools/factory.py defaults-seen <issue id>` (or `--all`). The
  coordinator records its own with `python3 tools/factory.py default <issue
  id> --by coordinator --text "..."`. **No default for what a person sees or
  feels directly:** words shown on a screen or in a notification, what stops
  or starts recording, and notifications themselves stay
  `needs-human-input`.
- **`needs-human-factory-judgment` and `wontfix` are the owner's**, or a seat's
  proposal for the owner.
- **Triage sits below building and reviews** in a seat's queue, and a seat's
  session works it with subagents (ADR 0037). Its outcome is logged and
  marked in calibration.

The two category roles map to Beads issue types, not labels: `bug` is type
`bug`, and `enhancement` is type `feature`.

One more label belongs to the factory (ADR 0035) and no skill uses it:
`parked`, on an issue that two agent sessions in a row failed to finish. A
parked issue also carries `needs-human-input` and has lost `ready-for-agent`,
and a comment on it says why. The owner removes `parked` after looking.

A fourth label, `on-hold`, puts a pull request on hold (goodall-mew). The
owner or a seat sets it with `python3 tools/factory.py hold <issue id>` and
lifts it with `unhold`; the router never applies it. It goes on the issue
linked to the pull request, or on any open issue that mentions the pull
request's address. While it is there the factory does not send the pull
request back for the owner's comments, does not ask for reviews of it, and
leaves it out of `waiting` and `watch`. Nothing is marked seen, so lifting
the hold sends back what came meanwhile. A seat that is sent back for a note
like "do not ask me to review this until I say so" sets the hold itself.

A third kind of label queues work for a seat: `seat:<key>`, for example
`seat:foundations`. The owner sets it, a seat filing work for another seat, or
a consulting session (ADR 0040), which also adds `filed-by-consulting` so the
issue shows who filed it.
It is separate from the triage labels above and from the assignee:

- **The label says whose queue the issue is in; the assignee says who is
  working on it now.** A queued issue has no assignee. The seat takes it with
  `bd update <id> -a <key> -s in_progress` (ADR 0032), and the label may stay.
- **A seat lists its queue** with
  `bd list --status open --label seat:<key>`. `python3 tools/seat.py wake`
  prints the same list under "Your queue", next to the issues in progress.
- **To hand queued work to another seat,** swap the label
  (`bd label remove <id> seat:<old>`, `bd label add <id> seat:<new>`) and say
  why in a comment on the issue.
- **A label naming a seat that does not exist is allowed on purpose.** The
  owner may queue work for a seat before its charter is written; the issue
  waits until `<key>` is a seat. A misspelled key sits in nobody's queue, so
  when an issue seems ignored, compare its label with the keys in
  `python3 tools/seat.py roster`.

Beads labels need no setup; a label exists as soon as an issue carries it.
These labels are separate from Beads' own statuses (`open`, `in_progress`,
`blocked`, `closed`), which keep their usual meaning. A `wontfix` issue is
labeled and then closed.
