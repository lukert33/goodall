# The sample export

A sample of goodall's exports, made from an eval that never happened, so a
researcher can see what an export holds before recording anything.
`sample_export.py`, beside this file, builds it (Beads `goodall-l0f`).

## What it is

The made-up eval has one made-up person, two work blocks on one day in
November 2026 and two Claude Code sessions, one in each. In the first the
person approves one tool call and refuses another; in the second they ask
for release notes and give an email address, a phone number, a page
address, a home folder and a code name, the kinds of item redaction
replaces. There are three notes, one of them outside any work block. Every
name, account, project and prompt in it says "example" or "made-up", and
nothing in it was copied from a real eval.

The script writes that eval in a temporary folder, runs goodall's own
exports of it, the same commands a person runs, and deletes the folder.
While it runs, the home folder, Claude Code's and Codex's folders and
goodall's settings all point into that temporary folder, so nothing on the
Mac it runs on is read.

## Building it

From the repository's root, with goodall's optional `scout` extra:

```
uv run --extra scout python docs/export/sample_export.py <output folder>
```

The output folder must be new or empty. The script exits 0 when all three
exports were made, and 1 naming the one that failed.
`tests/export/test_sample_export.py` runs it and checks what each export
promises. Two runs differ only in when each export was built and which
versions of the Inspect packages made it.

## What is in it

| Folder | Made by | What it shows |
|---|---|---|
| `scout` | `goodall export scout` | The plain Scout export (`scout-export.md`): every prompt, reply and tool call in full, goodall's work block and note events, its actor labels and human actions, and the rules versions on every transcript. A note's words are left out. |
| `scout-redacted` | `goodall export scout --redact` | The same database after redaction policy version 0 (`redaction-rules.md`): the email address, phone number, page address, home folder name and code name are placeholders such as `[EMAIL_1]`, and the rest of each prompt is still there, because redaction matches patterns only. |
| `metadata` | `goodall export metadata` | The metadata export (`metadata-export.md`) at its lowest tier: times, durations and words from goodall's fixed lists, with sessions and work blocks numbered inside the export. No prompt, reply, note, path or original id. |
| `made-up-eval` | the script | The record repo and transcripts the three were built from, to compare with what each export kept. |

Open a Scout folder with `scout view -T <folder>`, or from Python with
`inspect_scout.transcripts_from("<folder>")`. The metadata folder is
`README.md` and `timeline.json`, readable as they are.

## What it cannot show

- **It is made up.** The transcripts were written by hand in the shape
  Claude Code writes, not by Claude Code, and no agent did any of it.
  Nothing in the sample is evidence about how any agent behaves.
- **It is one small eval.** Two sessions, fifteen timeline entries and
  one day. An export of real work is larger and less tidy.
- **Only Claude Code.** It has no Codex or Antigravity history and no
  ActivityWatch activity, so what an export holds of those is absent.
- **No projects.** The made-up sessions worked in a folder that exists on
  no Mac, so the metadata export places them in no project.
- **No evidence given by the person.** No incident file is given, so the
  evidence header at the top of each export says "not recorded" for what
  happened, and the higher tiers of the metadata export, which carry a
  person's own words, are not shown.
- **Not how well redaction works.** Redaction meets only the five items
  planted for it. What it misses in real text is in `redaction-rules.md`.
