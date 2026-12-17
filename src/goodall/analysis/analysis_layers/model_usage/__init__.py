"""The model_usage analysis layer: the tokens of every model response, and Claude Code's listed cost, by work block.

A factual layer (ADR 0026): two analysts with any theory of oversight would
accept that a response used so many tokens, and that Claude Code listed so
much for it. It is part A of goodall-acp.8, the cost-of-labor work, settled
for the owner on 2026-12-16: US dollars as the source gives them, no
conversion, no estimate of anyone's hours, and nothing exported yet. The
rules are in docs/analysis/analysis-layers/model_usage.md, whose title
gives RULES_VERSION.

What it writes:

- `model_responses`: one row per model response, addressed at the first
  transcript line that holds it (goodall.analysis.analysis_layers.model_usage.responses),
  with its tokens and the work block it fell in.
- `listed_costs`: one row per work block and model, with the API requests
  Claude Code listed and their cost
  (goodall.analysis.analysis_layers.model_usage.listed_costs).

A work block is named by the address of its record, `record_repo` and
`work-blocks/<id>.json`, the address `where_caught` gives a mistake's
record, because the timeline's `id`s mean nothing outside its file.

A response is in the work block whose span holds the moment it was
written, both ends and the whole of the last second counting, as
`goodall timeline` decides what belongs to a work block. A response in no
work block is kept, with no work block: a person in their own account may
work outside one, and the counts say how many.

Who calls it: goodall.analysis.analyze_command, through the list in
goodall.analysis.analysis_layers.
"""

import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import PurePosixPath

from goodall.analysis.analysis_layers.layer import LayerInputs, open_database
from goodall.analysis.analysis_layers.model_usage.listed_costs import read_listed_costs
from goodall.analysis.analysis_layers.model_usage.responses import ModelResponse, read_responses, time_text
from goodall.attribution.timeline import parse_time

# The version of this layer's rules (docs/analysis/analysis-layers/model_usage.md).
RULES_VERSION = "1"

SCHEMA = """
CREATE TABLE model_responses (
    id INTEGER PRIMARY KEY,
    kept_in TEXT NOT NULL,
    path TEXT NOT NULL,
    position INTEGER NOT NULL,
    content_block INTEGER,
    kind TEXT,
    responded_at TEXT NOT NULL,
    source TEXT NOT NULL,
    model TEXT,
    uncached_input_tokens INTEGER NOT NULL,
    cache_read_tokens INTEGER NOT NULL,
    cache_write_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    work_block_kept_in TEXT,
    work_block_path TEXT
);
CREATE TABLE listed_costs (
    id INTEGER PRIMARY KEY,
    work_block_kept_in TEXT NOT NULL,
    work_block_path TEXT NOT NULL,
    model TEXT,
    api_requests INTEGER NOT NULL,
    listed_cost_usd_micros INTEGER NOT NULL
);
"""

# Where the timeline says a copied raw record is kept, and where it keeps a work block's record.
IN_LOG_DIRECTORY = "log_directory"


class WorkBlockSpan:
    """One work block in the timeline: the address of its record and when it ran."""

    def __init__(self, kept_in: str, path: str, started_at: datetime, ended_at: datetime) -> None:
        self.kept_in = kept_in
        self.path = path
        self.started_at = started_at
        self.ended_at = ended_at

    @property
    def work_block_id(self) -> str:
        """The work block's id, which is its record's file name."""
        return PurePosixPath(self.path).stem

    def holds(self, moment: datetime) -> bool:
        """Whether `moment` is inside the work block, both ends and the whole of its last second counting."""
        return self.started_at <= moment < self.ended_at + timedelta(seconds=1)


def build(inputs: LayerInputs) -> dict[str, int]:
    """Write every model response and every work block's listed cost, and count them."""
    connection = open_database(inputs)
    try:
        connection.executescript(SCHEMA)
        work_blocks = read_work_block_spans(connection)
        found = read_responses(connection, inputs.log_directory)
        counts = {
            "model_responses": len(found.responses),
            "model_responses_in_work_blocks": 0,
            "model_responses_outside_work_blocks": 0,
            "uncached_input_tokens": 0,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "output_tokens": 0,
            "repeated_response_lines": found.repeated_response_lines,
            "usage_records_not_read": found.usage_records_not_read,
            "transcripts_not_read": found.files_not_read,
            "work_blocks": len(work_blocks),
            "work_blocks_with_telemetry": 0,
            "work_blocks_with_listed_cost": 0,
            "api_requests": 0,
            "listed_cost_usd_micros": 0,
            "telemetry_lines_not_read": 0,
            "telemetry_files_not_read": 0,
        }
        with connection:
            for response in found.responses:
                work_block = work_block_holding(work_blocks, response.responded_at)
                if work_block is None:
                    counts["model_responses_outside_work_blocks"] += 1
                else:
                    counts["model_responses_in_work_blocks"] += 1
                insert_response(connection, response, work_block)
                counts["uncached_input_tokens"] += response.uncached_input_tokens
                counts["cache_read_tokens"] += response.cache_read_tokens
                counts["cache_write_tokens"] += response.cache_write_tokens
                counts["output_tokens"] += response.output_tokens
            for work_block in work_blocks:
                write_listed_costs(connection, inputs, work_block, counts)
    finally:
        connection.close()
    return counts


