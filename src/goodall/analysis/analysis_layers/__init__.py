"""The list of analysis layers goodall knows, and the rules that list must keep.

Every analysis layer (ADR 0026) is one entry in `LAYERS`: an
`AnalysisLayer` record giving its name, its kind (factual or judgmental),
its rules version, the lower layers it reads with the rules version of each
it was written against, and the function that builds it. A layer's code
lives in its own package beside this file, `analysis_layers/<name>/`. To
add a layer, write that package and add its record here; to remove one,
delete both. docs/analysis/analysis-layers.md walks through it.

Who reads it: goodall.analysis.analyze_command, which runs `goodall analyze <name>`.
It reads `LAYERS` from this module each time it runs, and never copies it,
so a test registers fake layers by replacing `LAYERS` with
`monkeypatch.setattr`. That is the one way to register a layer, in tests
and out.

The layers are `document_fidelity`, `model_usage` and `where_caught`. The list's rules are checked by
`registry_problems`, which a test runs over the real list and which
`goodall analyze` runs before it runs anything:

- a name is a Python identifier, because it is also a package name and the
  SQLite schema name a layer's database is attached under, and it is not
  one SQLite or the timeline already uses (`main`, `temp`, `timeline`);
- no two layers share a name, and every dependency names a listed layer;
- dependencies form no cycle;
- a factual layer depends on no judgmental one, because regenerable data
  cannot be built from a run that cannot itself be rebuilt.
"""

import keyword
from collections.abc import Sequence

from goodall.analysis.analysis_layers import document_fidelity, model_usage, where_caught
from goodall.analysis.analysis_layers.layer import FACTUAL, JUDGMENTAL, KINDS, TIMELINE_SCHEMA, AnalysisLayer

# Every layer goodall can run, lowest first by habit (order does not matter).
LAYERS: tuple[AnalysisLayer, ...] = (
    AnalysisLayer(
        name="document_fidelity",
        kind=FACTUAL,
        rules_version=document_fidelity.RULES_VERSION,
        dependencies=(),
        build=document_fidelity.build,
        headline=document_fidelity.headline,
    ),
    AnalysisLayer(
        name="model_usage",
        kind=FACTUAL,
        rules_version=model_usage.RULES_VERSION,
        dependencies=(),
        build=model_usage.build,
        headline=model_usage.headline,
    ),
    AnalysisLayer(
        name="where_caught",
        kind=FACTUAL,
        rules_version=where_caught.RULES_VERSION,
        dependencies=(),
        build=where_caught.build,
        headline=where_caught.headline,
    ),
)

# Schema names a layer may not take: SQLite's own two, and the timeline's.
RESERVED_NAMES = ("main", "temp", TIMELINE_SCHEMA)


def find_layer(layers: Sequence[AnalysisLayer], name: str) -> AnalysisLayer | None:
    """The layer with this name, or None when none is listed."""
    for layer in layers:
        if layer.name == name:
            return layer
    return None


def registry_problems(layers: Sequence[AnalysisLayer]) -> list[str]:
    """Every rule the list of layers breaks, each as one sentence naming the layers involved; empty when none."""
    problems = []
    names_seen: set[str] = set()
    for layer in layers:
        name_problem = describe_name_problem(layer.name)
        if name_problem is not None:
            problems.append(name_problem)
        if layer.name in names_seen:
            problems.append(f"Two analysis layers are named {layer.name}; each needs a name of its own.")
        names_seen.add(layer.name)
        if layer.kind not in KINDS:
            problems.append(
                f"Analysis layer {layer.name} is of kind {layer.kind}, which is neither {FACTUAL} nor {JUDGMENTAL}."
            )
        for dependency in layer.dependencies:
            lower_layer = find_layer(layers, dependency.layer)
            if lower_layer is None:
                problems.append(
                    f"Analysis layer {layer.name} depends on {dependency.layer}, which is not a listed layer."
                )
            elif layer.kind == FACTUAL and lower_layer.kind == JUDGMENTAL:
                problems.append(
                    f"Factual analysis layer {layer.name} depends on judgmental layer {lower_layer.name}. A factual "
                    "layer is rebuilt on every run, so it cannot rest on a judgmental run, which cannot be rebuilt."
                )
    in_cycles = layers_in_or_after_a_cycle(layers)
    if in_cycles:
        problems.append(f"The dependencies of these analysis layers form a cycle: {', '.join(in_cycles)}.")
    return problems


def describe_name_problem(name: str) -> str | None:
    """What is wrong with a layer's name, as a sentence, or None when nothing is."""
    if not name.isidentifier() or keyword.iskeyword(name):
        return (
            f"Analysis layer name {name!r} is not a Python identifier. Use lowercase letters, digits and "
            "underscores, starting with a letter, such as document_fidelity."
        )
    if name in RESERVED_NAMES:
        return f"Analysis layer name {name} is already a schema name in SQLite or goodall; choose another."
    return None


def layers_in_or_after_a_cycle(layers: Sequence[AnalysisLayer]) -> list[str]:
    """The names of layers that cannot be put in an order where each comes after what it depends on.

    Layers are taken one by one once everything they depend on has been
    taken; a dependency on an unlisted layer counts as taken, because that
    is a problem of its own. What is left over is in a cycle, or depends on
    one. Empty when there is no cycle.
    """
    listed_names = set()
    for layer in layers:
        listed_names.add(layer.name)
    taken: set[str] = set()
    left = list(layers)
    progress = True
    while left and progress:
        progress = False
        still_left = []
        for layer in left:
            ready = True
            for dependency in layer.dependencies:
                if dependency.layer in listed_names and dependency.layer not in taken:
                    ready = False
            if ready:
                taken.add(layer.name)
                progress = True
            else:
                still_left.append(layer)
        left = still_left
    names_left = []
    for layer in left:
        names_left.append(layer.name)
    return sorted(names_left)
