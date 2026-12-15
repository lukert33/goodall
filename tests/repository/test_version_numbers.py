"""The version number lives in two files; this test keeps them the same.

`pyproject.toml` is what the installer reads and `goodall.__version__` is
what `goodall --version` prints. A release changes both in one pull request
(docs/agents/release.md), and this fails when only one moved.
"""

import tomllib
from pathlib import Path

import goodall

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def test_pyproject_version_matches_package_version() -> None:
    pyproject = tomllib.loads((REPOSITORY_ROOT / "pyproject.toml").read_text())
    assert pyproject["project"]["version"] == goodall.__version__


def test_uv_lock_version_matches_package_version() -> None:
    lock = tomllib.loads((REPOSITORY_ROOT / "uv.lock").read_text())
    goodall_package = next(p for p in lock["package"] if p["name"] == "goodall")
    assert goodall_package["version"] == goodall.__version__
