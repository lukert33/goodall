"""The ActivityWatch buckets held in the copies of its data in the log directory, as ActivityWatch exports a bucket.

Reads `<log directory>/activitywatch/<moment of a copy>/`, which
goodall.capture.activitywatch_copies fills when a work block ends:
`buckets.json` and one events file for each bucket
(docs/attribution/activitywatch-rules.md, "Copies in the log directory").

Who calls it:

- goodall.surfaces.activity_sources, for the time by application that
  `goodall activity` shows.
- goodall.analysis, for the time by application and time away in
  `goodall report --json`. The analysis layers may import only
  attribution/ and export/ (ADR 0033), which is why this reader lives
  here and not beside the page that used it first.

Both hand what this returns to
goodall.attribution.activity_summary.watched_time_from, which does the
adding up.

Decisions a reader would otherwise reverse-engineer:

- Only the window bucket and the AFK bucket are read: the application in
  front, and whether the person was at the keyboard. Browser and editor
  buckets hold page addresses and file paths, and nothing that calls this
  needs them.
- Copies overlap, and nothing here joins them: each copy's buckets are
  returned as they are, and the adding up is left to the caller.
- Nothing here raises for what it cannot read. A copy or a file that
  cannot be read is passed over, and the caller shows what could be read.
  goodall.attribution.timeline_activitywatch, which builds the timeline's
  entries from the same copies, is the reader that names each problem.
- Standard library only, as all of attribution/ is.
"""

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

from goodall.capture.activitywatch_copies import BUCKETS_FILE_NAME, COPIES_FOLDER_NAME, EVENTS_FOLDER_NAME
from goodall.capture.verbatim_copies import list_folders

# The bucket types read: the window in front, and whether the person was at the keyboard.
BUCKET_TYPES_READ = ("currentwindow", "afkstatus")


def buckets_from_copies(log_directory: Path) -> list[dict[str, Any]]:
    """Every window and AFK bucket in every copy in the log directory, as `{"id", "type", "events"}`, oldest copy first.

    A copy or a file that cannot be read is passed over: the caller shows
    what could be read.
    """
    buckets: list[dict[str, Any]] = []
    copies_folder = log_directory / COPIES_FOLDER_NAME
    try:
        copy_names = list_folders(copies_folder)
    except OSError:
        return buckets
    for copy_name in copy_names:
        copy_folder = copies_folder / copy_name
        try:
            listed = json.loads((copy_folder / BUCKETS_FILE_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(listed, dict):
            continue
        for bucket_id, bucket in listed.items():
            if not isinstance(bucket, dict) or bucket.get("type") not in BUCKET_TYPES_READ:
                continue
            events_file = copy_folder / EVENTS_FOLDER_NAME / f"{quote(bucket_id, safe='')}.json"
            try:
                events = json.loads(events_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            buckets.append({"id": bucket_id, "type": bucket.get("type"), "events": events})
    return buckets
