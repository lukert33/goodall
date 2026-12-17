"""Tests of redaction policy version 0 (goodall.export.redaction), measured on a made-up corpus.

The corpus (tests/export/redaction_corpus.py) plants private-looking items
in text. `test_every_planted_item_of_a_rule_is_found` measures recall per
rule: the share of a rule's planted items that are gone after redaction.
The bar is that no planted secret is missed; the other rules are held to
the same bar on this corpus, because the corpus holds only what version 0
is built to find. What it is known to miss is in `KNOWN_MISSES`, and
`test_what_version_0_is_known_to_miss_survives` keeps the documented
limits honest.

`recall_per_rule` is also what produces the numbers quoted in the docs:
run `uv run python tests/export/test_redaction.py`.
"""

import json
import time
from pathlib import Path

import pytest
from redaction_corpus import (
    ALL_RULES,
    KNOWN_MISSES,
    KNOWN_VALUE_MISSES,
    PLANTED_ITEMS,
    PLANTED_VALUES,
    SECRETS,
    TERM_LIST_TEXT,
    PlantedItem,
    PlantedValue,
)

from goodall.export.redaction import (
    REDACTION_POLICY_VERSION,
    Redactor,
    read_term_list,
    terms_in,
)

CORPUS_TERMS = terms_in(TERM_LIST_TEXT)


def redacted(text: str) -> str:
    """`text` after redaction with the corpus's term list, by a redactor that has seen nothing else."""
    return Redactor(CORPUS_TERMS).redact_text(text)


def is_found(item: PlantedItem) -> bool:
    """True when redaction removed everything the item says must go and kept everything that must stay."""
    after = redacted(item.text)
    for private in item.must_remove:
        if private in after:
            return False
    for public in item.must_keep:
        if public not in after:
            return False
    return True


def is_value_found(planted_value: PlantedValue) -> bool:
    """`is_found` for an item held in a dictionary: the same test, on the value written out as JSON."""
    after = json.dumps(Redactor(CORPUS_TERMS).redact_value(planted_value.value))
    for private in planted_value.must_remove:
        if private in after:
            return False
    for public in planted_value.must_keep:
        if public not in after:
            return False
    return True


def recall_per_rule() -> dict[str, tuple[int, int]]:
    """For each rule, how many of its planted items and values were found, and how many were planted."""
    recall: dict[str, tuple[int, int]] = {}
    for rule in ALL_RULES:
        found = 0
        total = 0
        for item in PLANTED_ITEMS:
            if item.rule != rule:
                continue
            total += 1
            if is_found(item):
                found += 1
        for planted_value in PLANTED_VALUES:
            if planted_value.rule != rule:
                continue
            total += 1
            if is_value_found(planted_value):
                found += 1
        recall[rule] = (found, total)
    return recall


# ---------------------------------------------------------------------------
# Recall on the corpus
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rule", ALL_RULES)
def test_every_planted_item_of_a_rule_is_found(rule: str) -> None:
    missed = []
    for item in PLANTED_ITEMS:
        if item.rule == rule and not is_found(item):
            missed.append((item.text, redacted(item.text)))

    assert missed == []


def test_the_corpus_plants_several_items_for_every_rule() -> None:
    for rule, (_found, total) in recall_per_rule().items():
        assert total >= 4, rule


def test_no_planted_secret_survives_when_the_whole_corpus_is_redacted_by_one_redactor() -> None:
    # One redactor for everything, as in an export, so numbering carries
    # from one text to the next and nothing depends on a fresh start.
    redactor = Redactor(CORPUS_TERMS)
    everything = ""
    for item in PLANTED_ITEMS:
        everything += redactor.redact_text(item.text) + "\n"

    for item in PLANTED_ITEMS:
        if item.rule == SECRETS:
            for private in item.must_remove:
                assert private not in everything


@pytest.mark.parametrize("planted_value", PLANTED_VALUES, ids=lambda planted_value: json.dumps(planted_value.value))
def test_every_planted_value_is_found_in_the_dictionary_that_holds_it(planted_value: PlantedValue) -> None:
    assert is_value_found(planted_value), json.dumps(Redactor(CORPUS_TERMS).redact_value(planted_value.value))


@pytest.mark.parametrize(("what", "value", "survives"), KNOWN_VALUE_MISSES)
def test_what_version_0_is_known_to_miss_in_a_dictionary_survives(what: str, value: object, survives: str) -> None:
    # If this fails, version 0 has started finding it: move it to
    # PLANTED_VALUES and out of "What version 0 misses".
    assert survives in json.dumps(Redactor(CORPUS_TERMS).redact_value(value)), what


