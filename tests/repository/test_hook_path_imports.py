"""Proves that recording loads only the standard library: every module of `capture/` and `core/`.

ADR 0005 and AGENTS.md invariant 7: the prompt gate runs before every prompt,
so the code a hook imports must be cheap to load and must not break when a
third-party package is missing. ADR 0033 made that a rule about directories:
`capture/` and `core/` hold everything a hook imports, and `analysis/` is the
only directory that may import a third-party package. So the test imports
every module of the first two, and nobody has to remember to list a new one.
It starts a fresh interpreter, because the test process itself has pytest
and much else already loaded.

This proves what is really loaded, through every import along the way.
test_layout.py reads each file's own import statements for the same rules.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent.parent / "src" / "goodall"

RECORDING_DIRECTORIES = ["capture", "core"]


def recording_modules() -> list[str]:
    """`goodall.capture.hook` and every other module of the recording directories, plus where the command starts."""
    # Where the `goodall` command starts: it sends `goodall hook` on its way
    # without importing the rest of the command line.
    module_names = ["goodall.command_line.entry_point"]
    for directory in RECORDING_DIRECTORIES:
        for module_file in sorted((PACKAGE_ROOT / directory).rglob("*.py")):
            if module_file.name == "__init__.py":
                continue
            relative = module_file.relative_to(PACKAGE_ROOT).with_suffix("")
            module_names.append("goodall." + ".".join(relative.parts))
    return module_names


# Runs inside the fresh interpreter: import the modules, then print every
# newly loaded module that is neither the standard library nor goodall
# itself. Modules loaded before the imports are left out, because the
# virtual environment's start-up loads a helper (`_virtualenv`) that the
# hook path has no say over.
LIST_THIRD_PARTY_MODULES = """
import importlib
import sys

already_loaded = set(sys.modules)
for module_name in sys.argv[1:]:
    importlib.import_module(module_name)

for loaded_name in sorted(set(sys.modules) - already_loaded):
    top_level_name = loaded_name.split(".")[0]
    if top_level_name in sys.stdlib_module_names or top_level_name == "goodall":
        continue
    print(loaded_name)
"""


def test_every_module_of_capture_and_core_loads_only_the_standard_library() -> None:
    # sys.executable is the project's virtual environment, which is how the
    # fresh interpreter finds the installed goodall package.
    completed = subprocess.run(
        [sys.executable, "-c", LIST_THIRD_PARTY_MODULES, *recording_modules()],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == ""


# Runs inside the fresh interpreter: read real local settings and the eval
# config they lead to, then print every module loaded along the way that is
# neither the standard library nor goodall. Reading, not just importing, is
# checked, because a module can import more inside a function the first time
# it runs.
READ_SETTINGS_AND_LIST_THIRD_PARTY_MODULES = """
import sys

already_loaded = set(sys.modules)
from goodall.core.eval_config import EvalForThisAccount, read_eval_for_this_account
from goodall.core.local_settings import LocalSettings, read_local_settings

reading = read_local_settings()
if not isinstance(reading, LocalSettings):
    raise SystemExit(f"expected valid local settings, got {reading!r}")
eval_reading = read_eval_for_this_account(reading)
if not isinstance(eval_reading, EvalForThisAccount):
    raise SystemExit(f"expected a valid eval config, got {eval_reading!r}")

for loaded_name in sorted(set(sys.modules) - already_loaded):
    top_level_name = loaded_name.split(".")[0]
    if top_level_name in sys.stdlib_module_names or top_level_name == "goodall":
        continue
    print(loaded_name)
