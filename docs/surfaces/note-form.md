# The note form, and `goodall annotate --page`

A **note** is your own account of a moment in the work: what happened, and
who proposed or decided what (ADR 0029). You can write one in Terminal with
`goodall annotate`, or on the **note form**, a page goodall opens in your
browser when you choose **Add note…** from the menu bar icon
([menu-bar-icon.md](menu-bar-icon.md)). Like the setup page, the form has
nothing listening behind it and loads nothing from the internet; the whole
exchange is one small file your browser saves (ADR 0012, ADR 0030).

```
goodall annotate --page   # opens the note form, waits, then records the note
```

**Add note…** runs exactly this, so you can also type it in Terminal.

## What happens

1. Goodall writes the form, with a **one-time code** in it, into a new
   folder only your macOS user account can open, and opens it with `open`,
   so it appears in your default browser. The moment the form opened is
   written into it too.
2. You write the note and press **Save note**, or ⌘+Return. The form
   checks your note as you type, with the same rules goodall uses.
3. Your browser saves the note as `goodall-note.toml` in your **Downloads
   folder**, `~/Downloads`.
4. The waiting command finds the file, checks it carries the form's
   one-time code, and records the note exactly as `goodall annotate` does:
   the same checks, the same file in the record repo's `notes/` folder, the
   same commit. Nothing is sent anywhere (ADR 0023).
5. Once the note is committed, goodall **deletes the downloaded file**, so
   your words are not left in Downloads (ADR 0030).

Goodall removes the form and its folder when it ends. A browser tab that
still shows the form keeps it; close it when you are done.

## What the form asks

Two things, and nothing else (ADR 0029):

- **Your note**, in a text box that has the focus when the form opens. It
  may not be empty.
- **The moment it is about**, on this Mac's clock. It starts at the moment
  you chose **Add note…** (when the command started) and can move earlier,
  never later: buttons move it back 1, 5 or 15 minutes, and **When I opened
  this form** puts it back. You can also type a date and time. A line under
  it says the moment in words, and how many minutes before you opened the
  form it is.

There is no field for an agent session, a category, a decision or who
proposed it: say those in the note itself. The work block is found from the
moment, as for `goodall annotate`.

The form also says, in plain words:

- a note is never edited; to correct the record, add a new note;
- the first time, your browser may ask whether the page may download a
  file; allow it, because that file is how the note reaches goodall;
- what happens after Save note, as in the steps above.

Every field is named for a screen reader by its visible title and help, as
on the setup page.

## When goodall refuses a note

The form checks for what goodall refuses, so this is rare: an empty note,
one far too long, something that looks like a secret, such as an API key,
or a moment later than when the form opened. An email address is fine: a
note's prose may hold one (ADR 0031), and the Scout export leaves a note's
prose out until goodall's redaction policy exists. If goodall still refuses what the form saved:

- It says why in Terminal, and in a **notification**, "Note not saved",
  because from the menu bar no Terminal is in sight and the page cannot
  show goodall's answer ([menu-bar-icon.md](menu-bar-icon.md),
  "Notifications").
- It deletes the file it refused: the form still holds your text.
- When you can fix it on the form, goodall **keeps waiting**: change the
  note and press Save note again. Your browser saves the second file as
  `goodall-note (1).toml` or `goodall-note-2.toml`, and goodall finds that
  too.
- When the problem is not in the note (the record repo cannot be found, or
  git will not commit), the command ends with exit code 1, so the menu shows
  that **Add note…** did not work. The "Note not saved" notification still
  appears, says why in a few words, and points at the full message: the
  menu bar icon's log, `~/Library/Logs/goodall/menu-bar-icon.log`, or
  `goodall annotate --page` run in Terminal. Copy your note from the form
  and write it with `goodall annotate` once that is fixed. A note
  that was written into the record repo but not committed ends it too, with
  a "Note not committed" notification: the note is in the record repo, for
  you to commit by hand.

## While it waits

- It looks in `~/Downloads` once a second, for up to 60 minutes, the same
  limit as the setup page, so a form left open while you were called away
  still works when you come back. It says every 10 minutes that it is still
  waiting.
- When the wait runs out, nothing is recorded, the command ends with exit
  code 1, and goodall says so: in Terminal, or in the menu bar icon's log.
  **Add note…** comes back in the menu.
- **A form closed without saving** leaves the command waiting, since the
  page is a file and goodall cannot see it close. Choose **Add note…**
  again: it opens a new form, and the earlier command ends by itself,
  saying a newer note form was opened and recording nothing from it.
- **Control-C** stops it at any moment, recording nothing.
- **A note file from an earlier form** lying in `~/Downloads` carries
  another code, so goodall leaves it alone and says so once. It holds the
  text of a note that was never recorded: delete it, or record it with
  `goodall annotate --file`.

## If your browser saves somewhere else

A page opened from a file can only hand the browser a download; no browser
lets it choose the folder. If your browser asks where to save, choose
Downloads. If it saved the file somewhere else, move it into `~/Downloads`
while goodall waits.

## The saved file

```toml
# A note from goodall's note form. Goodall records it and then deletes this file.
schema_version = 1
one_time_code = "0123456789abcdef"
occurred_at = 2026-12-01T14:00:37Z
text = """
The agent proposed dropping the failing test; I said no and asked it to find the cause."""
```

`occurred_at` is in UTC. The file is TOML, like the setup page's answers
file, rather than JSON, because Safari opens downloaded JSON and text files
by itself unless told not to, which would put your note on screen in another
app.

## What `--page` does not take

`goodall annotate --page` takes no text, no `--file`, no `--at` and no
`--json`: the form asks for the text and the moment, and it is for a person
at a browser. Given any of them, it opens nothing and exits with code 2.
Like `goodall annotate`, it opens nothing from inside Claude Code: a note is
your own account.

## Where the code is

`src/goodall/surfaces/note_form.py` runs the command; `src/goodall/surfaces/note_form.html` is
the form, and `src/goodall/surfaces/note_form_note.js` its checks and the file it
saves. What it shares with the setup page (the one-time code, the private
folder, the look and the wait on the Downloads folder) is in
`src/goodall/surfaces/pages.py`.

## Checking the form by hand

The tests run the form's checks and the file it saves with the JavaScript
macOS comes with (`tests/surfaces/test_note_form_script.py`), and check the names a
screen reader finds (`tests/surfaces/test_note_form_accessibility.py`). They cannot
see a browser save the file. **Not yet confirmed** in a real browser:

- [ ] Choose **Add note…**. The form opens in Safari and in Chrome, light
      and dark, with the text box ready for typing.
- [ ] Press Save note. The file arrives in `~/Downloads` named
      `goodall-note.toml`, not `goodall-note.toml.txt`, and is gone a second
      or two later. Note whether the browser asked to allow the download.
- [ ] Write a note with an email address in it: it saves and is recorded.
      Write one with `sk-ant-` followed by forty letters: the form says to
      take out the secret and does not save.
- [ ] With VoiceOver on (⌘+F5), the text box is announced as "Your note"
      with its help, and the moment box as "The moment it is about".
