# Files goodall cannot rebuild are upgraded on read, and never rewritten

When the shape of a file goodall cannot rebuild changes, the file keeps the shape it was written in, and goodall upgrades it in memory each time it reads it. This covers record repo records, local settings, the eval config, bookkeeping in the log directory, and a judgmental analysis layer's kept runs (ADR 0026). Each such file carries the version of its shape. A reader accepts that version and every older one: for each step it runs one documented function that turns the older shape into the next. A file with a newer version than the reader knows is refused, with a message saying to update goodall. Files that can be rebuilt, such as the timeline, a factual layer's database and a Scout export, are rebuilt when their version changes, and need neither migrations nor upgrades. We rejected Rails-style migrations, which rewrite files in place, because most of what goodall keeps is closer to a historical document than to an application's live data. A record, or a judgmental layer's run that others may contest (ADR 0027), should stay as it was written, so that what was published can be checked against what is on disk. Git history would show a rewrite, but every reader of the record would then have to trust that the rewrite changed nothing that mattered. The cost we accept is that each old shape is read forever, by a small function per step.

## Consequences

- Records stay as written, as ADR 0003 and ADR 0014 already require. No goodall command rewrites a file only to bring its shape up to date.
- A new shape raises the file's version number. The step function and a test reading a file of the older version arrive in the same commit.
- Code past the reader sees only the current shape. Old shapes live only in the step functions.
- The first instance is records schema version 2, which renames references to the `<thing>_id` names in `AGENTS.md`. Version 1 records are read and upgraded, never rewritten.
- An export writes the current shape. It is a new file, and it is stamped with the versions it used (ADR 0017).
