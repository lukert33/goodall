"""What Claude Code's settings must say for its telemetry to reach goodall's receiver.

Called by `goodall onboard` (writes it), `goodall teardown` (takes it out),
`goodall doctor` (checks it) and `goodall start` (the port). It lives in
`capture/` because it is about how capture gets its telemetry; it imports
only the standard library.

Why a fixed port: Claude Code reads its telemetry settings once, when a
session starts, from the `env` table of its user settings. A receiver on
any free port would have a different port in every work block, and nothing
could tell a session already running, or one started from the Claude
desktop app, which reads no shell environment, where to send. So goodall
asks for one port, `FIXED_TELEMETRY_PORT`, writes it into those settings once
at onboarding, and `goodall start` starts every receiver there. The cost is
that another program on this port makes the receiver fail to start, which
`goodall start` already reports as a warning, and `--telemetry-port` for a
different port means Claude Code's settings no longer match (doctor cannot
see that; the start output says so).

The settings: logs and metrics as `otlp`, over `http/json` (the receiver
speaks that and stores the request body verbatim, ADR 0013). Claude Code
sends it uncompressed, which the receiver needs.
"""

FIXED_TELEMETRY_PORT = 48318

# The environment variables, in the order they are written and reported.
TELEMETRY_VARIABLE_NAMES = [
    "CLAUDE_CODE_ENABLE_TELEMETRY",
    "OTEL_LOGS_EXPORTER",
    "OTEL_METRICS_EXPORTER",
    "OTEL_EXPORTER_OTLP_PROTOCOL",
    "OTEL_EXPORTER_OTLP_ENDPOINT",
]


def telemetry_environment() -> dict[str, str]:
    """The `env` entries that make Claude Code send its telemetry to goodall's receiver."""
    return {
        "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        "OTEL_LOGS_EXPORTER": "otlp",
        "OTEL_METRICS_EXPORTER": "otlp",
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/json",
        "OTEL_EXPORTER_OTLP_ENDPOINT": f"http://127.0.0.1:{FIXED_TELEMETRY_PORT}",
    }


def variables_not_set_for_goodall(env: object) -> list[str]:
    """The names, in order, of telemetry variables `env` (a settings file's `env` value) does not set as goodall needs.

    Only names are returned, never values: the table may hold keys.
    """
    wanted = telemetry_environment()
    if not isinstance(env, dict):
        return list(TELEMETRY_VARIABLE_NAMES)
    wrong = []
    for name in TELEMETRY_VARIABLE_NAMES:
        if env.get(name) != wanted[name]:
            wrong.append(name)
    return wrong
