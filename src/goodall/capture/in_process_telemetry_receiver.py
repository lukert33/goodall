"""A simulated background program that is a real telemetry receiver, for tests.

Handed to `FakeBackgroundPrograms` (`core/fake_runner.py`) so telemetry sent
to it really lands on disk while the test stays in one process. It is here,
not in `core/`, because it runs the real receiver and `core/` imports no
other directory (ADR 0033).
"""

from dataclasses import dataclass

from goodall.capture import telemetry_receiver
from goodall.core.fake_runner import SimulatedExit
from goodall.core.runner import Command


@dataclass
class InProcessTelemetryReceiver:
    """A real telemetry receiver, run in the test's own process, not as `python -m goodall.capture.telemetry_receiver`.

    It reads the directory and port from the command's arguments as the
    real program would, listens on a real port, writes real files, and
    holds its real lock on the receipt log, so anything that checks the
    receiver sees what it would see of a real one. `crash` ends it as a
    killed receiver ends: whatever it had acknowledged is already on disk.
    A port it cannot have makes it exit with code 1, as the real one does.
    """

    running_receiver: telemetry_receiver.RunningReceiver | None = None

    def start(self, command: Command) -> str | SimulatedExit:
        parsed_arguments = telemetry_receiver.parse_arguments(command.arguments[command.arguments.index("-m") + 2 :])
        try:
            self.running_receiver = telemetry_receiver.start_receiver(
                parsed_arguments.telemetry_directory, port=parsed_arguments.port
            )
        except (OSError, ValueError) as start_error:
            return SimulatedExit(1, f"The telemetry receiver did not start: {start_error}\n")
        return telemetry_receiver.ready_line(self.running_receiver)

    def is_running(self) -> bool:
        return self.running_receiver is not None

    def stop(self) -> None:
        if self.running_receiver is not None:
            self.running_receiver.stop()
            self.running_receiver = None

    def crash(self) -> None:
        self.stop()
