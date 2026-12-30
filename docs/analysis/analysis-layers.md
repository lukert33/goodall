# Analysis layers

An analysis layer is one style of analysis run over an eval's record, named
after that style, such as `document_fidelity` (`GLOSSARY.md`, ADR 0026). It
keeps its conclusions in a SQLite database of its own, points at events by
their event address, and never changes what it reads: the raw records, the
record repo, the timeline and other layers' databases stay as they are.

The first layer built is `document_fidelity`
(`docs/analysis/analysis-layers/document_fidelity.md`). `where_caught`
(`docs/analysis/analysis-layers/where_caught.md`) puts where each marked
mistake was caught, as the person said, beside the timeline. `model_usage`
(`docs/analysis/analysis-layers/model_usage.md`) counts the tokens of every
model response, by work block, beside Claude Code's own listed cost. The first judgmental
one is `work_block_summary`, the model-written part of a work block summary
(`docs/analysis/analysis-layers/work_block_summary.md`): it is about one work
block, is asked for with `goodall analyze work_block_summary --work-block
<id>`, and is the one layer not on the list of layers, so most of what
follows about running and adding a layer is not true of it. This page says
how `goodall analyze` runs a layer, and how to add one.

## Running one

```
goodall analyze <layer>
goodall analyze <layer> --json
```

`goodall analyze` builds the timeline first if it is not current, by the same
test `goodall timeline` uses (`docs/attribution/timeline.md`, "When it is built"). It then
runs the layer and says where its database is.

| Exit code | When |
|---|---|
| 0 | The layer was built. |
| 1 | It was not: a lower layer's rules version is not the one this layer was written against, a lower layer has not been built or was built by older rules, the timeline could not be built, or the layer's own build failed. The message says what to do next. |
| 2 | The name given is not a layer goodall has. The message lists the ones it has. `--work-block` given to any layer but `work_block_summary` is exit code 2 too. |

`--json` prints one document with the keys `layer`, `kind`, `rules_version`,
`output` (the database's path), `built_at`, `counts` (whatever counts the layer
reports), `warnings` and `failures`. When nothing was built, `layer`, `kind`,
`rules_version`, `output` and `built_at` are `null` and `counts` is empty.

Without `--json`, a layer that has a headline shows it after its counts: a
few sentences built from the counts each time, and never stored. The JSON
document holds the counts alone.

## Factual and judgmental

Each layer is one of two kinds, decided by one test: would two analysts with
different theories of good oversight both accept its values as true of the
record?

- **Factual**: yes. Its database is regenerable, so every run deletes and
  rebuilds it.
- **Judgmental**: no, or its values come from a model. A run cannot be rebuilt
  byte for byte, so every run is kept, and running it again adds a run. A
  published judgmental layer names its theory and its author (ADR 0027).

## Where the output goes

Everything a layer writes is under `analyses/<layer>/` in the log directory,
readable only by the eval's macOS user account.

```
analyses/
  entry_kinds/                        a factual layer
    entry_kinds.sqlite3
  prompt_judgments/                   a judgmental layer: one folder per run
    20261116T103500.000000Z/
      prompt_judgments.sqlite3
    20261116T104000.000000Z/
      prompt_judgments.sqlite3
```

A run folder is named for the moment the run began, in UTC with no colons, so
sorting the names sorts the runs. When another layer reads a judgmental layer,
it reads the latest run.

Both kinds are built somewhere temporary first and moved into place only when
the build has finished. So a factual build that fails leaves the last good
database, and a judgmental run that fails leaves nothing behind.

## What every layer's database holds

A `metadata` table of `id`, `key` and `value`, written by goodall before the
layer's own build runs:

| key | value |
|---|---|
| `layer` | The layer's name |
| `kind` | `factual` or `judgmental` |
| `rules_version` | The layer's rules version |
| `built_at` | When the run began, in UTC |
| `goodall_version` | The goodall that built it |
| `timeline_schema_version` | The timeline's `schema_version` |
| `timeline_rules_version`, `actor_label_rules_version`, `human_action_rules_version`, `activitywatch_rules_version` | Copied from the timeline the layer read |
| `<lower layer>_rules_version` | One for each layer this one reads |
| `<lower layer>_run` | For a judgmental lower layer, the name of the run read |

`goodall export scout` reads these for its stamp (ADR 0017), from the file
on disk, since the export may not import the analysis code (ADR 0033). So
this table's keys are a contract the export reads: renaming or removing one
changes what an export says it was built from. The export also counts the
rows of every table holding the five event-address columns, by the
transcript they point into (`docs/export/scout-export.md`, "Analysis
layers"), so those column names are part of the same contract. The export
carries a layer only when its name and its tables' names are plain
lower-case names and its version keys hold plain versions and times, and
leaves the rest out, so a layer that wants to be exported keeps to that.

The layer adds its own tables. They follow the timeline's column rule (ADR
0019): numbers, values from fixed lists and event addresses, and nothing a
person or a website wrote. Name them by the conventions in `AGENTS.md`.

## Reading a layer beside the timeline

Attach each database under one fixed schema name: the timeline as `timeline`,
and each layer under its own name. A query then reads `timeline.entries`
beside `entry_kinds.kind_counts`. From the log directory:

```
sqlite3 analyses/prompt_judgments/20261116T104000.000000Z/prompt_judgments.sqlite3
ATTACH 'timeline/timeline.sqlite3' AS timeline;
ATTACH 'analyses/entry_kinds/entry_kinds.sqlite3' AS entry_kinds;
```