def test_a_value_beside_a_name_that_is_not_a_secret_is_redacted_as_usual() -> None:
    value = {
        "env": [{"name": "EDITOR", "value": "made-up-editor"}, {"name": "HOME", "value": "/Users/adalovelace"}],
        "secret_settings": {"enabled": True, "rotation_days": 90, "note": "kept"},
        "usage_tokens": {"input": 1234567},
    }

    after = Redactor([]).redact_value(value)

    assert after == {
        "env": [{"name": "EDITOR", "value": "made-up-editor"}, {"name": "HOME", "value": "/Users/[USER]"}],
        "secret_settings": {"enabled": True, "rotation_days": 90, "note": "kept"},
        "usage_tokens": {"input": 1234567},
    }


def test_settings_and_counts_under_a_key_named_like_a_secret_are_kept_as_they_were() -> None:
    # The same limits as a name and a value in one text: a value shorter
    # than 6 characters is a setting, and a whole number under a name with
    # "token" in it is a count of tokens.
    value = {
        "usage": {"input_tokens": 10, "cache_read_input_tokens": 1234567, "output_tokens": 5},
        "max_tokens": "100000",
        "token": "auto",
        "password_required": True,
        "secret_rotation_days": 90,
        "elapsed_ms": 1234567890123,
    }

    after = Redactor([]).redact_value(value)

    assert after == value


@pytest.mark.parametrize(("what", "text", "survives"), KNOWN_MISSES)
def test_what_version_0_is_known_to_miss_survives(what: str, text: str, survives: str) -> None:
    # If this fails, version 0 has started finding it: move the item to
    # PLANTED_ITEMS and take it out of "What version 0 misses" in
    # docs/export/redaction-rules.md.
    assert survives in redacted(text), what


# ---------------------------------------------------------------------------
# Placeholders
# ---------------------------------------------------------------------------


def test_the_same_value_gets_the_same_numbered_placeholder_across_one_export() -> None:
    redactor = Redactor([])

    first = redactor.redact_text("Write to ada@example.com and grace@example.com.")
    second = redactor.redact_text("grace@example.com replied; ADA@EXAMPLE.COM did not.")

    assert first == "Write to [EMAIL_1] and [EMAIL_2]."
    assert second == "[EMAIL_2] replied; [EMAIL_1] did not."


def test_each_rule_numbers_its_own_placeholders() -> None:
    redactor = Redactor(["Zebra Mills"])

    after = redactor.redact_text(
        "ada@example.com on +1 202-555-0143 from 192.0.2.44 paid with 4242 4242 4242 4242 for Zebra Mills, "
        "key sk-ant-api03-madeUpKeyForTests0123456789abcdefGHIJ"
    )

    assert after == "[EMAIL_1] on [PHONE_1] from [IP_1] paid with [CARD_1] for [TERM_1], key [SECRET_1]"


def test_a_phone_number_written_two_ways_is_one_placeholder() -> None:
    redactor = Redactor([])

    after = redactor.redact_text("202-555-0143 or (202) 555-0143")

    assert after == "[PHONE_1] or [PHONE_1]"


def test_a_url_keeps_its_host_and_loses_its_path_query_and_sign_in() -> None:
    redactor = Redactor([])

    assert redactor.redact_text("https://example.com/a/b?c=d#e") == "https://example.com/[PATH]"
    assert redactor.redact_text("https://ada:made-up@example.com:8443/a") == "https://example.com:8443/[PATH]"
    assert redactor.redact_text("https://example.com/") == "https://example.com/"
    assert redactor.redact_text("See https://example.com/a/b.") == "See https://example.com/[PATH]."


def test_a_url_whose_host_cannot_be_told_apart_from_a_sign_in_loses_everything_after_the_scheme() -> None:
    # A password holding a slash ends the host early, so what looks like the
    # host is half a password. Nothing after the scheme is kept.
    after = Redactor([]).redact_text("postgres://app:made/up-word@db.example.com/pilot")

    assert after == "postgres://[PATH]"


