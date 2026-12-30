"""Outside-in tests for the model_usage analysis layer (docs/analysis/analysis-layers/model_usage.md).

The layer counts the tokens of every model response the copied transcripts
and rollouts hold, and puts each response in the work block it fell in. It
adds Claude Code's own listed cost from the telemetry captured for each work
block. Each test writes a made-up account's records the way goodall leaves
them, runs `goodall analyze model_usage`, and reads the layer's database.
"""

import hashlib
import io
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal
from work_block_account import PROJECT_FOLDER, SESSION_ID, Account, claude_timestamp, make_account, write_work_block

STARTED_AT = datetime(2026, 12, 7, 9, 30, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
FORKED_SESSION_ID = "7c1d2e3f-4a5b-4c6d-8e7f-a0b1c2d3e4f5"
CODEX_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f61"


@dataclass(frozen=True)
class GoodallRun:
    exit_code: int
    standard_output: str
    standard_error: str

    def json_document(self) -> dict[str, object]:
        document: dict[str, object] = json.loads(self.standard_output)
        return document


def run_goodall(arguments: list[str]) -> GoodallRun:
    """Run a goodall command in this process, with a captured terminal and the fake runner."""
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=FakeRunner(), clock=lambda: NOW)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def usage(input_tokens: int, cache_read: int, cache_write: int, output_tokens: int) -> dict[str, object]:
    """A Claude message's usage, as Claude Code copies it from the API's answer."""
    return {
        "input_tokens": input_tokens,
        "cache_read_input_tokens": cache_read,
        "cache_creation_input_tokens": cache_write,
        "output_tokens": output_tokens,
        "service_tier": "standard",
    }


def assistant_line(
    at: datetime, message_id: str, model: str, content: dict[str, object], message_usage: dict[str, object]
) -> dict[str, object]:
    message = {"id": message_id, "role": "assistant", "model": model, "content": [content], "usage": message_usage}
    return {
        "type": "assistant",
        "uuid": f"uuid-{message_id}-{content['type']}",
        "sessionId": SESSION_ID,
        "timestamp": claude_timestamp(at),
        "message": message,
    }


def write_transcript(account: Account, session_id: str, lines: list[dict[str, object]]) -> Path:
    transcript = account.log_directory / "transcripts" / PROJECT_FOLDER / f"{session_id}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return transcript


def claude_responses(first_at: datetime) -> list[dict[str, object]]:
    """Two model responses. The first is split over two lines, each repeating its usage, as Claude Code writes it.

    A third line is one Claude Code wrote itself, under the model name
    `<synthetic>`, and is no model's response.
    """
    first_usage = usage(10, 2000, 300, 40)
    return [
        {
            "type": "user",
            "uuid": "u-1",
            "sessionId": SESSION_ID,
            "timestamp": claude_timestamp(first_at),
            "message": {"role": "user", "content": "Please water the beds."},
        },
        assistant_line(
            first_at + timedelta(seconds=10),
            "msg_first",
            "claude-opus-5-5",
            {"type": "thinking", "thinking": "Beds.", "signature": "x"},
            first_usage,
        ),
        assistant_line(
            first_at + timedelta(seconds=11),
            "msg_first",
            "claude-opus-5-5",
            {"type": "text", "text": "Done."},
            first_usage,
        ),
        assistant_line(
            first_at + timedelta(seconds=20),
            "msg_second",
            "claude-sonnet-5-5",
            {"type": "text", "text": "And the tests pass."},
            usage(5, 2300, 0, 60),
        ),
        assistant_line(
            first_at + timedelta(seconds=30),
            "msg_synthetic",
            "<synthetic>",
            {"type": "text", "text": "No response requested."},
            usage(0, 0, 0, 0),
        ),
    ]


def telemetry_line(records: list[dict[str, object]]) -> str:
    """One OTLP/HTTP JSON logs request, as goodall's receiver keeps it: one line."""
    request = {
        "resourceLogs": [
            {
                "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "claude-code"}}]},
                "scopeLogs": [{"scope": {"name": "com.anthropic.claude_code.events"}, "logRecords": records}],
            }
        ]
    }
    return json.dumps(request) + "\n"


