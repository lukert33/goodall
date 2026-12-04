# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those
roles to the label strings used in this repo's issue tracker, Beads. Here they
are identical.

| Label in mattpocock/skills | Label in our tracker | Meaning                                  |
| -------------------------- | -------------------- | ---------------------------------------- |
| `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`               | `needs-info`         | Waiting on reporter for more information |
| `ready-for-agent`          | `ready-for-agent`    | Fully specified, ready for an AFK agent  |
| `ready-for-human`          | `ready-for-human`    | Requires human implementation            |
| `wontfix`                  | `wontfix`            | Will not be actioned                     |

When a skill mentions a role (for example "apply the AFK-ready triage label"),
use the corresponding label string from this table, applied with
`bd label add <id> <label>`.

The two category roles map to Beads issue types, not labels: `bug` is type
`bug`, and `enhancement` is type `feature`.

One more label belongs to the factory (ADR 0035) and no skill uses it:
`parked`, on an issue that two agent sessions in a row failed to finish. A
parked issue also carries `ready-for-human` and has lost `ready-for-agent`,
and a comment on it says why. The owner removes `parked` after looking.

A third kind of label queues work for a seat: `seat:<key>`, for example
`seat:foundations`. The owner sets it, or a seat filing work for another seat.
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
