# Browsing what was recorded: `goodall logs`

`goodall logs` shows what this eval has recorded on this Mac: its work
blocks, and the raw records in the log directory that belong to each. It
reads and changes nothing. It runs no program, makes no network call, and
writes no file, so it works on a log directory this account cannot write
to, such as a drive mounted read-only. The code is
`src/goodall/capture/logs_command.py`.

## The three forms

| Command | What it shows | `--json` |
| --- | --- | --- |
| `goodall logs` | Every work block, newest first: its contributor, the workstream it counts towards (with any work block fix applied, ADR 0014), when it started and ended, how many agent sessions of each app family were copied for it, its telemetry lines and whether its receipt log agrees, and how many notes and marked mistakes name it. | Yes |
| `goodall logs <work block id>` | One work block: its record, its fixes, notes and mistakes, and the path of each of its raw records in the log directory, with its line count and whether goodall could read it. Never what is in a file. | Yes |
| `goodall logs --raw <path>` | One file in the log directory, byte for byte, and nothing else. The path is relative to the log directory, as the form above lists it, or a full path. | No |

Each work block has a state:

| State | Meaning |
| --- | --- |
| `active` | Recording now. |
| `overdue` | Nobody stopped it and it has been idle past the idle limit. `goodall status` closes it at its last heartbeat (`docs/capture/work-block-endings.md`); `goodall logs` leaves it as it is. |
| `past_time_limit` | It has reached its time limit's deadline. `goodall status` ends it at the deadline (`docs/capture/work-block-endings.md`, "The time limit"); `goodall logs` leaves it as it is. |
| `waiting` | It has ended, and its record is still in the log directory. `goodall status` writes it into the record repo. |
| `ended` | Its record is in the record repo. |
| `deleted` | What it captured was deleted with `goodall delete`. Only its id, who asked and when are left. |

A raw record file is `readable`, `unparseable` (a `.jsonl` file with a line
that is not JSON, or a `.json` file that is not JSON), or `unreadable`
(goodall could not open or read it, or it is not a plain file, such as a
symbolic link or a named pipe). Its line count counts the last line
even without a line break; for a file that is not text, such as a database,
it says little.

Which agent sessions belong to a work block is decided as `goodall delete`
decides it: a copied agent session whose records include one timed inside
the work block, or one the work block's record names. Copies are made when
a work block ends, so a work block still running usually has none yet.

## Exit codes

- `0`: shown. Anything goodall could not read, such as a record file edited
  by hand, a folder this account cannot read, or a log directory that is not
  connected, is a warning with a next step, and the rest is still shown.
  Telemetry that is not a plain file inside the log directory is not
  counted, with a warning. `--raw` into a reader that stops early
  (`goodall logs --raw FILE | head`) also exits 0, quietly.
- `1`: goodall could not find this account's eval, the id names no work
  block, or the `--raw` file could not be read.
- `2`: the id is not shaped like a work block id, or `--raw` was used
  wrongly: a path outside the log directory (through `..` or a symbolic
  link alike), a path that names no file (nothing there, a part of it that
  is a file, or a name too long), or `--raw` with an id or `--json`.

A malformed id and every `--raw` path are never repeated back, in case
something private was pasted.

## The `--json` shapes

Both documents always have every key below; on a failure, `eval`,
`record_repo`, `log_directory` and `work_block` are null and the lists empty.
Times are UTC, as in records.

`goodall logs --json`:

```json
{
  "eval": {"name": "goodall-pilot"},
  "record_repo": "/Users/ada/records",
  "log_directory": "/Users/ada/logs",
  "work_blocks": [
    {
      "id": "20261116T093000Z-ada-lovelace-7f3a9c2e",
      "state": "ended",
      "contributor_id": "ada-lovelace",
      "workstream": "writing",
      "recorded_workstream": "research",
      "started_at": "2026-11-16T09:30:00Z",
      "ended_at": "2026-11-16T10:30:00Z",
      "end_state": "clean",
      "last_heartbeat_at": null,
      "deleted_at": null,
      "agent_session_copies": {"claude": 1, "antigravity": 0, "codex": 0},
      "telemetry": {"line_count": 1, "receipt_count": 1, "receipts_agree": true},
      "note_count": 1,
      "mistake_count": 1
    }
  ],
  "warnings": [],
  "failures": []
}
```

`workstream` is the effective workstream and `recorded_workstream` the one
in the record. `last_heartbeat_at` is set only while a work block is
running, and `deleted_at` only for a deleted one, whose times, workstreams
and `end_state` are null. `receipts_agree` is null when there is no receipt
log, as for telemetry an OpenTelemetry Collector wrote.

`goodall logs <work block id> --json` has `eval`, `record_repo`,
`log_directory`, `warnings` and `failures` as above, and:

- `work_block`: the entry above, with `record_path`, `record_kept_in`, `account_mode`,
  `continues_work_block_id`, `telemetry_state` (the record's own
  `telemetry`), `claude_session_ids`, `antigravity_conversation_ids`,
  `codex_thread_ids` and `machine` added.
  `record_path` is relative to the folder `record_kept_in` names:
  `record_repo`, or `log_directory` for a record still waiting there. Both
  are null for a work block still running, whose record is its marker.
- `work_block_fixes`: each with `id`, `written_at`, `workstream` and `path`.
- `notes`: each with `id`, `occurred_at`, `written_at` and `path`.
- `mistakes`: each with `id`, `marked_at`, `impact`, `made_by`, `caught` and
  `path`.

  The `path` of each fix, note and mistake is relative to the record repo,
  so a document names no account's folders and can be shared as it is.
- `raw_records`: each with `path` (relative to the log directory), `kind`
  (`agent_session_copy` or `telemetry`), `line_count` (null when unreadable)
  and `state`.

## Not in this version

- ActivityWatch's copies. Each copy taken since 2026-12-15 is of one work
  block (goodall-g2g), so it could be listed; one an older goodall took in
  dedicated account mode covers a stretch between two copies whatever work
  blocks fell in it, so belongs to no one work block.
- Goodall's own bookkeeping in the log directory (heartbeats, receiver
  records), which is not a raw record. `--raw` prints any file in the log
  directory, these included.
