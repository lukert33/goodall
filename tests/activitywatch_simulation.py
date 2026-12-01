"""A simulated ActivityWatch, for tests that run goodall against one without a real ActivityWatch.

Not a test file itself: tests/test_activitywatch_copies.py and
tests/test_onboard_activitywatch.py import it. The fake runner hands every
`curl` and every `open -g -a ActivityWatch` to `SimulatedActivityWatch`,
which answers as ActivityWatch 0.14.3 did in the hand test of 2026-11-26
(Beads issue goodall-fs9.19) and as its source says it does.

Given `data_folder`, the account's ActivityWatch folder
(`~/Library/Application Support/activitywatch`, inside the test's own home
folder), it also behaves as the real one does on disk:

- Opened, it reads its port from `aw-server/aw-server.toml` and listens
  there; when that file is missing it first writes ActivityWatch's own
  default, every setting commented out (aw-core's `load_config_toml`, which
  also writes `aw-client/aw-client.toml` when a watcher starts). So a test
  proves goodall wrote the port before ActivityWatch ever started.
- Answering `/api/0/info`, it writes its identifier to `aw-server/device_id`
  the first time, as aw-server's `get_device_id` does.

Nothing here contacts a real ActivityWatch, and every hostname and
identifier is made up.
"""

import json
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from goodall.fake_runner import ScriptedAnswer
from goodall.runner import Command, CommandOutcome, OutputMode

PORT = 5610
DEVICE_ID = "8d3f2c1e-4b5a-4c6d-9e7f-0a1b2c3d4e5f"
OTHER_ACCOUNTS_DEVICE_ID = "11111111-2222-4333-8444-555555555555"

# A made-up hostname, inside every bucket id, which goodall must never show.
SYNTHETIC_HOSTNAME = "synthetic-hostname-7"

# ActivityWatch's own default port.
DEFAULT_PORT = 5600

# What ActivityWatch 0.14.3 writes when one of these files is missing: its
# defaults with every setting commented out, and no new line at the end
# (aw-core aw_core/config.py `_comment_out_toml`, applied to the defaults in
# aw-server aw_server/config.py and aw-client aw_client/config.py).
COMMENTED_SERVER_SETTINGS = (
    '[server]\n#host = "localhost"\n#port = "5600"\n#storage = "peewee"\n#cors_origins = ""\n'
    "## Cache query results for finished past periods in memory (see query_cache.py)\n#query_cache = true\n\n"
    "[server.custom_static]\n\n[server.auth]\n"
    "## Uncomment and set to enable API key authentication for /api/* endpoints.\n"
    "## Clients must send: Authorization: Bearer <api_key>\n"
    "## GET /api/0/info and OPTIONS preflight requests are always public.\n"
    '## api_key = ""\n\n'
    '[server-testing]\n#host = "localhost"\n#port = "5666"\n#storage = "peewee"\n#cors_origins = ""\n'
    "#query_cache = true\n\n[server-testing.custom_static]\n\n[server-testing.auth]\n"
    '## api_key = ""'
)
COMMENTED_CLIENT_SETTINGS = (
    '[server]\n#hostname = "127.0.0.1"\n#port = "5600"\n\n[client]\n#commit_interval = 10\n\n'
    '[server-testing]\n#hostname = "127.0.0.1"\n#port = "5666"\n\n[client-testing]\n#commit_interval = 5'
)

# The flags that would add credentials, change the request from a GET, or follow a redirect elsewhere.
FORBIDDEN_CURL_FLAGS = [
    "-u",
    "--user",
    "-H",
    "--header",
    "-X",
    "--request",
    "-d",
    "--data",
    "-b",
    "--cookie",
    "-n",
    "--netrc",
    "-L",
    "--location",
    "-K",
    "--config",
]


def as_served_json(answer: object) -> bytes:
    """An answer's bytes, spaced unlike Python's own JSON and with text that is not ASCII left as it is.

    A copy that parsed the answer and wrote it out again would not match
    these bytes, so a test comparing them proves the copy is byte for byte.
    """
    return (json.dumps(answer, indent=3, separators=(" ,", " : "), ensure_ascii=False) + "\n").encode("utf-8")


def read_time(text: str) -> datetime:
    return datetime.fromisoformat(text)


