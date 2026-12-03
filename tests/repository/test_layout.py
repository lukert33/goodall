"""Tests for how goodall's code is divided into directories (ADR 0033).

`src/goodall/` holds eight directories, each owned by one seat, and no
modules of its own. These tests keep the rules that division was agreed with:

- the package root holds the eight directories and nothing else;
- a directory's `__init__.py` is a docstring only, so that importing one
  module loads only what that module needs (the prompt gate runs on every
  prompt);
- only `export/` and `analysis/` name a third-party package in an import;
- `capture/` and `core/` never import `attribution/`, `export/` or
  `analysis/`, the three directories that compute from the records, so
  recording works when a package one of them needs is missing or broken;
- those three stand in one order: `attribution/` imports neither of the
  others, and `export/` does not import `analysis/`;
- `core/` imports no other directory, because every other directory stands
  on it.

Two of these rules are broken by a few imports today. Each is listed below
as a known exception, and the test fails when an exception is added and
also when a listed one is gone, so the lists can only shrink.

These tests read each file's own import statements. What a module loads
when it really runs is proved in test_hook_path_imports.py.
"""

import ast
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent.parent / "src" / "goodall"

DIRECTORIES = ["analysis", "attribution", "capture", "command_line", "core", "export", "setup", "surfaces"]

# The directories that may import a package from outside the standard
# library, each package approved by the owner (AGENTS.md, "Dependencies").
MAY_IMPORT_THIRD_PARTY_PACKAGES = ["analysis", "export"]

# The directories that compute from the records. Recording never needs them.
COMPUTED_FROM_THE_RECORDS = ["attribution", "export", "analysis"]

# (the importing module, the module it imports), as paths below src/goodall/
# without ".py". Removing these is goodall-6ur, for the capture seat.
CAPTURE_AND_CORE_IMPORTS_OF_WHAT_IS_COMPUTED = {
    ("capture/work_block_commands", "attribution/timeline"),
    ("capture/work_block_deletion", "attribution/timeline"),
    ("capture/work_block_deletion", "export/scout_export"),
}

# Removing these is goodall-2yh, for the foundations seat.
CORE_IMPORTS_OF_OTHER_DIRECTORIES = {
    ("core/eval_config", "setup/secrets_manager"),
    ("core/eval_config", "capture/records"),
    ("core/fake_runner", "capture/telemetry_receiver"),
}


def modules_in(directory: str) -> list[Path]:
    """Every Python file below one of the eight directories, at any depth."""
    return sorted((PACKAGE_ROOT / directory).rglob("*.py"))


def name_below_the_package(module_file: Path) -> str:
    """`capture/hook` for src/goodall/capture/hook.py."""
    return module_file.relative_to(PACKAGE_ROOT).with_suffix("").as_posix()


def imported_module_names(module_file: Path) -> set[str]:
    """Every dotted name this file imports, with `from a import b` given as both `a` and `a.b`.

    `from goodall.core import runner` imports the module goodall.core.runner,
    but `from goodall.core.runner import Command` imports a name from it, and
    the syntax does not say which. Giving both lets a caller look for either.
    """
    names: set[str] = set()
    tree = ast.parse(module_file.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{module_file} uses a relative import; goodall writes the full name"
            assert node.module is not None
            names.add(node.module)
            for alias in node.names:
                names.add(f"{node.module}.{alias.name}")
    return names


def goodall_modules_imported_by(module_file: Path) -> set[str]:
    """The goodall modules this file imports, as paths below src/goodall/ without ".py"."""
    found: set[str] = set()
    for dotted_name in imported_module_names(module_file):
        parts = dotted_name.split(".")
        if parts[0] != "goodall":
            continue
        # Walk the name from its longest form down to find the module file
        # it names: goodall.core.runner.Command is the module core/runner.
        for length in range(len(parts), 1, -1):
            candidate = PACKAGE_ROOT.joinpath(*parts[1:length])
            if candidate.with_suffix(".py").is_file():
                found.add("/".join(parts[1:length]))
                break
    return found


def imports_across(from_directories: list[str], into_directories: list[str]) -> set[tuple[str, str]]:
    crossing: set[tuple[str, str]] = set()
    for directory in from_directories:
        for module_file in modules_in(directory):
            for imported in goodall_modules_imported_by(module_file):
                if imported.split("/")[0] in into_directories:
                    crossing.add((name_below_the_package(module_file), imported))
    return crossing


def test_the_package_root_holds_the_eight_directories_and_no_module_of_its_own() -> None:
    entries = sorted(entry.name for entry in PACKAGE_ROOT.iterdir() if entry.name != "__pycache__")

    assert entries == sorted([*DIRECTORIES, "__init__.py", "__main__.py"])


def test_a_directorys_init_file_holds_a_docstring_and_nothing_else() -> None:
    """A directory that imported its own modules would load them all on the prompt gate's path."""
    for directory in DIRECTORIES:
        tree = ast.parse((PACKAGE_ROOT / directory / "__init__.py").read_text())

        assert ast.get_docstring(tree), f"{directory}/__init__.py says what the directory is for"
        assert len(tree.body) == 1, f"{directory}/__init__.py holds only its docstring"


def test_only_export_and_analysis_name_a_third_party_package_in_an_import() -> None:
    third_party: list[str] = []
    for directory in DIRECTORIES:
        if directory in MAY_IMPORT_THIRD_PARTY_PACKAGES:
            continue
        for module_file in modules_in(directory):
            for dotted_name in imported_module_names(module_file):
                top_level_name = dotted_name.split(".")[0]
                if top_level_name not in sys.stdlib_module_names and top_level_name != "goodall":
                    third_party.append(f"{name_below_the_package(module_file)} imports {dotted_name}")

    assert sorted(third_party) == []


def test_capture_and_core_do_not_import_what_is_computed_from_the_records() -> None:
    crossing = imports_across(["capture", "core"], COMPUTED_FROM_THE_RECORDS)

    assert crossing == CAPTURE_AND_CORE_IMPORTS_OF_WHAT_IS_COMPUTED


def test_attribution_imports_neither_export_nor_analysis() -> None:
    """Labels and the timeline are what the export and the layers are built from."""
    assert imports_across(["attribution"], ["export", "analysis"]) == set()


def test_export_does_not_import_analysis() -> None:
    """What leaves the Mac must not depend on a layer, which may bring any package with it."""
    assert imports_across(["export"], ["analysis"]) == set()


def test_core_imports_no_other_directory() -> None:
    other_directories = [directory for directory in DIRECTORIES if directory != "core"]

    assert imports_across(["core"], other_directories) == CORE_IMPORTS_OF_OTHER_DIRECTORIES
