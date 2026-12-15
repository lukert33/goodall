# The design library and the design canvas

This folder shows how goodall looks and how its copy reads. Goodall's own pages are the one source: everything here
is built from them, with made-up data, by one command on a Mac with Chrome, Node 22 or later and Xcode's command
line tools.

```
uv run python scripts/design_library/build.py
```

| What | What it is for |
|---|---|
| [index.md](index.md) and `images/` | A picture of every screen, its state and how to reach it |
| [copy.md](copy.md) | Every screen's words as text |
| `canvas/` | Every screen as the owner edits it: one file per screen, and `canvas.json`, which lays them out |
| `proposals/` | Designs for screens goodall does not have yet |
| `sources.json` | What the library was built from, so a test can tell when a page changed and the library did not |

Run the command after changing a page, and commit what it writes with that change. A screen that looks the same
keeps its picture and its date. `tests/surfaces/test_design_library.py` fails until it has been run.

Nobody edits `canvas/`, `images/`, `copy.md` or `index.md` by hand: the next build would undo it.

## A round of edits

The canvas is a private Claude Design artifact of the owner's. They change words and styles there and leave sticky
notes. An edit stays private until it is brought in; after that it is as public as this repository. Only an agent
session can read and publish the canvas, so these steps are an agent's.

1. Save every file under the canvas's `project/` into a new folder outside the repository, keeping the file names.
2. List what the owner changed since the canvas was published:

   ```
   python3 scripts/design_library/canvas_files.py compare --live <that folder>
   ```

   Read every comment on the canvas as well: `compare` cannot see them. Use the tool that reads all of them
   (`read_all_comments`, which asks the owner first). `read_comments` returns only those sent to Claude, and an empty
   answer from it once hid twelve comments of the owner's.
3. Change goodall's real pages to match, run the build, and put both in one pull request. A changed word can come
   from a value goodall fills in, such as a count or the name of an app: change the sentence, not the value.
4. Once it is merged, save the canvas again, since the owner may have edited it meanwhile, and prepare the next version:

   ```
   git fetch origin
   python3 scripts/design_library/canvas_files.py prepare --live <folder> --output <new folder> --brought-in <file>
   ```

   Name with `--brought-in` each screen whose edits are now in goodall. It refuses, and writes nothing, while a
   screen holds an edit you have not named. It keeps the owner's own screens, sticky notes and moves.
5. Publish the files it lists to the canvas, and remove those it says to remove, against the version you saved in
   step 4. If the canvas changed in between, the publish is refused: go back to step 4.

A sticky note on the canvas says which commit it shows. `compare` needs it. The canvas can be behind `main` until
someone publishes it, and that note is how to tell.

## Words goodall fills in

Some words come from a list, such as the agent apps goodall reads. The page marks them with `data-filled-in`. On the
canvas they have a dotted underline, and in `copy.md` they read `{agent apps: Claude Code, Antigravity and Codex}`.
Edit the sentence around them and leave the marked words. The list is `src/goodall/surfaces/page_agent_apps.js`: an
agent app added there appears on every page that names them, and a test fails when a page types the names out itself.

## Parts to reuse

The canvas's page "Parts to reuse" shows the messages goodall's pages share, each with when to use it. The red error
mark means one thing: something goodall tried did not work. The screen is `scripts/design_library/parts.html`, in the
pages' own look. Add a part there when a second screen needs it.

## Proposals

A design for a screen that does not exist yet is one `.dc.html` file in `proposals/`, in the same format as the
files in `canvas/`. Run the build to put it on the canvas, on a page of its own. Delete it in the pull request that
builds the screen, so that a proposal is never mistaken for how goodall looks today.

When the owner draws a new screen on the canvas, `compare` lists it as new. Save it here.
