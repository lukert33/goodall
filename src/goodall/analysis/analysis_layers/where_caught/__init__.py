"""The `where_caught` analysis layer: where each marked mistake was caught, as the person who marked it said.

An analysis layer (ADR 0026, docs/analysis/analysis-layers.md) is one style
of analysis run over an eval's record, into a database of its own. Where a
mistake was caught is the first analytic question goodall was asked to
answer (ADR 0018): at review, before the work left the person's hands, or
downstream, after it had effects. Goodall detects no mistakes itself in
version 1; only a person marks one, and the person says where it was caught
(ADR 0039). So this layer finds nothing new. It puts what every marked
mistake says into one table that sits beside the timeline, so that an
analyst can count mistakes by where they were caught and join each one,
through its mistake origin, to the events it was made at.

It is factual: two analysts with different theories of good oversight
would both accept that the person said what the file says. Where the
mistake was caught is the person's judgment; that they made it is a fact
of the record. The layer adds no judgment of its own, and keeps the
person's `unknown` as it is rather than guessing. So it is rebuilt from
scratch on every run, from the mistake files as they stand then.

What it reads: every file in the record repo's `mistakes/` folder, read
only, by the same reader the work block summary uses
(goodall.attribution.timeline_records.read_record_files). A file that
cannot be read is counted and left out, so one broken file does not hide
the others; `goodall mistake list` says what is wrong with it. It reads
the files as they are on disk, including a change the person made by hand
and has not committed. It does not read the timeline.

What it writes: the table `mistakes`, one row for each marked mistake,
and `mistake_origins`, one row for each event a mistake was traced to,
by its event address. Like the timeline they hold only times, values from
fixed lists and addresses, never the person's prose or postmortem summary
(ADR 0019), because a marked mistake's words stay on this Mac until
redaction (ADR 0031).

The rules and their limits are in docs/analysis/analysis-layers/where_caught.md;
change a rule, that page and RULES_VERSION together.

Who calls it: goodall.analysis.analysis_layers lists `build` and `headline`,
and goodall.analysis.analyze_command runs `build` for
`goodall analyze where_caught` and shows `headline` with the counts it
returned.
"""

from goodall.analysis.analysis_layers.layer import LayerInputs, open_database
from goodall.attribution.timeline import format_time
from goodall.attribution.timeline_records import read_record_files
from goodall.capture import records

# The version of this layer's rules (docs/analysis/analysis-layers/where_caught.md).
RULES_VERSION = "1"

# The values a mistake's `caught` takes (records.CAUGHT), as named here.
CAUGHT_AT_REVIEW = "at_review"
CAUGHT_DOWNSTREAM = "downstream"

SCHEMA = """
CREATE TABLE mistakes (
    id INTEGER PRIMARY KEY,
    kept_in TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE,
    marked_at TEXT NOT NULL,
    made_by TEXT NOT NULL,
    caught TEXT NOT NULL,
    impact TEXT NOT NULL
);
CREATE TABLE mistake_origins (
    id INTEGER PRIMARY KEY,
    mistake_id INTEGER NOT NULL REFERENCES mistakes (id),
    kept_in TEXT NOT NULL,
    path TEXT NOT NULL,
    position INTEGER,
    content_block INTEGER,
    kind TEXT
);
"""


def build(inputs: LayerInputs) -> dict[str, int]:
    """Write one row for each marked mistake and one for each event it was traced to, and count them.

    A mistake's own row is addressed as the timeline addresses any record:
    `kept_in` is `record_repo` and `path` is `mistakes/<id>.md`, which a
    rebuild never changes. The file name is the mistake's id.
    """
    problems: list[str] = []
    found = read_record_files(inputs.record_repo, records.MISTAKES_FOLDER, "*.md", records.parse_mistake, problems)
    counts = {
        "marked_mistakes": 0,
        "caught_at_review": 0,
        "caught_downstream": 0,
        "caught_not_said": 0,
        "traced_mistakes": 0,
        "unreadable_mistake_files": len(problems),
    }
    connection = open_database(inputs)
    try:
        connection.executescript(SCHEMA)
        with connection:
            for mistake, pointer in found:
                cursor = connection.execute(
                    "INSERT INTO mistakes (kept_in, path, marked_at, made_by, caught, impact) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        pointer.kept_in,
                        str(pointer.path),
                        format_time(mistake.marked_at),
                        mistake.made_by,
                        mistake.caught,
                        mistake.impact,
                    ),
                )
                for origin in mistake.mistake_origin:
                    connection.execute(
                        "INSERT INTO mistake_origins (mistake_id, kept_in, path, position, content_block, kind) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            cursor.lastrowid,
                            origin.kept_in,
                            origin.path,
                            origin.position,
                            origin.content_block,
                            origin.kind,
                        ),
                    )
                counts["marked_mistakes"] += 1
                if mistake.caught == CAUGHT_AT_REVIEW:
                    counts["caught_at_review"] += 1
                elif mistake.caught == CAUGHT_DOWNSTREAM:
                    counts["caught_downstream"] += 1
                else:
                    counts["caught_not_said"] += 1
                if mistake.mistake_origin:
                    counts["traced_mistakes"] += 1
    finally:
        connection.close()
    return counts


def headline(counts: dict[str, int]) -> list[str]:
    """Where the marked mistakes were caught, in a few sentences, for `goodall analyze` to show."""
    sentences = []
    marked = counts["marked_mistakes"]
    if marked == 0:
        sentences.append("No mistakes have been marked.")
    else:
        sentences.append(
            f"{marked} marked {plural(marked, 'mistake')}: {counts['caught_at_review']} caught at review, "
            f"{counts['caught_downstream']} caught downstream, and {counts['caught_not_said']} where the "
            "person has not said."
        )
        sentences.append(f"{counts['traced_mistakes']} traced to the events they were made at.")
    unreadable = counts["unreadable_mistake_files"]
    if unreadable:
        sentences.append(
            f"{unreadable} mistake {plural(unreadable, 'file')} could not be read and "
            f"{plural(unreadable, 'was', 'were')} left out; goodall mistake list says why."
        )
    sentences.append(
        "Each is where the person who marked it said it was caught: goodall detects no mistakes itself, "
        "so a mistake nobody marked is not here."
    )
    return sentences


def plural(number: int, one: str, many: str | None = None) -> str:
    """`one` when `number` is 1, otherwise `many`, which is `one` with an s by default."""
    if number == 1:
        return one
    if many is None:
        return one + "s"
    return many
