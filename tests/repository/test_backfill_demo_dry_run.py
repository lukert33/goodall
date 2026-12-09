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
