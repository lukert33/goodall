"""The settings the owner tunes the factory by, read from their constants.

Why this exists. The owner tunes the factory (ADR 0035) by changing a few
constants in `tools/`, each in a pull request the owner merges. A run's
history is easier to read beside the settings it ran with (goodall-xko), so
the history page shows them, and `factory_runner.start` records them in the
run_started event.

Who calls it. `tools/factory/factory_history.py` shows the settings now and those a
past run recorded. `factory_runner.start` records them.

Design decisions a reader would otherwise have to reverse-engineer:

- Each setting is named by its module and constant, and its value is read
  with `getattr` each time it is asked for. Nothing is copied, so the page
  always shows what the code will use, and a test can change a constant.
- This module imports `factory_runner`, which imports it back inside
  `start` only. `factory_calibration` imports `factory_runner` too, so the
  runner cannot import this module at its top without a cycle.
- `tools/factory/factory_settings.py` holds the constants the owner decides most
  directly (permission mode, models, the router's threshold); the timing
  constants stay in the runner and calibration modules. This module only
  reads them all and is not itself a setting, so a change to it is not a
  change of setting.
- The page is read only. Changing a setting stays an edit to its constant.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import ModuleType

import factory_calibration
import factory_runner
import factory_settings

SECONDS = "seconds"
COUNT = "count"
TEXT = "text"


@dataclass
class Setting:
    module: ModuleType
    constant: str
    label: str
    kind: str  # SECONDS, COUNT or TEXT: how the page writes the value

    @property
    def file(self) -> str:
        return f"tools/factory/{self.module.__name__}.py"


# In the order the owner reads them: how sessions run, when they are stopped, the loop, then calibration.
SETTINGS = [
    Setting(factory_settings, "PERMISSION_MODE", "How an agent session's permission prompts are answered", TEXT),
    Setting(factory_settings, "SEAT_MODEL_DEFAULT", "The model a seat's agent session runs on", TEXT),
    Setting(factory_settings, "JUDGING_MODEL", "The model that makes the router's and the triage's judgments", TEXT),
    Setting(
        factory_settings,
        "CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT",
        "The router's confidence needed to put an issue in a seat's queue",
        TEXT,
    ),
    Setting(
        factory_runner, "SESSION_IS_ASKED_TO_HAND_OFF_AFTER_SECONDS", "A session is asked to hand off after", SECONDS
    ),
    Setting(
        factory_runner,
        "SESSION_IS_ASKED_ONCE_MORE_AFTER_SECONDS",
        "It is asked once more, and told it will be stopped, after",
        SECONDS,
    ),
    Setting(
        factory_runner, "SECONDS_TO_ANSWER_THE_LAST_REQUEST", "It is stopped if it has not handed off within", SECONDS
    ),
    Setting(factory_runner, "SECONDS_BETWEEN_PASSES", "Time between the loop's passes", SECONDS),
    Setting(factory_runner, "ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED", "Failed attempts before an issue is parked", COUNT),
    Setting(factory_calibration, "DECISIONS_IN_A_BATCH", "Decisions in a calibration batch", COUNT),
    Setting(factory_calibration, "DECISIONS_SHOWN_FROM_A_BATCH", "Decisions the owner marks from each batch", COUNT),
]


def setting_named(constant: str) -> Setting | None:
    for setting in SETTINGS:
        if setting.constant == constant:
            return setting
    return None


def settings_now() -> dict[str, object]:
    """Each setting's value as the code holds it now, keyed by its constant's name, in the order shown."""
    values: dict[str, object] = {}
    for setting in SETTINGS:
        values[setting.constant] = getattr(setting.module, setting.constant)
    return values
