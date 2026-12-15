#!/usr/bin/env python3
"""Release workflow step: tag the version in pyproject.toml if it has no tag.

Why this exists. A patch or minor release needs nobody's approval, so nothing
after the merge should need the owner (docs/agents/release.md). The `release`
workflow runs this on every push to main, and its pull request job runs it
with `--check` so a wrong version number is caught before it merges.

Who calls it. `.github/workflows/release.yml`, from a checkout with its full
history and tags:

    python3 .github/scripts/tag_release.py                   # tag and push
    python3 .github/scripts/tag_release.py --check           # judge only
    python3 .github/scripts/tag_release.py --approved-major  # allow a major step

The version rule (the owner's words, 2026-12-15: "Only patches and minor
version increments allowed without my approval"). A new tag is exactly one
step above the newest `v*` tag: the next patch (0.1.0 to 0.1.1), the next
minor with the patch reset (0.1.4 to 0.2.0), or, with approval, the next major
with minor and patch reset (0.9.3 to 1.0.0). A lower version, a skipped
number, or a minor step that keeps its patch is refused. Any version whose tag
already exists is left alone, which is what makes re-running a push safe.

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

- Approval for a major step is not something the script can read from the
  repository, because an agent can edit anything in a pull request. The
  workflow passes `--approved-major` only from a job that runs in the GitHub
  environment `major-release`, whose required reviewer is the owner; GitHub
  holds that job until they approve it in the Actions tab.

Exit codes: 0 tagged, checked ok, or nothing to do; 1 the version is wrong or
git failed (message says what to do); 3 a major step that needs the owner's
approval, so nothing was tagged.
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


def parse_version(text: str) -> tuple[int, int, int]:
    major, minor, patch = text.split(".")
    return int(major), int(minor), int(patch)


def newest_tag_version(tag_names: list[str]) -> tuple[int, int, int] | None:
    """The highest version among tags named v<MAJOR>.<MINOR>.<PATCH>; other tags are ignored."""
    versions = []
    for tag_name in tag_names:
        if re.fullmatch(r"v\d+\.\d+\.\d+", tag_name):
            versions.append(parse_version(tag_name[1:]))
    if not versions:
        return None
    return max(versions)


def judge_step(newest: tuple[int, int, int] | None, new: tuple[int, int, int]) -> str:
    """Say what kind of step `new` is from the newest tag: first, patch, minor, major or a refusal.

    A refusal starts with "refuse:" and says what to do.
    """
    if newest is None:
        return "first"
    text = ".".join(str(number) for number in newest)
    major, minor, patch = newest
    if new <= newest:
        return (
            f"refuse: {'.'.join(str(n) for n in new)} is not above the newest tag v{text}. Raise the version above it."
        )
    if new == (major, minor, patch + 1):
        return "patch"
    if new == (major, minor + 1, 0):
        return "minor"
    if new == (major + 1, 0, 0):
        return "major"
    return (
        f"refuse: {'.'.join(str(n) for n in new)} skips a number after the newest tag v{text}. "
        f"Use {major}.{minor}.{patch + 1} (patch) or {major}.{minor + 1}.0 (minor); a major step is {major + 1}.0.0."
    )


def main() -> int:
    arguments = sys.argv[1:]
    check_only = "--check" in arguments
    approved_major = "--approved-major" in arguments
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

    succeeded, tag_list = run_git(["tag", "--list", "v*"])
    if not succeeded:
        return fail(f"Could not list tags: {tag_list}")
    step = judge_step(newest_tag_version(tag_list.split()), parse_version(version))
    if step.startswith("refuse:"):
        return fail(f"Version {step[len('refuse: ') :]}")
    if step == "major" and not approved_major:
        print(
            f"{tag} is a major step. It needs the owner's approval: the owner approves the "
            "`major-release` deployment of this workflow run in the Actions tab. Nothing was tagged.",
            file=sys.stderr,
        )
        return 3
    if check_only:
        print(f"{tag} is a valid {step} step.")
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
