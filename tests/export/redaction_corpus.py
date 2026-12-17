"""A made-up corpus of Claude Code transcript entries with private-looking items planted in them.

Used by tests/export/test_redaction.py, which measures how many planted
items each rule of redaction policy version 0 finds, and by
tests/export/test_export_scout_redact.py, which exports the corpus and
looks for the planted items in the redacted database.

Everything here is invented. The keys follow the published shape of each
issuer's keys but were typed by hand for this file, the card numbers are
the card networks' published test numbers, the phone numbers are in ranges
reserved for fiction, the IP addresses are in ranges reserved for
documentation, and the people and companies do not exist. A real
transcript holds a person's private prompts and is never copied into a
test.

Three lists:

- `PLANTED_ITEMS` is what version 0 is built to find. Each item names its
  rule, the text around it, and the exact strings that must be gone
  afterward (`must_remove`) and that must stay (`must_keep`).
- `PLANTED_VALUES` is the same for items held in a dictionary or list
  rather than in a text: a password under its own key, a card number
  stored as a number.
- `KNOWN_MISSES` and `KNOWN_VALUE_MISSES` are what version 0 is known not to find: names, context,
  and shapes it has no pattern for. The tests assert these survive, so the
  limits written in docs/export/redaction-rules.md are checked, and a
  later version that finds one has to move it and update the docs.
"""

from dataclasses import dataclass, field
from typing import Any

# The rules, by the names the redaction module counts them under.
SECRETS = "secrets"
EMAILS = "emails"
PHONE_NUMBERS = "phone_numbers"
CARD_NUMBERS = "card_numbers"
IP_ADDRESSES = "ip_addresses"
URLS = "urls"
HOME_FOLDERS = "home_folders"
TERMS = "terms"

ALL_RULES = [SECRETS, EMAILS, PHONE_NUMBERS, CARD_NUMBERS, IP_ADDRESSES, URLS, HOME_FOLDERS, TERMS]

# The person's own term list for the corpus: a customer, a project code name
# and a colleague, as they would write them, one per line.
TERM_LIST_TEXT = """\
# Names goodall cannot guess. One per line.
Zebra Mills
Project Halibut

Grace Hopperton
"""


@dataclass
class PlantedItem:
    """One private-looking item, the made-up text it sits in, and what redaction must do to it."""

    rule: str
    text: str
    must_remove: list[str]
    must_keep: list[str] = field(default_factory=list)


def planted(rule: str, text: str, must_remove: list[str], must_keep: list[str] | None = None) -> PlantedItem:
    return PlantedItem(rule, text, must_remove, must_keep or [])


# The body of a made-up private key: lines of base64 as in a real PEM file.
PRIVATE_KEY_BODY_LINES = [
    "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQDExampleOnly/Qx",
    "madeUpKeyBody+NotARealKey/abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMN",
    "OPQRSTUVWXYZ/onlyLettersHereAndSlashes+andPlusSigns/noDigitsAtAll",
]
PRIVATE_KEY = (
    "-----BEGIN RSA PRIVATE KEY-----\n" + "\n".join(PRIVATE_KEY_BODY_LINES) + "\n-----END RSA PRIVATE KEY-----"
)

JSON_WEB_TOKEN = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJzdWIiOiJtYWRlLXVwLXN1YmplY3QiLCJuYW1lIjoiTm9ib2R5In0"
    ".c2lnbmF0dXJlLW1hZGUtdXAtZm9yLXRlc3Rz"
)

# Written in two parts each, as tests/core/test_quoting.py writes its made-up
# keys: GitHub refuses a push that holds a whole text in one of these
# formats, made-up or not.
SLACK_TOKEN = "xoxb-" + "000000000000-000000000000-madeUpSlackTokenForTests"
STRIPE_KEY = "sk_live_" + "madeUpStripeKey0123456789ab"

