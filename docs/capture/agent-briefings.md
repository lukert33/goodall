# Agent briefings

An agent briefing is a file goodall writes where you choose, for you to give
your agents (GLOSSARY.md, "Agent briefing"). Today it holds your marked
mistakes. Goodall records each briefing it writes, with its exact text, in
the record repo, because giving it to an agent steers the work that follows,
and a mistake may be changed after it was quoted (ADR 0039).

A briefing is not an export. It is written on this Mac, for you, and goodall
prepares nothing for anyone else.

The code is `src/goodall/capture/briefing_command.py`; the record's shape is
in [record-schemas.md](record-schemas.md#agent-briefing-markdown).

## Writing one

```
goodall briefing write --to ~/Documents/agent-briefing.md
goodall briefing write --to briefing.md --work-block 20261116T090000Z-ada-lovelace-0a1b2c3d
goodall briefing write --to ~/Documents/agent-briefing.md --replace --json
```

- `--to <file>` (required): where to write it. A relative path is taken
  from the folder you run the command in.
- `--work-block <work block id>`: quote only the mistakes marked in this
  work block. Give it once for each work block. Leave it out to quote every
  marked mistake in the record repo, including any marked outside a work
  block.
- `--replace`: write over the file if one is already there.
- `--json`: print one JSON document (below) instead of text.

Run it yourself, in the Terminal app. Like marking a mistake, it refuses to
run from inside Claude Code (`CLAUDECODE=1`), before reading anything.

## What the file holds

A heading, a sentence saying when goodall wrote the file, how many mistakes
it quotes and which record holds its copy, and then, for each mistake, oldest
first:

- its id, when it was marked and by whom, and its work block;
- its impact, as you judged it (`unknown` until you say);
- its prose, word for word;
- its postmortem summary, word for word, under `### Postmortem summary`,
  when it has one.

Each mistake is quoted as its last commit in the record repo saved it. A
change made to a mistake's file by hand and not yet committed is not
quoted; `goodall mistake change` commits it. No model writes or rewrites
any of the file.

## What goodall records

`agent-briefings/<id>.md` in the record repo, committed as
`Add agent briefing <id>`. Its header says when the briefing was written,
the file it went to, the work blocks it quotes from, and one
`[[quoted_mistake]]` table per mistake with the commit it was quoted at.
Its body is the file's text, byte for byte. When a mistake changes later,
the record still holds the words the briefing gave; write a new briefing to
give the new ones.

## What it refuses

Every refusal writes nothing and records nothing, and says what to do next.

| What | Exit code | `kind` |
| --- | --- | --- |
| Run from inside Claude Code | 1 | `must_be_run_by_a_person` |
| A `--work-block` that is not a work block id | 2 | `work_block_id_unreadable` |
| A destination inside the record repo, including through a link | 2 | `agent_briefing_destination_in_record_repo` |
| A destination whose folder is not there | 1 | `agent_briefing_folder_missing` |
| A destination that is a folder, even with `--replace` | 1 | `agent_briefing_destination_is_a_folder` |
| A file already at the destination, without `--replace` | 1 | `agent_briefing_destination_exists` |
| No marked mistake in the record repo | 1 | `agent_briefing_nothing_to_brief` |
| A chosen work block with no marked mistake | 1 | `agent_briefing_work_block_without_mistakes` |
| A mistake whose last saved version cannot be read | 1 | `agent_briefing_mistake_unreadable` |
| A mistake whose saved words look like they hold a secret | 1 | `agent_briefing_holds_a_secret` |
| The file could not be written | 1 | `agent_briefing_not_written` |
| Git would not commit the record | 1 | `agent_briefing_not_recorded` |

With no marked mistake there is nothing to brief, so goodall writes nothing
and says how to mark one: a briefing of no mistakes would tell an agent
nothing, and its record would only be noise. A chosen work block with no
marked mistake is refused by name, so you never believe a work block's
mistakes were given when it had none.

The whole text passes the secrets check every record passes. The words of
a mistake are checked when it is marked or changed, so a secret reaches a
briefing only in a mistake committed by hand; goodall names that mistake
and never repeats the secret.

## Never a file without a record, nor a record without a file

Goodall puts the file in place first, then commits its record. If git
refuses the commit, as a hook or commit signing can, goodall takes the file
away again, and with `--replace` puts back the file that was there, so
running the same command again is the retry. The file goes first because
taking it away can always be done, and a commit, once made, is never
undone: goodall never rewrites git history.

With `--replace`, the new text is written to a hidden temporary file beside
the destination, the old file is renamed aside, and the new one renamed into
its place; the old file is deleted only once the record is committed.
Without `--replace`, the file is created only if nothing is there, in one
step, so a file that appears meanwhile is never written over.

## `--json`

The keys are always the same. On success:

```json
{
  "ok": true,
  "agent_briefing": {
    "id": "20261120T163000Z-ada-lovelace-6b7c8d9e",
    "written_at": "2026-11-20T16:30:00Z",
    "written_to": "/Users/ada/Documents/agent-briefing.md",
    "record_path": "/Users/ada/evals/goodall-pilot-records/agent-briefings/20261120T163000Z-ada-lovelace-6b7c8d9e.md",
    "work_block_ids": ["20261116T090000Z-ada-lovelace-0a1b2c3d"],
    "quoted_mistakes": [
      {
        "mistake_id": "20261116T114205Z-ada-lovelace-2d3e4f5a",
        "version": "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
      }
    ]
  },
  "failures": []
}
```

On failure, `ok` is `false`, `agent_briefing` is `null`, and `failures`
holds each failure with `kind`, `what_happened`, `why`, `what_to_do_next`
and, when there are some, `commands_to_try`, as every goodall command's
`--json` does.
