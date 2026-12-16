# Releasing goodall

A patch or minor release needs nobody's approval: merging its pull request
is enough, and the `release` workflow (`.github/workflows/release.yml`) tags
the merge. A major release needs the owner. No agent and no factory step tags
or pushes a tag by hand.

## Scheme

Semantic versioning, `MAJOR.MINOR.PATCH`. The major number stays 0 until
goodall reaches version 0.9, as the docs already say. A tag is `v` plus the
number (`v0.1.0`), annotated, on a commit of `main`.

A release is always one step above the newest tag, and a lower, repeated or
skipped number is refused (the owner, 2026-12-15: "Only patches and minor
version increments allowed without my approval"):

- **Patch** (`0.1.0` to `0.1.1`): a fix, or a change nobody has to relearn.
  Anything that behaves as before.
- **Minor** (`0.1.4` to `0.2.0`, the patch resets to 0): something new a
  person can use or must know about: a command, a setting, a screen, a change
  to what is recorded or exported.
- **Major** (`0.9.3` to `1.0.0`): needs the owner. The workflow tags it only
  after the owner approves the `major-release` deployment on the workflow run
  in the Actions tab. That approval is a GitHub setting no pull request can
  touch, so an agent cannot supply it.

## Where the number lives

`pyproject.toml` (`version`), `goodall.__version__` in
`src/goodall/__init__.py`, and the `goodall` entry in `uv.lock`. They always
match: `tests/repository/test_version_numbers.py` fails when they differ.

## Steps

1. In one pull request, change all three to the new number. A pull request
   that changes only goodall's own version by a patch or minor step does not
   wait for the owner; anything else in it, `uv.lock` apart from that
   version line included, does (AGENTS.md, "Git").
2. On the pull request, the `check-version` job runs
   `.github/scripts/tag_release.py --check` and fails when the number is not
   one step above the newest tag. It tags nothing and holds no write token.
3. After the merge, on the push to `main`, the `release` workflow runs
   `.github/scripts/tag_release.py`. If `v<version>` has no tag, it makes
   the annotated tag on that commit and pushes it. The tag message is the
   titles of the pull requests merged since the last tag. There is no
   changelog file. An existing tag is never moved: a merge at a version that
   is already tagged changes nothing. For a major step it tags nothing and the
   `tag-major` job waits for the owner.
4. Check that the tag appeared (`git ls-remote --tags origin`). If the
   workflow failed, its message says why; fix the version in a new pull
   request, or re-run the workflow from the Actions tab if git failed.

The owner sets up the `major-release` environment once (Settings,
Environments, required reviewer: themselves). Until it exists, GitHub makes
it with no reviewer, which would not hold a major step, so a major release
must wait until it is set up.

Only the `tag` and `tag-major` jobs hold `contents: write`, and they run only
on a push to `main`, so a pull request's code never has a write token.
