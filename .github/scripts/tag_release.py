#!/usr/bin/env python3
"""Release workflow step: tag the version in pyproject.toml if it has no tag.

Why this exists. The owner approves a release by merging the pull request that
changes goodall's version (docs/agents/release.md); nothing after the merge
should need them. The `release` workflow runs this on every push to main.

Who calls it. `.github/workflows/release.yml`, from a checkout with its full
history and tags, with no arguments:

    python3 .github/scripts/tag_release.py

Design decisions a reader would otherwise have to reverse-engineer:

- It fetches origin's tags first and skips when `v<version>` exists anywhere.
  An existing tag is never moved or replaced, so re-running a push, or merging
  an unrelated pull request at the same version, changes nothing.
- The tag message is `goodall <version>` and then the subjects of the merge
  commits since the latest earlier `v*` tag, which are the pull request
  titles. With no earlier tag, every merge counts.
- It tags HEAD, the commit the push brought to main. If two pushes race, the
  workflow's concurrency group makes them take turns.
- Standard library only, and it calls `subprocess` directly: this is
  repository tooling, outside the `goodall` package's runner gateway
  (AGENTS.md invariant 9).

Exit codes: 0 tagged or nothing to do, 1 could not answer (message says what
to do).
"""

from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from pathlib import Path


def run_git(arguments: list[str]) -> tuple[bool, str]:
    """Run git here and return (succeeded, its output or its complaint)."""
    completed = subprocess.run(["git", *arguments], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        return False, completed.stderr.strip()
    return True, completed.stdout.strip()


def fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def read_version() -> str | None:
    try:
        pyproject = tomllib.loads(Path("pyproject.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return None
    version = pyproject.get("project", {}).get("version")
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        return None
    return version


def main() -> int:
    version = read_version()
    if version is None:
        return fail("pyproject.toml has no project version like 1.2.3. Fix it, then push to main again.")
    tag = f"v{version}"

    succeeded, output = run_git(["fetch", "--tags", "--quiet", "origin"])
    if not succeeded:
        return fail(f"Could not fetch tags from origin: {output}. Re-run the release workflow.")

    succeeded, existing = run_git(["tag", "--list", tag])
    if succeeded and existing:
        print(f"{tag} already exists; nothing to tag.")
        return 0

    notes = ""
    succeeded, last_tag = run_git(["describe", "--tags", "--abbrev=0", "--match", "v*"])
    revision_range = f"{last_tag}..HEAD" if succeeded else "HEAD"
    succeeded, subjects = run_git(["log", "--merges", "--format=%s", revision_range])
    if succeeded:
        notes = subjects

    arguments = ["tag", "-a", tag, "-m", f"goodall {version}"]
    if notes:
        arguments += ["-m", notes]
    succeeded, output = run_git(arguments)
    if not succeeded:
        return fail(f"Could not make tag {tag}: {output}")
    # Pushing the one tag by name never touches a branch or another tag.
    succeeded, output = run_git(["push", "origin", f"refs/tags/{tag}"])
    if not succeeded:
        return fail(f"Made tag {tag} but could not push it: {output}. Re-run the release workflow.")
    print(f"Tagged and pushed {tag}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
