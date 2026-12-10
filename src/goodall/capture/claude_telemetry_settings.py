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

What goodall never sets: `CONTENT_LOGGING_VARIABLE_NAMES`. Each makes Claude
Code put prompt text or tool input and output into its telemetry, which the
receiver then keeps verbatim. Every telemetry event already carries the
person's email address, account id and organization id, so goodall asks for
nothing more, and `goodall doctor` warns when a person has turned one on.
"""

from collections.abc import Mapping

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


# The variables that make Claude Code log prompt text or tool content, in the
# order they are reported. Goodall never writes them.
CONTENT_LOGGING_VARIABLE_NAMES = [
    "OTEL_LOG_USER_PROMPTS",
    "OTEL_LOG_TOOL_DETAILS",
    "OTEL_LOG_TOOL_CONTENT",
]

# The values Claude Code takes as "on" for a variable like these, compared
# after trimming spaces and ignoring case. Anything else, "0" and "false"
# included, leaves the variable off.
TURNED_ON_VALUES = ["1", "true", "yes", "on"]


def is_turned_on(value: object) -> bool:
    """True when `value` is one Claude Code reads as turning a variable on."""
    if not isinstance(value, str):
        return False
    return value.strip().lower() in TURNED_ON_VALUES


def content_logging_turned_on(env: object) -> list[str]:
    """The names, in order, of content-logging variables `env` turns on.

    `env` is a settings file's `env` value or a process environment; a value
    that is not a table turns nothing on. Only names are returned.
    """
    if not isinstance(env, Mapping):
        return []
    turned_on = []
    for name in CONTENT_LOGGING_VARIABLE_NAMES:
        if is_turned_on(env.get(name)):
            turned_on.append(name)
    return turned_on