PLANTED_ITEMS = [
    # ---- Secrets: keys in a published format --------------------------------
    planted(
        SECRETS,
        "Use my key sk-ant-api03-madeUpKeyForTests0123456789abcdefGHIJ for this.",
        ["sk-ant-api03-madeUpKeyForTests0123456789abcdefGHIJ", "madeUpKeyForTests"],
    ),
    planted(
        SECRETS,
        "export OPENAI_API_KEY=sk-proj-madeUpProjectKey0123456789abcdefghij",
        ["sk-proj-madeUpProjectKey0123456789abcdefghij"],
    ),
    planted(
        SECRETS,
        "The old key was sk-abcdefghijklmnopqrstuvwxyzABCDEFGHIJ0123 before we rotated it.",
        ["sk-abcdefghijklmnopqrstuvwxyzABCDEFGHIJ0123"],
    ),
    planted(
        SECRETS,
        "remote: token ghp_madeUpGithubTokenForTests0123456789ab was used",
        ["ghp_madeUpGithubTokenForTests0123456789ab"],
    ),
    planted(
        SECRETS,
        "github_pat_11MADEUP0abcdefghijklmn_opqrstuvwxyz0123456789 is the fine-grained one",
        ["github_pat_11MADEUP0abcdefghijklmn_opqrstuvwxyz0123456789"],
    ),
    planted(
        SECRETS,
        "aws_access_key_id = AKIAMADEUPKEY0123456",
        ["AKIAMADEUPKEY0123456"],
    ),
    planted(
        SECRETS,
        "aws_secret_access_key = madeUp/SecretKey+ForTests/0123456789abcdEF",
        ["madeUp/SecretKey+ForTests/0123456789abcdEF", "SecretKey+ForTests"],
    ),
    planted(
        SECRETS,
        "SLACK_BOT_TOKEN: " + SLACK_TOKEN,
        [SLACK_TOKEN],
    ),
    planted(
        SECRETS,
        "maps key AIzaMadeUpGoogleKeyForTests0123456789ab in the page source",
        ["AIzaMadeUpGoogleKeyForTests0123456789ab"],
    ),
    planted(
        SECRETS,
        "Here is the deploy key:\n" + PRIVATE_KEY + "\nKeep it safe.",
        ["BEGIN RSA PRIVATE KEY", *PRIVATE_KEY_BODY_LINES],
        ["Here is the deploy key:", "Keep it safe."],
    ),
    planted(
        SECRETS,
        "curl -H 'Authorization: Bearer " + JSON_WEB_TOKEN + "' api.example.com",
        [JSON_WEB_TOKEN, "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9", "c2lnbmF0dXJlLW1hZGUtdXAtZm9yLXRlc3Rz"],
    ),
    # ---- Secrets: named like a secret ---------------------------------------
    planted(SECRETS, "DB_PASSWORD=hunter-two-horses", ["hunter-two-horses"], ["DB_PASSWORD"]),
    planted(SECRETS, 'config = {"password": "correct horse battery"}', ["correct horse battery"], ["password"]),
    planted(
        SECRETS,
        'The file holds {\\"api_key\\": \\"madeupshortkey\\"} as escaped JSON.',
        ["madeupshortkey"],
    ),
    planted(SECRETS, "client_secret: 'made up client secret'", ["made up client secret"]),
    planted(SECRETS, "Authorization: Bearer madeUpOpaqueBearerValue", ["madeUpOpaqueBearerValue"]),
    # ---- Secrets: long and random-looking, with no name or known format -----
    planted(
        SECRETS,
        "The webhook signing value is 9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c and nothing else.",
        ["9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c"],
    ),
    planted(
        SECRETS,
        "Stripe says " + STRIPE_KEY + " is the live one.",
        [STRIPE_KEY],
    ),
    planted(
        SECRETS,
        "npm_madeUpNpmTokenForTests0123456789abcdef went into .npmrc",
        ["npm_madeUpNpmTokenForTests0123456789abcdef"],
    ),
    # ---- Secrets inside URLs ------------------------------------------------
    planted(
        SECRETS,
        "DATABASE_URL=postgres://app_user:made-up-db-password@db.example.com:5432/pilot",
        ["made-up-db-password", "app_user"],
        ["db.example.com"],
    ),
    planted(
        SECRETS,
        "GET https://api.example.com/v1/things?api_key=madeUpQueryKey0123456789&page=2 returned 200",
        ["madeUpQueryKey0123456789", "page=2"],
        ["api.example.com"],
    ),
    # ---- Email addresses ----------------------------------------------------
    planted(EMAILS, "Send the draft to grace.hopperton@example.com today.", ["grace.hopperton@example.com"]),
    planted(EMAILS, "From: Ada <ada+billing@mail.example.co.uk>", ["ada+billing@mail.example.co.uk"]),
    planted(EMAILS, "git config user.email first_last-99@example.org", ["first_last-99@example.org"]),
    planted(EMAILS, "CC'd (j.doe@sub.example.net), who agreed.", ["j.doe@sub.example.net"], ["who agreed."]),
    planted(EMAILS, "mailto:SUPPORT@EXAMPLE.COM", ["SUPPORT@EXAMPLE.COM"]),
    # ---- Phone numbers ------------------------------------------------------
    planted(PHONE_NUMBERS, "Call me on +1 (202) 555-0143 after lunch.", ["(202) 555-0143", "555-0143"]),
    planted(PHONE_NUMBERS, "Her mobile is +44 7700 900123.", ["7700 900123", "+44 7700"]),
    planted(PHONE_NUMBERS, "Office: 202-555-0178", ["202-555-0178"]),
    planted(PHONE_NUMBERS, "tel 202.555.0199 ext 4", ["202.555.0199"]),
    planted(PHONE_NUMBERS, "London desk 020 7946 0958, mornings only", ["020 7946 0958", "7946 0958"]),
    planted(PHONE_NUMBERS, "text 07700 900456 when you land", ["07700 900456"]),
    planted(PHONE_NUMBERS, "+33 1 99 00 12 34 is the Paris line", ["1 99 00 12 34"]),
    planted(PHONE_NUMBERS, "WhatsApp +61491570156", ["+61491570156", "61491570156"]),
    # ---- Card numbers (the networks' published test numbers) ----------------
    planted(CARD_NUMBERS, "Charge 4242 4242 4242 4242 for the order.", ["4242 4242 4242 4242"]),
    planted(CARD_NUMBERS, "card=4111111111111111&cvc=123", ["4111111111111111"]),
    planted(CARD_NUMBERS, "Mastercard 5555-5555-5555-4444 on file", ["5555-5555-5555-4444"]),
    planted(CARD_NUMBERS, "Amex 378282246310005 expired", ["378282246310005"]),
    planted(CARD_NUMBERS, "Amex written 3782 822463 10005 on the form", ["3782 822463 10005"]),
    planted(CARD_NUMBERS, "Discover 6011111111111117.", ["6011111111111117"]),
    # ---- IP addresses -------------------------------------------------------
    planted(IP_ADDRESSES, "ssh deploy@192.0.2.44 failed", ["192.0.2.44"]),
    planted(IP_ADDRESSES, "The server at 203.0.113.7.", ["203.0.113.7"]),
    planted(IP_ADDRESSES, "allow from 198.51.100.0/24", ["198.51.100.0"]),
    planted(IP_ADDRESSES, "listening on 10.20.30.40:8443", ["10.20.30.40"], [":8443"]),
    planted(IP_ADDRESSES, "AAAA record 2001:db8:85a3::8a2e:370:7334 added", ["2001:db8:85a3::8a2e:370:7334"]),
    planted(IP_ADDRESSES, "link-local fe80::1ff:fe23:4567:890a seen", ["fe80::1ff:fe23:4567:890a"]),
    planted(IP_ADDRESSES, "open http://192.0.2.99:8080/admin/users", ["192.0.2.99", "admin/users"]),
    # ---- URLs: the path and query go, the host stays -------------------------
    planted(
        URLS,
        "See https://docs.example.com/customers/zebra/contract.pdf for the terms.",
        ["customers/zebra/contract.pdf", "contract"],
        ["https://docs.example.com", "for the terms."],
    ),
    planted(
        URLS,
        "Search was https://www.example.com/search?q=divorce+lawyer+near+me&lang=en",
        ["divorce", "lawyer", "search?q", "lang=en"],
        ["www.example.com"],
    ),
    planted(
        URLS,
        "[the ticket](https://tracker.example.org/browse/SECRET-42#comment-7) says so",
        ["browse/SECRET-42", "comment-7"],
        ["tracker.example.org", "says so"],
    ),
    planted(
        URLS,
        "clone git@code.example.com:ada-lovelace-private/halibut-pricing.git first",
        ["ada-lovelace-private", "halibut-pricing"],
        ["code.example.com"],
    ),
    planted(
        URLS,
        "s3://example-bucket/exports/2026/customers.csv was public",
        ["exports/2026/customers.csv", "customers.csv"],
        ["example-bucket"],
    ),
    planted(
        URLS,
        "fetch('http://intranet.example.com:8080/hr/salaries?year=2026')",
        ["hr/salaries", "year=2026"],
        ["intranet.example.com:8080"],
    ),
    planted(
        URLS,
        "open file:///Users/adalovelace/Documents/tax-return.pdf",
        ["adalovelace", "tax-return"],
    ),
    planted(URLS, "The site https://example.com is up.", [], ["https://example.com", "is up."]),
    # ---- The home folder's user name in paths --------------------------------
    planted(
        HOME_FOLDERS,
        "Read /Users/adalovelace/repos/pilot/src/main.py",
        ["adalovelace"],
        ["/Users/", "/repos/pilot/src/main.py"],
    ),
    planted(HOME_FOLDERS, "cd /Users/grace.h/Desktop && ls", ["grace.h"], ["/Desktop && ls"]),
    planted(HOME_FOLDERS, "/home/adal/.ssh/config: line 4", ["adal/"], ["/.ssh/config: line 4"]),
    planted(
        HOME_FOLDERS,
        "~/.claude/projects/-Users-adalovelace-repos-pilot/11111111.jsonl",
        ["adalovelace"],
        ["-repos-pilot"],
    ),
    planted(HOME_FOLDERS, "C:\\Users\\adal\\Documents\\notes.txt", ["adal\\"], ["\\Documents\\notes.txt"]),
    planted(HOME_FOLDERS, "Shared files are in /Users/Shared/pilot", [], ["/Users/Shared/pilot"]),
    # ---- The person's own term list -----------------------------------------
    planted(TERMS, "The Zebra Mills renewal is due in March.", ["Zebra Mills"], ["renewal is due in March."]),
    planted(TERMS, "zebra mills asked again", ["zebra mills"]),
    planted(TERMS, "Rename project halibut to something public.", ["project halibut", "halibut"]),
    planted(TERMS, "Grace Hopperton's review of ZEBRA MILLS", ["Grace Hopperton", "ZEBRA MILLS"]),
]


