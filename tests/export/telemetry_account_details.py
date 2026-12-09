"""A work block's telemetry, as goodall's receiver stores it, carrying made-up account details.

Claude Code puts resource attributes on every OpenTelemetry log and metric
it sends, and three of them identify the person or their account:
`user.email`, `user.account_uuid` and `organization.id`. The receiver
keeps what it is sent verbatim (invariant 2), so they sit in the log
directory's telemetry files. The export tests use this module to write
such files and then check that no export carries any of the three values
(goodall-wa0b; docs/export/scout-export.md and docs/export/metadata-export.md).

The files go exactly where the receiver writes them
(goodall.capture.telemetry_capture.TelemetryFiles), one request body per
line, in OTLP's JSON encoding. Every value here is made up.
"""

import json
from pathlib import Path

from goodall.capture.telemetry_capture import TelemetryFiles
from goodall.capture.telemetry_receiver import TELEMETRY_FILE_NAME_FOR_PATH

TELEMETRY_EMAIL = "grace.telemetry@example.net"
TELEMETRY_ACCOUNT_UUID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
TELEMETRY_ORGANIZATION_ID = "3f2504e0-4f89-41d3-9a0c-0305e82c3301"

# Every value an export must never carry.
ACCOUNT_DETAILS = (TELEMETRY_EMAIL, TELEMETRY_ACCOUNT_UUID, TELEMETRY_ORGANIZATION_ID)


def resource_attributes(claude_session_id: str) -> list[dict[str, object]]:
    """The resource attributes Claude Code sends with each signal, in OTLP's JSON encoding."""
    values = {
        "service.name": "claude-code",
        "user.email": TELEMETRY_EMAIL,
        "user.account_uuid": TELEMETRY_ACCOUNT_UUID,
        "organization.id": TELEMETRY_ORGANIZATION_ID,
        "session.id": claude_session_id,
        "app.version": "2.1.274",
        "terminal.type": "example-terminal",
    }
    attributes: list[dict[str, object]] = []
    for key, value in values.items():
        attributes.append({"key": key, "value": {"stringValue": value}})
    return attributes


def write_telemetry_with_account_details(log_directory: Path, work_block_id: str, claude_session_id: str) -> Path:
    """Write a log request and a metric request for the work block, and return the folder they are in."""
    telemetry_directory = TelemetryFiles(log_directory, work_block_id).telemetry_directory
    telemetry_directory.mkdir(parents=True, exist_ok=True)
    resource = {"attributes": resource_attributes(claude_session_id)}
    log_request = {
        "resourceLogs": [
            {
                "resource": resource,
                "scopeLogs": [
                    {
                        "scope": {"name": "com.anthropic.claude_code.events"},
                        "logRecords": [
                            {
                                "timeUnixNano": "1794821400000000000",
                                "body": {"stringValue": "claude_code.user_prompt"},
                                "attributes": [
                                    {"key": "event.name", "value": {"stringValue": "user_prompt"}},
                                    {"key": "user.email", "value": {"stringValue": TELEMETRY_EMAIL}},
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }
    metric_request = {
        "resourceMetrics": [
            {
                "resource": resource,
                "scopeMetrics": [
                    {
                        "scope": {"name": "com.anthropic.claude_code"},
                        "metrics": [
                            {
                                "name": "claude_code.session.count",
                                "sum": {
                                    "dataPoints": [{"asInt": "1", "timeUnixNano": "1794821400000000000"}],
                                    "isMonotonic": True,
                                },
                            }
                        ],
                    }
                ],
            }
        ]
    }
    with (telemetry_directory / TELEMETRY_FILE_NAME_FOR_PATH["/v1/logs"]).open("a") as logs_file:
        logs_file.write(json.dumps(log_request) + "\n")
    with (telemetry_directory / TELEMETRY_FILE_NAME_FOR_PATH["/v1/metrics"]).open("a") as metrics_file:
        metrics_file.write(json.dumps(metric_request) + "\n")
    return telemetry_directory
