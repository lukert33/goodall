"""Turn an eval's real records into test fixtures that may be made public.

Run by a person on the Mac that holds the records, never by the test suite:

    python3 tests/fixture_scrubber.py <plan.toml> --source <records folder> --output <review folder>

The plan names each fixture and the files, or lines of a file, it is cut
from. It stays on the Mac with the records, because it holds the stand-ins
for private names and the salt. docs/analysis/fixture-scrubbing.md has the
rules and an example plan. The tests (tests/analysis/test_fixture_scrubber.py)
run it only on made-up records.

What a fixture keeps, so a test over it checks the real shape: every key,
the nesting and order of every value, numbers, booleans and nulls, ids and
times, and the names of kinds (a record's `type`, a tool's `name`, an app's
name). What it loses: every text a person, an agent or a website wrote,
which becomes placeholder text of the same shape (same length, the same
spaces, line breaks and punctuation, letters for letters and digits for
digits). The same text always becomes the same placeholder, so a path or a
prompt that appears in two records still matches.

Three traps this module is shaped around:

- A kept value can still name something private: a tool name that is a
  domain, a hostname, an account name inside a work block id. So private
  names are swapped for stand-ins first, and a kept value that looks like
  a site, a URL or an email address is replaced like any text.
- Codex keeps JSON inside strings (a tool call's `arguments`). A string
  that parses as a JSON object or array is scrubbed inside and written
  back as JSON, or the fixture would stop parsing where the real one did.
- Placeholder letters are random, so they could spell a private name by
  chance. A placeholder that would is drawn again.

Before anything is written where the owner will look, every domain, URL
host and email address found in the source files, and every private name
in the plan, is searched for in what was written. One found anywhere
stops the harvest and leaves no output: `LeakFound`.
"""

import argparse
import functools
import hashlib
import json
import random
import re
import shutil
import sys
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

# Keys whose value is the name of a kind, an enum or a version, never text a
# person or an agent wrote. Their values are kept when they look like a name
# (no spaces, no site). Anything not named here is treated as written text.
KEPT_NAME_KEYS = {
    "access",
    "account_mode",
    "actionName",
    "approval_policy",
    "approvals_reviewer",
    "claude_code_version",
    "cli_version",
    "client",
    "collaboration_mode_kind",
    "comp_hash",
    "compaction_model_hash",
    "connectorId",
    "connector_id",
    "content_item_kinds",
    "contributor_id",
    "effort",
    "end_state",
    "goodall_version",
    "history_mode",
    "hostname",
    "id",
    "kind",
    "limit_id",
    "line_type",
    "macos_version",
    "missing_path_behavior",
    "mode",
    "model",
    "model_provider",
    "model_provider_id",
    "model_search_state",
    "multi_agent_version",
    "name",
    "namespace",
    "network",
    "personality",
    "phase",
    "plan_type",
    "process_id",
    "profile",
    "reason",
    "reasoning_effort",
    "reasoning_summary",
    "record_type",
    "ref_id",
    "required",
    "response_length",
    "role",
    "server",
    "server_name",
    "service_tier",
    "shell",
    "source",
    "status",
    "summary",
    "syntax",
    "telemetry",
    "thread_source",
    "tool",
    "tool_name",
    "truncated_fields",
    "turn_trigger",
    "type",
    "version",
    "work_block_id",
    "workstream",
}

# Keys whose value is an application's name, which may hold spaces
# ("System Settings"). Kept unless it looks like a site. Codex's actor
# labels read `originator`, so a fixture without it labels prompts wrongly.
KEPT_APPLICATION_KEYS = {"app", "originator"}

