"""Redaction policy version 0: replace text that matches a pattern with a placeholder.

Called by goodall.export.scout_export when `goodall export scout --redact`
runs, which hands one `Redactor` to goodall.export.scout_database to pass
every transcript through on its way into the redacted database. The rules
and what they miss are written for a person in
docs/export/redaction-rules.md; change the two together and raise
`REDACTION_POLICY_VERSION` (ADR 0017).

What version 0 is, exactly: pattern matching. It finds text with a shape
it knows (a key's published format, an email address, a card number that
passes the card check) and the terms a person lists. It does not
understand what it reads, so it misses names and anything private that
only context reveals. Nothing here may be described as making an export
safe to share; the person reads the export first.

Design decisions a reader would otherwise reverse-engineer:

- A text is held as a list of pieces while the rules run. A piece is
  either plain text or a placeholder a rule has already put in. Each rule
  looks only at the plain pieces, so no rule can match inside another
  rule's placeholder (a term "user" never touches `[USER]`), and a rule
  can leave part of what it matched as plain text for later rules (a
  URL's host, which may be an IP address).
- The order of the rules matters, and RULES_IN_ORDER in `redact_text` is
  that order. URLs go first: a later rule that replaced something in the
  middle of a URL would cut it in two, and the second half of its path or
  query would be left behind. Terms go last, so a term inside an email
  address goes with the whole address.
- Where a rule has to guess, it guesses toward replacing. A URL whose
  host cannot be told apart from a sign-in keeps nothing after its
  scheme; a private key with no last line is replaced to the end of the
  text. The cost is that ordinary text is sometimes replaced: commit ids
  and session ids look like keys and become `[SECRET_n]`.
- One `Redactor` serves one export and remembers every value it has
  numbered, so the same email address is `[EMAIL_1]` in every transcript
  of that export. The numbers mean nothing in another export.
- An id is kept. `redact_value` knows a field is an id by its key (`id`,
  `uuid`, a key ending in `_id`), and there the guess that a long run of
  letters and digits is a key is not made, so the transcripts of an
  export still join to each other. Every other rule still applies there.
- A fixed word of the transcript's format is kept. Some fields hold one
  of a few words the format allows (a message's role is "user" or
  "assistant", an event's kind is "model" or "tool"), and Inspect refuses
  a transcript with any other word there. A term may be found inside such
  a word ("Ser" in "user"), so `redact_value` is given the fixed words by
  key and leaves a value alone when it is one of the words its key allows.
  This module does not know the format; goodall.export.scout_database
  reads the words from Inspect's own schema.
- A timestamp of the transcript's format is kept, for the same reason.
  Inspect refuses a transcript whose `timestamp` is not a timestamp, and a
  term with digits in it (a year, "2026") is found inside one
  (goodall-saby). So `redact_value` is given the keys whose values the
  format says are timestamps, and leaves a value alone when it is a whole
  timestamp under one of them. A timestamp in free text is still redacted.
  The policy's version stays 0: before this, a term found inside an
  event's timestamp stopped the export, so the only export that can come
  out different is one where a term matched a whole timestamp under such
  a key in free-form metadata and in no event's timestamp, which then
  kept that timestamp.
- The note a Scout export puts in place of words given to an agent
  (goodall.export.scout_given_words, ADR 0048) is kept whole, before any
  rule runs. Its words are goodall's and a date, and a term that is one of
  them ("agent") would otherwise turn it into a note that no longer says
  what was left out, or a term with digits would take its year. The
  policy's version stays 0, as it did for timestamps above: no export
  held the note before it was kept, so the only export that can come out
  different is one where a person's own text was, character for
  character, such a note, which holds nothing of theirs but a date.
- Standard library only, and it reuses the checks goodall already has:
  the key formats and the random-token guess in goodall.core.quoting, and
  the email pattern in goodall.capture.records.
- Nothing here prints or returns a value it found. Counts only.
"""

import ipaddress
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from goodall.core.quoting import KEY_FORMATS, TOKEN_CHARACTERS_RUN, looks_like_a_random_token
from goodall.export.scout_given_words import NOTE_PATTERN

# The version of the rules in this file, stamped on every redacted export.
REDACTION_POLICY_VERSION = "0"

# The person's own term list: a plain text file in the record repo, one
# term per line. Lines starting with # and blank lines are ignored.
TERM_LIST_FILE_NAME = "redaction-terms.txt"

# The rules, by the names their replacements are counted under.
SECRETS = "secrets"
EMAILS = "emails"
PHONE_NUMBERS = "phone_numbers"
CARD_NUMBERS = "card_numbers"
IP_ADDRESSES = "ip_addresses"
URLS = "urls"
HOME_FOLDERS = "home_folders"
TERMS = "terms"
EMBEDDED_DATA = "embedded_data"

COUNTED_RULES = [SECRETS, EMAILS, PHONE_NUMBERS, CARD_NUMBERS, IP_ADDRESSES, URLS, HOME_FOLDERS, TERMS, EMBEDDED_DATA]

# The word in each numbered placeholder: [SECRET_1], [EMAIL_1] and so on.
PLACEHOLDER_WORDS = {
    SECRETS: "SECRET",
    EMAILS: "EMAIL",
    PHONE_NUMBERS: "PHONE",
    CARD_NUMBERS: "CARD",
    IP_ADDRESSES: "IP",
    TERMS: "TERM",
}

