# Fixtures from real records, scrubbed

Goodall's tests mostly run over records a person made up, so they check the
shapes we guessed. `tests/fixture_scrubber.py` cuts small fixtures out of an
eval's real records and scrubs them, so the shapes come from the apps
themselves (goodall-acp.14, "Harvest a diverse set of test fixtures from
the domain-naming work block"). This page gives its rules and how a harvest
runs. The module's docstring gives the same rules in less space.

## How a harvest runs

1. The records stay where they are, on the Mac. Nothing read from them goes
   into the repository until the owner has looked at it.
2. Write a plan (below) next to the review folder, outside the repository.
   The plan holds the private names, so it stays on the Mac too.
3. Run, from the repository:

   ```
   python3 tests/fixture_scrubber.py <plan.toml> --source <records folder> --output <new review folder>
   ```

   The output folder must not exist yet. Beside it the scrubber writes
   `<output>.kept-values.txt`: every value and key it kept as it was, apart
   from ids and times. Each fixture is a folder named
   after it, holding its files at the same paths they had in the records
   folder, with stand-ins in place of private names. A fixture of a log
   directory can therefore be handed to goodall's readers as a log
   directory.
4. The owner reads the kept-values list first, since that is where a
   private word could pass every rule, and then the scrubbed files. Only after that can a fixture be
   committed under `tests/fixtures/`, a branch and a draft pull request
   included, because the repository is public.

## The plan

```toml
salt = "<random words, the same for every harvest>"
# Names to search for after scrubbing, besides those found by the scrubber.
forbidden = ["A Person's Name"]

[stand_ins]
"private-account" = "example-eval"
"person" = "ada"
"Their-Mac.lan" = "example-mac"

[[fixtures]]
name = "codex_short_turn"
[[fixtures.files]]
source = "log-directory/codex/sessions/2026/01/02/rollout-....jsonl"
lines = [[1, 1], [409, 420]]   # optional: 1-based, inclusive; JSON Lines and text only, refused for .json

[[fixtures]]
name = "antigravity_chunks"
[[fixtures.files]]
source = "log-directory/gemini/antigravity/brain/<id>/.system_generated/logs/chunks/transcript_full"
```

A `source` that is a folder is a folder of numbered chunk files, scrubbed as
one file (below).

## What is kept, and what is replaced

Kept as it is:

- every key, the nesting and order of everything, numbers, booleans, nulls;
- ids and times, under any key: UUIDs, hex ids, ids such as `call_<hex>`,
  work block ids (after stand-ins), dates and times, numbers written as text.
  These are the real ids: a conversation's, a thread's, a turn's. They name
  nothing outside the records, but they are real;
- the names of kinds, under the keys listed in `KEPT_NAME_KEYS` (`type`,
  `role`, `source`, `status`, a tool's `name`, `model`, and so on), when the
  value has no spaces and names no site;
- application names under `app` and Codex's `originator`, which Codex's
  actor labels read (`goodall.attribution.actor_labels_codex`: without it,
  every typed prompt would be read as a scripted one);
- the folders of a path that say where a record lives (`Users`, `.codex`,
  `brain`, `activitywatch`, a part that is a date, a time, a number or an
  id) and the file names of the layouts goodall copies
  (`aw-watcher-window_<host>.json`, `rollout-<time>-<id>.jsonl`,
  `transcript_full.jsonl`, `output.txt`).

Replaced:

- the ids of a real account, person or Mac, under the keys in
  `REPLACED_ID_KEYS` (`device_id`, `creator_account_id`, `client_id` and
  others): by another id of the same shape, the same one wherever it
  appears;
- every other text, by placeholder text of the same shape: the same length,
  the same spaces, line breaks and punctuation, a random letter of the same
  case for each letter and a random digit for each digit. A text replaced
  in the same way, by the same plan, gives the same placeholder (it is
  seeded by the salt and the text), so a prompt that appears in two records
  still matches. A path is replaced part by part, so the same words as a
  path and as text give different placeholders;
- each other part of a path, one part at a time, keeping its file extension,
  so two paths that shared a folder still share it;
- private names, by their stand-ins, everywhere, keys included;
- the fixture's own file paths, by the same rules as a path inside a
  record, so a file an agent named (`scratch/check_names.py`) has the same
  placeholder on disk as in the transcript that names it;
- any kept name or key that holds a URL, an email address or a domain.

A string that holds a JSON object or array (Codex's tool `arguments`, and
some of its keys) is scrubbed inside and written back as JSON. A line of a
JSON Lines file that does not parse is replaced like text, so it still does
not parse.

### Chunks

Antigravity keeps a conversation's steps in numbered chunk files too, and
one step can be cut across two of them: the first file ends in the middle
of a line. The scrubber joins a folder of chunks, scrubs the lines, and cuts
them again in the same line at the same place, or at the line's end when the
scrubbed line came out shorter. Joined, the scrubbed chunks are still whole
steps.

## The check before anything is written

The scrubber lists every name that must not survive: the plan's stand-ins
and `forbidden` names, every URL host and email address in the source files,
and every word in them ending in a common domain ending (`.com`, `.ai`,
`.life` and others in `COMMON_TOP_LEVEL_DOMAINS`). Each written file, and
its path, is searched for every one of them, as a whole word, ignoring case.
One found anywhere and nothing is written: the scrubber names the name and
the file, and stops. A placeholder whose random letters spell a listed name
has those letters drawn again.

## What a placeholder still shows

This is a privacy caveat, not only a matter of format. A placeholder keeps
each word's length, its capital letters and its punctuation, so a short
text is partly readable by its shape: a bolded 12-letter word ending in a
3-letter domain ending, a window title as long as the app's own name, a
time zone shaped `Xxxxxx/Xxxxxx`. Read short values with that in mind.

## Where the rules can let a private word through

Checked on made-up input. None of these occurs in the first harvest, but a
later one could meet them, Claude Code's records above all:

- Any value without spaces under a kept key, at any depth, is kept: a
  brand as a tool's `name`, a `reason` or a `status`, or a dotted name
  whose ending is not a common domain ending. The kept-values list is the
  check for this, and the plan's `forbidden` list should name the brands
  and domains the work considered.
- A key is kept unless it is a path, a site or JSON: a map keyed by file
  names (Claude Code's `trackedFileBackups`) or by anything a person
  chose keeps those names. They appear in the kept-values list.
- Ids and numbers are kept under any key: a secret written as hex or as
  `sk_<hex>`, a phone number, a birth date.
- Stand-ins and the final check match whole words, so `Pats-MacBook-Pro`
  survives a stand-in for `pat`. Give each form as its own stand-in.
- Claude Code's links and kinds are not all listed yet: `tool_use_id`,
  `subtype`, `stop_reason`, `userType`, `entrypoint`, `permissionMode` and
  others would be replaced, which breaks the pairing of a call and its
  result. The first Claude Code harvest adds them to `KEPT_NAME_KEYS`.

## What the scrubber cannot do

- It cannot read a database (`.db`, `.sqlite`): Antigravity's
  `conversations/<id>.db` is left out of every fixture.
- It reads TOML and Antigravity's `.pbtxt` as plain text, which would turn
  their keys into placeholders; leave them out.
- JSON is written back by Python's `json`: values are the same, but a
  string holding pretty-printed JSON comes back on one line, `1.50` comes
  back as `1.5`, a tab-indented file loses its tabs, and `\r\n` line endings
  in JSON Lines become `\n`. Over the first harvest's records, every line
  and file came back byte for byte apart from the scrubbed values.
- A text that contained another (a file's content and the `old_string` of
  an edit to it) no longer does once both are scrubbed: each whole string
  gets its own placeholder. A test of that needs a fixture made by hand.
- A hash or name computed from a path or a text (Claude Code's file-history
  backup names) is not computed again. No harvest so far has needed it; the
  first harvest of Claude Code records will.
- A domain with an ending not in the list, written without `https://`, is
  replaced wherever it is text, but the final check would not catch it in a
  kept value. The kept-values list and the owner's review are the last
  check.