"""


def test_reading_local_settings_and_eval_config_loads_only_the_standard_library(tmp_path: Path) -> None:
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    (tmp_path / "records").mkdir()
    (tmp_path / "records" / "eval.toml").write_text(
        "schema_version = 2\n"
        'name = "goodall-pilot"\n'
        'description = "A test eval."\n'
        'workstreams = ["research"]\n'
        '[[contributors]]\nid = "ada-lovelace"\ndisplay_name = "Ada Lovelace"\n'
        '[[scope]]\nrepository = "github.com/your-org/goodall-pilot-app"\npaths = ["**"]\n'
    )
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        f'record_repo = "{tmp_path / "records"}"\n'
        f'log_directory = "{tmp_path / "logs"}"\n'
        'secrets_manager = "1password"\n'
    )
    environment = dict(os.environ)
    environment["GOODALL_CONFIG_DIR"] = str(config_directory)

    completed = subprocess.run(
        [sys.executable, "-c", READ_SETTINGS_AND_LIST_THIRD_PARTY_MODULES],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=environment,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == ""


# Runs inside the fresh interpreter: read a real env file and check its
# references, then print every module loaded along the way that is neither
# the standard library nor goodall. The code that launches programs will
# read the env files through these two modules, so they stay standard
# library only like the hook path (ADR 0005).
READ_ENV_FILE_AND_LIST_THIRD_PARTY_MODULES = """
import sys
from pathlib import Path

already_loaded = set(sys.modules)
from goodall.setup.env_files import EnvFileReading, read_env_file
from goodall.setup.secrets_manager import is_well_formed_secret_reference

reading = read_env_file(Path(sys.argv[1]))
if not isinstance(reading, EnvFileReading) or reading.problems:
    raise SystemExit(f"expected a readable env file, got {reading!r}")
for entry in reading.entries:
    if not is_well_formed_secret_reference("1password", entry.value):
        raise SystemExit(f"expected a well-formed reference for {entry.name}")

for loaded_name in sorted(set(sys.modules) - already_loaded):
    top_level_name = loaded_name.split(".")[0]
    if top_level_name in sys.stdlib_module_names or top_level_name == "goodall":
        continue
    print(loaded_name)
"""


def test_reading_an_env_file_and_checking_its_references_loads_only_the_standard_library(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('ANTHROPIC_API_KEY_ENGINEERING="op://Eval/anthropic-engineering/credential"\n')

    completed = subprocess.run(
        [sys.executable, "-c", READ_ENV_FILE_AND_LIST_THIRD_PARTY_MODULES, str(env_file)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == ""


# Runs inside the fresh interpreter: with a work block running in the log
# directory named on the command line, ask whether it is active and leave a
# heartbeat, as the hook will on every prompt, then print every module loaded
# along the way that is neither the standard library nor goodall, and
# `subprocess` if it was loaded at all: the hook's work-block calls must
# never start a program.
HEARTBEAT_AND_LIST_MODULES = """
import sys
from datetime import UTC, datetime

already_loaded = set(sys.modules)
from goodall.capture import work_blocks

log_directory = __import__("pathlib").Path(sys.argv[1])
now = datetime(2026, 11, 16, 10, 0, tzinfo=UTC)
if work_blocks.active_work_block(log_directory, now) is None:
    raise SystemExit("expected an active work block")
if work_blocks.record_heartbeat(log_directory, now, "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5") is None:
    raise SystemExit("expected the heartbeat to be recorded")

for loaded_name in sorted(set(sys.modules) - already_loaded):
    top_level_name = loaded_name.split(".")[0]
    if top_level_name == "subprocess":
        print(loaded_name)
    if top_level_name in sys.stdlib_module_names or top_level_name == "goodall":
        continue
    print(loaded_name)
"""


def test_checking_the_work_block_and_leaving_a_heartbeat_loads_only_the_standard_library(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from goodall.capture import records, work_blocks

    machine = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None)
    running = records.build_work_block_record(
        "ada-lovelace", "research", datetime(2026, 11, 16, 9, 30, tzinfo=UTC), machine
    )
    assert work_blocks.create_marker(tmp_path, running)

    completed = subprocess.run(
        [sys.executable, "-c", HEARTBEAT_AND_LIST_MODULES, str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == ""
    assert work_blocks.read_claude_sessions(tmp_path, running.id) == ("0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5",)


# Runs inside the fresh interpreter as the `goodall` command does, with the
# event name given on the command line and Claude Code's input on standard
# input. Afterwards it prints every module that is neither the standard
# library nor goodall, and any of NOT_ON_THE_HOOK_PATH that was loaded at
# all. Only modules loaded after start-up count, as above.
RUN_HOOK_AND_LIST_MODULES = """
import sys