# Folder names that say where a record lives, not what anyone wrote. A path
# keeps these, and any part that begins with a digit (a date, a time, an id).
KEPT_PATH_PARTS = {
    "",
    ".",
    "..",
    "~",
    ".aws",
    ".claude",
    ".codex",
    ".gemini",
    ".git",
    ".system",
    ".system_generated",
    "Application Support",
    "activitywatch",
    "activitywatch-sync",
    "annotations",
    "log-directory",
    "record-repo",
    "copies",
    "heartbeats",
    "receivers",
    "telemetry",
    "timeline",
    "transcript-sync",
    "work-blocks",
    "Codex",
    "Desktop",
    "Documents",
    "Downloads",
    "Library",
    "Users",
    "antigravity",
    "bin",
    "brain",
    "chunks",
    "codex",
    "conversations",
    "events",
    "gemini",
    "home",
    "local",
    "logs",
    "opt",
    "private",
    "projects",
    "root",
    "scratch",
    "sessions",
    "skills",
    "steps",
    "tmp",
    "transcript",
    "transcript_full",
    "usr",
    "var",
}

# Keys whose value is a path even when it does not begin with a slash: goodall's
# own records name copied files relative to the log directory.
PATH_KEYS = {"cwd", "file", "folder", "path"}

# File names in the layouts goodall copies, kept so a record that names a file
# still names the file beside it: ActivityWatch's bucket files and Codex's rollouts.
# Files named by the apps and by goodall, the same on every Mac.
KEPT_FILE_NAMES = {
    "active-work-block.json",
    "buckets.json",
    "claude-config-folders.json",
    "info.json",
    "output.txt",
    "receipts.jsonl",
    "transcript.jsonl",
    "transcript_full.jsonl",
}

# Keys whose value is an id of a real account, person or Mac, the same in
# every record it made. Replaced by another id of the same shape, the same
# one every time, so records that share it still share it.
REPLACED_ID_KEYS = {"account_id", "client_id", "creator_account_id", "device_id", "user_id"}

# A part of a path that begins with a digit is kept only when it is a date,
# a time or a number, possibly with an extension: "2026", "20261205T152841.704797Z".
DATE_OR_NUMBER_PART = re.compile(r"^[0-9][0-9TZ:._-]*$")

KEPT_FILE_NAME = re.compile(r"^(aw-watcher-[a-z-]+_[A-Za-z0-9._-]+|rollout-[0-9T-]+-[0-9a-f-]+\.jsonl)$")

# File extensions a dotted name may end in without being a site.
FILE_EXTENSIONS = {
    "csv",
    "db",
    "git",
    "html",
    "js",
    "json",
    "jsonl",
    "lock",
    "log",
    "md",
    "pbtxt",
    "plist",
    "py",
    "sh",
    "sqlite",
    "sqlite3",
    "toml",
    "ts",
    "txt",
    "yaml",
    "yml",
}

# Top-level domains to look for in the source when listing the names that must
# not survive. Hosts in URLs and email addresses are found whatever their domain.
COMMON_TOP_LEVEL_DOMAINS = (
    "com|net|org|io|ai|co|uk|us|dev|app|software|me|info|xyz|so|to|tv|book|books|press|studio|site|online|"
    "store|shop|tech|page|link|club|life|ly|is|ink|pub|blog|news|media|world|today|space|cloud|works|design|"
    "digital|agency|fm|gg|sh|eu|de|fr|ca|au|in|cc|biz|pro|one|reviews|reading|read|library|guide|email|mail"
)

UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
HEX_ID = re.compile(r"^[0-9a-fA-F]{8,}$")
PREFIXED_ID = re.compile(r"^[a-z]{1,12}_[0-9a-fA-F-]{8,}$")
WORK_BLOCK_ID = re.compile(r"^\d{8}T\d{6}Z-[A-Za-z0-9_-]+-[0-9a-f]{8}$")
TIME = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?)?(Z|[+-]\d{2}:?\d{2})?$")
NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
NAME = re.compile(r"^[A-Za-z0-9_.:@+/-]{1,100}$")
URL_OR_EMAIL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://|[^\s@]+@[^\s@]+\.[A-Za-z]{2,}|\bwww\.", re.IGNORECASE)
HOST_NAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")
URL_HOST = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://(?:[^/\s@\"']+@)?([^/\s:\"'?#\\]+)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
DOMAIN_WITH_COMMON_ENDING = re.compile(
    rf"(?<![\w-])(?:[A-Za-z0-9-]+\.)+(?:{COMMON_TOP_LEVEL_DOMAINS})(?![\w-])",
    re.IGNORECASE,
)

