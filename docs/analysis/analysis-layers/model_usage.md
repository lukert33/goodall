# The `model_usage` layer: rules version 1

`model_usage` counts the tokens of every model response the copied
transcripts and rollouts hold, and puts each response in the work block it
was written in. Beside them it keeps the cost Claude Code itself listed for
its API requests, from the telemetry captured for each work block. It is
the first part of the cost-of-labor work (ADR 0018, goodall-acp.8): what the
agents used, measured, before any estimate of what the work was worth.

It is **factual** (`docs/analysis/analysis-layers.md`): two analysts with
different theories of good oversight would both accept that a response used
so many tokens, and that Claude Code listed so much for it. Every run
deletes and rebuilds it.

```
goodall analyze model_usage
goodall analyze model_usage --json
```

The database is `analyses/model_usage/model_usage.sqlite3` in the log
directory.

## The rules

1. **A response is read from the files the timeline read.** Claude family
   transcripts and Codex rollouts copied into the log directory, chosen as
   the timeline chooses them (`docs/attribution/timeline.md`): one copy of
   each Codex rollout, and no compressed rollout this Python cannot read.
2. **A Claude response is an `assistant` line with a `message.usage`.**
   Claude Code writes a response as one line per content block, and repeats
   the whole response's `usage` on each, so a response is counted once, by
   its `message.id`. A line whose model is `<synthetic>` was written by
   Claude Code itself, and is no response.
3. **A Codex response is a `token_usage_record`,** counted once by its
   `response_id`. Its model is the record's own `model` when it names one
   (none of the rollouts seen so far does),
   and otherwise the one the latest `turn_context` before it names.
4. **A response in two files is counted once, at its earliest line.** A
   forked or resumed Claude session starts with the lines of the session it
   came from, and a Codex subagent's rollout can replay its parent's. The
   earliest line wins, then the first path, then the first line number.
   `repeated_response_lines` counts every line passed over, whether it
   repeats a response in the same file (rule 2) or in another.
5. **Tokens are put on one footing**: input not read from the cache
   (`uncached_input_tokens`), read from the cache (`cache_read_tokens`),
   written to the cache (`cache_write_tokens`), and `output_tokens`.
   Claude's `input_tokens` already leaves the cache out. Codex's includes
   `cached_input_tokens`, which is taken away from it. Codex counts its
   reasoning inside `output_tokens`.
6. **A response is in the work block that holds the moment it was
   written**, both ends and the whole of the last second counting, as
   `goodall timeline` decides. A response in no work block is kept, with
   no work block: in a person's own account, work happens outside one.
7. **The listed cost is read from `telemetry/<work block id>/logs.jsonl`,**
   from Claude Code's `claude_code.api_request` events, counted once per
   `request_id` because a telemetry request sent again is stored again
   (ADR 0013), and a line identical to one already read is passed over, for
   a retry whose events carry no `request_id`. The cost is kept in
   millionths of a dollar: Claude Code's own `cost_usd_micros` when it is a
   whole number, otherwise `cost_usd` read as a decimal and rounded to the
   nearest millionth.
8. **A record that cannot be read is counted and left out,** and so is a
   number too large for the database's 64-bit integers. The layer still
   builds.
9. **Models are named from the timeline's list,** or `other_model`
   (`docs/attribution/timeline.md`, the `model` column).

## What it cannot know

- **The listed cost is a list price, not a bill.** Claude Code gives the
  same `cost_usd` whether the person pays per token or by subscription
  (spike goodall-fs9.2, 2026-11-16). What a subscriber paid is not in the
  record.
- **The listed cost undercounts.** Some requests, such as a small model's
  permission check, send no `api_request` event, and so have no listed
  cost.
- **Codex lists no cost,** so its responses have tokens and nothing else.
- **No telemetry, no listed cost.** A work block whose telemetry is
  `missing` (`docs/capture/record-schemas.md`) has no row in
  `listed_costs`; the headline says when none has one.
- **Whether Codex counts `cache_write_input_tokens` inside `input_tokens`
  is not confirmed.** Every rollout seen held 0. If it does, a Codex
  response's `uncached_input_tokens` is too high by that number.
- **Tokens and cost are placed in a work block in different ways.** A
  response goes by when its line was written (rule 6), a listed cost by
  the telemetry folder it arrived in (rule 7), so a request at a work
  block's edge can fall in one work block in `model_responses` and the
  next in `listed_costs`.
- Antigravity's conversations are not read: the timeline holds them only in
  a preview.

## Tables

**`model_responses`**: one row for each model response.

| column | |
|---|---|
| `id` | This database's own number for the row |
| `kept_in`, `path`, `position` | The first line that holds the response: always `log_directory`, the file's path, and its line number as the timeline counts them |
| `content_block`, `kind` | Always empty: the address is of a whole line. A Claude line holds one or more timeline entries; a Codex `token_usage_record` line holds none, so a join to the timeline on path and position finds nothing for it |
| `responded_at` | When the line says it was written, in UTC, as the timeline writes times |
| `source` | `claude` or `codex` |
| `model` | The model, from the timeline's list, or `other_model`; empty when the record names none |
| `uncached_input_tokens`, `cache_read_tokens`, `cache_write_tokens`, `output_tokens` | Its tokens, by rule 5 |
| `work_block_kept_in`, `work_block_path` | The work block it was written in, by the address of its record (`record_repo`, `work-blocks/<id>.json`); empty when in none |

**`listed_costs`**: one row for each work block and model Claude Code
listed a cost for.

| column | |
|---|---|
| `id` | This database's own number for the row |
| `work_block_kept_in`, `work_block_path` | The work block, as above |
| `model` | As above |
| `api_requests` | How many distinct API requests |
| `listed_cost_usd_micros` | Their listed cost, in millionths of a US dollar |

Tokens per work block and model:

```
sqlite3 analyses/model_usage/model_usage.sqlite3
SELECT work_block_path, source, model, COUNT(*) AS responses,
       SUM(uncached_input_tokens), SUM(cache_read_tokens),
       SUM(cache_write_tokens), SUM(output_tokens)
FROM model_responses
GROUP BY work_block_path, source, model;
```

## Counts

`goodall analyze model_usage --json` gives these under `counts`:
`model_responses`, `model_responses_in_work_blocks`,
`model_responses_outside_work_blocks`, the four token sums,
`repeated_response_lines`, `usage_records_not_read`, `transcripts_not_read`,
`work_blocks`, `work_blocks_with_telemetry`,
`work_blocks_with_listed_cost`, `api_requests`, `listed_cost_usd_micros`,
`telemetry_lines_not_read` and `telemetry_files_not_read`.

## Leaving the Mac

Nothing of this layer's values leaves the Mac. A Scout export carries every
factual layer's versions and how many of its rows point into each
transcript (`docs/export/scout-export.md`, "Analysis layers"), so it says
how many model responses each transcript held, and no tokens or cost.

## Not in this version

What the work would have cost a person to do, the hours it took, an hourly
rate, subscriptions and other currencies are later parts of goodall-acp.8,
each waiting on the owner's decisions written there.