@dataclass
class PlantedValue:
    """One private-looking item held in a dictionary or list, not in a text.

    A tool's arguments and a tool's structured result are dictionaries, so
    a password can sit under its own key, with no text that holds both the
    name and the value, and a card number can be a number rather than text.
    `must_remove` and `must_keep` are looked for in the value written out as
    JSON after redaction.
    """

    rule: str
    value: dict[str, Any]
    must_remove: list[str]
    must_keep: list[str] = field(default_factory=list)


PLANTED_VALUES = [
    # ---- Secrets under a key named like a secret (goodall-rh1e) -------------
    PlantedValue(SECRETS, {"username": "ada", "password": "hunter22x"}, ["hunter22x"], ["password", "ada"]),
    PlantedValue(SECRETS, {"env": {"DB_PASSWORD": "made-up pass 7"}}, ["made-up pass 7", "pass 7"], ["DB_PASSWORD"]),
    PlantedValue(SECRETS, {"apiKey": "madeupkeyvalue"}, ["madeupkeyvalue"], ["apiKey"]),
    PlantedValue(SECRETS, {"client_secret": ["first-made-up", "second-made-up"]}, ["first-made-up", "second-made-up"]),
    PlantedValue(SECRETS, {"pin_passcode_password": 73914286}, ["73914286"], ["pin_passcode_password"]),
    # ---- Secrets one step away from their name (goodall-2kos) ---------------
    PlantedValue(SECRETS, {"password": {"value": "hunter22x"}}, ["hunter22x"], ["password", "value"]),
    PlantedValue(
        SECRETS,
        {"credentials": {"user": "ada", "secret": {"current": "made-up-current", "previous": [12345678]}}},
        ["made-up-current", "12345678"],
        ['"user": "ada"'],
    ),
    PlantedValue(SECRETS, {"name": "password", "value": "hunter22x"}, ["hunter22x"], ['"name": "password"']),
    PlantedValue(
        SECRETS,
        {"env": [{"name": "PATH_PREFIX", "value": "/opt/made-up"}, {"name": "DB_PASSWORD", "value": "made-up-pass"}]},
        ["made-up-pass"],
        ["/opt/made-up", "DB_PASSWORD"],
    ),
    PlantedValue(SECRETS, {"Key": "ApiToken", "Value": "madeuptokenvalue"}, ["madeuptokenvalue"], ["ApiToken"]),
    # A nearer name like a secret wins over an outer one with "token" in it,
    # under which digits alone would be kept as a count.
    PlantedValue(SECRETS, {"token_request": {"password": 73914286}}, ["73914286"], ["password"]),
    PlantedValue(SECRETS, {"token_request": {"password": "73914286"}}, ["73914286"], ["password"]),
    PlantedValue(
        SECRETS,
        {"tokens": [{"name": "password", "value": "73914286"}]},
        ["73914286"],
        ['"name": "password"'],
    ),
    # ---- Card numbers stored as numbers (goodall-rh1e) ----------------------
    PlantedValue(CARD_NUMBERS, {"card": 4111111111111111, "cvc": 123}, ["4111111111111111"], ['"cvc": 123']),
    PlantedValue(CARD_NUMBERS, {"payment": {"number": 5555555555554444}}, ["5555555555554444"]),
    PlantedValue(
        CARD_NUMBERS, {"cards_on_file": [378282246310005, 6011111111111117]}, ["378282246310005", "6011111111111117"]
    ),
    PlantedValue(CARD_NUMBERS, {"amount_in_cents": 4200, "card": 4242424242424242}, ["4242424242424242"], ["4200"]),
]