def test_a_home_folder_keeps_its_shape_and_loses_the_user_name() -> None:
    redactor = Redactor([])

    assert redactor.redact_text("/Users/adalovelace/repos/pilot") == "/Users/[USER]/repos/pilot"
    assert redactor.redact_text("/Users/adalovelace") == "/Users/[USER]"
    assert redactor.redact_text("/home/adal/x") == "/home/[USER]/x"
    assert redactor.redact_text("/Users/Shared/x") == "/Users/Shared/x"


# ---------------------------------------------------------------------------
# What is left alone
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Build the example.",
        "Running the example build at 09:31:05 took 12.5 seconds.",
        "2026-11-16T09:31:00.000Z",
        "version 2.1.326 on branch claude/redaction-v0",
        "max_tokens = 4096",
        "the author = Ada",
        "127.0.0.1:8080 and ::1 are this Mac",
        "std::vector<int> and cafe::bad",
        "a 16-digit number that fails the card check: 4242 4242 4242 4241",
        "tests/export/test_export_scout.py::test_export_json_has_a_stable_shape",
    ],
)
def test_ordinary_text_is_left_as_it_was(text: str) -> None:
    assert redacted(text) == text


def test_text_that_holds_a_placeholder_already_is_not_redacted_twice() -> None:
    # "path" and "email" are terms here, and both are inside placeholders.
    redactor = Redactor(["path", "email"])

    after = redactor.redact_text("https://example.com/a and ada@example.com")

    assert after == "https://example.com/[PATH] and [EMAIL_1]"


def test_a_card_number_is_found_among_other_numbers() -> None:
    redactor = Redactor([])

    assert redactor.redact_text("4242 4242 4242 4242 12 29") == "[CARD_1] 12 29"
    assert redactor.redact_text("7 4111111111111111 and 4242-4242-4242-4242") == "7 [CARD_2] and [CARD_1]"
    assert redactor.redact_text("1 2 3 5555 5555 5555 4444 4111111111111111 9") == "1 2 3 [CARD_3] [CARD_2] 9"


def test_large_texts_are_redacted_in_seconds_not_minutes() -> None:
    # Tool results hold tables of numbers, minified code and embedded files.
    # Each of these is a shape one of the patterns could dwell on.
    large_texts = [
        "1 2 3 4 5 6 7 8 9 " * 20000,
        "0123456789" * 30000,
        "a " * 200000,
        "abcdefghij0123456789" * 20000,
        "data:image/png;base64," + "iVBORw0KGgoAAAANSUhEUgAA" * 20000,
        "9f8e7d6c5b4a3928\n" * 20000,
        "x.y.z.1.2.3:4:5::6 " * 20000,
        "password password password = = = " * 10000,
        "https://example.com/" + "a/" * 100000,
        "-----BEGIN PRIVATE KEY-----" * 5000,
        "+1 2 3 +4 5 6 (7) 8 9 0 " * 15000,
        "/Users/" * 40000,
        "word@" * 60000,
    ]
    started = time.monotonic()
    for large_text in large_texts:
        Redactor(["Zebra Mills"]).redact_text(large_text)

    assert time.monotonic() - started < 20


@pytest.mark.parametrize(
    "long_run",
    [
        # URL-safe base64 and dotted text with no white space: before the fix
        # the named-secret and email patterns restarted after every -, _ and
        # ., so each of these took minutes (goodall-3d95).
        "aB3-_xY9" * 50000,
        "ab." * 100000,
        "my-very_long.name-" * 20000 + "token",
        "token" * 60000 + "=",
        "a.b-c_d%e+f" * 30000 + "@",
        # A run of backslashes: the Windows home folder pattern started at
        # each one and scanned the rest (goodall-g8tb).
        "\\" * 200000,
        # Addresses followed by a colon, with no slash after any of them: the
        # git remote pattern looked for one from each address to the end of
        # the run (goodall-g8tb).
        "a@b.c:" * 30000,
        "ada@example.com:22," * 15000,
    ],
)
def test_a_long_run_with_no_white_space_is_redacted_in_seconds(long_run: str) -> None:
    started = time.monotonic()
    Redactor([]).redact_text(long_run)

    assert time.monotonic() - started < 5


def test_a_named_secret_is_found_at_the_start_of_its_name_wherever_it_sits() -> None:
    redactor = Redactor([])

    assert redactor.redact_text("my_db.api-token=hunter22hunter") == "my_db.api-token=[SECRET_1]"
    assert redactor.redact_text('pwd="first-secret"TOKEN=second-secret') == 'pwd="[SECRET_2]"TOKEN=[SECRET_3]'
    assert redactor.redact_text("token.name=not-a-secret-name") == "token.name=not-a-secret-name"


