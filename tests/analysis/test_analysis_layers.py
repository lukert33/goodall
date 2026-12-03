"""Unit tests for the list of analysis layers and the rules it must keep (goodall.analysis.analysis_layers)."""

from goodall.analysis import analysis_layers
from goodall.analysis.analysis_layers import find_layer, registry_problems
from goodall.analysis.analysis_layers.layer import FACTUAL, JUDGMENTAL, AnalysisLayer, Dependency, LayerInputs


def build_nothing(inputs: LayerInputs) -> dict[str, int]:
    return {}


def layer(name: str, kind: str = FACTUAL, dependencies: tuple[Dependency, ...] = ()) -> AnalysisLayer:
    return AnalysisLayer(name=name, kind=kind, rules_version="1", dependencies=dependencies, build=build_nothing)


def on(name: str) -> Dependency:
    return Dependency(layer=name, rules_version="1")


def test_the_layers_goodall_ships_keep_every_rule() -> None:
    assert registry_problems(analysis_layers.LAYERS) == []


def test_layers_that_build_on_each_other_in_a_line_keep_every_rule() -> None:
    layers = (layer("lowest"), layer("middle", dependencies=(on("lowest"),)), layer("top", JUDGMENTAL, (on("middle"),)))

    assert registry_problems(layers) == []


def test_a_cycle_of_dependencies_is_a_problem() -> None:
    layers = (layer("first", dependencies=(on("second"),)), layer("second", dependencies=(on("first"),)))

    problems = registry_problems(layers)

    assert len(problems) == 1
    assert "cycle" in problems[0]
    assert "first" in problems[0] and "second" in problems[0]


def test_a_layer_that_depends_on_itself_is_a_cycle() -> None:
    problems = registry_problems((layer("alone", dependencies=(on("alone"),)),))

    assert len(problems) == 1
    assert "cycle" in problems[0]


def test_a_factual_layer_may_not_depend_on_a_judgmental_one() -> None:
    layers = (layer("judged", JUDGMENTAL), layer("counted", FACTUAL, (on("judged"),)))

    problems = registry_problems(layers)

    assert len(problems) == 1
    assert "counted" in problems[0] and "judged" in problems[0]


def test_a_judgmental_layer_may_depend_on_another_judgmental_one() -> None:
    layers = (layer("judged", JUDGMENTAL), layer("judged_again", JUDGMENTAL, (on("judged"),)))

    assert registry_problems(layers) == []


def test_a_name_that_is_not_a_python_identifier_is_a_problem() -> None:
    for name in ["document-fidelity", "2nd_layer", "", "with space", "class"]:
        problems = registry_problems((layer(name),))
        assert len(problems) == 1, name


def test_a_name_sqlite_already_uses_for_a_schema_is_a_problem() -> None:
    for name in ["main", "temp", "timeline"]:
        problems = registry_problems((layer(name),))
        assert len(problems) == 1, name


def test_two_layers_with_one_name_is_a_problem() -> None:
    problems = registry_problems((layer("twice"), layer("twice")))

    assert len(problems) == 1
    assert "twice" in problems[0]


def test_a_dependency_on_a_layer_nobody_registered_is_a_problem() -> None:
    problems = registry_problems((layer("orphan", dependencies=(on("missing"),)),))

    assert len(problems) == 1
    assert "missing" in problems[0]


def test_a_kind_off_the_list_is_a_problem() -> None:
    problems = registry_problems((layer("odd", kind="objective"),))

    assert len(problems) == 1
    assert "objective" in problems[0]


def test_find_layer_returns_the_layer_by_name_or_none() -> None:
    layers = (layer("first"), layer("second"))

    assert find_layer(layers, "second") == layers[1]
    assert find_layer(layers, "third") is None