# The placeholders that carry no number, because what they replace is not
# worth telling apart: the rest of a URL, a home folder's user name, and an
# embedded file.
PATH_PLACEHOLDER = "[PATH]"
USER_PLACEHOLDER = "[USER]"
DATA_PLACEHOLDER = "[DATA]"

# The three ways a secret is found, counted apart because they are not
# equally sure. A known format is close to certain. The other two are
# guesses that also replace ordinary text.
KNOWN_FORMAT = "known_format"
NAMED_LIKE_A_SECRET = "named_like_a_secret"
RANDOM_LOOKING = "random_looking"

SECRET_KINDS = [KNOWN_FORMAT, NAMED_LIKE_A_SECRET, RANDOM_LOOKING]


@dataclass
class Piece:
    """A stretch of a text being redacted: plain text, or a placeholder a rule has put in."""

    text: str
    is_placeholder: bool


@dataclass
class Replacement:
    """What one rule puts in place of the characters from `start` to `end` of a plain piece."""

    start: int
    end: int
    pieces: list[Piece]


def plain(text: str) -> Piece:
    return Piece(text, is_placeholder=False)


def placeholder(text: str) -> Piece:
    return Piece(text, is_placeholder=True)


def keep_whole(match: re.Match[str]) -> Replacement:
    """Keep what `match` found as it is, out of every later rule's reach: a placeholder of itself, never counted."""
    return Replacement(match.start(), match.end(), [placeholder(match.group(0))])


# ---------------------------------------------------------------------------
# The patterns
# ---------------------------------------------------------------------------

# A URL: a scheme, ://, and everything up to white space, a quote, an angle
# bracket, a backslash or a backtick. Any scheme counts, so a database
# address (postgres://) and a bucket (s3://) are URLs too.
URL_PATTERN = re.compile(r"(?<![A-Za-z0-9+.\-])([A-Za-z][A-Za-z0-9+.\-]*)://([^\s\"'<>\\`]*)")

# Punctuation that ends a sentence or closes a bracket around a URL, and is
# not part of it.
URL_TRAILING_PUNCTUATION = ".,;:!?)]}"

# A host goodall is willing to keep: a name or an IPv4 address, or an IPv6
# address in square brackets, with an optional port.
URL_HOST_PATTERN = re.compile(r"(?:[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*|\[[0-9A-Fa-f:.]+\])(?P<port>:\d{1,5})?")

# The short form of a git remote, `git@host:owner/repository.git`. The path
# must hold a slash or end in .git, so "ada@example.com: thanks" is left to
# the email rule.
#
# The trap is speed (goodall-g8tb). Whether a path holds a slash is known
# only at the end of the run of characters with no white space or quote in
# it, and such a run may hold thousands of `name@host:` ("a@b.c:d@e.f:...").
# Looking from each of them to the end of the run takes time that grows
# with the square of its length. So the pattern reads a run once, from its
# start:
# - It starts only where the run starts, and `before` is what the run holds
#   ahead of the remote. That part is not replaced: `replace_git_remote`
#   starts where `before` ends.
# - `before` and the `name@host:` after it are an atomic group `(?>...)`,
#   so only the first `name@host:` of the run is tried. When no slash or
#   .git follows the first, none follows a later one either, because what
#   follows a later one is the end of what follows the first. When one does
#   follow, the remote runs to the end of the run and takes the later ones
#   with it.
# What is found is the same as looking from each `name@host:` in turn.
CHARACTER_OF_A_RUN = r"[^\s\"'<>\\`]"
GIT_REMOTE_PATTERN = re.compile(
    r"(?<!" + CHARACTER_OF_A_RUN + r")"
    r"(?>(?P<before>" + CHARACTER_OF_A_RUN + r"*?)"
    r"(?<![A-Za-z0-9._%+/\-])[A-Za-z0-9._\-]+@(?P<host>[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+):)"
    r"(?=" + CHARACTER_OF_A_RUN + r"*(?:/|\.git))" + CHARACTER_OF_A_RUN + r"+"
)

# A private key in PEM form, from its first line to its last. With no last
# line, to the end of the text: the lines after the first are the key.
# goodall.core.quoting's format finds the first line only, which is enough
# to say a key is there and not enough to take it out.
PRIVATE_KEY_BLOCK_PATTERN = re.compile(
    r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----.*?(?:-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----|\Z)", re.DOTALL
)

