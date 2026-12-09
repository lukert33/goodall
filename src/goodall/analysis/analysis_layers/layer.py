"""What an analysis layer is made of, and how it opens the databases it reads.

An analysis layer (GLOSSARY.md, ADR 0026) is one style of analysis run over
an eval's record. This module holds the records every layer is described
by, `AnalysisLayer` and `Dependency`; what `goodall analyze` hands a layer
when it runs, `LayerInputs`; and `open_database`, which a layer's build
function calls to open its own database with everything it reads attached.

Who calls it: goodall.analysis.analysis_layers lists the layers; each layer's own
package, `goodall.analysis.analysis_layers.<name>`, imports `LayerInputs` and
`open_database` from here; goodall.analysis.analyze_command runs them.

Why these are not in goodall.analysis.analysis_layers itself: that module imports
every layer to list it, and every layer imports these records. Kept in the
package's `__init__.py`, the two would import each other.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

# The two kinds of layer, decided by one test (ADR 0026): would two analysts
# with different theories of good oversight both accept its values as true
# of the record? If so it is factual: regenerable, deleted and rebuilt on
# every run. If not, or if its values come from a model, it is judgmental:
# every run is kept, because none can be rebuilt byte for byte.
FACTUAL = "factual"
JUDGMENTAL = "judgmental"
KINDS = (FACTUAL, JUDGMENTAL)

# The schema name the timeline is attached under, so a query reads
# `timeline.entries`. No layer may take this name.
TIMELINE_SCHEMA = "timeline"


@dataclass(frozen=True)
class Dependency:
    """A lower layer this one reads, and the rules version of it this one was written against.

    `goodall analyze` refuses to run the layer when the lower layer's
    registered rules version is not `rules_version`: what this layer reads
    may have changed meaning, and someone has to check before it runs again.
    """

    layer: str
    rules_version: str


@dataclass(frozen=True)
class LayerInputs:
    """What a layer's build function is given: where everything it reads is, and where it writes.

    - `timeline_file`: the timeline database, current when the layer runs.
    - `dependency_files`: each lower layer's database, by the lower layer's
      name. For a judgmental lower layer, its latest run.
    - `log_directory`: the eval's log directory, to read raw records from.
      Nothing in it may be changed; the layer writes only `output_file`.
    - `record_repo`: the eval's record repo, to read the records a person
      wrote there, such as marked mistakes. Nothing in it may be changed
      either.
    - `output_file`: the layer's own database. It already exists and holds
      the `metadata` table, which goodall writes; the layer adds its own
      tables. It is a temporary file until the build returns, so a build
      that raises leaves the last good database in place.
    """

    timeline_file: Path
    dependency_files: dict[str, Path]
    log_directory: Path
    record_repo: Path
    output_file: Path


# A layer's build function. It returns counts worth reporting, such as
# {"delegated_edits": 12}, which `goodall analyze` prints and puts in its
# JSON; an empty dictionary is fine.
BuildFunction = Callable[[LayerInputs], dict[str, int]]

# A layer's headline: sentences built from the counts its build returned,
# which `goodall analyze` shows above the counts. Built each time it is
# shown and never stored, so it cannot drift from the numbers. A layer that
# has none leaves it out.
HeadlineFunction = Callable[[dict[str, int]], list[str]]


@dataclass(frozen=True)
class AnalysisLayer:
    """One analysis layer, as goodall.analysis.analysis_layers lists it.

    `name` names the style of analysis, not its source (`document_fidelity`).
    It is the layer's folder in `src/goodall/analysis/analysis_layers/` and under
    `analyses/` in the log directory, the word after `goodall analyze`, and
    the schema name its database is attached under when another layer reads
    it, so it must be a Python identifier.

    `rules_version` is raised whenever a rule that decides the layer's
    values changes (invariant 3), and is written into its database.

    `headline`, when given, turns the counts `build` returned into a few
    sentences for a person; `--json` gives the counts alone.
    """

    name: str
    kind: str
    rules_version: str
    dependencies: tuple[Dependency, ...]
    build: BuildFunction
    headline: HeadlineFunction | None = None


def read_only_uri(database_file: Path) -> str:
    """The URI SQLite opens `database_file` with so that nothing can be written to it."""
    return f"file:{quote(str(database_file))}?mode=ro"


def open_database(inputs: LayerInputs) -> sqlite3.Connection:
    """Open the layer's own database for writing, with the timeline and every lower layer attached read-only.

    The timeline is attached as `timeline` and each lower layer under its
    own name, so a query reads `timeline.entries` beside
    `document_fidelity.delegated_edits` (ADR 0026). Attached read-only, a
    layer cannot change what it reads even by mistake: SQLite refuses the
    write. The caller closes the connection.
    """
    connection = sqlite3.connect(f"file:{quote(str(inputs.output_file))}", uri=True)
    try:
        connection.execute(f'ATTACH DATABASE ? AS "{TIMELINE_SCHEMA}"', (read_only_uri(inputs.timeline_file),))
        for dependency_name, dependency_file in inputs.dependency_files.items():
            # The name cannot be passed as a parameter. It is safe to put in
            # the statement because every registered name is a Python
            # identifier (goodall.analysis.analysis_layers.registry_problems).
            connection.execute(f'ATTACH DATABASE ? AS "{dependency_name}"', (read_only_uri(dependency_file),))
    except sqlite3.Error:
        connection.close()
        raise
    return connection
