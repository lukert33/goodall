"""The first step of finding this account's eval, for commands that only read.

`goodall logs` and `goodall export scout` both begin the same way: read
local settings, then check that the record repo folder they name is there,
because the eval config is inside it and a missing folder should be reported
as that, not as a missing eval config. Neither writes anything, so the check
asks only that the folder exists (ADR 0033: this is in `core/` so the two
callers, in `capture/` and `export/`, share it without importing each other).

What each does next differs on purpose: logs treats an unreadable log
directory as a warning and still lists the record repo, and the export
treats it as a failure. Those steps stay with their commands.
"""

from goodall.core.folders import describe_folder_problem, record_repo_missing_failure
from goodall.core.local_settings import LocalSettings, read_local_settings
from goodall.core.terminal import Failure


def find_settings_with_record_repo() -> LocalSettings | list[Failure]:
    """Read local settings and check the record repo folder is there, touching nothing."""
    settings_reading = read_local_settings()
    if isinstance(settings_reading, list):
        return settings_reading
    record_repo_problem = describe_folder_problem(settings_reading.record_repo.path, needs_writing=False)
    if record_repo_problem is not None:
        return [record_repo_missing_failure(settings_reading, record_repo_problem)]
    return settings_reading
