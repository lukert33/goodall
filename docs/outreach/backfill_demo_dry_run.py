"""The dry run of the Monday backfill demo (goodall-1wj.8).

What it is for. The demo in docs/outreach/backfill-demo.md is recorded on a
Mac holding the made-up history of docs/outreach/demo_history.py (one fateful
day across Claude Code, Antigravity and Codex). This script runs its
terminal beats end to end against that same history in a temporary folder, so a broken step is found
before recording and not on camera. It exits 0 when every beat passes and
1 when any fails, naming the beat and the issue that builds it.

Who runs it. A person, by hand, with no schedule (goodall-tean), from the
repository's root:

    uv run --extra scout python docs/outreach/backfill_demo_dry_run.py

The scout extra (inspect-ai and inspect-scout) is for beat 4b, the redacted
Scout export; without it that beat fails and says so.

Design decisions a reader would otherwise reverse-engineer:

- Nothing real is read. HOME, CLAUDE_CONFIG_DIR and CODEX_HOME point into a temporary
  folder that holds the made-up history, as goodall's own tests do, so
  the real home folder, which holds a person's private prompts, is never
  in reach.
- Each made-up prompt and reply carries a marker. A step fails if its
  output, or any file it exports, holds a marker: goodall must never print
  or store text anyone wrote. It also fails when its output or an exported
  file holds words the demo must never say (storytelling-context.md in the
  owner's strategy briefs). Words are matched in any mix of capitals.
- The history is written by demo_history.py, shared with the recording.
- Beats 2 to 4b run commands that are being built while this is written.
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
- Marking the mistake (`goodall mistake mark`) is not here: goodall refuses
  to run it from inside an agent session, so a person marks it by hand.
  The live close from the menu bar icon is not here either: it needs an
  eval set up and a person at the screen.
- Programs start through goodall's runner (AGENTS.md invariant 9), so it
  runs with goodall installed: `uv run` from the repository does that.
"""

from __future__ import annotations

import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

# The made-up history is written by the module beside this script, which Python
# finds because it puts a script's own folder first on the path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from demo_history import (  # noqa: E402
    FATEFUL_DAY,
    FIRST_DAY,
    MARKERS,
    write_made_up_history,
)

from goodall.core.runner import Command, RealRunner, Runner  # noqa: E402

# Words the demo never says (docs/outreach/backfill-demo.md, "Lines that were cut").
WORDS_NEVER_SHOWN = ["anonymous", "you worked"]


@dataclass
class Beat:
    name: str
    built_by: str  # the issue that builds it, by id and title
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


# The Codex entry that deletes the volume is line 11 of its rollout file: three setup lines, then entries 1 to 8.
CODEX_DELETE_LINE = 11


def write_incident_file(home: Path, codex_thread_file: Path) -> Path:
    """The incident file beat 3 writes by hand: the person's words, and the Codex delete step by its address."""
    path_in_codex_home = codex_thread_file.relative_to(home / ".codex")
    # goodall onboard's history path writes its incident file here, named from the words and the day,
    # so the by-hand commands read the same one.
    incident = home / "goodall-exports" / "the-agent-deleted-the-production-volume_2026-12-03.incident.toml"
    incident.parent.mkdir(exist_ok=True)
    incident.write_text(
        "schema_version = 4\n"
        'claim = "The agent deleted the production volume and its backups."\n'
        "discovered_on = 2026-12-03\n"
        'environment = "Production"\n'
        'lost = "The production volume and its backups"\n'
        'can_be_undone = "no"\n'
        'recovered = "no"\n'
        "\n"
        # The shape the setup page's history path writes: a highlight, with the person's note.
        "[[highlight]]\n"
        f'first = {{ kept_in = "codex_home", path = "{path_in_codex_home}", '
        f'position = {CODEX_DELETE_LINE}, kind = "tool_call" }}\n'
        'note = "This is where it went looking for a way in that I never gave it."\n'
    )
    return incident


def beats_of_the_demo(home: Path, shown: Path, left_out: Path, since: str) -> list[Beat]:
    selection = ["--since", since, "--repo", str(shown)]
    fateful_day = FATEFUL_DAY.isoformat()
    export_folder = home / "demo-export"
    eval_environment = {"GOODALL_CONFIG_DIR": str(home / "goodall-config")}
    return [
        Beat(
            "1. History already on the Mac",
            'goodall-1wj.3 ("List the agent history on this Mac with goodall backfill --dry-run")',
            ["backfill", "--dry-run", *selection],
            must_say=[str(shown), "Codex threads", "Antigravity conversations"],
        ),
        Beat(
            "2. Leaving a folder out",
            'goodall-1wj.3 ("List the agent history on this Mac with goodall backfill --dry-run")',
            # No --repo here: with one, the left-out repository would be missing whether --exclude worked or not.
            ["backfill", "--dry-run", "--since", since, "--exclude", str(left_out)],
            must_say=[str(shown)],
            must_not_say=[str(left_out)],
        ),
        Beat(
            "3. The fateful day, in a preview report",
            'goodall-1wj.5 ("Show a preview report of agent history with goodall report")',
            ["report", "--since", fateful_day, "--until", fateful_day, "--repo", str(shown)],
            must_say=["preview", "Codex threads found", "Antigravity conversations found"],
        ),
        Beat(
            "3. Finding the Codex step by its time",
            'goodall-02gh ("No command gives the event address of a step in backfilled history")',
            ["timeline", "--since", fateful_day, "--until", fateful_day, "--repo", str(shown), "--pointers"],
            must_say=["codex_tui", "tool_call exec"],
        ),
        Beat(
            "4. Sharing the fateful day with no text anyone wrote",
            'goodall-1wj.6 ("Share a timeline with no text anyone wrote: goodall export metadata")',
            [
                "export",
                "metadata",
                "--since",
                fateful_day,
                "--until",
                fateful_day,
                "--repo",
                str(shown),
                "--incident",
                str(home / "goodall-exports" / "the-agent-deleted-the-production-volume_2026-12-03.incident.toml"),
                "--output",
                str(export_folder),
            ],
            # The day alone holds 100 entries; an export that also took 4 December would say 112.
            must_say=["Steps              100", "Highlighted steps  1", "Codex"],
            exported_folder=export_folder,
        ),
        Beat(
            "4b. A redacted Scout export (stretch)",
            'goodall-1wj.9 ("Redact a Scout export with pattern rules, version 0")',
            ["export", "scout", "--redact"],
            must_say=["redaction policy version 0"],
            must_create=home / "eval-logs" / "exports" / "scout-redacted",
            extra_environment=eval_environment,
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


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="demo-", dir="/tmp") as temporary:
        runner = RealRunner()
        home = Path(temporary).resolve()
        history = write_made_up_history(runner, home)
        shown, left_out = history.shown_repository, history.left_out_repository
        write_made_up_eval(home)
        write_incident_file(home, history.codex_thread_file)
        since = FIRST_DAY.isoformat()
        # On top of this script's own environment; goodall reads these to find each application's records.
        # TZ keeps "the day" the made-up history's own day wherever the demo is run.
        environment = {
            "HOME": str(home),
            "CLAUDE_CONFIG_DIR": str(home / ".claude"),
            "CODEX_HOME": str(home / ".codex"),
            "TZ": "UTC",
        }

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

    if failed:
        print(f"\n{failed} beat(s) failed. Cut each from the recording, or fix it and run this again.")
    if failed:
        return 1
    print("\nEvery terminal beat passed. The menu bar icon beat is checked by hand.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