# An email address: the shape of goodall.capture.records.EMAIL_PATTERN,
# which checks that no structured value in a record holds one, written so
# its time grows only in step with the text (goodall-3d95). The part before
# the @ may hold letters, digits and . _ % + -, so a long run of those with
# no @ in it was scanned from every character to its end: minutes for a few
# hundred kilobytes. Here the part before the @ is either
# - the whole run, read only from where the run starts; or
# - at most 64 characters, the most an address may have (RFC 5321), from
#   anywhere else.
# The first is the match the records pattern finds, since its leftmost match
# starts where the run does. The second is needed only when an earlier
# address ends inside the run (`ada@example.com-grace@example.org`), and
# then the part before the next @ loses only what lies more than 64
# characters back.
EMAIL_LOCAL_CHARACTERS = r"[A-Za-z0-9._%+-]"
EMAIL_PATTERN = re.compile(
    r"(?:(?<!" + EMAIL_LOCAL_CHARACTERS + r")" + EMAIL_LOCAL_CHARACTERS + r"+|" + EMAIL_LOCAL_CHARACTERS + r"{1,64})"
    r"@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)

# A value given to something named like a secret: `DB_PASSWORD=...`,
# `"api_key": "..."`, `client_secret: '...'`. The value is what is inside
# the quotes, or up to white space when there are none. A backslash may
# stand before each quote, as in JSON text held inside a JSON string.
#
# The trap is speed (goodall-3d95). A name may hold letters, digits, -, _
# and ., so a long run of those (URL-safe base64, minified code) offers a
# start at every character, and each start scans the rest of the run: time
# that grows with the square of its length. Two things keep it in step with
# the length instead, and neither changes what is found:
# - A name starts only where the run of name characters starts. A match
#   found from inside a run is also found from its start, and the leftmost
#   match is the one taken, so the old pattern began there too.
# - The name is an atomic group `(?>...)`: once it has found its secret word
#   it is not tried again with an earlier one. The name must end where the
#   run ends, with no . after the word, so the word nearest the end is the
#   only one that can lead to a match.
SECRET_NAME_WORDS = (
    r"password|passwd|pwd|passphrase|secret|token|api[_\-]?key|apikey|access[_\-]?key|private[_\-]?key|credentials?"
)
NAMED_SECRET_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_.\-])(?P<name>(?>[A-Za-z0-9_.\-]*(?:" + SECRET_NAME_WORDS + r")[A-Za-z0-9_\-]*))"
    r"\\?[\"']?\s*[:=]\s*"
    r"(?:\\?\"(?P<double_quoted>[^\"\n]+?)\\?\"|\\?'(?P<single_quoted>[^'\n]+?)\\?'|(?P<bare>[^\s\"',;\\]+))",
    re.IGNORECASE,
)

# A dictionary key named like a secret, for a value that sits under its own
# key rather than beside its name in one text (`{"password": "..."}` in a
# tool's arguments). The same names as the rule above.
SECRET_KEY_PATTERN = re.compile(r"[A-Za-z0-9_.\-]*(?:" + SECRET_NAME_WORDS + r")[A-Za-z0-9_\-]*", re.IGNORECASE)

# A dictionary that gives a name and its value as two entries, as lists of
# environment variables and tags often do: `{"name": "DB_PASSWORD",
# "value": "..."}`. When the name is like a secret, so is the value.
NAME_KEYS = ("name", "Name", "key", "Key")
VALUE_KEYS = ("value", "Value")

# The shortest value the rule above replaces. Shorter values are nearly
# always settings (`token: true`, `max_tokens = 4096`), and a password that
# short is rare.
SHORTEST_NAMED_SECRET = 6

# What follows `Authorization:` in a request, and a bearer token by itself.
AUTHORIZATION_PATTERN = re.compile(
    r"(?i:authorization)[\"']?\s*[:=]\s*[\"']?(?i:bearer|basic|token)\s+(?P<value>[^\s\"'\\]+)"
)
BEARER_PATTERN = re.compile(r"\bBearer\s+(?P<value>[A-Za-z0-9._~+/=\-]{16,})")

# An embedded file: a data URL, or a run of base64 too long to be anything
# a person typed. A screenshot may show anything, and no pattern reads it.
DATA_URL_PATTERN = re.compile(r"data:[A-Za-z0-9.+/\-]+(?:;[A-Za-z0-9=.+\-]+)*;base64,[A-Za-z0-9+/=]*")
LONG_BASE64_PATTERN = re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")

# A home folder on macOS, Linux and Windows, and the same path as Claude
# Code writes it in the name of a project's folder, with each / made a -.
# The user name ends at the next separator, white space or quote, so a
# name with a space in it is only half replaced.
#
# The Windows pattern starts only at the first of a run of backslashes.
# Without that, a long run of them offered a start at each one, and each
# start scanned the rest of the run for "Users" (goodall-g8tb). Nothing
# found is lost: a match from inside a run is also one from the run's
# start, and the leftmost match is the one taken.
HOME_FOLDER_PATTERN = re.compile(r"(?<![A-Za-z0-9_.\-])(/Users/|/home/)([^/\s\"'\\`:<>|*?]+)")
WINDOWS_HOME_FOLDER_PATTERN = re.compile(r"(?<!\\)(\\+Users\\+)([^\\/\s\"'`:<>|*?]+)")
PROJECT_FOLDER_NAME_PATTERN = re.compile(r"(?<![A-Za-z0-9])(-Users-|-home-)([^\-/\s\"'\\]+)")

# Folders under /Users that belong to nobody.
SHARED_HOME_FOLDERS = {"Shared"}

# A run of 13 or more digits, alone or in groups parted by single spaces or
# hyphens: where card numbers may be. `card_number_spans` then looks for
# the parts of it that pass the card check.
DIGIT_GROUPS_PATTERN = re.compile(r"(?<![\d\-])\d(?:[ \-]?\d){12,}(?!\d)")
SHORTEST_CARD_NUMBER = 13
LONGEST_CARD_NUMBER = 19

