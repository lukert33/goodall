"""Claude Code's own listed cost of its API requests, from the telemetry captured for one work block.

The `model_usage` layer (docs/analysis/analysis-layers/model_usage.md)
calls `read_listed_costs` once for each work block, to write its
`listed_costs` table. goodall's telemetry receiver keeps each OTLP/HTTP
JSON request it receives as one line of
`telemetry/<work block id>/logs.jsonl` (ADR 0013,
goodall.capture.telemetry_capture). Every Claude Code session that sends
telemetry while the work block runs sends it there, so the folder says
which work block a request belongs to.

Decisions a reader would otherwise reverse-engineer:

- Only `claude_code.api_request` events are read. Each carries `cost_usd`,
  Claude Code's own figure at the API's list price. It is the same figure
  whether the person pays per token or by subscription, so it is what the
  requests would cost at list price, not what anyone was billed
  (spike goodall-fs9.2, 2026-11-16).
- Claude Code sends an attribute's value as text, and the OTLP format
  allows a number too, so both are read. The cost is kept in millionths of
  a dollar: Claude Code's own `cost_usd_micros` when the event has it as a
  whole number, otherwise `cost_usd` read as a decimal, so that adding
  thousands of them gives the same sum on every machine. A cost too large
  for the database is counted as not read.
- A telemetry request Claude Code sent again, after the receiver did not
  answer in time, is stored again (ADR 0013), so an event is counted once
  per `request_id`, the API request's own id, and a line identical to
  one already read is passed over, for a retry whose events carry none. An event without
  one is counted as it comes.
- Known gap: some requests, such as a small model's permission check, are
  sent with no `api_request` event, so the listed cost undercounts
  (spike goodall-fs9.2). The layer reports what Claude Code listed.
"""

from dataclasses import dataclass, field
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Any

from goodall.attribution.timeline_entries import listed_model
from goodall.attribution.transcript_lines import UnreadableLine, numbered_lines, record_of_line

TELEMETRY_FOLDER_NAME = "telemetry"
LOGS_FILE_NAME = "logs.jsonl"
API_REQUEST_EVENT = "claude_code.api_request"
API_REQUEST_EVENT_NAME = "api_request"
MICROS_PER_DOLLAR = Decimal(1_000_000)

# SQLite's INTEGER holds a signed 64-bit number; a larger one cannot be stored.
LARGEST_STORED_NUMBER = 2**63 - 1


@dataclass
class ModelCost:
    """What Claude Code listed for one model's requests in one work block."""

    api_requests: int = 0
    listed_cost_usd_micros: int = 0


@dataclass
class ListedCosts:
    """One work block's listed costs by model, and what could not be read."""

    by_model: dict[str | None, ModelCost] = field(default_factory=dict)
    telemetry_found: bool = False
    lines_not_read: int = 0
    events_not_read: int = 0


def read_listed_costs(log_directory: Path, work_block_id: str) -> ListedCosts:
    """The listed cost of each model's API requests in the telemetry kept for one work block.

    A work block with no telemetry file gives nothing, and `telemetry_found`
    says so. Raises OSError when the file is there but cannot be read.
    """
    costs = ListedCosts()
    logs_file = log_directory / TELEMETRY_FOLDER_NAME / work_block_id / LOGS_FILE_NAME
    if not logs_file.is_file():
        return costs
    costs.telemetry_found = True
    request_ids_seen: set[str] = set()
    lines_seen: set[str] = set()
    for _line_number, line in numbered_lines(logs_file):
        # A telemetry request sent again is stored again, byte for byte.
        # Dropping a line already seen catches a retry whose events carry
        # no request_id; the request_id catches the rest.
        if line in lines_seen:
            continue
        lines_seen.add(line)
        request = record_of_line(line)
        if isinstance(request, UnreadableLine):
            costs.lines_not_read += 1
            continue
        for log_record in log_records_of(request):
            if not is_api_request(log_record):
                continue
            attributes = attributes_of(log_record)
            request_id = attributes.get("request_id")
            if isinstance(request_id, str):
                if request_id in request_ids_seen:
                    continue
                request_ids_seen.add(request_id)
            cost_micros = listed_cost_micros(attributes)
            if cost_micros is None:
                costs.events_not_read += 1
                continue
            model = listed_model(attributes.get("model"))
            model_cost = costs.by_model.setdefault(model, ModelCost())
            model_cost.api_requests += 1
            model_cost.listed_cost_usd_micros += cost_micros
    return costs


def log_records_of(request: dict[str, Any]) -> list[dict[str, Any]]:
    """Every log record in one OTLP logs request, skipping any part that is not the shape OTLP gives it."""
    found: list[dict[str, Any]] = []
    resource_logs = request.get("resourceLogs")
    if not isinstance(resource_logs, list):
        return found
    for resource_log in resource_logs:
        if not isinstance(resource_log, dict) or not isinstance(resource_log.get("scopeLogs"), list):
            continue
        for scope_log in resource_log["scopeLogs"]:
            if not isinstance(scope_log, dict) or not isinstance(scope_log.get("logRecords"), list):
                continue
            for log_record in scope_log["logRecords"]:
                if isinstance(log_record, dict):
                    found.append(log_record)
    return found


def is_api_request(log_record: dict[str, Any]) -> bool:
    """Whether a log record is Claude Code's `api_request` event, by its body or its `event.name`."""
    body = log_record.get("body")
    if isinstance(body, dict) and body.get("stringValue") == API_REQUEST_EVENT:
        return True
    return attributes_of(log_record).get("event.name") == API_REQUEST_EVENT_NAME


def attributes_of(log_record: dict[str, Any]) -> dict[str, object]:
    """A log record's attributes by key, each value as text or a number, as OTLP JSON gives it."""
    attributes: dict[str, object] = {}
    listed = log_record.get("attributes")
    if not isinstance(listed, list):
        return attributes
    for attribute in listed:
        if not isinstance(attribute, dict) or not isinstance(attribute.get("key"), str):
            continue
        value = attribute.get("value")
        if not isinstance(value, dict):
            continue
        for value_kind in ("stringValue", "doubleValue", "intValue"):
            if value_kind in value:
                attributes[attribute["key"]] = value[value_kind]
                break
    return attributes


def listed_cost_micros(attributes: dict[str, object]) -> int | None:
    """An event's listed cost in millionths of a dollar: `cost_usd_micros` when it is a whole number, else `cost_usd`.

    The whole number is Claude Code's own, so no rounding of `cost_usd`'s
    decimal text can change a sum.
    """
    micros = attributes.get("cost_usd_micros")
    if isinstance(micros, str) and micros.isdigit():
        micros = int(micros)
    if isinstance(micros, int) and not isinstance(micros, bool) and 0 <= micros <= LARGEST_STORED_NUMBER:
        return micros
    return dollars_as_micros(attributes.get("cost_usd"))


def dollars_as_micros(value: object) -> int | None:
    """A dollar amount as whole millionths of a dollar, or None when it is not a number of zero or more.

    OTLP JSON writes an `intValue` as text, so text is read as a number too.
    """
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    try:
        dollars = Decimal(str(value))
        if not dollars.is_finite() or dollars < 0 or dollars * MICROS_PER_DOLLAR > LARGEST_STORED_NUMBER:
            return None
        return int((dollars * MICROS_PER_DOLLAR).to_integral_value())
    except DecimalException:
        # Text such as 1E+999999999 overflows the decimal context itself.
        return None