TEXT_SUFFIXES_READ_BY_LINE = {".jsonl"}
BINARY_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".ldb"}


class LeakFound(Exception):
    """A private name, site or address survived scrubbing; nothing was written."""


class PlanProblem(Exception):
    """The plan cannot be followed as written."""


@dataclass(frozen=True)
class HarvestRules:
    """What scrubbing needs to know: the salt, the stand-ins, and the names no placeholder may spell."""

    salt: str
    stand_ins: dict[str, str]
    forbidden: tuple[str, ...] = ()
    # What was kept as it was, gathered for the owner's review (see write_kept_values).
    kept_values: set[str] = field(default_factory=set, compare=False)
    kept_keys: set[str] = field(default_factory=set, compare=False)


@dataclass(frozen=True)
class FixtureFile:
    """One source file, given relative to the records folder, and the lines of it to keep (1-based, inclusive)."""

    source: str
    lines: tuple[tuple[int, int], ...] | None = None


@dataclass(frozen=True)
class Fixture:
    name: str
    files: tuple[FixtureFile, ...]


@dataclass(frozen=True)
class HarvestPlan:
    rules: HarvestRules
    fixtures: tuple[Fixture, ...]
    extra_forbidden: tuple[str, ...] = field(default=())


def load_plan(plan_path: Path) -> HarvestPlan:
    """Read a plan file. Its shape is in docs/analysis/fixture-scrubbing.md."""
    with plan_path.open("rb") as plan_file:
        settings = tomllib.load(plan_file)
    if not settings.get("salt"):
        raise PlanProblem(
            f'{plan_path} has no salt. Add a line such as salt = "<random words>", the same for every harvest.'
        )
    fixtures = []
    for fixture_settings in settings.get("fixtures", []):
        files = []
        for file_settings in fixture_settings.get("files", []):
            line_ranges = None
            if "lines" in file_settings:
                line_ranges = tuple((int(first), int(last)) for first, last in file_settings["lines"])
            files.append(FixtureFile(source=file_settings["source"], lines=line_ranges))
        fixtures.append(Fixture(name=fixture_settings["name"], files=tuple(files)))
    rules = HarvestRules(salt=str(settings["salt"]), stand_ins=dict(settings.get("stand_ins", {})))
    return HarvestPlan(rules=rules, fixtures=tuple(fixtures), extra_forbidden=tuple(settings.get("forbidden", [])))


def word_pattern(term: str) -> re.Pattern[str]:
    """Match a term on its own, not inside a longer word: `pat` matches in `-pat-`, never in `path`."""
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.IGNORECASE)


def apply_stand_ins(text: str, stand_ins: dict[str, str]) -> str:
    """Swap each private name for its stand-in, the longest first so `Pats-Mac.lan` wins over `pat`."""
    for private_name in sorted(stand_ins, key=len, reverse=True):
        text = word_pattern(private_name).sub(stand_ins[private_name], text)
    return text


def names_a_site_or_address(text: str) -> bool:
    """Whether a value holds a URL, an email address or a domain, which a fixture never keeps."""
    # Only domains with a known ending count: a dotted name of a kind, such
    # as Codex's "web.search", is not a site. Free text is replaced anyway;
    # this decides only for kept names, keys and paths.
    return bool(URL_OR_EMAIL.search(text) or DOMAIN_WITH_COMMON_ENDING.search(text))


# The characters a host name, an email address or an account name is made of.
# A run of them is where a forbidden name can be; anything else ends it.
NAME_RUN = re.compile(r"[A-Za-z0-9._%+@-]+")