# An IPv4 address: four numbers parted by dots, not part of a longer run.
IPV4_PATTERN = re.compile(r"(?<!\d)(?<!\d\.)(?:\d{1,3}\.){3}\d{1,3}(?!\d)(?!\.\d)")

# Where an IPv6 address may be: groups of hexadecimal digits parted by
# colons. Python's ipaddress module then says whether it is one.
IPV6_CANDIDATE_PATTERN = re.compile(r"(?<![\w:.])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![\w:])")

# Phone numbers in three written forms. Each needs separators or a leading
# +, because a bare run of digits is far more often an id or a count.
# - International: + and a country code, then 7 to 14 more digits.
# - North American: 202-555-0143, 202.555.0143, (202) 555-0143.
# - Starting with 0, as in the UK: 020 7946 0958, 07700 900123.
INTERNATIONAL_PHONE_PATTERN = re.compile(
    r"(?<![\w+])\+\d{1,3}[\s.\-]?(?:\(\d{1,4}\)[\s.\-]?)?\d(?:[\s.\-]?\d){5,13}(?!\d)"
)
NORTH_AMERICAN_PHONE_PATTERN = re.compile(r"(?<![\w.\-])(?:\(\d{3}\)\s?|\d{3}[\s.\-])\d{3}[\s.\-]\d{4}(?![\w\-])")
LEADING_ZERO_PHONE_PATTERN = re.compile(r"(?<![\w.\-])0\d{2,4}[\s\-]\d{3,4}[\s\-]?\d{3,4}(?![\w\-])")

# How many digits a phone number has, by the international numbering plan.
FEWEST_PHONE_DIGITS = 8
MOST_PHONE_DIGITS = 15

# Keys whose value is an id or a model's name: a long run of letters and
# digits that is not a secret. See `is_id_key`.
ID_KEYS = {"id", "uuid", "model"}
ID_KEY_ENDINGS = ("_id", "_ids", "_uuid", "Id", "Ids", "Uuid")


def is_a_timestamp(text: str) -> bool:
    """Whether `text` is a whole ISO 8601 date and time, the way Inspect writes a timestamp."""
    if "T" not in text:
        return False
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


class RedactionBrokeATranscript(Exception):
    """Raised when a redacted transcript is one Inspect's format refuses.

    Keeping the format's fixed words (see the module docstring) is meant to
    prevent it; this is what the export stops with if it happens anyway.
    The error carries no text from the transcript, because that text is
    what redaction is for.
    """


# ---------------------------------------------------------------------------
# The term list
# ---------------------------------------------------------------------------


def read_term_list(term_list_file: Path) -> list[str]:
    """The terms in the person's term list, or none when the file is not there.

    Raises OSError or UnicodeDecodeError for a file that is there and cannot
    be read: the caller must stop, because exporting without the terms the
    person listed would leave in exactly what they asked to have taken out.
    """
    if not term_list_file.exists():
        return []
    return terms_in(term_list_file.read_text(encoding="utf-8"))


def terms_in(term_list_text: str) -> list[str]:
    """The terms in the text of a term list: one per line, without blank lines and # comments."""
    terms = []
    for line in term_list_text.splitlines():
        term = line.strip()
        if term == "" or term.startswith("#"):
            continue
        terms.append(term)
    return terms


def term_pattern(terms: list[str]) -> re.Pattern[str] | None:
    """One pattern that finds any of `terms`, whatever its case, or None when there are no terms.

    Longer terms are tried first, so "Zebra Mills" is found whole where
    "Zebra" is also a term. White space inside a term matches any white
    space, so a term broken across two lines is still found.
    """
    alternatives = []
    for term in sorted(terms, key=len, reverse=True):
        words = []
        for word in term.split():
            words.append(re.escape(word))
        if words:
            alternatives.append(r"\s+".join(words))
    if not alternatives:
        return None
    return re.compile("|".join(alternatives), re.IGNORECASE)


# ---------------------------------------------------------------------------
# The redactor
# ---------------------------------------------------------------------------


