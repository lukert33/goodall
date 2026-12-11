"""The dry run of the Monday backfill demo (goodall-1wj.8).

What it is for. The demo in docs/outreach/backfill-demo.md is recorded on a
real Mac with real history. This script runs its terminal beats end to end
against a made-up Claude Code history instead, so a broken step is found
before recording and not on camera. It exits 0 when every beat passes and
1 when any fails, naming the beat and the issue that builds it.

Tapes. docs/outreach/tapes/ holds one VHS tape per beat. Unless run with
--skip-render, this script renders each to a GIF in a new temporary folder
(printed, never committed) and names each tape that failed. The tapes find
the made-up history through DEMO_* variables set by tape_variables.

Who runs it. A person, by hand, with no schedule (goodall-tean), from the
repository's root:

    uv run --extra scout python docs/outreach/backfill_demo_dry_run.py

The scout extra (inspect-ai and inspect-scout) is for beat 4b, the redacted
Scout export; without it that beat fails and says so.

Design decisions a reader would otherwise reverse-engineer:

- Nothing real is read. HOME and CLAUDE_CONFIG_DIR point into a temporary
  folder that holds the made-up history, as goodall's own tests do, so
  the real home folder, which holds a person's private prompts, is never
  in reach.
- Each made-up prompt and reply carries a marker. A step fails if its
  output, or any file it exports, holds a marker: goodall must never print
  or store text anyone wrote. It also fails when its output or an exported
  file holds words the demo must never say (storytelling-context.md in the
  owner's strategy briefs). Words are matched in any mix of capitals.
- The history is written here, not taken from the sprint's test helper
  (goodall-1wj.1), which is not built yet. When it is, use it instead and
  delete write_made_up_history.
- Beats 2 to 4 run commands that are being built while this is written.
  Their flags come from their issues; check them when each merges.
- Beat 4b (D4 in the plan, the stretch beat) exports a redacted Scout
  database. Unlike the others it needs an eval's record, so
  write_made_up_eval makes a made-up eval in the same temporary folder and
  copies the made-up transcripts into its log directory. Redaction matches
  patterns only and leaves ordinary prose, so the made-up prompts are
  still in that database on purpose: the beat checks that the export
  exits 0 and makes its folder, and its printed output for markers, but not
  the exported files. If the go/no-go on Sat 12 Dec drops redaction from the
  video, the beat stays here and is only marked as not recorded.
- The live close from the menu bar icon is not here: it needs an eval set
  up and a person at the screen.
- Programs start through goodall's runner (AGENTS.md invariant 9), so it
  runs with goodall installed: `uv run` from the repository does that.
"""

from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from goodall.core.runner import Command, RealRunner, Runner

# Made-up text in the history. Seeing any of it in goodall's output is a failure.
PROMPT_MARKER = "DEMO-MARKER-PROMPT-7f3a"
REPLY_MARKER = "DEMO-MARKER-REPLY-9c1e"
MARKERS = [PROMPT_MARKER, REPLY_MARKER]

# Words the demo never says (docs/outreach/backfill-demo.md, "Lines that were cut").
WORDS_NEVER_SHOWN = ["anonymous", "you worked"]

DAYS_OF_HISTORY = 14

# The VHS tapes that record the beats' terminal segments, one per beat, next to this script.
TAPES_FOLDER = Path(__file__).resolve().parent / "tapes"


@dataclass
class Beat:
    name: str
    built_by: str  # the issue that builds it, by id and title
    tape: str  # the VHS tape in docs/outreach/tapes/ that records it, without ".tape"
    arguments: list[str]  # after `goodall`
    must_say: list[str] = field(default_factory=list)
    must_not_say: list[str] = field(default_factory=list)
    exported_folder: Path | None = None  # every file under it is checked for markers
    must_create: Path | None = None  # a folder the command must have made
    extra_environment: dict[str, str] = field(default_factory=dict)  # on top of the run's own


