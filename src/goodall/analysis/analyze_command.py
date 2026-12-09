"""`goodall analyze <name>`: run one analysis layer over the eval's record, into its own database.

Called by `cli.main`. An analysis layer (ADR 0026, docs/analysis/analysis-layers.md)
is listed in goodall.analysis.analysis_layers; this module is the machinery every
layer runs on, so a layer's own code only reads and writes rows.

In order:

1. Check the list of layers keeps its rules, find the layer asked for, and
   check that every lower layer it reads still has the rules version it
   was written against. Nothing is read from the disk until these pass.
2. Find this account's eval, as `goodall timeline` does.
3. Build the timeline if it is not current, by the same test and the same
   build `goodall timeline` uses (goodall.attribution.timeline.is_current).
4. Find each lower layer's database and check it was built by the lower
   layer's current rules.
5. Write the layer's database: a new file holding the `metadata` table,
   handed to the layer's build function, and put in place only once the
   build has returned. A factual layer's replaces the last one, at
   `analyses/<name>/<name>.sqlite3`. A judgmental layer's is a new run
   folder, `analyses/<name>/<UTC time>/<name>.sqlite3`, beside every
   earlier run, which is never removed.
6. Say what was built, as text or as one JSON document with `--json`. The
   document always has the keys `layer`, `kind`, `rules_version`,
   `output`, `built_at`, `counts`, `warnings` and `failures`. As text, a
   layer that has a headline has it shown after its counts, built from
   them; the JSON document holds the counts alone.

Exit codes: 0 when the layer was built; 2 for a name that is not a listed
layer; 1 for everything else that stops it, each with what to do next.

Decisions a reader would otherwise reverse-engineer:

- Nothing outside `analyses/<name>/` is written, apart from the timeline
  when it is not current. Everything the layer reads is attached
  read-only (goodall.analysis.analysis_layers.layer.open_database).
- A run folder is named for the moment the run began, in UTC with no
  colons (`20261116T103500.000000Z`), the same way copies of ActivityWatch's
  data are, so sorting the names sorts the runs.
- A build that raises is reported by the kind of error alone, as a timeline
  build is, because a message can quote the raw record that caused it.
"""

import os
import secrets
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import goodall
from goodall.analysis import analysis_layers
from goodall.analysis.analysis_layers.layer import FACTUAL, AnalysisLayer, LayerInputs
from goodall.attribution import timeline
from goodall.attribution.timeline_command import build_timeline, timeline_unreadable_failure
from goodall.capture.verbatim_copies import (
    FILE_PERMISSIONS,
    FOLDER_PERMISSIONS,
    TEMPORARY_SUFFIX,
    format_moment,
    make_folders,
)
from goodall.capture.work_block_commands import Clock, describe_moment, find_eval_for_work_blocks
from goodall.core import exit_codes
from goodall.core.derived_folders import ANALYSES_FOLDER_NAME
from goodall.core.terminal import Failure, Terminal