def test_an_email_address_that_follows_another_with_no_space_between_is_found_too() -> None:
    redactor = Redactor([])

    assert redactor.redact_text("ada@example.com-grace@example.org") == "[EMAIL_1][EMAIL_2]"
    assert redactor.redact_text("x" * 30 + ".long.name@example.com") == "[EMAIL_3]"


def test_text_glued_to_the_front_of_an_email_address_goes_with_it_however_long() -> None:
    # Percent-encoded addresses glued to the front of a real one are hidden
    # with it, however far back they reach (goodall-3d95).
    encoded_addresses = ["grace.hopper%40example.org", "alan.turing%40example.org", "edsger.dijkstra%40example.org"]
    glued = "to=" + "%2C".join(encoded_addresses) + "%2Cada@example.com"

    assert Redactor([]).redact_text(glued) == "to=[EMAIL_1]"


# ---------------------------------------------------------------------------
# Whole values: the dictionaries and lists a transcript is made of
# ---------------------------------------------------------------------------


def test_every_text_inside_a_value_is_redacted_and_everything_else_is_kept() -> None:
    redactor = Redactor([])
    value = {
        "content": [{"type": "text", "text": "mail ada@example.com"}, {"type": "text", "text": "ok"}],
        "count": 3,
        "ratio": 0.5,
        "done": True,
        "nothing": None,
    }

    after = redactor.redact_value(value)

    assert after == {
        "content": [{"type": "text", "text": "mail [EMAIL_1]"}, {"type": "text", "text": "ok"}],
        "count": 3,
        "ratio": 0.5,
        "done": True,
        "nothing": None,
    }
    assert value["content"] == [{"type": "text", "text": "mail ada@example.com"}, {"type": "text", "text": "ok"}]


def test_an_id_is_not_taken_for_a_secret_by_its_shape_alone() -> None:
    # A session id, a record id and a model's name are long runs of letters
    # and digits, which is all the random-looking rule goes by. Under a key
    # that says it is an id they are kept, so the export's transcripts still
    # join to each other.
    redactor = Redactor([])
    session_id = "1a2b3c4d-2222-4333-8444-555555555555"
    record_id = "20261116T093000Z-ada-lovelace-0000000a"
    value = {
        "id": session_id,
        "uuid": session_id,
        "goodall_work_block_id": record_id,
        "goodall_work_block_ids": [record_id],
        "model": "example-model-4-5-20260101",
        "text": f"resuming {session_id}",
    }

    after = redactor.redact_value(value)

    assert after["id"] == session_id
    assert after["uuid"] == session_id
    assert after["goodall_work_block_id"] == record_id
    assert after["goodall_work_block_ids"] == [record_id]
    assert after["model"] == "example-model-4-5-20260101"
    assert after["text"] == "resuming [SECRET_1]"


def test_a_fixed_word_of_the_format_is_kept_whole_under_its_own_key_only() -> None:
    # A transcript's format has fields that hold one of a few fixed words: a
    # message's role, an event's kind. A term found inside one would make
    # the transcript one Inspect refuses, so such a word is kept when it is
    # the whole value under its own key. The same word anywhere else, and
    # any other value under that key, is redacted as usual.
    redactor = Redactor(["Ser"])
    fixed_words = {"role": {"user", "assistant"}}
    value = {
        "role": "user",
        "text": "user",
        "messages": [{"role": "user"}, {"role": "a user named Serena"}],
    }

    after = redactor.redact_value(value, fixed_words=fixed_words)

    assert after == {
        "role": "user",
        "text": "u[TERM_1]",
        "messages": [{"role": "user"}, {"role": "a u[TERM_1] named [TERM_1]ena"}],
    }


def test_a_timestamp_of_the_format_is_kept_whole_under_its_own_key_only() -> None:
    # A transcript's format has fields that hold a timestamp, which Inspect
    # refuses when it is not one. A term with digits in it, such as a year,
    # can be found inside one (goodall-saby), so a value that is a whole
    # timestamp under such a key is kept. The same text anywhere else, and
    # anything under that key that is not a timestamp, is redacted as usual.
    redactor = Redactor(["2026"])
    timestamp_keys = {"timestamp"}
    value = {
        "timestamp": "2026-11-16T09:31:00+00:00",
        "text": "2026-11-16T09:31:00+00:00",
        "events": [{"timestamp": "2026-11-16T09:32:00+00:00"}, {"timestamp": "around 2026"}],
    }

    after = redactor.redact_value(value, timestamp_keys=timestamp_keys)

    assert after == {
        "timestamp": "2026-11-16T09:31:00+00:00",
        "text": "[TERM_1]-11-16T09:31:00+00:00",
        "events": [{"timestamp": "2026-11-16T09:32:00+00:00"}, {"timestamp": "around [TERM_1]"}],
    }