def api_request(request_id: str, model: str, cost_usd: str) -> dict[str, object]:
    """One `claude_code.api_request` event, its attributes given as Claude Code sends them, as text."""
    attributes = {
        "event.name": "api_request",
        "model": model,
        "cost_usd": cost_usd,
        "input_tokens": "10",
        "output_tokens": "40",
        "request_id": request_id,
        "user.email": "ada.lovelace@example.org",
    }
    listed = []
    for key, value in attributes.items():
        listed.append({"key": key, "value": {"stringValue": value}})
    return {
        "timeUnixNano": "1796636400000000000",
        "body": {"stringValue": "claude_code.api_request"},
        "attributes": listed,
    }


def other_event() -> dict[str, object]:
    return {
        "timeUnixNano": "1796636400000000000",
        "body": {"stringValue": "claude_code.tool_result"},
        "attributes": [{"key": "tool_name", "value": {"stringValue": "Bash"}}],
    }


def write_telemetry(account: Account, work_block_id: str) -> None:
    """Two requests, the second a retry that repeats one event of the first, plus an event that is no API request."""
    folder = account.log_directory / "telemetry" / work_block_id
    folder.mkdir(parents=True)
    first = telemetry_line([api_request("req_1", "claude-opus-5-5", "0.125"), other_event()])
    retried = telemetry_line([api_request("req_1", "claude-opus-5-5", "0.125")])
    second = telemetry_line([api_request("req_2", "claude-sonnet-5-5", "0.0301")])
    (folder / "logs.jsonl").write_text(first + retried + second)


def database_file(account: Account) -> Path:
    return account.log_directory / "analyses" / "model_usage" / "model_usage.sqlite3"


def read_rows(account: Account, query: str) -> list[tuple[object, ...]]:
    connection = sqlite3.connect(database_file(account))
    try:
        return list(connection.execute(query))
    finally:
        connection.close()


