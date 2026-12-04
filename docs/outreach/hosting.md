# Hosting and build

**Proposal: GitHub Pages, served from this public repository, from plain
HTML in `site/`. No site generator.**

- **Why plain HTML.** The site is three pages. A generator is a new
  dependency, which AGENTS.md ("Dependencies") allows only after the
  owner approves a request, and it would add a build step for no gain. The
  pages share one `site/style.css`. When there are enough pages that copying
  the header hurts, ask for a generator then.
- **Why GitHub Pages.** It costs nothing, the content is already public, it
  serves HTTPS on a custom domain, and it loads nothing from anyone else. The
  site never holds instance data (invariant 1), so nothing private can reach it.
- **Docs are linked, not copied.** `site/docs.html` links to the files on
  GitHub, so a page here cannot drift from the doc it points to.
  `tests/repository/test_site.py` fails when a linked file is renamed or
  removed.
- **Every claim is true as of the commit the site is built from.** Pages
  deploy from `main` only. A page that needs a claim that is not yet true
  waits for a feature request to land (see the issues linked in the pull
  request that added this note).

## What the owner decides

1. The domain (`domain-shortlist.md`).
2. Turning on Pages for the repository: Settings, Pages, Source "GitHub
   Actions".
3. Adding the publishing workflow below. It is held back from this pull
   request because `.github/` is the foundations seat's and every change
   there waits for the owner.

## The workflow, for review

Save as `.github/workflows/site.yml`:

```yaml
name: site
on:
  push:
    branches: [main]
    paths: [site/**]
permissions:
  contents: read
  pages: write
  id-token: write
concurrency:
  group: pages
  cancel-in-progress: false
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v3
        with:
          path: site
      - id: deployment
        uses: actions/deploy-pages@v4
```

Action versions here were chosen from memory, not checked today; the
foundations seat checks them and pins them before the workflow is added.

## Trade-off

GitHub Pages ties the site to GitHub. If goodall leaves GitHub, the site
moves with a copy of `site/` to any static host; nothing in it depends on
GitHub except links to the repository.