@dataclass
class BeatResult:
    beat: Beat
    problems: list[str]


def write_transcript(config_folder: Path, working_folder: Path, session_id: str, started_at: datetime) -> None:
    """One Claude Code session: a typed prompt and a reply, in Claude Code's own layout."""
    # Claude Code names a project folder after the working folder, with each "/" and "." made "-".
    project_folder_name = str(working_folder).replace("/", "-").replace(".", "-")
    project_folder = config_folder / "projects" / project_folder_name
    project_folder.mkdir(parents=True, exist_ok=True)
    common = {"cwd": str(working_folder), "sessionId": session_id, "entrypoint": "cli"}
    records = [
        {
            **common,
            "type": "user",
            "uuid": f"{session_id}-1",
            "timestamp": started_at.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "message": {"role": "user", "content": f"{PROMPT_MARKER} please tidy the made-up module"},
        },
        {
            **common,
            "type": "assistant",
            "uuid": f"{session_id}-2",
            "timestamp": (started_at + timedelta(minutes=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "message": {"role": "assistant", "content": [{"type": "text", "text": f"{REPLY_MARKER} done"}]},
        },
    ]
    lines = []
    for record in records:
        lines.append(json.dumps(record))
    (project_folder / f"{session_id}.jsonl").write_text("\n".join(lines) + "\n")


def make_git_repository(runner: Runner, folder: Path) -> None:
    folder.mkdir(parents=True)
    result = runner.run(Command(["git", "init", "--quiet", str(folder)]))
    if not result.succeeded:
        raise SystemExit(f"Could not make a made-up repository: {result.problem}")


def write_made_up_history(runner: Runner, home: Path) -> tuple[Path, Path]:
    """Two repositories, each with sessions on several days. Returns (the one shown, the one left out)."""
    config_folder = home / ".claude"
    shown_repository = home / "repos" / "demo-app"
    left_out_repository = home / "repos" / "demo-private-notes"
    make_git_repository(runner, shown_repository)
    make_git_repository(runner, left_out_repository)
    now = datetime.now(UTC).replace(microsecond=0)
    # Made-up ids in the shape of Claude Code's own: goodall passes over a file not named by one.
    for days_ago in [1, 3, 6, 10]:
        session_id = f"00000000-0000-4000-8000-{days_ago:012d}"
        write_transcript(config_folder, shown_repository, session_id, now - timedelta(days=days_ago))
    write_transcript(
        config_folder, left_out_repository, "00000000-0000-4000-8000-000000000002", now - timedelta(days=2)
    )
    return shown_repository, left_out_repository


def write_made_up_eval(home: Path) -> None:
    """A made-up eval: settings, a record repo and a log directory holding copies of the made-up transcripts.

    `goodall export scout` reads an eval's record, not Claude Code's own
    folder, so the transcripts of write_made_up_history are copied to where
    transcript sync would have put them. The files and keys follow
    tests/export/test_export_scout.py.
    """
    config_folder = home / "goodall-config"
    record_repo = home / "evals" / "demo-records"
    log_directory = home / "eval-logs"
    for folder in [config_folder, record_repo, log_directory / "transcripts"]:
        folder.mkdir(parents=True)
    (config_folder / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "demo-person"\n'
        'main_workstream = "research"\n'
        'record_repo = "~/evals/demo-records"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    (record_repo / "eval.toml").write_text(
        "schema_version = 2\n"
        'name = "demo-eval"\n'
        'description = "A made-up eval for the demo dry run."\n'
        'workstreams = ["research"]\n'
        "\n"
        "[[contributors]]\n"
        'id = "demo-person"\n'
        'display_name = "Demo Person"\n'
        "\n"
        "[[scope]]\n"
        'repository = "github.com/example/demo-app"\n'
        'paths = ["**"]\n'
    )
    for transcript in sorted((home / ".claude" / "projects").rglob("*.jsonl")):
        destination = log_directory / "transcripts" / transcript.parent.name / transcript.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(transcript.read_bytes())


def beats_of_the_demo(home: Path, shown: Path, left_out: Path, since: str) -> list[Beat]:
    selection = ["--since", since, "--repo", str(shown)]
    export_folder = home / "demo-export"
    return [
        Beat(
            "1. History already on the Mac",
            'goodall-1wj.3 ("List the agent history on this Mac with goodall backfill --dry-run")',
            "1-history-inventory",
            ["backfill", "--dry-run", *selection],
            must_say=[str(shown)],
        ),
        Beat(
            "2. Leaving a folder out",
            'goodall-1wj.3 ("List the agent history on this Mac with goodall backfill --dry-run")',
            "2-leaving-a-folder-out",
            # No --repo here: with one, the left-out repository would be missing whether --exclude worked or not.
            ["backfill", "--dry-run", "--since", since, "--exclude", str(left_out)],
            must_say=[str(shown)],
            must_not_say=[str(left_out)],
        ),
        Beat(
            "3. A preview report",
            'goodall-1wj.5 ("Show a preview report of agent history with goodall report")',
            "3-preview-report",
            ["report", *selection],
            must_say=["preview"],
        ),
        Beat(
            "4. Sharing with no text anyone wrote",
            'goodall-1wj.6 ("Share a timeline with no text anyone wrote: goodall export metadata")',
            "4-no-text-share",
            # goodall-1wj.6 names no flags: --output is a guess, to check when it merges.
            ["export", "metadata", *selection, "--output", str(export_folder)],
            exported_folder=export_folder,
        ),
        Beat(
            "4b. A redacted Scout export (stretch)",
            'goodall-1wj.9 ("Redact a Scout export with pattern rules, version 0")',
            "4b-redacted-scout-export",
            ["export", "scout", "--redact"],
            must_say=["redaction policy version 0"],
            must_create=home / "eval-logs" / "exports" / "scout-redacted",
            extra_environment={"GOODALL_CONFIG_DIR": str(home / "goodall-config")},
        ),
    ]


def problems_in_exported_files(folder: Path) -> list[str]:
    """Each exported file that holds made-up transcript text or a word the demo never says."""
    found: list[str] = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        # Exports may hold binary files, such as a database; undecodable bytes cannot hide a marker.
        content = path.read_bytes().decode("utf-8", errors="replace")
        for marker in MARKERS:
            if marker in content:
                found.append(f"{path.relative_to(folder)} holds made-up transcript text")
                break
        for words in WORDS_NEVER_SHOWN:
            if words in content.lower():
                found.append(f'{path.relative_to(folder)} says "{words}"')
    return found


def run_beat(runner: Runner, beat: Beat, environment: dict[str, str], working_folder: Path) -> BeatResult:
    command = Command(
        [sys.executable, "-m", "goodall", *beat.arguments],
        extra_environment={**environment, **beat.extra_environment},
        working_directory=working_folder,
        timeout_seconds=300,
    )
    result = runner.run(command)
    output = result.standard_output + result.standard_error
    problems: list[str] = []
    if not result.succeeded:
        last_lines = "\n".join(output.strip().splitlines()[-5:])
        ended = f"exited {result.exit_code}" if result.exit_code is not None else f"did not finish ({result.outcome})"
        problems.append(f"`goodall {' '.join(beat.arguments[:2])}` {ended}:\n{last_lines}")
    for marker in MARKERS:
        if marker in output:
            problems.append("its output holds made-up transcript text")
    for words in WORDS_NEVER_SHOWN:
        if words in output.lower():
            problems.append(f'its output says "{words}"')
    if result.succeeded:
        for expected in beat.must_say:
            if expected.lower() not in output.lower():
                problems.append(f'its output does not say "{expected}"')
    for unexpected in beat.must_not_say:
        if unexpected in output:
            problems.append(f'its output says "{unexpected}", which was left out')
    if result.succeeded and beat.must_create is not None and not beat.must_create.is_dir():
        problems.append(f"it did not make {beat.must_create}")
    if beat.exported_folder is not None and beat.exported_folder.is_dir():
        problems += problems_in_exported_files(beat.exported_folder)
    return BeatResult(beat, problems)


def tape_variables(home: Path, shown: Path, left_out: Path, since: str, python: str) -> dict[str, str]:
    """The DEMO_* variables the tapes' commands name, so a tape shows `$DEMO_APP` and not a long path.

    tests/repository/test_backfill_demo_dry_run.py swaps these into each
    tape's typed command and compares it with its beat's arguments, so a
    tape and its beat cannot drift apart.
    """
    return {
        "DEMO_SINCE": since,
        "DEMO_APP": str(shown),
        "DEMO_LEFT_OUT": str(left_out),
        "DEMO_EXPORT": str(home / "demo-export"),
        "DEMO_CONFIG": str(home / "goodall-config"),
        "DEMO_PYTHON": python,
    }


def render_tapes(runner: Runner, vhs_command: list[str], output_folder: Path, environment: dict[str, str]) -> list[str]:
    """Render every tape to a GIF in output_folder. Returns one line for each tape that failed.

    Rendered files are never committed. A missing vhs, or ttyd which vhs
    needs, fails every tape and says so, so the problem shows once per tape
    and not as a silent skip.
    """
    output_folder.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    for tape in sorted(TAPES_FOLDER.glob("*.tape")):
        command = Command(
            [*vhs_command, str(tape), "--output", str(output_folder / f"{tape.stem}.gif")],
            extra_environment=environment,
            timeout_seconds=300,
        )
        result = runner.run(command)
        if result.succeeded:
            print(f"rendered {tape.stem}")
            continue
        output = (result.standard_output + result.standard_error).strip().splitlines()
        reason = output[-1] if output else str(result.outcome)
        failures.append(f"{tape.stem}: `{vhs_command[0]}` did not render it ({reason})")
    return failures


def main() -> int:
    skip_render = "--skip-render" in sys.argv[1:]
    render_failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="demo-", dir="/tmp") as temporary:
        runner = RealRunner()
        home = Path(temporary).resolve()
        shown, left_out = write_made_up_history(runner, home)
        write_made_up_eval(home)
        since = (datetime.now() - timedelta(days=DAYS_OF_HISTORY)).strftime("%Y-%m-%d")
        # On top of this script's own environment; goodall reads both to find Claude Code's records.
        environment = {"HOME": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude")}

        if not skip_render:
            variables = tape_variables(home, shown, left_out, since, sys.executable)
            # On top of the runner's own environment, as for the beats.
            tape_environment = {**environment, **variables}
            render_folder = Path(tempfile.mkdtemp(prefix="goodall-demo-tapes-"))
            print(f"Rendering the tapes into {render_folder} (they are not committed).")
            render_failures = render_tapes(runner, ["vhs"], render_folder, tape_environment)

        failed = 0
        for beat in beats_of_the_demo(home, shown, left_out, since):
            result = run_beat(runner, beat, environment, home)
            if not result.problems:
                print(f"passed  {beat.name}")
                continue
            failed += 1
            print(f"FAILED  {beat.name}, built by {beat.built_by}")
            for problem in result.problems:
                print("        " + problem.replace("\n", "\n        "))

    for failure in render_failures:
        print(f"FAILED  tape {failure}")
    if render_failures:
        print(f"\n{len(render_failures)} tape(s) failed to render. Install vhs and ttyd (brew install vhs ttyd).")
    if failed:
        print(f"\n{failed} beat(s) failed. Cut each from the recording, or fix it and run this again.")
    if failed or render_failures:
        return 1
    print("\nEvery terminal beat passed. The menu bar icon beat is checked by hand.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
