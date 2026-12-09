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
- This is a door out of the Mac, so nothing a layer wrote is trusted to be
  free of private text. Only the four named metadata keys and keys ending
  `_version` reach the stamp, and every value must look like a version or
  a time (PLAIN_VALUE). A layer's name and its tables' names become
  metadata keys, so each must be a plain lower-case name (PLAIN_NAME): a
  layer that breaks either rule is left out, and a table is not counted.
  A warning about either never quotes the name or value.
- Two layers can give the same key (`a` with table `b_c`, and `a_b` with
  table `c`). The layer later by name is then left out, so no count is
  silently overwritten.
"""

import re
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
SKIPPED_NAME_CLASH = "name_clash"

# A layer's or a table's name, which becomes part of a metadata key: what
# `goodall analyze` allows for a layer (a Python identifier), lower case.
PLAIN_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")

# A metadata value the stamp may carry: a version such as "3" or "0.1.0", or
# a time such as "2026-11-16T12:00:00.000000Z", or a layer's name or kind. Never a sentence or a path.
PLAIN_VALUE = re.compile(r"[A-Za-z0-9_.:+-]{1,64}")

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
            if key.endswith("_version") and key not in STAMP_KEYS:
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
    try:
        layer_folders = sorted(analyses_folder.iterdir())
    except OSError:
        reading.warnings.append(analyses_unreadable_warning(analyses_folder))
        return reading
    for layer_folder in layer_folders:
        if layer_folder.name.startswith(".") or layer_folder.is_symlink() or not layer_folder.is_dir():
            continue
        read_layer_folder(layer_folder, reading)
    return reading


def read_layer_folder(layer_folder: Path, reading: AnalysisLayersReading) -> None:
    """Sort one layer's folder into a layer carried, a layer left out, or nothing built."""
    name = layer_folder.name
    database_file = layer_folder / f"{name}.sqlite3"
    try:
        has_runs = False
        for entry in layer_folder.iterdir():
            if not entry.name.startswith(".") and entry.is_dir() and not entry.is_symlink():
                has_runs = True
        if has_runs:
            reading.skipped.append(SkippedLayer(name, SKIPPED_JUDGMENTAL))
            return
        if database_file.is_symlink() or not database_file.is_file():
            return
        metadata, counts_by_table, unplain_tables = read_database(database_file)
    except (OSError, sqlite3.Error):
        leave_out_unreadable(reading, name, database_file)
        return
    if not PLAIN_NAME.fullmatch(name) or not is_plain_metadata(metadata, name):
        leave_out_unreadable(reading, name, database_file)
        return
    if metadata["kind"] == JUDGMENTAL:
        reading.skipped.append(SkippedLayer(name, SKIPPED_JUDGMENTAL))
        return
    layer = IncludedLayer(name, metadata, counts_by_table)
    if clashes_with_earlier_layers(layer, reading.layers):
        reading.skipped.append(SkippedLayer(name, SKIPPED_NAME_CLASH))
        reading.warnings.append(layer_name_clash_warning(name))
        return
    if unplain_tables > 0:
        reading.warnings.append(tables_not_counted_warning(name, unplain_tables))
    reading.layers.append(layer)


def leave_out_unreadable(reading: AnalysisLayersReading, name: str, database_file: Path) -> None:
    """Leave a layer out as unreadable, with a warning saying to build it again."""
    reading.skipped.append(SkippedLayer(name, SKIPPED_UNREADABLE))
    reading.warnings.append(layer_unreadable_warning(name, database_file))


def is_plain_metadata(metadata: dict[str, str], name: str) -> bool:
    """Whether the metadata names this layer, gives a known kind, and holds only plain values where the stamp reads."""
    if metadata.get("layer") != name or metadata.get("kind") not in (FACTUAL, JUDGMENTAL):
        return False
    for key, value in metadata.items():
        carried = key in STAMP_KEYS or key.endswith("_version")
        if carried and not PLAIN_VALUE.fullmatch(value):
            return False
    return True


def clashes_with_earlier_layers(layer: IncludedLayer, earlier_layers: list[IncludedLayer]) -> bool:
    """Whether any of this layer's count keys is already one of an earlier layer's."""
    taken_keys = set()
    for earlier in earlier_layers:
        for table in earlier.counts_by_table:
            taken_keys.add(f"{earlier.name}_{table}_count")
    for table in layer.counts_by_table:
        if f"{layer.name}_{table}_count" in taken_keys:
            return True
    return False


