# Releasing goodall

Only the owner tags a release. No agent and no factory step tags, pushes a
tag or publishes anything; an agent prepares the pull request below.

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
2. After it merges, the owner pulls `main` and checks `goodall --version`
   prints the new number.
3. The owner writes the release notes as the tag message: the titles of the
   pull requests merged since the last tag
   (`git log --merges --format=%s <last tag>..main`). There is no changelog
   file.
4. The owner tags and pushes the tag:

   ```
   git tag -a v0.1.0 -m "goodall 0.1.0" -m "<merged pull request titles>"
   git push origin v0.1.0
   ```