# What version 0 is known not to find in a dictionary or list: (what it is,
# the value, the string that survives in it written out as JSON).
KNOWN_VALUE_MISSES: list[tuple[str, Any, str]] = [
    ("a password given to a command as its own argument", {"args": ["--password", "hunter22x"]}, "hunter22x"),
]

# What version 0 is known not to find. Each is (what it is, text, the string
# that survives). See the module docstring.
KNOWN_MISSES = [
    ("a person's name", "Ask Wilhelmina Featherstonehaugh about the invoice.", "Wilhelmina Featherstonehaugh"),
    ("a company's name", "The Northwind Tapestry account is behind on payment.", "Northwind Tapestry"),
    (
        "something private that only context reveals",
        "My landlord in the blue house on Elm Street is suing me over the deposit.",
        "blue house on Elm Street",
    ),
    ("a health detail", "I was diagnosed with a made-up condition last spring.", "diagnosed with a made-up condition"),
    ("an email address written out in words", "write to ada at example dot com", "ada at example dot com"),
    ("a phone number with no separators", "ring 2025550143 tonight", "2025550143"),
    ("a phone number in words", "two oh two, five five five, oh one four three", "five five five"),
    ("a short password with no name beside it", "the wifi one is tulip-seven", "tulip-seven"),
    (
        "a key made only of letters, slashes and plus signs, with no name beside it",
        "use madeUp/OnlyLetters+AndSlashes/NoDigitsHere to sign",
        "OnlyLetters+AndSlashes",
    ),
    ("a web address with no scheme", "it is at example.com/customers/zebra", "customers/zebra"),
    ("the user name outside a home folder path", "logged in as adalovelace on the build machine", "adalovelace"),
    ("a street address", "Ship it to 12 Made Up Lane, Springfield", "12 Made Up Lane"),
    ("a term spelled differently from the list", "the Zebra-Mills deal", "Zebra-Mills"),
    ("a hardware (MAC) address", "the router is 00:1a:2b:3c:4d:5e", "00:1a:2b:3c:4d:5e"),
    ("a password given to a command", "curl -u ada:made-up-basic-word intranet", "made-up-basic-word"),
    ("the rest of a home folder name with a space in it", 'cwd is "/Users/Ada Lovelace"', "Lovelace"),
]