# The `metadata` table every layer's database holds, shaped as the
# timeline's is. goodall writes it; the layer adds its own tables.
METADATA_SCHEMA = """
CREATE TABLE metadata (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class AnalyzeRequest:
    """What the person asked `goodall analyze` for."""

    layer_name: str
    as_json: bool
    # Only work_block_summary takes a work block (goodall.analysis.model_written_summary),
    # and the command line hands that one over before it gets here.
    work_block_id: str | None = None


@dataclass(frozen=True)
class LayerSources:
    """Everything a layer reads, found before its database is made; the output file is added once it exists."""

    timeline_file: Path
    dependency_files: dict[str, Path]
    log_directory: Path
    record_repo: Path

    def with_output_file(self, output_file: Path) -> LayerInputs:
        return LayerInputs(self.timeline_file, self.dependency_files, self.log_directory, self.record_repo, output_file)


@dataclass(frozen=True)
class BuiltLayer:
    """What one run of a layer made: its database, where it now is, and the counts the layer gave."""

    output_file: Path
    counts: dict[str, int]


def run_analyze(terminal: Terminal, clock: Clock, request: AnalyzeRequest) -> int:
    """Run one analysis layer, say what it built, and return the exit code."""
    if request.work_block_id is not None:
        return show_failures(terminal, request, [work_block_not_taken_failure()], [], exit_codes.USAGE_ERROR)
    layers = analysis_layers.LAYERS
    registry_problems = analysis_layers.registry_problems(layers)
    if registry_problems:
        return show_failures(terminal, request, [registry_invalid_failure(registry_problems)], [], exit_codes.ERROR)
    layer = analysis_layers.find_layer(layers, request.layer_name)
    if layer is None:
        return show_failures(terminal, request, [layer_unknown_failure(layers)], [], exit_codes.USAGE_ERROR)
    version_failures = dependency_version_failures(layer, layers)
    if version_failures:
        return show_failures(terminal, request, version_failures, [], exit_codes.ERROR)

    eval_reading = find_eval_for_work_blocks()
    if isinstance(eval_reading, list):
        return show_failures(terminal, request, eval_reading, [], exit_codes.ERROR)
    log_directory = eval_reading.local_settings.log_directory.path
    timeline_file = timeline.timeline_file_in(log_directory)
    built_at = clock()
    warnings = []
    if not timeline.is_current(timeline_file):
        build = build_timeline(eval_reading, built_at)
        if not build.built:
            failure = timeline.build_problems_failure(build)
            return show_failures(terminal, request, [failure], [], exit_codes.ERROR)
        if build.problems:
            warnings.append(timeline.build_problems_failure(build))

    dependency_files = {}
    dependency_runs = {}
    dependency_failures = []
    for dependency in layer.dependencies:
        lower_layer = analysis_layers.find_layer(layers, dependency.layer)
        # registry_problems has made sure every dependency is listed.
        assert lower_layer is not None
        dependency_file = latest_database(log_directory, lower_layer)
        if dependency_file is None:
            dependency_failures.append(dependency_not_built_failure(layer, lower_layer))
            continue
        built_by = read_rules_version(dependency_file)
        if built_by != lower_layer.rules_version:
            dependency_failures.append(dependency_out_of_date_failure(layer, lower_layer, built_by))
            continue
        dependency_files[lower_layer.name] = dependency_file
        if lower_layer.kind != FACTUAL:
            dependency_runs[lower_layer.name] = dependency_file.parent.name
    if dependency_failures:
        return show_failures(terminal, request, dependency_failures, warnings, exit_codes.ERROR)

    try:
        timeline_metadata = timeline.read_metadata(timeline_file)
    except sqlite3.Error:
        return show_failures(
            terminal, request, [timeline_unreadable_failure(timeline_file)], warnings, exit_codes.ERROR
        )
    metadata = layer_metadata(layer, built_at, timeline_metadata, dependency_runs)
    sources = LayerSources(timeline_file, dependency_files, log_directory, eval_reading.local_settings.record_repo.path)
    try:
        if layer.kind == FACTUAL:
            built = build_factual_layer(layer, sources, metadata)
        else:
            built = build_judgmental_run(layer, sources, metadata, built_at)
    except Exception as error:
        # Catching every error is deliberate, as in goodall.attribution.timeline: the
        # layer's code reads raw records in shapes nobody has seen yet, and
        # a person running it is owed a sentence and a next step, not a
        # traceback. What it had written is gone; what it read is unchanged.
        failure = layer_not_built_failure(layer, error)
        return show_failures(terminal, request, [failure], warnings, exit_codes.ERROR)

    if request.as_json:
        terminal.write_json(
            {
                "layer": layer.name,
                "kind": layer.kind,
                "rules_version": layer.rules_version,
                "output": str(built.output_file),
                "built_at": timeline.format_time(built_at),
                "counts": built.counts,
                "warnings": [warning.as_json() for warning in warnings],
                "failures": [],
            }
        )
        return exit_codes.SUCCESS
    show_built_layer(terminal, layer, built, built_at)
    terminal.show_warnings(warnings)
    return exit_codes.SUCCESS


def show_failures(
    terminal: Terminal, request: AnalyzeRequest, failures: list[Failure], warnings: list[Failure], exit_code: int
) -> int:
    """Show why nothing was built, as text or as the JSON document, and return `exit_code`."""
    if request.as_json:
        terminal.write_json(
            {
                "layer": None,
                "kind": None,
                "rules_version": None,
                "output": None,
                "built_at": None,
                "counts": {},
                "warnings": [warning.as_json() for warning in warnings],
                "failures": [failure.as_json() for failure in failures],
            }
        )
    else:
        terminal.show_warnings(warnings)
        terminal.show_failures(failures)
    return exit_code


def show_built_layer(terminal: Terminal, layer: AnalysisLayer, built: BuiltLayer, built_at: datetime) -> None:
    """Write what was built, then how to read it."""
    facts = [
        ("Layer", layer.name),
        ("Kind", layer.kind),
        ("Rules version", layer.rules_version),
        ("Database", str(built.output_file)),
        ("Built", describe_moment(built_at)),
    ]
    for count_name, count in built.counts.items():
        facts.append((count_name, str(count)))
    terminal.show_facts(facts)
    if layer.headline is not None:
        # After the counts, so the sentences are what a person reads last.
        for sentence in layer.headline(built.counts):
            terminal.show_paragraph(sentence)
    closing = (
        "Any program that reads SQLite can read the database. To join it to the timeline, attach the timeline "
        "as timeline (docs/analysis/analysis-layers.md)."
    )
    if layer.kind != FACTUAL:
        closing += " Every earlier run of this judgmental layer is kept beside this one."
    terminal.show_paragraph(closing)


# ---------------------------------------------------------------------------
# Where layers' databases are


def layer_folder_in(log_directory: Path, layer: AnalysisLayer) -> Path:
    """The one folder a layer writes in."""
    return log_directory / ANALYSES_FOLDER_NAME / layer.name


def database_name(layer: AnalysisLayer) -> str:
    return f"{layer.name}.sqlite3"


def latest_database(log_directory: Path, layer: AnalysisLayer) -> Path | None:
    """A layer's current database: a factual layer's only one, a judgmental layer's latest run. None if none yet."""
    folder = layer_folder_in(log_directory, layer)
    if layer.kind == FACTUAL:
        database_file = folder / database_name(layer)
        if database_file.is_file():
            return database_file
        return None
    if not folder.is_dir():
        return None
    run_names = []
    for path in folder.iterdir():
        # A name starting with a dot is a run still being written, or one
        # that was killed.
        if not path.name.startswith(".") and (path / database_name(layer)).is_file():
            run_names.append(path.name)
    if not run_names:
        return None
    return folder / max(run_names) / database_name(layer)


