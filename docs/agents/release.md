# Releasing goodall

The owner's only step is merging the pull request below. No agent and no
factory step tags, pushes a tag or publishes anything; the `release` workflow
(`.github/workflows/release.yml`) tags the merge.

## Scheme

Semantic versioning, `MAJOR.MINOR.PATCH`. The major number stays 0 until
goodall reaches version 0.9, as the docs already say. A tag is `v` plus the
number (`v0.1.0`), annotated, on a commit of `main`.

## Where the number lives

`pyproject.toml` (`version`), `goodall.__version__` in
`src/goodall/__init__.py`, and the `goodall` entry in `uv.lock`. They always
match: `tests/repository/test_version_numbers.py` fails when they differ.

## Steps

1. In one pull request, change all three to the new number. It touches
   `pyproject.toml`, so it waits for the owner (AGENTS.md, "Git").
2. The owner merges it. That is the whole approval.
3. On the push to `main`, the `release` workflow runs
   `.github/scripts/tag_release.py`. If `v<version>` has no tag, it makes
   the annotated tag on that commit and pushes it. The tag message is the
   titles of the pull requests merged since the last tag. There is no
   changelog file. An existing tag is never moved: a merge at a version that
   is already tagged changes nothing.
4. Check that the tag appeared (`git ls-remote --tags origin`). If the
   workflow failed, re-run it from the Actions tab; its message says why.

The workflow holds `contents: write` and nothing more, and runs only on a
push to `main`, so a pull request's code never has a write token.
