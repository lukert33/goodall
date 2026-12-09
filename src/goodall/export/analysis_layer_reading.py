"""Which analysis layers a Scout export carries, read from their databases on disk.

`goodall export scout` carries every factual analysis layer that has been
built (ADR 0026), in two ways: a stamp in `goodall-export.json` naming each
layer and the versions it was built from (ADR 0017), and, on each Claude
Code transcript, how many of each layer's rows point into that transcript.
No event address, path or text from a layer leaves the Mac this way: only
the layer's own versions and counts.

Who calls it: goodall.export.scout_additions, which reads the layers while
it gathers goodall's additions, and goodall.export.scout_database, which
adds the counts to each transcript.

Design decisions a reader would otherwise reverse-engineer:

- The layers are found by looking in `analyses/` in the log directory, not
  by reading goodall's list of layers, because export/ may not import
  analysis/ (ADR 0033, AGENTS.md invariant 8). So a layer's `metadata`
  table, whose keys `goodall analyze` writes, is a contract this module
  reads (docs/analysis/analysis-layers.md).
- A factual layer is `analyses/<name>/<name>.sqlite3`. A folder inside a
  layer's folder is a judgmental layer's run. Judgmental layers are left
  out, and said so: whether one may reach an export is the owner's
  decision (goodall-acp.10.7), and a run cannot be rebuilt to check it.
  A database whose own `kind` says judgmental is left out the same way.
- A file whose name starts with a dot is what an interrupted build left.
  It is ignored, so a layer whose build never finished is absent, as one
  never built is. Neither is an error.
- A table is counted when it has every column of an event address
  (`kept_in`, `path`, `position`, `content_block`, `kind`). A row is in a
  transcript when its `kept_in` is `log_directory` and its `path` is the
  transcript's raw copy, relative to the log directory. Tables without an
  address, such as `document_fidelity`'s `sufficiency`, are not counted in
  this version.
- Each database is opened read-only, so reading it changes nothing
  (AGENTS.md invariant 2).
"""

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from goodall.core.derived_folders import ANALYSES_FOLDER_NAME
from goodall.core.terminal import Failure

FACTUAL = "factual"
JUDGMENTAL = "judgmental"

# Why a layer found in `analyses/` is not in the export.
SKIPPED_JUDGMENTAL = "judgmental"
SKIPPED_UNREADABLE = "unreadable"

# The columns of an event address (ADR 0026). A table with every one is counted.
EVENT_ADDRESS_COLUMNS = ("kept_in", "path", "position", "content_block", "kind")

# Where the raw copies the export reads are kept, as a layer's `kept_in` names it.
KEPT_IN_LOG_DIRECTORY = "log_directory"

# The metadata keys the stamp gives by name; every other key goes under `versions`.
STAMP_KEYS = ("layer", "kind", "rules_version", "built_at")


@dataclass
class IncludedLayer:
    """One factual layer the export carries.

    `metadata` is the layer database's `metadata` table, as it is.
    `counts_by_table` gives, for each table with event addresses, how many
    of its rows point into each raw copy, by the copy's path in the log
    directory.
    """

    name: str
    metadata: dict[str, str]
    counts_by_table: dict[str, dict[str, int]]

    def stamp(self) -> dict[str, Any]:
        """The layer's entry in the export's stamp: name, kind, rules version, when built, and every other version."""
        versions = {}
        for key, value in self.metadata.items():
            if key not in STAMP_KEYS:
                versions[key] = value
        return {
            "layer": self.name,
            "kind": self.metadata.get("kind"),
            "rules_version": self.metadata.get("rules_version"),
            "built_at": self.metadata.get("built_at"),
            "versions": versions,
        }


@dataclass(frozen=True)
class SkippedLayer:
    """A layer found in `analyses/` that the export leaves out, and why (one of the SKIPPED_ values)."""

    layer: str
    reason: str


@dataclass
class AnalysisLayersReading:
    """Every analysis layer found in the log directory: the ones carried, and the ones left out."""

    layers: list[IncludedLayer] = field(default_factory=list)
    skipped: list[SkippedLayer] = field(default_factory=list)
    warnings: list[Failure] = field(default_factory=list)

    def stamp(self) -> list[dict[str, Any]]:
        """The `analysis_layers` entry of `goodall-export.json`: one item for each layer carried."""
        entries = []
        for layer in self.layers:
            entries.append(layer.stamp())
        return entries

    def skipped_as_json(self) -> list[dict[str, str]]:
        """The layers left out, as plain values for `--json`."""
        entries = []
        for skipped in self.skipped:
            entries.append({"layer": skipped.layer, "reason": skipped.reason})
        return entries

    def counts_for(self, raw_path: str) -> dict[str, int]:
        """The metadata for one transcript: `<layer>_<table>_count` for each counted table, 0 when none point there.

        `raw_path` is the transcript's raw copy, relative to the log
        directory, with forward slashes, as a layer's `path` column holds it.
        """
        counts = {}
        for layer in self.layers:
            for table, counts_by_path in layer.counts_by_table.items():
                counts[f"{layer.name}_{table}_count"] = counts_by_path.get(raw_path, 0)
        return counts