def read_rules_version(database_file: Path) -> str | None:
    """The rules version a layer's database says it was built by, or None when it cannot be read."""
    try:
        connection = timeline.open_to_read(database_file)
        try:
            row = connection.execute("SELECT value FROM metadata WHERE key = 'rules_version'").fetchone()
        finally:
            connection.close()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    return str(row[0])


def dependency_version_failures(layer: AnalysisLayer, layers: tuple[AnalysisLayer, ...]) -> list[Failure]:
    """A failure for each lower layer whose rules version is not the one `layer` was written against."""
    failures = []
    for dependency in layer.dependencies:
        lower_layer = analysis_layers.find_layer(layers, dependency.layer)
        if lower_layer is not None and lower_layer.rules_version != dependency.rules_version:
            failures.append(dependency_version_differs_failure(layer, lower_layer, dependency.rules_version))
    return failures


# ---------------------------------------------------------------------------
# Writing a layer's database


def layer_metadata(
    layer: AnalysisLayer, built_at: datetime, timeline_metadata: dict[str, str], dependency_runs: dict[str, str]
) -> dict[str, str]:
    """The facts a layer's database holds about itself: the layer, and every version it was built from.

    ADR 0017's export stamp reads these. The timeline's own versions are
    copied from the timeline file the layer read, with its schema version
    renamed `timeline_schema_version` so it cannot be mistaken for one of
    the layer's own. A judgmental lower layer also names the run read.
    """
    metadata = {
        "layer": layer.name,
        "kind": layer.kind,
        "rules_version": layer.rules_version,
        "built_at": timeline.format_time(built_at),
        "goodall_version": goodall.__version__,
    }
    for key in timeline.VERSIONS:
        value = timeline_metadata.get(key, "")
        if key == "schema_version":
            metadata["timeline_schema_version"] = value
        else:
            metadata[key] = value
    for dependency in layer.dependencies:
        metadata[f"{dependency.layer}_rules_version"] = dependency.rules_version
        if dependency.layer in dependency_runs:
            metadata[f"{dependency.layer}_run"] = dependency_runs[dependency.layer]
    return metadata