@dataclass(frozen=True)
class ForbiddenNames:
    """The forbidden names, arranged to be found quickly in megabytes of text.

    A single pattern with thousands of alternatives is tried at every place
    in the text, which takes minutes. Instead, each run of name characters is
    cut at its word boundaries and each piece looked up in a set. A name with
    a space in it ("Ada Example") cannot be a piece, so those few are searched
    for with a pattern.
    """

    simple_names: frozenset[str]
    longest_simple_name: int
    names_with_spaces: re.Pattern[str] | None


@functools.lru_cache(maxsize=8)
def arrange_forbidden(forbidden: tuple[str, ...]) -> ForbiddenNames:
    simple_names = set()
    names_with_spaces = []
    for name in forbidden:
        if NAME_RUN.fullmatch(name):
            simple_names.add(name.lower())
        else:
            names_with_spaces.append(name)
    pattern = None
    if names_with_spaces:
        alternatives = "|".join(re.escape(name) for name in sorted(names_with_spaces, key=len, reverse=True))
        pattern = re.compile(rf"(?<![A-Za-z0-9])(?:{alternatives})(?![A-Za-z0-9])", re.IGNORECASE)
    longest = max((len(name) for name in simple_names), default=0)
    return ForbiddenNames(frozenset(simple_names), longest, pattern)


def forbidden_spans(text: str, forbidden: tuple[str, ...]) -> list[tuple[int, int]]:
    """Where in the text a forbidden name stands on its own (see word_pattern), as start and end positions."""
    if not forbidden:
        return []
    arranged = arrange_forbidden(forbidden)
    spans = []
    for run in NAME_RUN.finditer(text):
        run_text = run.group(0)
        # A name stands on its own where the character before it and after it is not a letter or digit.
        starts = []
        ends = []
        for position, character in enumerate(run_text):
            if character.isalnum() and (position == 0 or not run_text[position - 1].isalnum()):
                starts.append(position)
            if character.isalnum() and (position == len(run_text) - 1 or not run_text[position + 1].isalnum()):
                ends.append(position + 1)
        for start in starts:
            for end in ends:
                if end <= start:
                    continue
                if end - start > arranged.longest_simple_name:
                    break
                if run_text[start:end].lower() in arranged.simple_names:
                    spans.append((run.start() + start, run.start() + end))
    if arranged.names_with_spaces is not None:
        for match in arranged.names_with_spaces.finditer(text):
            spans.append((match.start(), match.end()))
    return spans


def draw_like(character: str, generator: random.Random) -> str:
    """A random letter for a letter, keeping its case; a random digit for a digit; anything else as it is."""
    if character.isalpha():
        if character.isupper():
            return generator.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        return generator.choice("abcdefghijklmnopqrstuvwxyz")
    if character.isdigit():
        return generator.choice("0123456789")
    return character


def placeholder_text(text: str, salt: str, forbidden: tuple[str, ...] = ()) -> str:
    """Text of the same shape: letters for letters, digits for digits, everything else as it was.

    Seeded by the salt and the text, so the same text always gives the same
    placeholder. Where the random letters happen to spell a forbidden name,
    the letters of that stretch alone are drawn again: a long text would
    almost surely spell some short name somewhere, so drawing the whole
    text again would never end.
    """
    seed = hashlib.sha256(f"{salt}\0{text}".encode()).digest()
    generator = random.Random(seed)
    characters = []
    for character in text:
        characters.append(draw_like(character, generator))
    for _ in range(100):
        spans = forbidden_spans("".join(characters), forbidden)
        if not spans:
            return "".join(characters)
        for start, end in spans:
            for position in range(start, end):
                characters[position] = draw_like(characters[position], generator)
    raise LeakFound(f"Could not make a placeholder for a text of length {len(text)} that spells no forbidden name.")