A layer's row points at a timeline entry by its event address, never by the
timeline's `id`, which every rebuild renumbers.

## Adding a layer

1. **Choose its name and kind.** The name says the style of analysis, not where
   the data comes from. It must be a Python identifier, because it is also the
   package's name and the schema name the database is attached under, and it
   may not be `main`, `temp` or `timeline`. Apply the test above for the kind.

2. **Write its package**, `src/goodall/analysis/analysis_layers/<name>/__init__.py`,
   with a build function:

   ```python
   from goodall.analysis.analysis_layers.layer import LayerInputs, open_database

   RULES_VERSION = "1"


   def build(inputs: LayerInputs) -> dict[str, int]:
       """What the layer finds, and why each rule is the way it is."""
       connection = open_database(inputs)
       try:
           with connection:
               connection.execute("CREATE TABLE ...")
               connection.execute("INSERT INTO ... SELECT ... FROM timeline.entries ...")
       finally:
           connection.close()
       return {"rows": ...}
   ```

   `inputs` holds the timeline's path, each lower layer's database path by
   name, the log directory (for reading raw records, never for writing), the
   record repo (for reading what a person wrote there, such as marked
   mistakes, never for writing) and `output_file`, the layer's database. `open_database` opens `output_file`
   with the timeline and every lower layer attached read-only, so a write to
   what the layer reads fails. The function returns counts worth reporting,
   or an empty dictionary. Anything it raises is reported by the kind of
   error alone, so that no raw record is quoted.

3. **List it** in `src/goodall/analysis/analysis_layers/__init__.py`:

   ```python
   from goodall.analysis.analysis_layers import document_fidelity
   from goodall.analysis.analysis_layers.layer import FACTUAL, AnalysisLayer, Dependency

   LAYERS: tuple[AnalysisLayer, ...] = (
       AnalysisLayer(
           name="document_fidelity",
           kind=FACTUAL,
           rules_version=document_fidelity.RULES_VERSION,
           dependencies=(),
           build=document_fidelity.build,
       ),
   )
   ```

   A layer that wants a headline also gives `headline=`, a function that
   turns the counts its build returned into a list of sentences.

   A layer that reads another names it with the rules version it was written
   against, `Dependency(layer="document_fidelity", rules_version="1")`. The
   list is checked before any layer runs, and by a test: no two layers share a
   name, every dependency is listed, dependencies form no cycle, and a factual
   layer depends on no judgmental one.

4. **Write a page** for it in `docs/` with its rules and the version they
   are, as `docs/attribution/timeline.md` does, and give the version in the page's title.

5. **Test it** the way `tests/analysis/test_analyze.py` tests the fake layers: run
   `goodall analyze <name>` over a synthetic work block and read the database.
   A test registers layers of its own by replacing `LAYERS` with
   `monkeypatch.setattr`.

When a rule changes, change the function, its page and `RULES_VERSION`
together. Every layer that pins the old version then refuses to run until
someone has checked it against the new rules and raised its pin.

To remove a layer, delete its package and its entry in `LAYERS`.

## When a work block is deleted

`goodall delete <work block id> --delete-captured-data` (ADR 0021) deletes
each factual layer's database whole: `analyses/<layer>/<layer>.sqlite3`, and
any temporary file an interrupted build left beside it. That removes every
row in it that pointed into the deleted raw records (ADR 0026), and nothing
is lost: `goodall analyze <layer>` builds it again from the records left.
The preview lists the databases as one kind, "Analysis layers", with that
command for each layer found; in `--json` the kind is `analysis_layers` and
its `rebuild_command` is `goodall analyze <name>`.

`goodall delete` finds the layers by looking in `analyses/`, not by reading
the list of layers, because recording may not depend on the analysis code
(invariant 8 in `AGENTS.md`). So a `<layer>.sqlite3` directly in its layer's
folder is taken as a factual layer's database, and a folder inside a layer's
folder as a judgmental run.

A run about one work block names it in its database: the key
`work_block_id` in the run's `metadata` table, as the model-written work
block summary writes it (`analysis-layers/work_block_summary.md`). Each run
whose `<layer>.sqlite3` names the deleted work block is deleted whole, its
folder and everything in it, an interrupted run (a folder whose name starts
with a dot) included. A run is kept because it cannot be built again
(ADR 0026), but a run about only the deleted work block is nothing but rows
about it, and ADR 0021 deletes what is derived from a deleted work block
whole rather than edit it. Nothing about it can be built again, and the
preview says so: the kind is "Judgmental analysis runs", counted in runs,
and in `--json` it is `judgmental_analysis_runs` with a null
`rebuild_command`. A run's database that cannot be read stops the whole
deletion, as any unreadable record does, because the run may be about the
deleted work block; a run folder with no database is left.

So a judgmental layer whose runs are each about one work block writes
`work_block_id` into its metadata, and nothing else is needed for
`goodall delete` to find them. Every other run, about no one work block or
about another, is left in place, and the output says so with a next step:
it may hold rows about the deleted work block among others.

## What is not built yet

- `goodall delete --delete-captured-data` does not take a deleted work
  block's rows out of a judgmental run about other work blocks too
  (`goodall-acp.10.3`, "goodall delete removes analysis layer rows that
  point into deleted raw records").
- An export carries factual layers only: their stamp and their rows' counts by transcript, not the rows themselves (`docs/export/scout-export.md`, "Analysis layers").
