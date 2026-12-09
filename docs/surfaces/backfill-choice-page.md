# The page for leaving projects out of a backfill (a stub)

**Not built yet.** This page shows what a backfill found on this Mac as
tick boxes, one row for each repository where you worked with Claude Code,
and one for the sessions goodall could not place in a repository. Ticking a
box does nothing, and the page says so at the top. To leave a folder out
today, use `goodall backfill --dry-run --exclude <folder>`.

Nothing in goodall opens the page yet. A sample copy, with made-up folders,
is kept beside this file for the backfill demo:

```
open docs/surfaces/backfill-choice-page-sample.html
```

It is written by `goodall.surfaces.backfill_choice_page`, and a test fails
when the copy and the code disagree. After changing the page, write the copy
again:

```
uv run python -c 'from goodall.surfaces import backfill_choice_page as page; page.write_sample_copy()'
```
