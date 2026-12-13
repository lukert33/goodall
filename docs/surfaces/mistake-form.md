# The mistake form, and `goodall mistake mark --page`

A **marked mistake** is your own account of something that went wrong
(ADR 0039, and `GLOSSARY.md`). You can mark one in Terminal with
`goodall mistake mark`, or on the **mistake form**, a page goodall opens in
your browser when you choose **Mark mistake…** from the menu bar icon
([menu-bar-icon.md](menu-bar-icon.md)). It works as the note form does
([note-form.md](note-form.md)): nothing is listening behind it, it loads
nothing from the internet, and the whole exchange is one small file your
browser saves (ADR 0012, ADR 0030).

```
goodall mistake mark --page   # opens the mistake form, waits, then marks the mistake
```

**Mark mistake…** runs exactly this, so you can also type it in Terminal.

## What the form asks

Your words about what went wrong, and nothing else. Marking a mistake in
the middle of the work asks for prose only (ADR 0039): who made it, what it
cost (its impact), where it was caught, where in the record it was made
(its mistake origin) and a postmortem summary all start as unknown, and are
added later with `goodall mistake change`.

The mistake is marked at the moment you chose **Mark mistake…** (when the
command started). The form shows that moment under the text box and does
not ask for it: the moment you noticed is the one worth keeping, however
long the words take. If a work block is being recorded at that moment, the
mistake names it, as `goodall mistake mark` does.

The text box has the focus when the form opens, and ⌘+Return saves from
anywhere on the form. The box is named for a screen reader by its visible
title, "What went wrong", and its help, and the moment is read with it.

The form also says, in plain words, that the other facts start as unknown
and can be added later with `goodall mistake change`, that every version is
kept with the first always holding these words, to allow the download the
first time, and what happens after **Save mistake**.

## What happens

1. Goodall writes the form, with a **one-time code** and the moment the
   command started in it, into a new folder only your macOS user account
   can open, and opens it with `open`.
2. You write what went wrong and press **Save mistake**, or ⌘+Return. The
   form checks your words as you type, with the same rules goodall uses.
3. Your browser saves them as `goodall-mistake.toml` in `~/Downloads`.
4. The waiting command finds the file, checks it carries the form's
   one-time code, and marks the mistake through the same functions as
   `goodall mistake mark` (`check_mistake_text` and `mark_mistake` in
   `src/goodall/capture/mistake_command.py`): the same checks, the same file
   in the record repo's `mistakes/` folder, the same commit, as the first
   version. Nothing is sent anywhere (ADR 0023).
5. Once the mistake is committed, goodall **deletes the downloaded file**,
   so your words are not left in Downloads (ADR 0030).

## When goodall refuses a mistake

The form checks for what goodall refuses, so this is rare: empty text,
text far too long, or something that looks like a secret, such as an API
key. An email address is fine: a marked mistake's prose may hold one, as a
note's may (ADR 0031). If goodall still refuses what the form saved:

- It says why in Terminal, and in a **notification**, "Mistake not saved",
  because from the menu bar no Terminal is in sight.
- It deletes the file it refused: the form still holds your words.
- When you can fix it on the form, goodall **keeps waiting**: change your
  words and press Save mistake again. The mistake is still marked at the
  moment you chose **Mark mistake…**.
- When the problem is not in your words (the record repo cannot be found,
  or git will not commit), the command ends with exit code 1, so the menu
  shows that **Mark mistake…** did not work. The notification says why in a
  few words and points at the full message: the menu bar icon's log,
  `~/Library/Logs/goodall/menu-bar-icon.log`, or `goodall mistake mark
  --page` run in Terminal. When git refuses the commit, goodall takes the
  mistake's file away again, so marking again is the retry. Only if it
  cannot take it away does the mistake stay in the record repo
  uncommitted; then the notification is "Mistake not committed", so you
  do not mark it twice.

## While it waits

As for the note form: it looks in `~/Downloads` once a second for up to 60
minutes, reminds you every 10 minutes in Terminal, and stops at Control-C.
When the wait runs out nothing is marked, the command ends with exit code 1,
and **Mark mistake…** comes back in the menu. A form closed without saving
leaves the command waiting; choose **Mark mistake…** again and goodall opens
a new form, marked at that moment, and the earlier command ends by itself. A mistake file from an earlier form
carries another code, so goodall leaves it alone and says so once.

## The saved file

```toml
# A marked mistake from goodall's mistake form. Goodall records it and then deletes this file.
schema_version = 1
one_time_code = "0123456789abcdef"
text = """
The agent pushed to main without asking, and I approved the prompt without reading it."""
```

There is no moment in the file: goodall already knows when the form opened.

## What `--page` does not take

`goodall mistake mark --page` takes no text and no `--json`: the form asks
for the words, and it is for a person at a browser. Given either, it opens
nothing and exits with code 2. Like `goodall mistake mark`, it opens
nothing from inside Claude Code: a marked mistake is your own account.

## Where the code is

`src/goodall/surfaces/mistake_form.py` runs the command;
`src/goodall/surfaces/mistake_form.html` is the form, and
`src/goodall/surfaces/mistake_form_mistake.js` its checks and the file it
saves. The secret patterns the form checks for are in
`src/goodall/surfaces/page_secrets.js`, shared with the note form. What it
shares with goodall's other pages (the one-time code, the private folder,
the look and the wait on the Downloads folder) is in
`src/goodall/surfaces/pages.py`.

## Checking the form by hand

The tests run the form's checks and the file it saves with the JavaScript
macOS comes with (`tests/surfaces/test_mistake_form_script.py`), and check
the names a screen reader finds
(`tests/surfaces/test_mistake_form_accessibility.py`). They cannot see a
browser save the file. **Not yet confirmed** in a real browser:

- [ ] Choose **Mark mistake…**. The form opens in Safari and in Chrome,
      light and dark, with the text box ready for typing and the moment you
      chose the item under it.
- [ ] Press Save mistake. The file arrives in `~/Downloads` named
      `goodall-mistake.toml`, and is gone a second or two later; `goodall
      mistake list` shows the mistake, marked at the moment you chose the
      item, not when you saved.
- [ ] Write `sk-ant-` followed by forty letters: the form says to take out
      the secret and does not save.
- [ ] With VoiceOver on (⌘+F5), the text box is announced as "What went
      wrong" with its help and the moment.