@dataclass
class SimulatedActivityWatch:
    """What the fake runner's `curl` reaches: one account's ActivityWatch server on one port of this Mac.

    `buckets` maps each bucket id to its type; `events` maps it to its
    events, in any order. `requests` keeps the path and query of every
    request, in order. Set `answering` to False for a server that is not
    running, and `failing_events_of` to a bucket id whose events it fails
    to send.

    `open -g -a ActivityWatch` brings the server up, as it does on a Mac
    where ActivityWatch is installed. Set `installed` to False for a Mac
    without it, where `open` fails as macOS's does, and
    `comes_up_when_opened` to False for an ActivityWatch that opens but
    whose server never answers. `times_opened` counts the opens, and
    `curl_arguments` keeps the arguments of every `curl`, answered or not.

    With `data_folder` set it also keeps its settings and identifier there,
    as the module docstring says.
    """

    port: int = PORT
    device_id: str = DEVICE_ID
    buckets: dict[str, str] = field(default_factory=dict)
    events: dict[str, list[dict[str, object]]] = field(default_factory=dict)
    requests: list[str] = field(default_factory=list)
    answering: bool = True
    failing_events_of: str | None = None
    # A decoration the server's info answer carries, so its bytes are not what goodall would write itself.
    info_extra: str = "Café ✓"
    installed: bool = True
    comes_up_when_opened: bool = True
    times_opened: int = 0
    curl_arguments: list[list[str]] = field(default_factory=list)
    data_folder: Path | None = None

    def add_bucket(self, bucket_id: str, bucket_type: str, events: list[dict[str, object]]) -> None:
        self.buckets[bucket_id] = bucket_type
        self.events[bucket_id] = list(events)

    def info_bytes(self) -> bytes:
        info = {
            "hostname": SYNTHETIC_HOSTNAME,
            "version": "v0.14.3",
            "testing": False,
            "device_id": self.device_id,
            "profile": self.info_extra,
        }
        return as_served_json(info)

    def buckets_bytes(self) -> bytes:
        listed: dict[str, object] = {}
        for bucket_id, bucket_type in self.buckets.items():
            listed[bucket_id] = {
                "id": bucket_id,
                "created": "2026-11-01T08:00:00.000000+00:00",
                "name": None,
                "type": bucket_type,
                "client": bucket_id.split("_")[0],
                "hostname": SYNTHETIC_HOSTNAME,
                "data": {},
                "last_updated": "2026-11-16T10:29:58.000000+00:00",
            }
        return as_served_json(listed)

    def events_in_range(self, bucket_id: str, start: datetime | None, end: datetime | None) -> list[dict[str, object]]:
        """The bucket's events, newest first; one that crosses the range is clipped and keeps its id."""
        answered = []
        for stored in self.events[bucket_id]:
            started = read_time(str(stored["timestamp"]))
            duration = stored["duration"]
            assert isinstance(duration, int | float)
            ended = started + timedelta(seconds=duration)
            if start is not None and ended < start:
                continue
            if end is not None and started > end:
                continue
            clipped = dict(stored)
            if start is not None and started < start:
                started = start
            if end is not None and ended > end:
                ended = end
            clipped["timestamp"] = started.strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")
            clipped["duration"] = (ended - started).total_seconds()
            answered.append(clipped)
        answered.sort(key=lambda answered_event: str(answered_event["timestamp"]), reverse=True)
        return answered

    def answer_for(self, path_and_query: str) -> bytes | int:
        """The body the server answers with, or the HTTP status of an answer that is not a 200."""
        split = urlsplit(path_and_query)
        if split.path == "/api/0/info":
            self.write_device_id_file()
            return self.info_bytes()
        if split.path == "/api/0/buckets":
            # The real server redirects to the form with a trailing slash.
            return 308
        if split.path == "/api/0/buckets/":
            return self.buckets_bytes()
        parts = split.path.split("/")
        if len(parts) == 6 and parts[:4] == ["", "api", "0", "buckets"] and parts[5] == "events":
            bucket_id = unquote(parts[4])
            if bucket_id not in self.buckets:
                return 404
            if bucket_id == self.failing_events_of:
                return 500
            times: dict[str, datetime | None] = {"start": None, "end": None}
            # Split by hand: the real server reads a raw `+` as a space and then cannot read the time.
            for name, value in parse_qsl(split.query, keep_blank_values=True):
                if name not in times:
                    return 400
                if " " in value:
                    return 400
                times[name] = read_time(value)
            return as_served_json(self.events_in_range(bucket_id, times["start"], times["end"]))
        # Among others: a bucket's events asked for with a trailing slash.
        return 404

    def curl(self, command: Command) -> ScriptedAnswer:
        """What `curl` does with `command`: check it is a request goodall may make, then answer as the server would."""
        arguments = command.arguments
        self.curl_arguments.append(list(arguments))
        assert arguments[:2] == ["curl", "--disable"], "--disable must come first, so curl reads no settings file"
        assert "--fail" in arguments, "without --fail an error page would be taken for an answer"
        assert arguments[arguments.index("--noproxy") + 1] == "*"
        for forbidden_flag in FORBIDDEN_CURL_FLAGS:
            assert forbidden_flag not in arguments, f"goodall must not pass {forbidden_flag} to curl"
        url = arguments[-1]
        origin = f"http://127.0.0.1:{self.port}"
        if not url.startswith("http://127.0.0.1:"):
            raise AssertionError("goodall asked for an address that is not on this Mac")
        if not url.startswith(origin + "/") or not self.answering:
            # Nothing is listening: curl's "could not connect".
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=7)
        path_and_query = url.removeprefix(origin)
        self.requests.append(path_and_query)
        answer = self.answer_for(path_and_query)
        if isinstance(answer, int):
            if answer >= 400:
                # What --fail makes of an error status.
                return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=22)
            answer = b""
        if "--output" in arguments:
            assert command.output == OutputMode.DISCARD, "a copy written to a file must not also be captured"
            Path(arguments[arguments.index("--output") + 1]).write_bytes(answer)
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0, standard_output=answer.decode("utf-8"))

    def open(self, command: Command) -> ScriptedAnswer:
        """What macOS's `open` does with `open -g -a ActivityWatch`: start ActivityWatch, or say it is not there.

        The `open` that brings goodall's menu bar icon back, once its helper
        is installed, is answered as working and not counted.
        """
        if command.arguments[-1] != "ActivityWatch":
            assert command.arguments[-1].endswith("goodall.app"), command.arguments
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        assert command.arguments == ["open", "-g", "-a", "ActivityWatch"], command.arguments
        self.times_opened += 1
        if not self.installed:
            # What macOS's `open` printed and exited with on 2026-12-01 for an app it could not find.
            return ScriptedAnswer(
                CommandOutcome.COMPLETED,
                exit_code=1,
                standard_error="Unable to find application named 'ActivityWatch'\n",
            )
        if self.answering:
            # Already running: macOS only brings it forward, and its port stays as it was.
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        if self.data_folder is not None:
            self.port = self.port_in_settings()
        if self.comes_up_when_opened:
            self.answering = True
        return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)

    def port_in_settings(self) -> int:
        """The port its server reads from its settings file; a missing file gets the commented default first."""
        assert self.data_folder is not None
        server_settings = self.data_folder / "aw-server" / "aw-server.toml"
        if not server_settings.exists():
            server_settings.parent.mkdir(parents=True, exist_ok=True)
            server_settings.write_text(COMMENTED_SERVER_SETTINGS)
        client_settings = self.data_folder / "aw-client" / "aw-client.toml"
        if not client_settings.exists():
            client_settings.parent.mkdir(parents=True, exist_ok=True)
            client_settings.write_text(COMMENTED_CLIENT_SETTINGS)
        server_table = tomllib.loads(server_settings.read_text()).get("server", {})
        # aw-server reads it with int(), so "5610" and 5610 both work (aw_server/main.py).
        return int(server_table.get("port", DEFAULT_PORT))

    def write_device_id_file(self) -> None:
        """Keep the identifier in this account's ActivityWatch folder, as aw-server does at its first /api/0/info."""
        if self.data_folder is None:
            return
        device_id_file = self.data_folder / "aw-server" / "device_id"
        if not device_id_file.exists():
            device_id_file.parent.mkdir(parents=True, exist_ok=True)
            device_id_file.write_text(self.device_id)
