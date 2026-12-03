"""Tests for scripts/install-for-every-account.sh, the administrator's one install command.

The script is run for real with bash, but on a PATH that holds only fake
`sudo`, `uv`, `xcode-select` and `id`, and a fake menu-bar-icon/build.sh in a
copy of the clone made under tmp_path. Each fake that does work appends one
line to a log file instead of doing it, so a test reads the log to see which
commands the script ran, and in what order. No test runs real sudo, installs
anything, or touches /usr/local or /Applications.
"""

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

REAL_SCRIPT = Path(__file__).resolve().parent.parent.parent / "scripts" / "install-for-every-account.sh"


@dataclass
class ScriptRun:
    exit_code: int
    output: str
    commands: list[str]


def write_fake(path: Path, body: str) -> None:
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(0o755)


def run_script(
    tmp_path: Path,
    *,
    groups: str = "staff admin everyone",
    uv_version: str = "uv 0.13.4 (abc123 2026-01-01)",
    command_line_tools_present: bool = True,
    failing_command: str | None = None,
) -> ScriptRun:
    """Run the script in a fresh fake clone; `failing_command` names the fake ("sudo" or "build.sh") that exits 1."""
    clone = tmp_path / "clone"
    (clone / "scripts").mkdir(parents=True)
    (clone / "menu-bar-icon").mkdir()
    shutil.copy(REAL_SCRIPT, clone / "scripts" / REAL_SCRIPT.name)

    log = tmp_path / "commands.log"
    log.write_text("")
    fakes = tmp_path / "fakes"
    fakes.mkdir()

    def logged(label: str, extra: str = "") -> str:
        failure = "exit 1\n" if failing_command == label else ""
        return f'echo "{label} $*" >> "{log}"\n{extra}{failure}'

    write_fake(fakes / "id", f'echo "{groups}"\n')
    write_fake(fakes / "uv", f'if [ "$1" = "--version" ]; then echo "{uv_version}"; fi\n')
    if command_line_tools_present:
        write_fake(fakes / "xcode-select", 'echo "/Library/Developer/CommandLineTools"\n')
    else:
        write_fake(fakes / "xcode-select", "exit 2\n")
    write_fake(fakes / "sudo", logged("sudo"))
    # The real build.sh makes goodall.app in the folder it is given.
    write_fake(clone / "menu-bar-icon" / "build.sh", logged("build.sh", 'mkdir -p "$1/goodall.app"\n'))

    completed = subprocess.run(
        ["/bin/bash", str(clone / "scripts" / REAL_SCRIPT.name)],
        capture_output=True,
        text=True,
        env={"PATH": f"{fakes}:/usr/bin:/bin", "HOME": str(tmp_path)},
        cwd=tmp_path,
        check=False,
    )
    commands = [line for line in log.read_text().splitlines() if line]
    return ScriptRun(completed.returncode, completed.stdout + completed.stderr, commands)


def test_runs_install_build_and_copy_in_order(tmp_path: Path) -> None:
    result = run_script(tmp_path)

    assert result.exit_code == 0, result.output
    clone = tmp_path / "clone"
    assert len(result.commands) == 4
    install_command = result.commands[0]
    assert install_command.startswith("sudo env UV_TOOL_DIR=/usr/local/goodall/tools")
    assert "UV_TOOL_BIN_DIR=/usr/local/goodall/bin" in install_command
    assert "UV_PYTHON_INSTALL_DIR=/usr/local/goodall/python" in install_command
    assert "tool install --managed-python --reinstall" in install_command
    assert install_command.endswith(str(clone))
    assert result.commands[1] == f"build.sh {clone}/menu-bar-icon/build"
    assert result.commands[2] == "sudo rm -rf /Applications/goodall.app"
    assert result.commands[3] == f"sudo cp -R {clone}/menu-bar-icon/build/goodall.app /Applications/goodall.app"


def test_prints_each_command_and_the_next_step(tmp_path: Path) -> None:
    result = run_script(tmp_path)

    assert "+ sudo env UV_TOOL_DIR=/usr/local/goodall/tools" in result.output
    assert "+ sudo rm -rf /Applications/goodall.app" in result.output
    assert "/usr/local/goodall/bin/goodall onboard" in result.output


def test_refuses_a_standard_account_before_running_anything(tmp_path: Path) -> None:
    result = run_script(tmp_path, groups="staff everyone")

    assert result.exit_code == 1
    assert "administrator" in result.output
    assert result.commands == []


def test_refuses_an_old_uv_before_running_anything(tmp_path: Path) -> None:
    result = run_script(tmp_path, uv_version="uv 0.12.9 (abc 2025-01-01)")

    assert result.exit_code == 1
    assert "0.13.4" in result.output
    assert result.commands == []


def test_accepts_a_newer_uv_whose_minor_number_has_more_digits(tmp_path: Path) -> None:
    result = run_script(tmp_path, uv_version="uv 0.100.0 (abc 2026-01-01)")

    assert result.exit_code == 0, result.output


def test_refuses_without_command_line_tools_and_says_how_to_install(tmp_path: Path) -> None:
    result = run_script(tmp_path, command_line_tools_present=False)

    assert result.exit_code == 1
    assert "xcode-select --install" in result.output
    assert result.commands == []


def test_stops_when_the_install_fails_and_does_not_build(tmp_path: Path) -> None:
    result = run_script(tmp_path, failing_command="sudo")

    assert result.exit_code == 1
    assert len(result.commands) == 1
    assert "did not finish" in result.output


def test_stops_when_the_build_fails_and_does_not_touch_applications(tmp_path: Path) -> None:
    result = run_script(tmp_path, failing_command="build.sh")

    assert result.exit_code == 1
    assert [command.split()[0] for command in result.commands] == ["sudo", "build.sh"]
    assert "Command Line Tools" in result.output