def fingerprint(folder: Path) -> dict[str, str]:
    """Every file under `folder` but git's own and goodall's derived output, with a hash of its bytes."""
    fingerprints = {}
    for path in sorted(folder.rglob("*")):
        parts = path.relative_to(folder).parts
        if path.is_file() and ".git" not in parts and "analyses" not in parts and "timeline" not in parts:
            fingerprints[str(path.relative_to(folder))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return fingerprints


@pytest.fixture
def account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Account:
    return make_account(tmp_path, monkeypatch)


def test_each_claude_response_is_counted_once_with_its_tokens_in_the_work_block_it_fell_in(account: Account) -> None:
    work_block_id = write_work_block(account, STARTED_AT)
    write_transcript(account, SESSION_ID, claude_responses(STARTED_AT + timedelta(minutes=5)))
    before = fingerprint(account.log_directory)

    analyze = run_goodall(["analyze", "model_usage", "--json"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    assert fingerprint(account.log_directory) == before
    rows = read_rows(
        account,
        "SELECT kept_in, path, position, content_block, kind, source, model, uncached_input_tokens, "
        "cache_read_tokens, cache_write_tokens, output_tokens, work_block_kept_in, work_block_path "
        "FROM model_responses ORDER BY responded_at",
    )
    transcript_path = f"transcripts/{PROJECT_FOLDER}/{SESSION_ID}.jsonl"
    work_block_path = f"work-blocks/{work_block_id}.json"
    assert rows == [
        ("log_directory", transcript_path, 2, None, None, "claude", "claude-opus-5-5", 10, 2000, 300, 40)
        + ("record_repo", work_block_path),
        ("log_directory", transcript_path, 4, None, None, "claude", "claude-sonnet-5-5", 5, 2300, 0, 60)
        + ("record_repo", work_block_path),
    ]
    counts = analyze.json_document()["counts"]
    assert isinstance(counts, dict)
    assert counts["model_responses"] == 2
    assert counts["model_responses_in_work_blocks"] == 2
    assert counts["output_tokens"] == 100


def test_a_response_copied_into_a_second_transcript_is_counted_once_at_its_first_line(account: Account) -> None:
    write_work_block(account, STARTED_AT)
    lines = claude_responses(STARTED_AT + timedelta(minutes=5))
    write_transcript(account, SESSION_ID, lines)
    # A forked or resumed session starts with the history it came from.
    write_transcript(account, FORKED_SESSION_ID, lines[:3])

    analyze = run_goodall(["analyze", "model_usage", "--json"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    rows = read_rows(account, "SELECT path, position FROM model_responses ORDER BY responded_at")
    assert rows == [
        (f"transcripts/{PROJECT_FOLDER}/{SESSION_ID}.jsonl", 2),
        (f"transcripts/{PROJECT_FOLDER}/{SESSION_ID}.jsonl", 4),
    ]


def test_a_response_outside_every_work_block_is_kept_with_no_work_block(account: Account) -> None:
    write_work_block(account, STARTED_AT, minutes=30)
    write_transcript(account, SESSION_ID, claude_responses(STARTED_AT + timedelta(hours=2)))

    analyze = run_goodall(["analyze", "model_usage", "--json"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    rows = read_rows(account, "SELECT work_block_kept_in, work_block_path FROM model_responses")
    assert rows == [(None, None), (None, None)]
    counts = analyze.json_document()["counts"]
    assert isinstance(counts, dict)
    assert counts["model_responses_outside_work_blocks"] == 2


def write_codex_rollout(account: Account, first_at: datetime) -> str:
    """A Codex exec thread with two responses; the second's usage record is written twice, as a replay would."""

    def record(seconds: int, record_type: str, payload: dict[str, object]) -> dict[str, object]:
        at = (first_at + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        return {"timestamp": at, "ordinal": seconds, "type": record_type, "payload": payload}

    def usage_record(response_id: str, input_tokens: int, cached: int, output_tokens: int) -> dict[str, object]:
        token_counts = {
            "input_tokens": input_tokens,
            "cached_input_tokens": cached,
            "cache_write_input_tokens": 0,
            "output_tokens": output_tokens,
            "reasoning_output_tokens": 0,
            "total_tokens": input_tokens + output_tokens,
        }
        return {"thread_id": CODEX_THREAD, "response_id": response_id, "usage": token_counts}

    reply: dict[str, object] = {
        "type": "message",
        "role": "assistant",
        "content": [{"type": "output_text", "text": "Done."}],
    }
    records = [
        record(0, "session_meta", {"id": CODEX_THREAD, "originator": "codex_exec", "source": "exec"}),
        record(1, "turn_context", {"turn_id": "turn-1", "model": "gpt-6-luna"}),
        record(2, "response_item", reply),
        record(3, "token_usage_record", usage_record("resp_1", 16000, 12000, 50)),
        record(4, "token_usage_record", usage_record("resp_2", 17000, 16000, 20)),
        record(5, "token_usage_record", usage_record("resp_2", 17000, 16000, 20)),
    ]
    rollout_name = f"rollout-2026-12-07T09-40-00-{CODEX_THREAD}.jsonl"
    rollout = account.log_directory / "codex" / "sessions" / "2026" / "12" / "07" / rollout_name
    rollout.parent.mkdir(parents=True)
    rollout.write_text("".join(json.dumps(line) + "\n" for line in records))
    return f"codex/sessions/2026/12/07/{rollout_name}"


def test_a_codex_response_counts_its_cached_tokens_apart_from_the_rest_of_its_input(account: Account) -> None:
    write_work_block(account, STARTED_AT)
    rollout_path = write_codex_rollout(account, STARTED_AT + timedelta(minutes=10))

    analyze = run_goodall(["analyze", "model_usage", "--json"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    rows = read_rows(
        account,
        "SELECT path, position, source, model, uncached_input_tokens, cache_read_tokens, cache_write_tokens, "
        "output_tokens FROM model_responses WHERE source = 'codex' ORDER BY responded_at",
    )
    assert rows == [
        (rollout_path, 4, "codex", "gpt-6-luna", 4000, 12000, 0, 50),
        (rollout_path, 5, "codex", "gpt-6-luna", 1000, 16000, 0, 20),
    ]


def test_claude_codes_listed_cost_is_summed_per_work_block_and_model_once_per_request(account: Account) -> None:
    work_block_id = write_work_block(account, STARTED_AT)
    write_telemetry(account, work_block_id)

    analyze = run_goodall(["analyze", "model_usage", "--json"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    rows = read_rows(
        account,
        "SELECT work_block_kept_in, work_block_path, model, api_requests, listed_cost_usd_micros "
        "FROM listed_costs ORDER BY model",
    )
    work_block_path = f"work-blocks/{work_block_id}.json"
    assert rows == [
        ("record_repo", work_block_path, "claude-opus-5-5", 1, 125000),
        ("record_repo", work_block_path, "claude-sonnet-5-5", 1, 30100),
    ]
    counts = analyze.json_document()["counts"]
    assert isinstance(counts, dict)
    assert counts["listed_cost_usd_micros"] == 155100
    assert counts["work_blocks_with_listed_cost"] == 1


def test_the_headline_gives_the_tokens_and_says_the_cost_is_a_list_price_not_a_bill(account: Account) -> None:
    work_block_id = write_work_block(account, STARTED_AT)
    write_transcript(account, SESSION_ID, claude_responses(STARTED_AT + timedelta(minutes=5)))
    write_telemetry(account, work_block_id)

    analyze = run_goodall(["analyze", "model_usage"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    # The terminal wraps long lines, so the words are compared with their spacing made plain.
    shown = " ".join(analyze.standard_output.split())
    assert "2 model responses, all in work blocks." in shown
    assert "100 output tokens" in shown
    assert "Claude Code listed $0.16 for 2 API requests in 1 work block." in shown
    assert "That is the list price of those requests, not what was billed" in shown


def test_a_telemetry_line_stored_twice_with_no_request_id_is_counted_once(account: Account) -> None:
    work_block_id = write_work_block(account, STARTED_AT)
    folder = account.log_directory / "telemetry" / work_block_id
    folder.mkdir(parents=True)
    event = api_request("unused", "claude-opus-5-5", "0.5")
    attributes = event["attributes"]
    assert isinstance(attributes, list)
    event["attributes"] = [attribute for attribute in attributes if attribute["key"] != "request_id"]
    line = telemetry_line([event])
    (folder / "logs.jsonl").write_text(line + line)

    analyze = run_goodall(["analyze", "model_usage", "--json"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    assert read_rows(account, "SELECT api_requests, listed_cost_usd_micros FROM listed_costs") == [(1, 500000)]


def test_cost_usd_micros_is_read_before_cost_usd_when_the_event_has_it(account: Account) -> None:
    work_block_id = write_work_block(account, STARTED_AT)
    folder = account.log_directory / "telemetry" / work_block_id
    folder.mkdir(parents=True)
    event = api_request("req_1", "claude-opus-5-5", "0.0000004")
    attributes = event["attributes"]
    assert isinstance(attributes, list)
    attributes.append({"key": "cost_usd_micros", "value": {"intValue": "7"}})
    (folder / "logs.jsonl").write_text(telemetry_line([event]))

    analyze = run_goodall(["analyze", "model_usage", "--json"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    assert read_rows(account, "SELECT listed_cost_usd_micros FROM listed_costs") == [(7,)]


def test_numbers_too_large_for_the_database_are_counted_as_not_read_and_the_layer_still_builds(
    account: Account,
) -> None:
    work_block_id = write_work_block(account, STARTED_AT)
    lines = claude_responses(STARTED_AT + timedelta(minutes=5))
    huge_message = lines[3]["message"]
    assert isinstance(huge_message, dict)
    huge_message["usage"] = usage(2**63, 0, 0, 1)
    write_transcript(account, SESSION_ID, lines)
    folder = account.log_directory / "telemetry" / work_block_id
    folder.mkdir(parents=True)
    too_costly = telemetry_line([api_request("req_1", "claude-opus-5-5", "1e30")])
    unreadable = telemetry_line([api_request("req_2", "claude-opus-5-5", "1E+999999999")])
    (folder / "logs.jsonl").write_text(too_costly + unreadable)

    analyze = run_goodall(["analyze", "model_usage", "--json"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    counts = analyze.json_document()["counts"]
    assert isinstance(counts, dict)
    assert counts["model_responses"] == 1
    assert counts["usage_records_not_read"] == 1
    assert counts["telemetry_lines_not_read"] == 2