class Redactor:
    """Applies the version 0 rules to the texts of one export, and counts what it replaced."""

    def __init__(self, terms: list[str]) -> None:
        self.term_pattern = term_pattern(terms)
        # For each numbered rule, the number given to each value seen so far.
        self.numbers: dict[str, dict[str, int]] = {}
        for rule in PLACEHOLDER_WORDS:
            self.numbers[rule] = {}
        self.replacements: dict[str, int] = {}
        for rule in COUNTED_RULES:
            self.replacements[rule] = 0
        self.secrets_by_kind: dict[str, int] = {}
        for kind in SECRET_KINDS:
            self.secrets_by_kind[kind] = 0

    # -- What the export calls ------------------------------------------------

    def redact_value(
        self,
        value: Any,
        key: str | None = None,
        fixed_words: dict[str, set[str]] | None = None,
        timestamp_keys: set[str] | None = None,
        secret_names: tuple[str, ...] = (),
    ) -> Any:
        """A copy of `value` with every text inside it redacted.

        `value` is what a transcript is made of: dictionaries, lists, texts,
        numbers, and other values that are returned as they are. `key` is
        the dictionary key the value sits under, if any; a list's items sit
        under the list's key. Dictionary keys themselves are not redacted,
        but they are read: a text or whole number under a key named like a
        secret is replaced whole, because no text holds both the name and
        the value. The same goes one step further away from the name:
        everything inside a dictionary or list under such a key
        (`{"password": {"value": "..."}}`), and the `value` beside a `name`
        or `key` that is named like a secret (`{"name": "DB_PASSWORD",
        "value": "..."}`, as environment variables and tags are often
        listed). `secret_names` are every such name above the value, outermost
        first, handed down to what sits inside. The value is replaced when
        any one of them takes it for a secret, so a nearer name is never
        hidden by an outer one: digits under `token_request` alone are a
        count, but under `{"token_request": {"password": ...}}` they are a
        password. The name beside a value stays readable: it is redacted as
        ordinary text, not as the secret it names. A whole number is also replaced when it is a card number
        (`redact_whole_number`); other numbers are kept.

        `fixed_words` maps a key to the words the transcript's format allows
        under it. A text that is exactly one of its key's words is kept
        whole (see the module docstring); any other text is redacted.

        `timestamp_keys` are the keys under which the format holds a
        timestamp. A text under one of them that is a whole timestamp is
        kept (see the module docstring); any other text is redacted.
        """
        if fixed_words is None:
            fixed_words = {}
        if timestamp_keys is None:
            timestamp_keys = set()
        if key is not None and SECRET_KEY_PATTERN.fullmatch(key) is not None:
            secret_names = secret_names + (key,)
        if isinstance(value, str):
            if key is not None and value in fixed_words.get(key, set()):
                return value
            if key in timestamp_keys and is_a_timestamp(value):
                return value
            if is_named_a_secret_by_any(secret_names, value):
                return self.secret(value, NAMED_LIKE_A_SECRET).text
            return self.redact_text(value, guess_random_looking=not is_id_key(key))
        if isinstance(value, int) and not isinstance(value, bool):
            return self.redact_whole_number(value, secret_names)
        if isinstance(value, dict):
            name_beside_the_value = secret_name_beside_a_value(value)
            redacted_dictionary = {}
            for item_key, item in value.items():
                item_key_text = item_key if isinstance(item_key, str) else None
                item_secret_names = secret_names
                if name_beside_the_value is not None and item_key in VALUE_KEYS:
                    item_secret_names = secret_names + (name_beside_the_value,)
                if name_beside_the_value is not None and item_key in NAME_KEYS and item == name_beside_the_value:
                    # The name itself is not the secret it names.
                    item_secret_names = ()
                redacted_dictionary[item_key] = self.redact_value(
                    item, item_key_text, fixed_words, timestamp_keys, item_secret_names
                )
            return redacted_dictionary
        if isinstance(value, list):
            redacted_list = []
            for item in value:
                redacted_list.append(self.redact_value(item, key, fixed_words, timestamp_keys, secret_names))
            return redacted_list
        if isinstance(value, tuple):
            redacted_items = []
            for item in value:
                redacted_items.append(self.redact_value(item, key, fixed_words, timestamp_keys, secret_names))
            return tuple(redacted_items)
        return value

    def redact_whole_number(self, number: int, secret_names: tuple[str, ...] = ()) -> int | str:
        """`number` as it is, or a placeholder text in its place when it is a secret or a card number.

        A number in a text is read by the rules for text; one stored as a
        number is read here. A card number can be stored as a number, and so
        can a numeric password under a key named like a secret. The
        placeholder is a text, so the value changes type: a field that must
        hold a number and holds one of these is broken by redaction, which
        is the safer way to be wrong. `secret_names` are the names like a
        secret the number sits under, if any (see `redact_value`).
        """
        digits = str(number)
        if is_named_a_secret_by_any(secret_names, digits):
            return self.secret(digits, NAMED_LIKE_A_SECRET).text
        if number < 0 or not SHORTEST_CARD_NUMBER <= len(digits) <= LONGEST_CARD_NUMBER:
            return number
        if passes_card_check(digits):
            return self.numbered(CARD_NUMBERS, digits).text
        return number

    def redact_text(self, text: str, guess_random_looking: bool = True) -> str:
        """`text` with everything the rules find replaced by placeholders.

        `guess_random_looking` is False for an id (see the module docstring):
        the rule that takes any long run of letters and digits for a key is
        then left out.
        """
        pieces = [plain(text)]
        # The note in place of words given to an agent is kept whole, so no rule sees it.
        pieces = replace_in_plain_pieces(pieces, NOTE_PATTERN, keep_whole)
        # RULES_IN_ORDER. See the module docstring for why the order matters.
        pieces = replace_in_plain_pieces(pieces, URL_PATTERN, self.replace_url)
        pieces = replace_in_plain_pieces(pieces, GIT_REMOTE_PATTERN, self.replace_git_remote)
        pieces = replace_in_plain_pieces(pieces, PRIVATE_KEY_BLOCK_PATTERN, self.replace_known_format_secret)
        for key_format in KEY_FORMATS:
            pieces = replace_in_plain_pieces(pieces, key_format.pattern, self.replace_known_format_secret)
        pieces = replace_in_plain_pieces(pieces, NAMED_SECRET_PATTERN, self.replace_named_secret)
        pieces = replace_in_plain_pieces(pieces, AUTHORIZATION_PATTERN, self.replace_authorization_value)
        pieces = replace_in_plain_pieces(pieces, BEARER_PATTERN, self.replace_authorization_value)
        pieces = replace_in_plain_pieces(pieces, DATA_URL_PATTERN, self.replace_embedded_data)
        pieces = replace_in_plain_pieces(pieces, LONG_BASE64_PATTERN, self.replace_embedded_data)
        pieces = replace_in_plain_pieces(pieces, EMAIL_PATTERN, self.replace_email)
        pieces = replace_in_plain_pieces(pieces, HOME_FOLDER_PATTERN, self.replace_home_folder)
        pieces = replace_in_plain_pieces(pieces, WINDOWS_HOME_FOLDER_PATTERN, self.replace_home_folder)
        pieces = replace_in_plain_pieces(pieces, PROJECT_FOLDER_NAME_PATTERN, self.replace_home_folder)
        pieces = self.replace_card_numbers(pieces)
        pieces = replace_in_plain_pieces(pieces, IPV4_PATTERN, self.replace_ipv4_address)
        pieces = replace_in_plain_pieces(pieces, IPV6_CANDIDATE_PATTERN, self.replace_ipv6_address)
        pieces = replace_in_plain_pieces(pieces, INTERNATIONAL_PHONE_PATTERN, self.replace_phone_number)
        pieces = replace_in_plain_pieces(pieces, NORTH_AMERICAN_PHONE_PATTERN, self.replace_phone_number)
        pieces = replace_in_plain_pieces(pieces, LEADING_ZERO_PHONE_PATTERN, self.replace_phone_number)
        if guess_random_looking:
            pieces = replace_in_plain_pieces(pieces, TOKEN_CHARACTERS_RUN, self.replace_random_looking_run)
        if self.term_pattern is not None:
            pieces = replace_in_plain_pieces(pieces, self.term_pattern, self.replace_term)
        texts = []
        for piece in pieces:
            texts.append(piece.text)
        return "".join(texts)

    def replacement_counts(self) -> dict[str, int]:
        """How many replacements each rule has made so far."""
        return dict(self.replacements)

    def secret_counts_by_kind(self) -> dict[str, int]:
        """The secrets replaced so far, by how each was found."""
        return dict(self.secrets_by_kind)

    def distinct_counts(self) -> dict[str, int]:
        """For each numbered rule, how many different values it has replaced so far."""
        counts = {}
        for rule, numbers in self.numbers.items():
            counts[rule] = len(numbers)
        return counts

    # -- Numbering and counting -----------------------------------------------

    def numbered(self, rule: str, value_key: str) -> Piece:
        """The placeholder for one value of a numbered rule, counting the replacement.

        `value_key` is the value in the form that decides sameness: an email
        address in lowercase, a phone number as its digits.
        """
        numbers = self.numbers[rule]
        if value_key not in numbers:
            numbers[value_key] = len(numbers) + 1
        self.replacements[rule] += 1
        return placeholder(f"[{PLACEHOLDER_WORDS[rule]}_{numbers[value_key]}]")

    def secret(self, value: str, kind: str) -> Piece:
        """The placeholder for a secret, counted under how it was found."""
        self.secrets_by_kind[kind] += 1
        return self.numbered(SECRETS, value)

    # -- One method per rule: what to put in place of a match, or None --------

    def replace_url(self, match: re.Match[str]) -> Replacement | None:
        """Keep a URL's scheme and host; replace its path and query, and drop any sign-in."""
        scheme = match.group(1)
        rest = match.group(2)
        trailing = ""
        while rest and rest[-1] in URL_TRAILING_PUNCTUATION:
            trailing = rest[-1] + trailing
            rest = rest[:-1]
        authority_end = len(rest)
        for position, character in enumerate(rest):
            if character in "/?#":
                authority_end = position
                break
        authority = rest[:authority_end]
        after_host = rest[authority_end:]
        host = authority.rpartition("@")[2]
        dropped_sign_in = host != authority

        host_match = URL_HOST_PATTERN.fullmatch(host)
        host_is_plain = host == "" and authority == ""
        if host_match is not None:
            # "user:12345/rest@host" reads as a host and a port followed by a
            # path, when it is a sign-in whose password holds a slash.
            host_is_plain = not (host_match.group("port") is not None and "@" in after_host)
        if not host_is_plain:
            self.replacements[URLS] += 1
            pieces = [plain(scheme + "://"), placeholder(PATH_PLACEHOLDER), plain(trailing)]
            return Replacement(match.start(), match.end(), pieces)
        if after_host in ("", "/"):
            if not dropped_sign_in:
                return None
            self.replacements[URLS] += 1
            return Replacement(match.start(), match.end(), [plain(scheme + "://" + host + after_host + trailing)])
        self.replacements[URLS] += 1
        pieces = [plain(scheme + "://" + host + "/"), placeholder(PATH_PLACEHOLDER), plain(trailing)]
        return Replacement(match.start(), match.end(), pieces)

    def replace_git_remote(self, match: re.Match[str]) -> Replacement | None:
        """Keep the host of a short git remote; replace the owner and repository, and drop the user."""
        self.replacements[URLS] += 1
        pieces = [plain(match.group("host") + ":"), placeholder(PATH_PLACEHOLDER)]
        # The match starts where its run of text does; the remote starts
        # after `before` (see GIT_REMOTE_PATTERN).
        return Replacement(match.end("before"), match.end(), pieces)

    def replace_known_format_secret(self, match: re.Match[str]) -> Replacement | None:
        return Replacement(match.start(), match.end(), [self.secret(match.group(0), KNOWN_FORMAT)])

    def replace_named_secret(self, match: re.Match[str]) -> Replacement | None:
        """Replace the value given to something named like a secret, keeping the name."""
        for group_name in ["double_quoted", "single_quoted", "bare"]:
            value = match.group(group_name)
            if value is None:
                continue
            if len(value) < SHORTEST_NAMED_SECRET:
                return None
            if value.isdigit() and "token" in match.group("name").lower():
                # A count of tokens, as in `max_tokens = 100000`.
                return None
            piece = self.secret(value, NAMED_LIKE_A_SECRET)
            return Replacement(match.start(group_name), match.end(group_name), [piece])
        return None

    def replace_authorization_value(self, match: re.Match[str]) -> Replacement | None:
        piece = self.secret(match.group("value"), NAMED_LIKE_A_SECRET)
        return Replacement(match.start("value"), match.end("value"), [piece])

    def replace_random_looking_run(self, match: re.Match[str]) -> Replacement | None:
        """Replace a long run of letters and digits, which is how a key with no known format looks."""
        if not looks_like_a_random_token(match.group(0)):
            return None
        return Replacement(match.start(), match.end(), [self.secret(match.group(0), RANDOM_LOOKING)])

    def replace_embedded_data(self, match: re.Match[str]) -> Replacement | None:
        self.replacements[EMBEDDED_DATA] += 1
        return Replacement(match.start(), match.end(), [placeholder(DATA_PLACEHOLDER)])

    def replace_email(self, match: re.Match[str]) -> Replacement | None:
        return Replacement(match.start(), match.end(), [self.numbered(EMAILS, match.group(0).lower())])

    def replace_home_folder(self, match: re.Match[str]) -> Replacement | None:
        """Replace the user name in a home folder's path, keeping the folders around it."""
        if match.group(2) in SHARED_HOME_FOLDERS:
            return None
        self.replacements[HOME_FOLDERS] += 1
        return Replacement(match.start(2), match.end(2), [placeholder(USER_PLACEHOLDER)])

    def replace_card_numbers(self, pieces: list[Piece]) -> list[Piece]:
        """Replace every part of a run of digit groups that passes the card check.

        Not done through `replace_in_plain_pieces`, because one run of digit
        groups (a table of numbers, say) may hold several card numbers, or
        none, among other numbers.
        """
        result: list[Piece] = []
        for piece in pieces:
            if piece.is_placeholder:
                result.append(piece)
                continue
            position = 0
            for match in DIGIT_GROUPS_PATTERN.finditer(piece.text):
                for start, end in card_number_spans(match.group(0)):
                    digits = digits_of(match.group(0)[start:end])
                    result.append(plain(piece.text[position : match.start() + start]))
                    result.append(self.numbered(CARD_NUMBERS, digits))
                    position = match.start() + end
            result.append(plain(piece.text[position:]))
        return joined_plain_pieces(result)

    def replace_ipv4_address(self, match: re.Match[str]) -> Replacement | None:
        return self.replace_ip_address(match)

    def replace_ipv6_address(self, match: re.Match[str]) -> Replacement | None:
        # "cafe::bad" is a valid IPv6 address and, far more often, code.
        if not any(character.isdigit() for character in match.group(0)):
            return None
        return self.replace_ip_address(match)

    def replace_ip_address(self, match: re.Match[str]) -> Replacement | None:
        """Replace an IP address, unless it is this Mac's own (127.0.0.1, ::1) or no address (0.0.0.0)."""
        try:
            address = ipaddress.ip_address(match.group(0))
        except ValueError:
            return None
        if address.is_loopback or address.is_unspecified:
            return None
        return Replacement(match.start(), match.end(), [self.numbered(IP_ADDRESSES, address.compressed)])

    def replace_phone_number(self, match: re.Match[str]) -> Replacement | None:
        digits = digits_of(match.group(0))
        if len(digits) < FEWEST_PHONE_DIGITS or len(digits) > MOST_PHONE_DIGITS:
            return None
        return Replacement(match.start(), match.end(), [self.numbered(PHONE_NUMBERS, digits)])

    def replace_term(self, match: re.Match[str]) -> Replacement | None:
        term_key = " ".join(match.group(0).lower().split())
        return Replacement(match.start(), match.end(), [self.numbered(TERMS, term_key)])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def replace_in_plain_pieces(
    pieces: list[Piece], pattern: re.Pattern[str], replacement_for: Callable[[re.Match[str]], Replacement | None]
) -> list[Piece]:
    """Apply one rule: replace what `pattern` finds in each plain piece, leaving placeholders alone.

    `replacement_for` decides, match by match, what goes in and over which
    characters, or returns None to leave the match as it is. Plain pieces
    that end up side by side are joined, so the next rule sees whole text.
    """
    result: list[Piece] = []
    for piece in pieces:
        if piece.is_placeholder:
            result.append(piece)
            continue
        position = 0
        for match in pattern.finditer(piece.text):
            replacement = replacement_for(match)
            if replacement is None or replacement.start < position:
                continue
            result.append(plain(piece.text[position : replacement.start]))
            result.extend(replacement.pieces)
            position = replacement.end
        result.append(plain(piece.text[position:]))
    return joined_plain_pieces(result)


