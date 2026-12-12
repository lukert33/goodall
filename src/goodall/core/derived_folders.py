"""Where goodall's derived data sits inside the log directory.

Who calls it: goodall.attribution.timeline, goodall.export.scout_export and
goodall.analysis.analyze_command, which write there, and
goodall.capture.work_block_deletion, which must find and remove what they
wrote. The names live here, in `core/`, because capture
may not import the directories that compute from the records (ADR 0033,
AGENTS.md invariant 8), and a second copy of a name in each would drift.
"""

from pathlib import Path

# The timeline's folder, inside the log directory.
TIMELINE_FOLDER_NAME = "timeline"

# The folder of the work block page (`goodall summary`), inside the timeline's
# folder. It holds prompts and replies read from the raw records, so it goes
# where the timeline goes: `goodall delete` removes the timeline's folder
# whole, and the page with it.
WORK_BLOCK_PAGE_FOLDER_NAME = "work-block-page"

# The folder of the activity page (`goodall activity`) and its Done page,
# inside the timeline's folder for the same reason: they hold window titles,
# notes and prompts read from the raw records.
ACTIVITY_PAGE_FOLDER_NAME = "activity-page"

# The Scout export's default folder, inside the log directory, and the file
# whose presence says goodall made the folder (so it is never one of a
# person's own).
DEFAULT_EXPORT_FOLDER = Path("exports") / "scout"

# The redacted Scout export's default folder (`goodall export scout
# --redact`), beside the unredacted one and never the same folder.
DEFAULT_REDACTED_EXPORT_FOLDER = Path("exports") / "scout-redacted"
EXPORT_MARKER_FILE_NAME = "goodall-export.json"

# Where every analysis layer's output is, inside the log directory: one
# folder per layer, named after it (ADR 0026, docs/analysis/analysis-layers.md).
ANALYSES_FOLDER_NAME = "analyses"