def is_id_or_time(text: str) -> bool:
    for pattern in (UUID, HEX_ID, PREFIXED_ID, TIME, NUMBER, WORK_BLOCK_ID):
        if pattern.match(text):
            return True
    return False


def scrub_path(path_text: str, rules: HarvestRules) -> str:
    """Scrub a path part by part, so its folders and the matching of one path to another survive."""
    scrubbed_parts = []
    stand_in_values = set(rules.stand_ins.values())
    for part in apply_stand_ins(path_text, rules.stand_ins).split("/"):
        stem, dot, extension = part.rpartition(".")
        if not (dot and stem and extension.lower() in FILE_EXTENSIONS):
            stem = part
        if (
            part in KEPT_PATH_PARTS
            or part in KEPT_FILE_NAMES
            or part in stand_in_values
            or DATE_OR_NUMBER_PART.match(part)
            or DATE_OR_NUMBER_PART.match(stem)
            or is_id_or_time(stem)
            or KEPT_FILE_NAME.match(part)
        ):
            scrubbed_parts.append(part)
            continue
        if dot and stem and extension.lower() in FILE_EXTENSIONS:
            scrubbed_parts.append(placeholder_text(stem, rules.salt, rules.forbidden) + "." + extension)
        else:
            scrubbed_parts.append(placeholder_text(part, rules.salt, rules.forbidden))
    return "/".join(scrubbed_parts)


def looks_like_path(text: str) -> bool:
    return (text.startswith("/") or text.startswith("~/")) and "\n" not in text and len(text) < 1000


def parse_embedded_json(text: str) -> Any:
    """The JSON object or array a string holds, or None."""
    stripped = text.strip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, (dict, list)):
        return parsed
    return None


def separators_are_spaced(original: str) -> bool:
    """Whether the first `:` or `,` outside a string is followed by a space, as Python's json writes by default.

    Looking for `", "` anywhere would be fooled by a string that holds one.
    """
    inside_string = False
    escaped = False
    for position, character in enumerate(original):
        if inside_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                inside_string = False
        elif character == '"':
            inside_string = True
        elif character in ":,":
            return original[position + 1 : position + 2] == " "
    return False


def dump_like(value: Any, original: str) -> str:
    """Write JSON back in the layout the original used: compact or spaced, escaped or not."""
    ensure_ascii = "\\u" in original
    if separators_are_spaced(original):
        return json.dumps(value, ensure_ascii=ensure_ascii)
    return json.dumps(value, ensure_ascii=ensure_ascii, separators=(",", ":"))


def scrub_string(text: str, key: str | None, rules: HarvestRules) -> str:
    """Scrub one string found under `key`. The module docstring gives the rules."""
    embedded = parse_embedded_json(text)
    if embedded is not None:
        return dump_like(scrub_value(embedded, None, rules), text)
    swapped = apply_stand_ins(text, rules.stand_ins)
    if key in REPLACED_ID_KEYS:
        return replacement_id(swapped, rules.salt)
    if swapped == "" or is_id_or_time(swapped):
        return swapped
    if looks_like_path(swapped) or (key in PATH_KEYS and "\n" not in swapped and " " not in swapped):
        return scrub_path(text, rules)
    if names_a_site_or_address(swapped):
        return placeholder_text(swapped, rules.salt, rules.forbidden)
    if key in KEPT_APPLICATION_KEYS or (key in KEPT_NAME_KEYS and NAME.match(swapped)):
        rules.kept_values.add(f"{key}: {swapped}")
        return swapped
    return placeholder_text(swapped, rules.salt, rules.forbidden)


def replacement_id(real_id: str, salt: str) -> str:
    """Another id of the same shape, hex digits for hex digits, the same for the same id."""
    generator = random.Random(hashlib.sha256(f"{salt}\0id\0{real_id}".encode()).digest())
    characters = []
    for character in real_id:
        if character in "0123456789abcdef":
            characters.append(generator.choice("0123456789abcdef"))
        elif character in "ABCDEF":
            characters.append(generator.choice("0123456789ABCDEF"))
        else:
            characters.append(draw_like(character, generator))
    return "".join(characters)