def read_analysis_layers(log_directory: Path) -> AnalysisLayersReading:
    """Find every analysis layer under the log directory's `analyses/`, read the factual ones, and list the rest."""
    reading = AnalysisLayersReading()
    analyses_folder = log_directory / ANALYSES_FOLDER_NAME
    if not analyses_folder.is_dir():
        return reading
    for layer_folder in sorted(analyses_folder.iterdir()):
        if layer_folder.name.startswith(".") or layer_folder.is_symlink() or not layer_folder.is_dir():
            continue
        read_layer_folder(layer_folder, reading)
    return reading


def read_layer_folder(layer_folder: Path, reading: AnalysisLayersReading) -> None:
    """Sort one layer's folder into a layer carried, a layer left out, or nothing built."""
    name = layer_folder.name
    has_runs = False
    for entry in layer_folder.iterdir():
        if not entry.name.startswith(".") and entry.is_dir() and not entry.is_symlink():
            has_runs = True
    if has_runs:
        reading.skipped.append(SkippedLayer(name, SKIPPED_JUDGMENTAL))
        return
    database_file = layer_folder / f"{name}.sqlite3"
    if database_file.is_symlink() or not database_file.is_file():
        return
    try:
        metadata, counts_by_table = read_database(database_file)
    except sqlite3.Error:
        reading.skipped.append(SkippedLayer(name, SKIPPED_UNREADABLE))
        reading.warnings.append(layer_unreadable_warning(name, database_file))
        return
    if metadata.get("layer") != name or metadata.get("kind") not in (FACTUAL, JUDGMENTAL):
        reading.skipped.append(SkippedLayer(name, SKIPPED_UNREADABLE))
        reading.warnings.append(layer_unreadable_warning(name, database_file))
        return
    if metadata["kind"] == JUDGMENTAL:
        reading.skipped.append(SkippedLayer(name, SKIPPED_JUDGMENTAL))
        return
    reading.layers.append(IncludedLayer(name, metadata, counts_by_table))


def read_database(database_file: Path) -> tuple[dict[str, str], dict[str, dict[str, int]]]:
    """Read a layer database's metadata, and count each addressed table's rows by raw copy. Raises sqlite3.Error."""
    # mode=ro: SQLite would otherwise create a missing file, or a journal beside it.
    connection = sqlite3.connect(f"{database_file.absolute().as_uri()}?mode=ro", uri=True)
    try:
        metadata = {}
        for key, value in connection.execute("SELECT key, value FROM metadata ORDER BY id"):
            metadata[str(key)] = str(value)
        counts_by_table: dict[str, dict[str, int]] = {}
        for table in addressed_tables(connection):
            counts_by_path: dict[str, int] = {}
            rows = connection.execute(
                f'SELECT path, COUNT(*) FROM "{table}" WHERE kept_in = ? GROUP BY path',
                (KEPT_IN_LOG_DIRECTORY,),
            )
            for path, row_count in rows:
                counts_by_path[str(path)] = int(row_count)
            counts_by_table[table] = counts_by_path
        return metadata, counts_by_table
    finally:
        connection.close()


def addressed_tables(connection: sqlite3.Connection) -> list[str]:
    """The names of the database's tables that hold an event address in every row, in name order."""
    tables = []
    table_rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
    for (table,) in table_rows.fetchall():
        if table == "metadata" or '"' in table:
            continue
        column_names = set()
        for column in connection.execute(f'PRAGMA table_info("{table}")'):
            column_names.add(column[1])
        if all(column in column_names for column in EVENT_ADDRESS_COLUMNS):
            tables.append(table)
    return tables


def layer_unreadable_warning(name: str, database_file: Path) -> Failure:
    """The warning for a layer database the export could not read, and so left out."""
    return Failure(
        kind="analysis_layer_unreadable",
        what_happened=(
            f"goodall could not read the analysis layer {name} in {database_file}, so the export does not carry it."
        ),
        why=(
            "The export reads each layer's metadata table and counts its rows; this file is not a layer database "
            "goodall analyze wrote, or it was damaged."
        ),
        what_to_do_next="Build the layer again, then run goodall export scout again.",
        commands_to_try=(f"goodall analyze {name}",),
    )