def joined_plain_pieces(pieces: list[Piece]) -> list[Piece]:
    """`pieces` with empty ones dropped and neighboring plain ones made one."""
    joined: list[Piece] = []
    for piece in pieces:
        if piece.text == "":
            continue
        if joined and not piece.is_placeholder and not joined[-1].is_placeholder:
            joined[-1] = plain(joined[-1].text + piece.text)
        else:
            joined.append(piece)
    return joined


def is_id_key(key: str | None) -> bool:
    """True when a dictionary key says its value is an id or a model's name."""
    if key is None:
        return False
    return key in ID_KEYS or key.endswith(ID_KEY_ENDINGS)


def secret_name_beside_a_value(dictionary: dict[Any, Any]) -> str | None:
    """The name like a secret that `dictionary` gives beside its value (NAME_KEYS), or None."""
    for name_key in NAME_KEYS:
        name = dictionary.get(name_key)
        if isinstance(name, str) and SECRET_KEY_PATTERN.fullmatch(name) is not None:
            return name
    return None


def is_named_a_secret_by_any(secret_names: tuple[str, ...], value: str) -> bool:
    """True when any one of `secret_names`, the names like a secret above `value`, takes it for a secret.

    Each name is asked on its own, so an outer name's limit (digits under
    a name with "token" in it are a count) never overrules a nearer name
    that has no such limit.
    """
    for secret_name in secret_names:
        if is_a_named_secret(secret_name, value):
            return True
    return False


