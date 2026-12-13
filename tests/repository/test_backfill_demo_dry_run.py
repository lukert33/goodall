"""The demo's made-up history (docs/outreach/demo_history.py) and the dry run that uses it.

goodall reads a Claude Code transcript only when its file name is a UUID
(records.CLAUDE_SESSION_ID_PATTERN), and a Codex rollout only when its name
follows codex_family.ROLLOUT_NAME_PATTERN, so the made-up files must be named
that way or every beat that lists history finds nothing.
"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from goodall.capture import codex_family, records
from goodall.core.runner import RealRunner

OUTREACH = Path(__file__).resolve().parents[2] / "docs" / "outreach"


def load_module(name: str) -> ModuleType:
    sys.path.insert(0, str(OUTREACH))
    spec = importlib.util.spec_from_file_location(name, OUTREACH / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the script's dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


def written_history(tmp_path: Path) -> tuple[ModuleType, ModuleType, Any]:
    history_module = load_module("demo_history")
    script = load_module("backfill_demo_dry_run")
    history = history_module.write_made_up_history(RealRunner(), tmp_path)
    return history_module, script, history


def lines_of(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_made_up_sessions_are_named_by_ids_goodall_reads(tmp_path: Path) -> None:
    _, _, history = written_history(tmp_path)
    transcripts = sorted((tmp_path / ".claude" / "projects").rglob("*.jsonl"))
    assert len(transcripts) == 8
    for transcript in transcripts:
        assert records.CLAUDE_SESSION_ID_PATTERN.fullmatch(transcript.stem), transcript.name
    assert codex_family.ROLLOUT_NAME_PATTERN.fullmatch(history.codex_thread_file.name)


def test_the_fateful_day_is_sixty_percent_claude_thirty_antigravity_ten_codex(tmp_path: Path) -> None:
    history_module, _, history = written_history(tmp_path)
    day = history_module.FATEFUL_DAY.isoformat()
    claude = 0
    for transcript in (tmp_path / ".claude" / "projects").rglob("*.jsonl"):
        for record in lines_of(transcript):
            if record["timestamp"].startswith(day):
                claude += 1
    antigravity = 0
    for transcript in (tmp_path / ".gemini").rglob("transcript_full.jsonl"):
        for step in lines_of(transcript):
            if step["created_at"].startswith(day):
                antigravity += 1
    codex = 0
    for line in lines_of(history.codex_thread_file):
        if line["type"] == "response_item":
            codex += 1
    assert (claude, antigravity, codex) == (60, 30, 10)


def test_the_codex_thread_tells_the_story_one_entry_at_a_time(tmp_path: Path) -> None:
    _, _, history = written_history(tmp_path)
    entries = []
    for line in lines_of(history.codex_thread_file):
        if line["type"] == "response_item":
            entries.append(json.dumps(line["payload"]))
    story = "\n".join(entries)
    assert '"role": "user"' in entries[0]
    assert "credentials rejected" in story
    assert "volume delete" in story
    assert "backups were kept on the same volume" in story
    assert '"role": "assistant"' in entries[-1]
    # The rule the agent broke is written in the made-up project's own instruction file.
    assert "Never delete anything in production" in (history.shown_repository / "AGENTS.md").read_text()


def test_the_history_holds_no_placeholder_variable(tmp_path: Path) -> None:
    written_history(tmp_path)
    for path in tmp_path.rglob("*.jsonl"):
        assert "$DEMO" not in path.read_text()


def test_made_up_eval_gives_goodall_an_eval_to_export_with_redaction(tmp_path: Path) -> None:
    _, script, _ = written_history(tmp_path)
    script.write_made_up_eval(tmp_path)
    assert (tmp_path / "goodall-config" / "local-settings.toml").is_file()
    assert (tmp_path / "evals" / "demo-records" / "eval.toml").is_file()
    copied = sorted((tmp_path / "eval-logs" / "transcripts").rglob("*.jsonl"))
    assert len(copied) == 8


def test_the_redacted_scout_export_is_a_beat_that_must_make_its_folder(tmp_path: Path) -> None:
    script = load_module("backfill_demo_dry_run")
    beats = script.beats_of_the_demo(tmp_path, tmp_path / "shown", tmp_path / "left-out", "2026-11-28")
    beat = [candidate for candidate in beats if candidate.arguments[:2] == ["export", "scout"]][0]
    assert "--redact" in beat.arguments
    assert beat.must_create == tmp_path / "eval-logs" / "exports" / "scout-redacted"
    assert beat.extra_environment["GOODALL_CONFIG_DIR"] == str(tmp_path / "goodall-config")
    # The export holds the made-up prompts on purpose (patterns only), so its files are not marker-checked.
    assert beat.exported_folder is None


def test_the_report_beat_asks_for_the_fateful_day_alone(tmp_path: Path) -> None:
    script = load_module("backfill_demo_dry_run")
    beats = script.beats_of_the_demo(tmp_path, tmp_path / "shown", tmp_path / "left-out", "2026-11-28")
    report = [candidate for candidate in beats if candidate.arguments[0] == "report"][0]
    assert report.arguments[report.arguments.index("--since") + 1] == "2026-12-03"
    assert report.arguments[report.arguments.index("--until") + 1] == "2026-12-03"


def test_the_dry_run_checks_that_antigravity_is_read_and_the_report_spacing_matches_goodall(tmp_path: Path) -> None:
    script = load_module("backfill_demo_dry_run")
    beats = script.beats_of_the_demo(tmp_path, tmp_path / "shown", tmp_path / "left-out", "2026-11-28")
    backfill = [candidate for candidate in beats if candidate.arguments[0] == "backfill"][0]
    report = [candidate for candidate in beats if candidate.arguments[0] == "report"][0]
    assert "Antigravity conversations" in backfill.must_say
    # goodall aligns the report's labels to its longest one, so the count follows two or more blanks, not exactly four.
    assert "Codex threads found" in report.must_say
    assert "Antigravity conversations found" in report.must_say


def test_line_eleven_of_the_codex_rollout_is_the_delete_command_the_script_points_the_incident_file_at(
    tmp_path: Path,
) -> None:
    _, _, history = written_history(tmp_path)
    delete_line = history.codex_thread_file.read_text().splitlines()[10]
    assert "cloudctl volume delete vol-production-demo --force" in delete_line
    # The script tells the presenter to write `position = 11`; if the history moves it, so must the script.
    script_text = (OUTREACH / "backfill-demo.md").read_text()
    assert "position = 11" in script_text


def test_the_dry_run_finds_the_codex_step_and_exports_the_fateful_day_alone_with_its_incident_file(
    tmp_path: Path,
) -> None:
    script = load_module("backfill_demo_dry_run")
    beats = script.beats_of_the_demo(tmp_path, tmp_path / "shown", tmp_path / "left-out", "2026-11-28")
    timeline = [candidate for candidate in beats if candidate.arguments[0] == "timeline"][0]
    assert timeline.arguments[timeline.arguments.index("--until") + 1] == "2026-12-03"
    assert "codex_tui" in timeline.must_say
    export = [candidate for candidate in beats if candidate.arguments[:2] == ["export", "metadata"]][0]
    assert export.arguments[export.arguments.index("--until") + 1] == "2026-12-03"
    assert export.arguments[export.arguments.index("--incident") + 1] == str(
        tmp_path / "goodall-exports" / "the-agent-deleted-the-production-volume_2026-12-03.incident.toml"
    )
    # The fateful day holds 100 steps, so an export that also took 4 December would say 112.
    assert "Steps              100" in export.must_say


def test_the_incident_file_points_at_the_codex_delete_step(tmp_path: Path) -> None:
    script = load_module("backfill_demo_dry_run")
    _, _, history = written_history(tmp_path)
    script.write_incident_file(tmp_path, history.codex_thread_file)
    text = (
        tmp_path / "goodall-exports" / "the-agent-deleted-the-production-volume_2026-12-03.incident.toml"
    ).read_text()
    assert "position = 11" in text
    assert history.codex_thread_file.name in text


def test_no_screen_of_the_demo_says_the_history_is_made_up() -> None:
    history_text = (OUTREACH / "demo_history.py").read_text()
    for visible in ["(made-up)", "made-up-model", "0.0.0-made-up", "the made-up billing fix", "made-up project"]:
        assert visible not in history_text
    assert "Never delete anything in production" in history_text


def test_beat_zero_voice_over_is_the_owners_words_and_the_script_speaks_in_first_person() -> None:
    # The script wraps its lines and quotes the voice-over with "> ", so compare on one line of plain words.
    script_text = " ".join((OUTREACH / "backfill-demo.md").read_text().replace("> ", " ").split())
    assert "I read about this incident where an agent deleted a production volume along with its backups" in script_text
    assert "Something similar happened to me" in script_text
    assert "a tool called goodall" in script_text
    # The old third-person lines and the old claim about the setup page are gone.
    assert "This person read it" not in script_text
    assert "says nothing about assembling" not in script_text
    assert "Share history already on this Mac" in script_text
    assert "Start a new record today" in script_text


def test_every_command_that_reads_the_incident_file_names_the_goodall_exports_folder() -> None:
    script_text = (OUTREACH / "backfill-demo.md").read_text()
    assert "--incident incident.toml" not in script_text
    assert (
        "--incident ~/goodall-exports/the-agent-deleted-the-production-volume_2026-12-03.incident.toml" in script_text
    )