def create_database(database_file: Path, metadata: dict[str, str]) -> None:
    """Create a layer's database, owner-only, holding only its `metadata` table.

    The file is made owner-only before SQLite opens it, because SQLite
    would otherwise create it readable by other accounts.
    """
    os.close(os.open(database_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_PERMISSIONS))
    connection = sqlite3.connect(database_file)
    try:
        connection.executescript(METADATA_SCHEMA)
        with connection:
            for key, value in metadata.items():
                connection.execute("INSERT INTO metadata (key, value) VALUES (?, ?)", (key, value))
    finally:
        connection.close()


def build_factual_layer(layer: AnalysisLayer, sources: LayerSources, metadata: dict[str, str]) -> BuiltLayer:
    """Build a factual layer's database afresh into a temporary file, then rename it over the last one.

    Raises whatever the layer's build raises, leaving the last good
    database as it was.
    """
    folder = make_folders(sources.log_directory, [ANALYSES_FOLDER_NAME, layer.name])
    temporary_file = folder / f".{database_name(layer)}.{secrets.token_hex(4)}{TEMPORARY_SUFFIX}"
    output_file = folder / database_name(layer)
    try:
        create_database(temporary_file, metadata)
        counts = layer.build(sources.with_output_file(temporary_file))
        os.replace(temporary_file, output_file)
    finally:
        temporary_file.unlink(missing_ok=True)
        # What SQLite leaves beside a file it was writing when it was interrupted.
        Path(f"{temporary_file}-journal").unlink(missing_ok=True)
    return BuiltLayer(output_file, counts)


def build_judgmental_run(
    layer: AnalysisLayer, sources: LayerSources, metadata: dict[str, str], built_at: datetime
) -> BuiltLayer:
    """Build one run of a judgmental layer in a temporary folder, then name the folder for the run's time.

    Every earlier run is left as it is. Raises whatever the layer's build
    raises, and removes the temporary folder, so a failed run leaves nothing.
    """
    folder = make_folders(sources.log_directory, [ANALYSES_FOLDER_NAME, layer.name])
    run_name = format_moment(built_at)
    run_folder = folder / run_name
    temporary_folder = folder / f".{run_name}.{secrets.token_hex(4)}{TEMPORARY_SUFFIX}"
    temporary_folder.mkdir(mode=FOLDER_PERMISSIONS)
    try:
        temporary_file = temporary_folder / database_name(layer)
        create_database(temporary_file, metadata)
        counts = layer.build(sources.with_output_file(temporary_file))
        if run_folder.exists():
            # Trap: renaming a folder onto an empty one replaces it silently,
            # so a run of the same moment is refused here, not by rename.
            raise FileExistsError(f"a run named {run_name} already exists")
        os.rename(temporary_folder, run_folder)
    finally:
        # Only ever the folder made above, which holds nothing but this run.
        if temporary_folder.exists():
            shutil.rmtree(temporary_folder)
    return BuiltLayer(run_folder / database_name(layer), counts)


# ---------------------------------------------------------------------------
# Failures


def work_block_not_taken_failure() -> Failure:
    """The failure for --work-block given to a layer built over the whole eval."""
    return Failure(
        kind="work_block_not_taken",
        what_happened="Nothing was built, because --work-block was given to a layer that reads the whole eval.",
        why="Only work_block_summary is about one work block; every other layer is built over the whole timeline.",
        what_to_do_next="Leave --work-block out, or ask for work_block_summary.",
    )


def registry_invalid_failure(problems: list[str]) -> Failure:
    """The failure for a list of layers that breaks its own rules: a fault in goodall, not in the eval."""
    return Failure(
        kind="analysis_layers_invalid",
        what_happened="Goodall's list of analysis layers breaks its rules, so no layer was run. " + " ".join(problems),
        why=(
            "Layers are attached to each other by name and read each other's output, so a broken list could "
            "build a layer from the wrong data."
        ),
        what_to_do_next=(
            "If you are adding a layer, fix its entry in src/goodall/analysis/analysis_layers/__init__.py; "
            "docs/analysis/analysis-layers.md gives the rules. Otherwise tell the researcher who runs the eval."
        ),
    )