def is_a_named_secret(key: str, value: str) -> bool:
    """True when `value`, sitting under the dictionary key `key`, is taken for a secret by its name.

    The same limits as `Redactor.replace_named_secret`, which finds a name
    and its value in one text: a value shorter than SHORTEST_NAMED_SECRET
    is a setting, and digits under a name with "token" in it are a count.
    The whole value is replaced, not part of it, because nothing in it
    tells where a password would end.
    """
    if SECRET_KEY_PATTERN.fullmatch(key) is None:
        return False
    if len(value) < SHORTEST_NAMED_SECRET:
        return False
    if value.isdigit() and "token" in key.lower():
        return False
    return True


def digits_of(text: str) -> str:
    """The digits in `text`, in order, with everything else left out."""
    digits = []
    for character in text:
        if character.isdigit():
            digits.append(character)
    return "".join(digits)


def passes_card_check(digits: str) -> bool:
    """True when `digits` passes the Luhn check, which every payment card number does.

    From the right, every second digit is doubled, and 9 is taken off a
    result over 9; the sum of all the digits must then divide by 10. About
    one random number in ten passes, so this rules most numbers out and
    does not prove a number is a card.
    """
    total = 0
    for position, character in enumerate(reversed(digits)):
        digit = int(character)
        if position % 2 == 1:
            digit = digit * 2
            if digit > 9:
                digit = digit - 9
        total += digit
    return total % 10 == 0