def scrub_key(key: str, rules: HarvestRules) -> str:
    """Scrub an object's key. Keys are structure, so most are kept, but some name things.

    ActivityWatch keys its buckets by an id holding the hostname, and Codex
    keys a table by a JSON array holding paths in the person's home folder.
    """
    embedded = parse_embedded_json(key)
    if embedded is not None:
        return dump_like(scrub_value(embedded, None, rules), key)
    swapped = apply_stand_ins(key, rules.stand_ins)
    if looks_like_path(swapped):
        return scrub_path(key, rules)
    if names_a_site_or_address(swapped):
        return placeholder_text(swapped, rules.salt, rules.forbidden)
    rules.kept_keys.add(swapped)
    return swapped


def scrub_value(value: Any, key: str | None, rules: HarvestRules) -> Any:
    """Scrub any JSON value, keeping keys, order and every non-string value as it is."""
    if isinstance(value, dict):
        scrubbed_object = {}
        for inner_key, inner_value in value.items():
            scrubbed_object[scrub_key(inner_key, rules)] = scrub_value(inner_value, inner_key, rules)
        return scrubbed_object
    if isinstance(value, list):
        scrubbed_list = []
        for item in value:
            scrubbed_list.append(scrub_value(item, key, rules))
        return scrubbed_list
    if isinstance(value, str):
        return scrub_string(value, key, rules)
    return value


def selected_lines(text: str, line_ranges: tuple[tuple[int, int], ...] | None) -> list[str]:
    lines = text.splitlines(keepends=True)
    if line_ranges is None:
        return lines
    chosen = []
    for first, last in line_ranges:
        if first < 1 or last < first or last > len(lines):
            raise PlanProblem(f"Lines {first} to {last} are outside a file of {len(lines)} lines.")
        chosen.extend(lines[first - 1 : last])
    return chosen


def scrub_json_file_text(text: str, rules: HarvestRules) -> str:
    """Scrub a whole JSON file, keeping its indentation and its final line break."""
    value = json.loads(text)
    scrubbed = scrub_value(value, None, rules)
    ensure_ascii = "\\u" in text
    second_line = text.split("\n", 2)[1] if text.count("\n") >= 2 else ""
    indent = len(second_line) - len(second_line.lstrip(" "))
    if indent:
        written = json.dumps(scrubbed, indent=indent, ensure_ascii=ensure_ascii)
    else:
        written = dump_like(scrubbed, text)
    if text.endswith("\n"):
        written += "\n"
    return written


def scrub_file_text(
    source_path: Path, text: str, line_ranges: tuple[tuple[int, int], ...] | None, rules: HarvestRules
) -> str:
    """Scrub a file by its kind: JSON Lines line by line, JSON as a whole, anything else as plain text."""
    suffix = source_path.suffix.lower()
    if suffix in TEXT_SUFFIXES_READ_BY_LINE:
        written_lines = []
        for line in selected_lines(text, line_ranges):
            ending = "\n" if line.endswith("\n") else ""
            body = line.rstrip("\n")
            if not body.strip():
                written_lines.append(line)
                continue
            try:
                parsed_line = json.loads(body)
            except json.JSONDecodeError:
                # A line cut short, as a writer stopped mid-line leaves it: keep it unreadable, in its shape.
                written_lines.append(placeholder_text(body, rules.salt, rules.forbidden) + ending)
                continue
            written_lines.append(dump_like(scrub_value(parsed_line, None, rules), body) + ending)
        return "".join(written_lines)
    if line_ranges is not None and suffix == ".json":
        raise PlanProblem(f"{source_path} is one JSON value, so lines cannot be cut from it. Drop `lines` for it.")
    if line_ranges is not None:
        return placeholder_text("".join(selected_lines(text, line_ranges)), rules.salt, rules.forbidden)
    if suffix == ".json":
        return scrub_json_file_text(text, rules)
    return placeholder_text(text, rules.salt, rules.forbidden)