def read_database(database_file: Path) -> tuple[dict[str, str], dict[str, dict[str, int]], int]:
    """Read a layer database's metadata, and count each addressed table's rows by raw copy.

    Also returns how many addressed tables were not counted because their
    names are not plain (PLAIN_NAME). Raises sqlite3.Error.
    """
    # mode=ro: SQLite would otherwise create a missing file, or a journal beside it.
    connection = sqlite3.connect(f"{database_file.absolute().as_uri()}?mode=ro", uri=True)
    try:
        metadata = {}
        for key, value in connection.execute("SELECT key, value FROM metadata ORDER BY id"):
            metadata[str(key)] = str(value)
        counts_by_table: dict[str, dict[str, int]] = {}
        unplain_tables = 0
        for table in addressed_tables(connection):
            if not PLAIN_NAME.fullmatch(table):
                unplain_tables += 1
                continue
            counts_by_path: dict[str, int] = {}
            rows = connection.execute(
                f'SELECT path, COUNT(*) FROM "{table}" WHERE kept_in = ? AND path IS NOT NULL GROUP BY path',
                (KEPT_IN_LOG_DIRECTORY,),
            )
            for path, row_count in rows:
                counts_by_path[str(path)] = int(row_count)
            counts_by_table[table] = counts_by_path
        return metadata, counts_by_table, unplain_tables
    finally:
        connection.close()


def addressed_tables(connection: sqlite3.Connection) -> list[str]:
    """The names of the database's tables that hold an event address in every row, in name order."""
    tables = []
    table_rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
    for (table,) in table_rows.fetchall():
        if table == "metadata":
            continue
        column_names = set()
        quoted_table = '"' + table.replace('"', '""') + '"'
        for column in connection.execute(f"PRAGMA table_info({quoted_table})"):
            column_names.add(column[1])
        if all(column in column_names for column in EVENT_ADDRESS_COLUMNS):
            tables.append(table)
    return tables


def layer_unreadable_warning(name: str, database_file: Path) -> Failure:
    """The warning for a layer database the export could not read, and so left out."""
    return Failure(
        kind="analysis_layer_unreadable",
        what_happened=(
            f"goodall could not read an analysis layer in {database_file.parent}, so the export does not carry it."
        ),
        why=(
            "The export reads each layer's metadata table and counts its rows, and carries only plain names and "
            "versions. This folder or file could not be read, is not a layer database goodall analyze wrote, or "
            "was damaged."
        ),
        what_to_do_next="Build the layer again, then run goodall export scout again.",
        commands_to_try=(f"goodall analyze {name}",),
    )


def analyses_unreadable_warning(analyses_folder: Path) -> Failure:
    """The warning for an `analyses/` folder the export could not list, so it carries no layer."""
    return Failure(
        kind="analyses_folder_unreadable",
        what_happened=f"goodall could not read {analyses_folder}, so the export carries no analysis layer.",
        why="The export finds the analysis layers by listing that folder.",
        what_to_do_next=(
            "Make sure this macOS user account can read that folder, then run goodall export scout again."
        ),
    )


def layer_name_clash_warning(name: str) -> Failure:
    """The warning for a layer left out because its counts would share a metadata key with an earlier layer's."""
    return Failure(
        kind="analysis_layer_name_clash",
        what_happened=(
            f"The export does not carry the analysis layer {name}: one of its counts would have the same name, "
            "<layer>_<table>_count, as a count of a layer before it by name."
        ),
        why="A count sharing a name with another would overwrite it, and a reader could not tell which it was.",
        what_to_do_next=(
            "Report it to whoever looks after goodall's analysis layers, so one layer or table can be renamed. "
            "The other layers are exported as usual."
        ),
    )


def tables_not_counted_warning(name: str, table_count: int) -> Failure:
    """The warning for a layer's tables left uncounted because their names are not plain. Never quotes the names."""
    return Failure(
        kind="analysis_layer_tables_not_counted",
        what_happened=(
            f"The export carries the analysis layer {name}, but does not count {table_count} of its tables, "
            "because their names are not plain lower-case names."
        ),
        why="A table's name becomes part of a metadata key in the export, so it may not hold anything else.",
        what_to_do_next="Report it to whoever looks after goodall's analysis layers, so the tables can be renamed.",
    )
