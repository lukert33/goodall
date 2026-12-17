# Redaction rules, version 0

`goodall export scout --redact` builds a second Scout database in which
text that matches a pattern is replaced by a placeholder. The rules are
`REDACTION_POLICY_VERSION` in `src/goodall/export/redaction.py`; change both
together and raise the version (ADR 0017).

**Version 0 matches patterns only. It misses names and context. Read a
redacted export before sharing it.** It does not understand what it reads.
It finds text with a shape it knows, and the terms a person lists. A
redacted export is not anonymous and is not safe to share unread: see
"What version 0 misses" below, and
`docs/research/privacy/wildchat-redaction-case-study.md` for what happened
to a public dataset that relied on pattern rules.

## What it replaces

| Rule | Finds | Becomes |
|---|---|---|
| Secrets, in a known key format | The key formats in `src/goodall/core/quoting.py` (Anthropic, OpenAI, GitHub, AWS access key ids, Slack, Google, 1Password, JSON Web Tokens), and a PEM private key from its first line to its last | `[SECRET_n]` |
| Secrets, named like a secret | The value given to a name holding `password`, `passwd`, `pwd`, `passphrase`, `secret`, `token`, `api_key`, `access_key`, `private_key` or `credential` (`DB_PASSWORD=...`, `"api_key": "..."`), when it is 6 characters or longer; the whole of a text or whole number, 6 characters or longer, held under a dictionary key with such a name (`{"password": "..."}` in a tool's arguments), or anywhere inside a dictionary or list under such a key (`{"password": {"value": "..."}}`), or as the `value` beside a `name` or `key` with such a name (`{"name": "DB_PASSWORD", "value": "..."}`), whose name stays readable. Every such name above a value is asked, and one is enough: digits under `token_request` alone are a count, but under `{"token_request": {"password": ...}}` they are replaced; what follows `Authorization: Bearer`, `Basic` or `Token`; and `Bearer` followed by 16 or more characters | `[SECRET_n]` |
| Secrets, by shape alone | Any run of 20 or more letters, digits, `-`, `_` and `+` that holds both a letter and a digit | `[SECRET_n]` |
| Email addresses | The shape of the email pattern in `src/goodall/capture/records.py`, written again in `src/goodall/export/redaction.py` so that long runs of text are quick to read; change both together | `[EMAIL_n]` |
| Phone numbers | Three written forms: `+` and a country code (`+44 7700 900123`); North American (`202-555-0143`, `(202) 555-0143`, `202.555.0143`); and starting with `0` with spaces or hyphens (`020 7946 0958`) | `[PHONE_n]` |
| Card numbers | 13 to 19 digits, alone or in groups parted by single spaces or hyphens, that pass the Luhn check, in a text or stored as a whole number | `[CARD_n]` |
| IP addresses | IPv4 and IPv6 addresses, except this Mac's own (`127.0.0.1`, `::1`) and `0.0.0.0` | `[IP_n]` |
| URLs | Anything with a scheme and `://`. The scheme and host (and port) are kept; the path, query and fragment become `[PATH]`; a user name and password before the host are dropped. A short git remote (`git@host:owner/repository.git`) keeps its host | `https://host/[PATH]` |
| Home folders | The user name after `/Users/` and `/home/`, after `\Users\`, and in the folder names Claude Code makes from a path (`-Users-name-...`). `/Users/Shared` is kept | `/Users/[USER]/` |
| Your term list | Every term in `redaction-terms.txt`, in any case, wherever it appears, even inside a longer word | `[TERM_n]` |
| Embedded files | A `data:` URL holding base64, and any run of 200 or more base64 characters: screenshots and attached files, which no pattern can read | `[DATA]` |

A numbered placeholder is the same for the same value everywhere in one
export: `[EMAIL_1]` is one address in every transcript. Email addresses and
terms are compared without regard to case, and phone and card numbers by
their digits. The numbers mean nothing in another export.

## Your term list

`redaction-terms.txt` in the record repo, beside `eval.toml`. One term per
line; a line starting with `#` and a blank line are ignored.

```
# Customers and code names
Zebra Mills
Project Halibut
```

This is the only way version 0 replaces a name. Write each spelling you
use: `Zebra Mills` does not find `Zebra-Mills` or `ZebraMills`. A short
term also matches inside longer words, except the fixed words of
Inspect's format and its timestamps, described below. Without the file,
the export still runs and says where the file goes. A file that is there and cannot be read
stops the export.

## What version 0 misses

Each of these is in the test corpus as a known miss
(`KNOWN_MISSES` in `tests/export/redaction_corpus.py`), and a test checks it
is still missed, so this list stays true.

- **Names**: of people, companies, products and projects, unless they are in
  your term list, spelled the same way.
- **Anything private that only context reveals**: a health detail, a
  dispute, where someone lives, what a customer said, a street address.
- **Secrets with no pattern**: a short password with no name beside it; a
  password given to a command (`curl -u name:password`, or `--password`
  and the password as two items of a command's list of arguments); a key made only of
  letters, slashes and plus signs with no name beside it; a card number
  stored as a number with a decimal point (`4111111111111111.0`).
- **Identifiers written differently**: an email address in words ("ada at
  example dot com"); in an address that follows another with no space
  between, anything more than 64 characters before its `@`; a phone number with no separators or in words; a web
  address with no scheme (`example.com/customers/zebra`); a hardware (MAC)
  address.
- **The user name outside a home folder path**: alone in a sentence, or in a
  URL's host. A home folder whose name has a space is only half
  replaced.
- **What it keeps on purpose**: the host of every URL, which can name a
  customer or an internal system; ids, model names, timestamps and all of
  goodall's metadata (the eval's name, contributor ids, workstreams, work
  block ids); the names of dictionary keys, such as a tool's argument
  names; and the shape of the work: when each event happened, which tools
  ran, how long texts are.
- **Writing style.** Text with every identifier replaced can still be tied
  to its author by how it is written (the case study above, section 3d).

Its recall has been measured only on a made-up corpus (below), never on
real conversations, and nobody has yet reviewed a real redacted export by
hand.

## What it replaces that is not private

Where a rule has to guess, it guesses toward replacing.

- Commit ids, session ids, long file names with a digit, and model names
  inside text all become `[SECRET_n]`, because they look like keys. The
  export's output counts these apart, as "long runs of letters and digits".
- A value after a name such as `token` or `password` is replaced even when
  it is code (`password = read_password()`).
- Everything inside a dictionary under a name like a secret is replaced
  when it is 6 characters or longer, settings and counts among them
  (`{"password": {"token_count": 12345678}}`).
- About one 13-to-19-digit number in ten passes the Luhn check by chance
  and becomes `[CARD_n]`, a time in milliseconds stored as a number among
  them. A version string with four parts (`1.2.3.4`)
  becomes `[IP_n]`.

Fields that are ids by their name (`id`, `uuid`, `model`, and names ending
in `_id`, `_ids`, `_uuid`, `Id`, `Ids` or `Uuid`) are not checked for the shape-alone rule, so
transcripts in a redacted export still join to each other. Every other rule
applies to them.

Some fields of Inspect's transcript format hold one of a few fixed words:
a message's role (`user`, `assistant`), an event's kind (`model`,
`tool`), a content part's type (`text`). Inspect refuses a transcript with
any other word there, and a short term can occur inside one (`ser` in
`user`). So a value that is exactly one of the words its field allows,
as Inspect's own schema of a transcript lists them, is kept whole. The same
word anywhere else is redacted as usual. The cost: a free-text field that
shares its name with such a field and holds nothing but one of its words
keeps that word.

The same goes for the fields Inspect's schema says hold a timestamp
(`timestamp`, `created_at`, `completed`). A term with digits in it, such
as a year, can occur inside one, and Inspect refuses a transcript whose
timestamp is not one. So a value under such a field that is a whole
timestamp (`2026-11-16T09:31:00+00:00`) is kept; the same timestamp in
any other field, and anything under such a field that is not a whole
timestamp, is redacted as usual. The cost: a term that is a year or a
date does not reach the times of the events, and a free-form metadata
field with one of those names keeps a whole timestamp in it.

The note an export puts in place of words that were given to an agent
(`scout-export.md`, "Words given to an agent") is kept whole, wherever it
is: "[Left out: these words were given to an agent on December 14, 2026
at the person's request.]" with any date. Its words are goodall's and a
date, and a term that is one of them, such as "agent" or a year, would
otherwise change it into a note that no longer says what it stands for.
The text around it is redacted as usual. The cost: a person's own text
that is exactly such a note keeps its date. The version stays 0, as it
did when timestamps were kept: no export held the note before.

A secret or card number stored as a number becomes a text placeholder,
so the value changes type. A field of Inspect's format that must hold a
number and holds one of these makes a transcript Inspect refuses.

If a redaction still makes a transcript Inspect refuses,
the export stops, writes nothing, and says to look in the term list.

## What is redacted, and where it goes

- Every text in every transcript of the database goes through the rules as
  the last step before it is written: messages, events (Scout's and
  goodall's own), and metadata.
- The redacted database is a separate folder,
  `<log directory>/exports/scout-redacted` unless `--output` names another.
  The raw records, the record repo and the unredacted database are read and
  never changed. An unredacted export refuses to replace a redacted
  database.
- A note's prose stays out of the Scout database, as in the unredacted
  export (ADR 0031). The metadata export carries a note's and a marked
  mistake's words through these same rules, and only when the person asks
  for them (ADR 0047; `metadata-export.md`, "The tiers").
- The database's `goodall-export.json` holds
  `"redaction_policy_version": "0"`, beside `rules_versions`, and every
  transcript's metadata holds `goodall_redaction_policy_version`. An
  unredacted database's file holds `null` there, and its transcripts lack
  the key.
- `goodall delete` removes the redacted database with a work block, as it
  does the unredacted one.

The command prints how many replacements each rule made, and never what it
found. With `--json`, the same counts are under `redaction`:
`policy_version`, `replacements` (by rule), `secrets_by_kind`,
`distinct_values`, `terms` (how many terms the list holds) and `term_list`
(its path, or `null` when there is none).

## How it was measured

`tests/export/redaction_corpus.py` is a made-up corpus: Claude Code
transcript lines with private-looking items planted in prompts, replies,
tool calls and tool results, and in a tool call's arguments as a dictionary
(a password under its own key, a card number stored as a number). Recall is the share of a rule's planted items
that are gone after redaction, with what must stay still there.
`uv run python tests/export/test_redaction.py` prints it.

| Rule | Planted | Found |
|---|---|---|
| Secrets | 34 | 34 |
| Email addresses | 5 | 5 |
| Phone numbers | 8 | 8 |
| Card numbers | 10 | 10 |
| IP addresses | 7 | 7 |
| URLs | 8 | 8 |
| Home folders | 6 | 6 |
| Terms | 4 | 4 |

Read these numbers for what they are. The corpus was written by the same
hand as the rules, and holds only shapes version 0 was built to find, so
finding all of them shows that the rules work as designed, and says nothing
about how much they miss in real conversations. The 17 known misses are
kept apart for that reason. `tests/export/test_export_scout_redact.py`
exports the corpus with `--redact` and checks that no planted item is in
the database Scout reads back.