def test_a_key_in_a_published_format_is_redacted_even_under_a_key_that_says_it_is_an_id() -> None:
    redactor = Redactor([])

    after = redactor.redact_value({"client_id": "sk-ant-api03-madeUpKeyForTests0123456789abcdefGHIJ"})

    assert after == {"client_id": "[SECRET_1]"}


def test_embedded_files_are_taken_out_whole() -> None:
    # A screenshot or an attached file is base64 text that no pattern can
    # read, so it goes whole.
    redactor = Redactor([])
    picture = "data:image/png;base64," + "iVBORw0KGgoAAAANSUhEUgAA" * 20

    after = redactor.redact_value({"image": picture, "data": "QUJD" * 100})

    assert after == {"image": "[DATA]", "data": "[DATA]"}


# ---------------------------------------------------------------------------
# Counts
# ---------------------------------------------------------------------------


def test_counts_say_how_many_replacements_each_rule_made() -> None:
    redactor = Redactor(["Zebra Mills"])
    redactor.redact_text("ada@example.com, ada@example.com and grace@example.com about Zebra Mills")
    redactor.redact_text(
        "https://example.com/a and /Users/adalovelace/x with ghp_madeUpGithubTokenForTests0123456789ab"
    )
    redactor.redact_text("DB_PASSWORD=hunter-two-horses and 9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c")

    assert redactor.replacement_counts() == {
        "secrets": 3,
        "emails": 3,
        "phone_numbers": 0,
        "card_numbers": 0,
        "ip_addresses": 0,
        "urls": 1,
        "home_folders": 1,
        "terms": 1,
        "embedded_data": 0,
    }
    assert redactor.secret_counts_by_kind() == {"known_format": 1, "named_like_a_secret": 1, "random_looking": 1}
    assert redactor.distinct_counts() == {
        "secrets": 3,
        "emails": 2,
        "phone_numbers": 0,
        "card_numbers": 0,
        "ip_addresses": 0,
        "terms": 1,
    }


def test_the_policy_version_is_0() -> None:
    assert REDACTION_POLICY_VERSION == "0"


# ---------------------------------------------------------------------------
# The term list
# ---------------------------------------------------------------------------


def test_a_term_list_is_one_term_per_line_with_comments_and_blank_lines_ignored(tmp_path: Path) -> None:
    term_list = tmp_path / "redaction-terms.txt"
    term_list.write_text("# customers\nZebra Mills\n\n  Project Halibut  \n#Grace\n")

    assert read_term_list(term_list) == ["Zebra Mills", "Project Halibut"]


def test_a_missing_term_list_is_no_terms(tmp_path: Path) -> None:
    assert read_term_list(tmp_path / "redaction-terms.txt") == []


def test_a_longer_term_wins_over_a_shorter_one_inside_it() -> None:
    redactor = Redactor(["Zebra", "Zebra Mills"])

    after = redactor.redact_text("Zebra Mills and Zebra")

    assert after == "[TERM_1] and [TERM_2]"


if __name__ == "__main__":
    for rule_name, (found_count, total_count) in recall_per_rule().items():
        print(f"{rule_name}: {found_count} of {total_count}")
    print(f"known misses: {len(KNOWN_MISSES) + len(KNOWN_VALUE_MISSES)}")


def test_the_note_in_place_of_words_given_to_an_agent_is_kept_whole_and_the_text_around_it_redacted() -> None:
    # goodall-4ev6.11.7: a term that is one of the note's own words must not
    # turn the note into "[Left out: these words were given to an [TERM_1] ...]".
    note = "[Left out: these words were given to an agent on December 14, 2026 at the person's request.]"
    redactor = Redactor(["agent", "December", "2026"])

    assert redactor.redact_text(note) == note
    assert redactor.redact_text(f"An agent wrote: {note}") == f"An [TERM_1] wrote: {note}"
    assert redactor.replacement_counts()["terms"] == 1