def chunk_files_of(folder: Path) -> list[Path]:
    """The chunk files in a folder, in the order their writer numbered them."""
    chunk_files = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix.lower() == ".jsonl":
            chunk_files.append(path)
    return chunk_files


def scrub_chunks(chunk_texts: list[str], rules: HarvestRules) -> list[str]:
    """Scrub numbered pieces of one JSON Lines file, and cut them where the originals were cut.

    Antigravity may cut one step across two chunk files, so each piece is
    not JSON Lines by itself. The pieces are joined, scrubbed line by line,
    and cut again: each cut falls in the same line, at the same place in it,
    or at its end when the scrubbed line came out shorter.
    """
    cuts: list[tuple[int, int]] = []
    line_number = 0
    for chunk_text in chunk_texts[:-1]:
        line_number += chunk_text.count("\n")
        joined_so_far = "".join(chunk_texts[: len(cuts) + 1])
        offset_in_line = len(joined_so_far) - (joined_so_far.rfind("\n") + 1)
        cuts.append((line_number, offset_in_line))
    scrubbed_lines = scrub_file_text(Path("joined.jsonl"), "".join(chunk_texts), None, rules).splitlines(keepends=True)
    pieces = []
    piece_lines: list[str] = []
    next_line = 0
    # How much of the line at next_line earlier pieces took, when one line is cut more than once.
    taken_from_line = 0
    for cut_line, cut_offset in cuts:
        while next_line < cut_line:
            piece_lines.append(scrubbed_lines[next_line])
            next_line += 1
            taken_from_line = 0
        if next_line < len(scrubbed_lines):
            line_to_cut = scrubbed_lines[next_line]
            body_length = len(line_to_cut.rstrip("\n"))
            cut_at = max(0, min(cut_offset - taken_from_line, body_length))
            piece_lines.append(line_to_cut[:cut_at])
            scrubbed_lines[next_line] = line_to_cut[cut_at:]
            taken_from_line += cut_at
        pieces.append("".join(piece_lines))
        piece_lines = []
    pieces.append("".join(scrubbed_lines[next_line:]))
    return pieces


def names_that_must_not_survive(texts: list[str], plan: HarvestPlan) -> tuple[str, ...]:
    """Every private name in the plan, and every site and address the source mentions."""
    names = set()
    for private_name in plan.rules.stand_ins:
        names.add(private_name.lower())
    for extra_name in plan.extra_forbidden:
        names.add(extra_name.lower())
    for text in texts:
        for match in URL_HOST.finditer(text):
            host = match.group(1).lower().strip(".-").removeprefix("www.")
            # Text that only mentions "https://" leaves punctuation here, which names nothing.
            if HOST_NAME.match(host):
                names.add(host)
        for match in EMAIL.finditer(text):
            names.add(match.group(0).lower())
        for match in DOMAIN_WITH_COMMON_ENDING.finditer(text):
            names.add(match.group(0).lower().removeprefix("www."))
    return tuple(sorted(names))


def find_leaks(folder: Path, forbidden: tuple[str, ...]) -> list[str]:
    """Each forbidden name found in a written file or a written file's path, with where it was found."""
    leaks = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        relative_path = str(path.relative_to(folder))
        searched = relative_path + "\n" + path.read_text()
        names_found = set()
        for start, end in forbidden_spans(searched, forbidden):
            names_found.add(searched[start:end].lower())
        for name in sorted(names_found):
            leaks.append(f"{name} in {relative_path}")
    return leaks