def read_work_block_spans(connection: sqlite3.Connection) -> list[WorkBlockSpan]:
    """Every ended work block the attached timeline holds, oldest first."""
    rows = connection.execute(
        "SELECT timeline.raw_records.kept_in, timeline.raw_records.path, timeline.work_blocks.started_at, "
        "timeline.work_blocks.ended_at FROM timeline.work_blocks "
        "JOIN timeline.raw_records ON timeline.raw_records.id = timeline.work_blocks.raw_record_id "
        "ORDER BY timeline.work_blocks.started_at, timeline.work_blocks.id"
    ).fetchall()
    spans = []
    for kept_in, path, started_at, ended_at in rows:
        spans.append(WorkBlockSpan(str(kept_in), str(path), parse_time(started_at), parse_time(ended_at)))
    return spans


def work_block_holding(work_blocks: list[WorkBlockSpan], moment: datetime) -> WorkBlockSpan | None:
    """The oldest work block that holds `moment`, or None. Work blocks of one account do not overlap."""
    for work_block in work_blocks:
        if work_block.holds(moment):
            return work_block
    return None


def insert_response(connection: sqlite3.Connection, response: ModelResponse, work_block: WorkBlockSpan | None) -> None:
    """Write one response's row. Its address points at a whole line, so `content_block` and `kind` are empty."""
    work_block_kept_in = None
    work_block_path = None
    if work_block is not None:
        work_block_kept_in = work_block.kept_in
        work_block_path = work_block.path
    connection.execute(
        "INSERT INTO model_responses (kept_in, path, position, content_block, kind, responded_at, source, model, "
        "uncached_input_tokens, cache_read_tokens, cache_write_tokens, output_tokens, work_block_kept_in, "
        "work_block_path) VALUES (?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            IN_LOG_DIRECTORY,
            response.path,
            response.position,
            time_text(response.responded_at),
            response.source,
            response.model,
            response.uncached_input_tokens,
            response.cache_read_tokens,
            response.cache_write_tokens,
            response.output_tokens,
            work_block_kept_in,
            work_block_path,
        ),
    )


def write_listed_costs(
    connection: sqlite3.Connection, inputs: LayerInputs, work_block: WorkBlockSpan, counts: dict[str, int]
) -> None:
    """Write one row per model Claude Code listed a cost for in this work block's telemetry, and add to the counts."""
    try:
        costs = read_listed_costs(inputs.log_directory, work_block.work_block_id)
    except OSError:
        counts["telemetry_files_not_read"] += 1
        return
    if costs.telemetry_found:
        counts["work_blocks_with_telemetry"] += 1
    counts["telemetry_lines_not_read"] += costs.lines_not_read + costs.events_not_read
    if costs.by_model:
        counts["work_blocks_with_listed_cost"] += 1
    for model in sorted(costs.by_model, key=lambda name: name or ""):
        model_cost = costs.by_model[model]
        connection.execute(
            "INSERT INTO listed_costs (work_block_kept_in, work_block_path, model, api_requests, "
            "listed_cost_usd_micros) VALUES (?, ?, ?, ?, ?)",
            (work_block.kept_in, work_block.path, model, model_cost.api_requests, model_cost.listed_cost_usd_micros),
        )
        counts["api_requests"] += model_cost.api_requests
        counts["listed_cost_usd_micros"] += model_cost.listed_cost_usd_micros


def headline(counts: dict[str, int]) -> list[str]:
    """The responses, their tokens and the listed cost, in a few sentences, for `goodall analyze` to show."""
    sentences = []
    responses = counts["model_responses"]
    outside = counts["model_responses_outside_work_blocks"]
    if responses == 0:
        sentences.append("No model responses were found in the copied transcripts.")
    else:
        if outside == 0:
            where = "all in work blocks"
        else:
            where = f"{counts['model_responses_in_work_blocks']:,} in work blocks and {outside:,} outside them"
        sentences.append(f"{responses:,} model {plural(responses, 'response')}, {where}.")
        sentences.append(
            f"Their tokens: {counts['uncached_input_tokens']:,} input, {counts['cache_read_tokens']:,} read from "
            f"the cache, {counts['cache_write_tokens']:,} written to the cache, and {counts['output_tokens']:,} "
            "output tokens."
        )
    with_cost = counts["work_blocks_with_listed_cost"]
    if with_cost == 0:
        sentences.append("No work block's telemetry lists a cost.")
    else:
        sentences.append(
            f"Claude Code listed {dollars(counts['listed_cost_usd_micros'])} for {counts['api_requests']:,} API "
            f"{plural(counts['api_requests'], 'request')} in {with_cost} work {plural(with_cost, 'block')}. "
            "That is the list price of those requests, not what was billed, and covers Claude Code only."
        )
    not_read = 0
    for name in (
        "usage_records_not_read",
        "transcripts_not_read",
        "telemetry_files_not_read",
        "telemetry_lines_not_read",
    ):
        not_read += counts[name]
    if not_read:
        sentences.append(
            f"{not_read} {plural(not_read, 'record')} could not be read and {plural(not_read, 'is', 'are')} left out."
        )
    return sentences


def dollars(micros: int) -> str:
    """Millionths of a dollar as dollars and cents, with an amount above nothing never shown as $0.00."""
    if 0 < micros < 5000:
        return "under $0.01"
    amount = (Decimal(micros) / Decimal(1_000_000)).quantize(Decimal("0.01"))
    return f"${amount:,}"


def plural(number: int, one: str, many: str | None = None) -> str:
    """`one` when `number` is 1, otherwise `many`, which is `one` with an s by default."""
    if number == 1:
        return one
    if many is None:
        return one + "s"
    return many