# ---------------------------------------------------------------------------
# The corpus as Claude Code transcript entries
# ---------------------------------------------------------------------------

CORPUS_SESSION = "4a4b4c4d-5555-4666-8777-888888888888"


def corpus_entry(**fields: Any) -> dict[str, Any]:
    """One transcript entry with the fields every Claude Code entry carries."""
    base: dict[str, Any] = {
        "sessionId": CORPUS_SESSION,
        "isSidechain": False,
        "cwd": "/Users/adalovelace/repos/pilot",
        "version": "2.1.326",
        "gitBranch": "main",
        "userType": "external",
    }
    base.update(fields)
    return base


def corpus_transcript_entries() -> list[dict[str, Any]]:
    """The planted items and values as one Claude session: each in a prompt, a reply, a tool call or a tool result.

    The items rotate through the four places text sits in a transcript, so
    every rule is tried in more than one of them.
    """
    entries: list[dict[str, Any]] = []
    previous_uuid: str | None = None
    for number, item in enumerate(PLANTED_ITEMS):
        second = number % 60
        minute = 31 + number // 60
        timestamp = f"2026-11-16T09:{minute:02d}:{second:02d}.000Z"
        uuid = f"corpus-{number}"
        place = number % 4
        if place == 0:
            entry = corpus_entry(
                type="user",
                uuid=uuid,
                parentUuid=previous_uuid,
                timestamp=timestamp,
                origin={"kind": "human"},
                permissionMode="default",
                message={"role": "user", "content": item.text},
            )
        elif place == 1:
            entry = corpus_entry(
                type="assistant",
                uuid=uuid,
                parentUuid=previous_uuid,
                timestamp=timestamp,
                message={
                    "id": f"msg_{number}",
                    "type": "message",
                    "role": "assistant",
                    "model": "example-model",
                    "content": [{"type": "text", "text": item.text}],
                    "stop_reason": "end_turn",
                    "usage": {"input_tokens": 10, "output_tokens": 5},
                },
            )
        elif place == 2:
            entry = corpus_entry(
                type="assistant",
                uuid=uuid,
                parentUuid=previous_uuid,
                timestamp=timestamp,
                message={
                    "id": f"msg_{number}",
                    "type": "message",
                    "role": "assistant",
                    "model": "example-model",
                    "content": [
                        {"type": "tool_use", "id": f"toolu_{number}", "name": "Bash", "input": {"command": item.text}}
                    ],
                    "stop_reason": "tool_use",
                    "usage": {"input_tokens": 10, "output_tokens": 5},
                },
            )
        else:
            entry = corpus_entry(
                type="user",
                uuid=uuid,
                parentUuid=previous_uuid,
                timestamp=timestamp,
                toolUseResult={"stdout": item.text, "stderr": "", "interrupted": False},
                message={
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": f"toolu_{number - 1}",
                            "content": item.text,
                            "is_error": False,
                        }
                    ],
                },
            )
        entries.append(entry)
        previous_uuid = uuid
    # The planted values, each as the arguments of a tool call: the one place
    # in a transcript where a dictionary of the agent's own making sits.
    for value_number, planted_value in enumerate(PLANTED_VALUES):
        number = len(PLANTED_ITEMS) + value_number
        uuid = f"corpus-{number}"
        entry = corpus_entry(
            type="assistant",
            uuid=uuid,
            parentUuid=previous_uuid,
            timestamp=f"2026-11-16T10:30:{value_number:02d}.000Z",
            message={
                "id": f"msg_{number}",
                "type": "message",
                "role": "assistant",
                "model": "example-model",
                "content": [
                    {
                        "type": "tool_use",
                        "id": f"toolu_{number}",
                        "name": "mcp__made_up__sign_in",
                        "input": planted_value.value,
                    }
                ],
                "stop_reason": "tool_use",
                "usage": {"input_tokens": 10, "output_tokens": 5},
            },
        )
        entries.append(entry)
        previous_uuid = uuid
    return entries