def layer_unknown_failure(layers: tuple[AnalysisLayer, ...]) -> Failure:
    """The failure for a name that is not a listed layer. The name given is not repeated back."""
    names = []
    for layer in layers:
        names.append(layer.name)
    if names:
        what_to_do_next = f"Give one of the layers this goodall has: {', '.join(names)}."
        commands_to_try: tuple[str, ...] = (f"goodall analyze {names[0]}",)
    else:
        what_to_do_next = "This goodall has no analysis layer yet, so there is nothing to run."
        commands_to_try = ()
    return Failure(
        kind="analysis_layer_unknown",
        what_happened="The name given is not an analysis layer goodall has, so nothing was run.",
        why="goodall analyze runs one of the analysis layers listed in goodall itself, named after its style.",
        what_to_do_next=what_to_do_next,
        commands_to_try=commands_to_try,
    )


def dependency_version_differs_failure(layer: AnalysisLayer, lower_layer: AnalysisLayer, pinned: str) -> Failure:
    """The failure for a lower layer whose rules changed since this layer was written against it."""
    return Failure(
        kind="analysis_layer_dependency_version_differs",
        what_happened=(
            f"Analysis layer {layer.name} was written against {lower_layer.name} rules version {pinned}, but this "
            f"goodall's {lower_layer.name} has rules version {lower_layer.rules_version}. Nothing was run."
        ),
        why=(
            f"What {layer.name} reads from {lower_layer.name} may mean something else under other rules, so it "
            "does not run until someone has checked it against them."
        ),
        what_to_do_next=(
            f"Check {layer.name} against {lower_layer.name}'s rules version {lower_layer.rules_version}, then raise "
            "the version it pins in src/goodall/analysis/analysis_layers/__init__.py. If you did not change goodall, "
            "tell the researcher who runs the eval."
        ),
    )


def dependency_not_built_failure(layer: AnalysisLayer, lower_layer: AnalysisLayer) -> Failure:
    """The failure for a lower layer that has no database yet."""
    return Failure(
        kind="analysis_layer_dependency_not_built",
        what_happened=f"Analysis layer {layer.name} reads {lower_layer.name}, which has not been built yet.",
        why="A layer is built from the databases of the layers beneath it, and goodall builds one layer at a time.",
        what_to_do_next=f"Build {lower_layer.name} first, then run goodall analyze {layer.name} again.",
        commands_to_try=(f"goodall analyze {lower_layer.name}", f"goodall analyze {layer.name}"),
    )


def dependency_out_of_date_failure(layer: AnalysisLayer, lower_layer: AnalysisLayer, built_by: str | None) -> Failure:
    """The failure for a lower layer whose database was built by other rules than its current ones."""
    if built_by is None:
        found = "cannot be read"
    else:
        found = f"was built by its rules version {built_by}"
    return Failure(
        kind="analysis_layer_dependency_out_of_date",
        what_happened=(
            f"Analysis layer {layer.name} reads {lower_layer.name}, whose database {found}; this goodall's "
            f"{lower_layer.name} has rules version {lower_layer.rules_version}. Nothing was run."
        ),
        why=f"{layer.name} must read what {lower_layer.name}'s current rules give, not what older ones gave.",
        what_to_do_next=f"Build {lower_layer.name} again, then run goodall analyze {layer.name} again.",
        commands_to_try=(f"goodall analyze {lower_layer.name}", f"goodall analyze {layer.name}"),
    )


def layer_not_built_failure(layer: AnalysisLayer, error: Exception) -> Failure:
    """The failure for a build that raised. It names the kind of error and never its message."""
    if layer.kind == FACTUAL:
        kept = "The last good database, if there was one, is still in place."
    else:
        kept = "This run left nothing behind, and every earlier run is kept."
    return Failure(
        kind="analysis_layer_not_built",
        what_happened=f"Analysis layer {layer.name} could not be built ({type(error).__name__}). {kept}",
        why=(
            "Nothing the layer reads was changed: the raw records, the record repo and the timeline are untouched, "
            "and the layer can be run again at any time."
        ),
        what_to_do_next=(
            f"If you are writing {layer.name}, fix it and run goodall analyze {layer.name} again. Otherwise check "
            "that the log directory has free space, then tell the researcher who runs the eval if it keeps happening."
        ),
        commands_to_try=(f"goodall analyze {layer.name}",),
    )
