"""The backfill demo's dry run (docs/outreach/backfill_demo_dry_run.py) makes up sessions.

goodall reads a Claude Code transcript only when its file name is a UUID
(records.CLAUDE_SESSION_ID_PATTERN), so the made-up sessions must be named
that way or every beat that lists history finds nothing.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

from goodall.capture import records
from goodall.core.runner import RealRunner

SCRIPT = Path(__file__).resolve().parents[2] / "docs" / "outreach" / "backfill_demo_dry_run.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("backfill_demo_dry_run", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the script's dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


def test_made_up_sessions_are_named_by_uuids_goodall_reads(tmp_path: Path) -> None:
    script = load_script()
    runner = RealRunner()
    script.write_made_up_history(runner, tmp_path)
    transcripts = sorted((tmp_path / ".claude" / "projects").rglob("*.jsonl"))
    assert len(transcripts) == 5
    for transcript in transcripts:
        assert records.CLAUDE_SESSION_ID_PATTERN.fullmatch(transcript.stem), transcript.name


def test_made_up_eval_gives_goodall_an_eval_to_export_with_redaction(tmp_path: Path) -> None:
    script = load_script()
    runner = RealRunner()
    shown, left_out = script.write_made_up_history(runner, tmp_path)
    script.write_made_up_eval(tmp_path)
    assert (tmp_path / "goodall-config" / "local-settings.toml").is_file()
    assert (tmp_path / "evals" / "demo-records" / "eval.toml").is_file()
    copied = sorted((tmp_path / "eval-logs" / "transcripts").rglob("*.jsonl"))
    assert len(copied) == 5


def test_the_redacted_scout_export_is_a_beat_that_must_make_its_folder(tmp_path: Path) -> None:
    script = load_script()
    beats = script.beats_of_the_demo(tmp_path, tmp_path / "shown", tmp_path / "left-out", "2026-11-01")
    beat = [candidate for candidate in beats if candidate.arguments[:2] == ["export", "scout"]][0]
    assert "--redact" in beat.arguments
    assert beat.must_create == tmp_path / "eval-logs" / "exports" / "scout-redacted"
    assert beat.extra_environment["GOODALL_CONFIG_DIR"] == str(tmp_path / "goodall-config")
    # The export holds the made-up prompts on purpose (patterns only), so its files are not marker-checked.
    assert beat.exported_folder is None


def typed_command(tape: Path) -> str:
    """The command a tape types for the viewer: its last `Type` line."""
    typed_lines = []
    for line in tape.read_text().splitlines():
        if line.startswith('Type "'):
            typed_lines.append(line[len('Type "') : -1])
    return typed_lines[-1]


def test_every_beat_has_a_tape_that_types_its_command(tmp_path: Path) -> None:
    script = load_script()
    beats = script.beats_of_the_demo(tmp_path, tmp_path / "shown", tmp_path / "left-out", "2026-11-01")
    variables = script.tape_variables(tmp_path, tmp_path / "shown", tmp_path / "left-out", "2026-11-01", "python")
    for beat in beats:
        tape = script.TAPES_FOLDER / f"{beat.tape}.tape"
        assert tape.is_file(), beat.name
        typed = typed_command(tape)
        for name, value in variables.items():
            typed = typed.replace(f"${name}", value)
        assert typed == "goodall " + " ".join(beat.arguments), beat.name


def test_each_tape_is_sized_for_1280_wide_and_720_high_except_the_tall_one(tmp_path: Path) -> None:
    """4b is taller: its redaction summary is about 40 lines and must fit the last frame."""
    script = load_script()
    for tape in sorted(script.TAPES_FOLDER.glob("*.tape")):
        text = tape.read_text()
        assert "Set Width 1280" in text, tape.name
        height = "1000" if tape.name == "4b-redacted-scout-export.tape" else "720"
        assert f"Set Height {height}" in text, tape.name


def test_render_reports_each_tape_that_failed(tmp_path: Path) -> None:
    script = load_script()
    failures = script.render_tapes(RealRunner(), ["no-such-program-vhs"], tmp_path / "out", {})
    assert len(failures) == len(list(script.TAPES_FOLDER.glob("*.tape")))
    assert "no-such-program-vhs" in failures[0]


def test_redacted_export_tape_waits_for_its_result_not_a_fixed_time() -> None:
    """The scout export is slow, so the tape waits for the last line it prints.

    The tape's screen is tall enough for the whole summary, but the wait is
    on the closing viewer command, the one line that is last whatever the size.
    """
    script = load_script()
    text = (script.TAPES_FOLDER / "4b-redacted-scout-export.tape").read_text()
    assert "Wait+Screen@90s /scout view -T/" in text
