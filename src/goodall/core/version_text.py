"""The text `goodall --version` prints: the version, and when this copy was installed.

`goodall --version` is called by `command_line/cli.py`.

Why the install time is there: `uv tool install` copies the package, so a
goodall installed on one day keeps that day's commands however far the clone
moves on. Two installs on one PATH (one in `/usr/local/goodall`, one in a
home folder) both say `0.0.1`, and the person typing `goodall report` gets
"invalid choice" from the older one without knowing why. The install time
tells them apart without a network call and without running `git`, which
the runner module alone may do (AGENTS.md invariant 9).

The time is the modification time of the install's own metadata folder,
which the installer writes once. A goodall run straight from a clone, with
no install metadata, prints the bare version.
"""

from datetime import datetime
from importlib import metadata
from pathlib import Path

from goodall import __version__

# The files the installer writes once, newest guess last; the first that exists is used.
INSTALL_RECORD_NAMES = ["direct_url.json", "INSTALLER", "METADATA"]


def installed_at() -> datetime | None:
    """When this goodall was installed, or None when it did not come from an install."""
    try:
        distribution = metadata.distribution("goodall")
    except metadata.PackageNotFoundError:
        return None
    for name in INSTALL_RECORD_NAMES:
        for packaged_file in distribution.files or []:
            if packaged_file.name != name:
                continue
            try:
                return datetime.fromtimestamp(Path(str(distribution.locate_file(packaged_file))).stat().st_mtime)
            except (OSError, ValueError):
                continue
    return None


def version_text(install_time: datetime | None) -> str:
    """The line `goodall --version` prints, given the install time (None when unknown)."""
    if install_time is None:
        return f"goodall {__version__}"
    return f"goodall {__version__} (installed {install_time:%Y-%m-%d %H:%M})"