NOT_ON_THE_HOOK_PATH = ["subprocess", "argparse", "goodall.command_line.cli", "goodall.core.runner"]

already_loaded = set(sys.modules)
sys.argv = ["goodall", "hook", *sys.argv[1:]]
from goodall.command_line.entry_point import main

exit_code = main()
if exit_code != 0:
    raise SystemExit(f"goodall hook exited {exit_code}")

for loaded_name in sorted(set(sys.modules) - already_loaded):
    top_level_name = loaded_name.split(".")[0]
    if loaded_name in NOT_ON_THE_HOOK_PATH:
        print(loaded_name)
    elif top_level_name not in sys.stdlib_module_names and top_level_name != "goodall":
        print(loaded_name)
"""


def test_the_hook_command_loads_no_third_party_module_and_starts_no_program(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    from goodall.capture import records, work_blocks

    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        f'record_repo = "{tmp_path}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    started_at = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=1)
    machine = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None)
    running = records.build_work_block_record("ada-lovelace", "research", started_at, machine)
    assert work_blocks.create_marker(log_directory, running)
    # A synthetic Claude config folder, so PostToolUse really remembers it.
    claude_config_directory = tmp_path / "claude-config"
    project_folder = claude_config_directory / "projects" / "-Users-ada-work"
    project_folder.mkdir(parents=True)
    transcript = project_folder / "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5.jsonl"
    transcript.write_bytes(b'{"type":"user"}\n')
    environment = dict(os.environ)
    environment["GOODALL_CONFIG_DIR"] = str(config_directory)
    environment["CLAUDE_CONFIG_DIR"] = str(claude_config_directory)
    hook_input = json.dumps({"session_id": "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5", "transcript_path": str(transcript)})

    # The prompt gate, and an event that leaves a heartbeat and remembers the Claude config folder.
    for event_name in ["UserPromptSubmit", "PostToolUse"]:
        completed = subprocess.run(
            [sys.executable, "-c", RUN_HOOK_AND_LIST_MODULES, event_name],
            input=hook_input,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
            env=environment,
        )
        assert completed.returncode == 0, completed.stderr
        assert completed.stdout == "", event_name

    # The prompt gate with input it cannot read, which notes the problem in
    # the log directory and prints its notice: standard output holds that one
    # JSON line and no module name.
    completed = subprocess.run(
        [sys.executable, "-c", RUN_HOOK_AND_LIST_MODULES, "UserPromptSubmit"],
        input="{cut short",
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=environment,
    )
    assert completed.returncode == 0, completed.stderr
    [notice_line] = completed.stdout.splitlines()
    assert list(json.loads(notice_line)) == ["systemMessage"]
    assert (log_directory / "hook-problems" / "hook-problems.ndjson").exists()

    # Antigravity's prompt gate, through `goodall hook antigravity`: its
    # answer, one JSON object, is all standard output holds.
    antigravity_input = json.dumps(
        {"conversationId": "1e0d7dfc-3e57-4071-a268-b61dedefea2e", "invocationNum": 0, "hookEventName": "PreInvocation"}
    )
    completed = subprocess.run(
        [sys.executable, "-c", RUN_HOOK_AND_LIST_MODULES, "antigravity", "PreInvocation"],
        input=antigravity_input,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=environment,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "{}\n"

    # All four heartbeats were recorded, so the hook really ran its whole path.
    heartbeat_file = work_blocks.WorkBlockFiles(log_directory).heartbeat_file(running.id)
    assert len(heartbeat_file.read_text().splitlines()) == 4
    remembered = json.loads((log_directory / "transcript-sync" / "claude-config-folders.json").read_text())
    assert remembered == {"claude_config_folders": [str(claude_config_directory.resolve())]}
    # Hooks copy nothing: agent sessions are copied when a work block ends.
    assert not (log_directory / "transcripts").exists()