def card_number_spans(digit_groups: str) -> list[tuple[int, int]]:
    """Where in a run of digit groups the card numbers are: the start and end of each part that passes.

    A card number is often followed or preceded by another number ("4242
    4242 4242 4242 12/29"), and the whole run then fails the check. So
    from each group's start, the parts that end on a group's edge and hold
    13 to 19 digits are tried, longest first; the search goes on after a
    part that passes. Only the few groups that fit in 19 digits are tried
    from each start, so a long table of numbers costs little.
    """
    group_starts = []
    group_ends = []
    for position, character in enumerate(digit_groups):
        if not character.isdigit():
            continue
        if position == 0 or not digit_groups[position - 1].isdigit():
            group_starts.append(position)
        if position == len(digit_groups) - 1 or not digit_groups[position + 1].isdigit():
            group_ends.append(position + 1)

    spans: list[tuple[int, int]] = []
    group = 0
    while group < len(group_starts):
        start = group_starts[group]
        # The groups that fit, with this one, in the longest card number.
        last_fitting = group
        digit_count = 0
        for candidate in range(group, len(group_starts)):
            digit_count += len(digits_of(digit_groups[group_starts[candidate] : group_ends[candidate]]))
            if digit_count > LONGEST_CARD_NUMBER:
                break
            last_fitting = candidate
        found_at: int | None = None
        for candidate in range(last_fitting, group - 1, -1):
            digits = digits_of(digit_groups[start : group_ends[candidate]])
            if len(digits) < SHORTEST_CARD_NUMBER:
                break
            if passes_card_check(digits):
                found_at = candidate
                break
        if found_at is None:
            group += 1
        else:
            spans.append((start, group_ends[found_at]))
            group = found_at + 1
    return spans
