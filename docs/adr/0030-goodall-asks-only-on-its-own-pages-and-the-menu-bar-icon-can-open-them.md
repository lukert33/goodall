# Goodall asks only on its own pages, and the menu bar icon can open them

Goodall asks a person for answers only on a page it writes and opens in their browser, with nothing listening behind it (ADR 0012); the setup page was the first, and the note form behind the menu bar icon's **Add note…** is the second. The terminal still never asks a question, and the menu bar icon still asks nothing itself: an item that needs answers runs one goodall command, which opens a page and waits for the file it saves, as **Settings…** already does (ADR 0024). We chose a page over a dialog drawn by the Swift helper, which would be quicker to reach, because a dialog would put asking and its logic into the helper, and a page needs nothing installed, lets goodall shape the whole experience, and reuses the setup page's parts: the one-time code, the private folder the page is written to, and the wait on the Downloads folder. We rejected a small local server behind the page for the reasons in ADR 0012.

## Consequences

- Invariant 9 in `AGENTS.md` says "goodall's pages" where it said "the setup page".
- A page that saves the person's own words, such as a note, leaves no copy behind: once goodall has committed the note to the record repo it removes the file the browser saved, so the record repo holds the only copy. The setup page's answers file is still left where the browser saved it, because it holds no prose and is the person's to reuse.
