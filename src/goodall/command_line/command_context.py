"""What every command module's `run` is handed: the terminal, the runner and the clock.

Called by goodall.command_line.cli, which builds one per `main` call, and by
each module in goodall.command_line that runs a command. It is a record so a
command module's `run` keeps one signature however many things the commands
need, and so the three gateways (invariant 9) are named in one place.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from goodall.core.runner import Runner
from goodall.core.terminal import Terminal


@dataclass
class CommandContext:
    """The gateways one `goodall` call was given: where it prints, how it starts programs, what time it is."""

    terminal: Terminal
    runner: Runner
    clock: Callable[[], datetime]