def harvest(plan: HarvestPlan, source_folder: Path, output_folder: Path) -> list[Path]:
    """Scrub every fixture in the plan into the output folder, or write nothing and raise LeakFound."""
    if output_folder.exists():
        raise PlanProblem(
            f"{output_folder} already exists. Move it aside or choose another --output, so no old fixture is mixed in."
        )
    source_texts: dict[str, str] = {}
    for fixture in plan.fixtures:
        for fixture_file in fixture.files:
            source_path = source_folder / fixture_file.source
            if source_path.suffix.lower() in BINARY_SUFFIXES:
                raise PlanProblem(
                    f"{fixture_file.source} is a database, which the scrubber cannot read. Leave it out of the plan."
                )
            if source_path.is_dir():
                for chunk_file in chunk_files_of(source_path):
                    source_texts[str(chunk_file.relative_to(source_folder))] = chunk_file.read_text()
            else:
                source_texts[fixture_file.source] = source_path.read_text()
    forbidden = names_that_must_not_survive(list(source_texts.values()), plan)
    rules = replace(plan.rules, forbidden=forbidden)

    partial_folder = output_folder.with_name(output_folder.name + ".partial")
    if partial_folder.exists():
        shutil.rmtree(partial_folder)
    written_paths = []
    for fixture in plan.fixtures:
        for fixture_file in fixture.files:
            written: dict[str, str] = {}
            source_path = source_folder / fixture_file.source
            if source_path.is_dir():
                chunk_sources = []
                for chunk_file in chunk_files_of(source_path):
                    chunk_sources.append(str(chunk_file.relative_to(source_folder)))
                chunk_texts = []
                for chunk_source in chunk_sources:
                    chunk_texts.append(source_texts[chunk_source])
                for chunk_source, scrubbed_chunk in zip(chunk_sources, scrub_chunks(chunk_texts, rules), strict=True):
                    written[chunk_source] = scrubbed_chunk
            else:
                text = source_texts[fixture_file.source]
                written[fixture_file.source] = scrub_file_text(source_path, text, fixture_file.lines, rules)
            for written_source, scrubbed_text in written.items():
                # The same placeholder a record gives this path, so a record still names its file.
                destination_relative = scrub_path(written_source, rules)
                destination = partial_folder / fixture.name / destination_relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(scrubbed_text)
                written_paths.append(output_folder / fixture.name / destination_relative)

    leaks = find_leaks(partial_folder, forbidden)
    if leaks:
        shutil.rmtree(partial_folder)
        raise LeakFound("These would have survived scrubbing, so nothing was written:\n" + "\n".join(leaks))
    partial_folder.rename(output_folder)
    write_kept_values(rules, output_folder.with_name(output_folder.name + ".kept-values.txt"))
    return written_paths


def write_kept_values(rules: HarvestRules, kept_values_path: Path) -> None:
    """List every name and key kept as it was, beside the output, for the owner to read.

    The leak check knows only the names it was given and the sites it found.
    A brand under a kept key (a tool's `name`, say) would pass it, so the
    owner reads this short list rather than megabytes of placeholders. Ids
    and times are left out: there are many, and they say nothing.
    """
    lines = ["# Values kept as they were, as key: value", *sorted(rules.kept_values), "", "# Keys kept as they were"]
    lines.extend(sorted(rules.kept_keys))
    kept_values_path.write_text("\n".join(lines) + "\n")


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Scrub an eval's real records into test fixtures for the owner to review."
    )
    parser.add_argument("plan", type=Path, help="The plan: which fixtures to cut, from which files (kept on the Mac).")
    parser.add_argument("--source", type=Path, required=True, help="The folder the plan's source paths start from.")
    parser.add_argument(
        "--output", type=Path, required=True, help="A new folder for the scrubbed fixtures, outside the repository."
    )
    options = parser.parse_args(arguments)
    try:
        written_paths = harvest(load_plan(options.plan), options.source, options.output)
    except (LeakFound, PlanProblem) as problem:
        print(problem, file=sys.stderr)
        return 1
    print(f"Wrote {len(written_paths)} files to {options.output}. Review every one before any of them is committed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
