# The `where_caught` layer: rules version 1

`where_caught` answers the first analytic question goodall was asked (ADR
0018): was each mistake **caught at review**, before the work left the
person's hands, or **caught downstream**, after it had effects? Goodall
detects no mistakes itself in version 1. Only a person marks a mistake, and
the person says where it was caught, at the moment or later at a
retrospective (ADR 0039, `GLOSSARY.md`). So this layer finds nothing new.
It puts what every marked mistake says into one database that sits beside
the timeline, so an analyst can count mistakes by where they were caught
and join each to the events it was made at.

It is **factual** (`docs/analysis/analysis-layers.md`): two analysts with
different theories of good oversight would both accept that the person said
what the mistake's file says. Where it was caught is the person's judgment;
that they made that judgment is a fact of the record. Every run deletes and
rebuilds it from the mistake files as they stand then.

```
goodall analyze where_caught
goodall analyze where_caught --json
```

The database is `analyses/where_caught/where_caught.sqlite3` in the log
directory.

## The rules

1. **Every marked mistake is one row of `mistakes`**, read from its file in
   the record repo's `mistakes/` folder (`docs/capture/record-schemas.md`,
   "Marked mistake"), as the file is on disk when the layer runs, including
   a change made by hand and not yet committed.
2. **`caught`, `made_by` and `impact` are copied as the person gave them**,
   `unknown` included. The layer never fills in an `unknown`.
3. **Each event the mistake was traced to is one row of
   `mistake_origins`**, by the event address the person gave (ADR 0026). An
   untraced mistake has none.
4. **A file that cannot be read as a mistake is counted and left out.** The
   layer still builds, so one broken file does not hide the others.
   `goodall mistake list` says what is wrong with it.
5. **No prose is copied.** The person's words and postmortem summary stay in
   their file (ADR 0019, ADR 0031).

## Tables

**`mistakes`**: one row for each marked mistake.

| column | |
|---|---|
| `id` | This database's own number for the row |
| `kept_in`, `path` | Where the mistake's file is: always `record_repo` and `mistakes/<mistake id>.md`. This is the mistake's lasting address; the file name is its id |
| `marked_at` | When it was marked, in UTC, as the timeline writes times |
| `made_by` | `agent`, `human`, `hybrid` or `unknown` |
| `caught` | `at_review`, `downstream` or `unknown` |
| `impact` | `quick_fix`, `costly_fix`, `project_damage`, `harm_beyond_the_project` or `unknown` |

**`mistake_origins`**: one row for each event a mistake was traced to.

| column | |
|---|---|
| `id` | This database's own number for the row |
| `mistake_id` | The row of `mistakes` it belongs to |
| `kept_in`, `path`, `position`, `content_block`, `kind` | The event's address, as the timeline gives it |

To read where caught beside what happened:

```
sqlite3 analyses/where_caught/where_caught.sqlite3
ATTACH 'timeline/timeline.sqlite3' AS timeline;
SELECT mistakes.caught, timeline.entries.actor, timeline.entries.kind
FROM mistake_origins
JOIN mistakes ON mistakes.id = mistake_origins.mistake_id
JOIN timeline.raw_records ON raw_records.kept_in = mistake_origins.kept_in
                          AND raw_records.path = mistake_origins.path
JOIN timeline.entries ON entries.raw_record_id = raw_records.id
                     AND entries.position IS mistake_origins.position
                     AND entries.content_block IS mistake_origins.content_block
                     AND entries.kind IS mistake_origins.kind;
```

## Counts

`--json` reports:

| count | |
|---|---|
| `marked_mistakes` | Mistakes read |
| `caught_at_review` | Of those, caught at review |
| `caught_downstream` | Caught downstream |
| `caught_not_said` | Where the person has not said (`unknown`) |
| `traced_mistakes` | Traced to at least one event |
| `unreadable_mistake_files` | Files in `mistakes/` that could not be read and were left out |

Without `--json`, the headline says the same in a sentence or two, and says
that goodall detects no mistakes itself.

## What it cannot know

- **A mistake nobody marked.** The counts are of marked mistakes, not of
  mistakes made. Few marked mistakes may mean few mistakes, or a person who
  marks few.
- **Whether the person is right.** Where it was caught is their judgment.
  They may change it later, and the next build follows the change; earlier
  versions are in git (`goodall mistake versions`), not here.
- **When it was caught.** `marked_at` is when it was marked, which may be
  long after it was caught.
- **Whether an origin points at a real event.** The address is the person's;
  the layer copies it without checking it against the timeline. The join
  above finds no entry for one that does not match.
