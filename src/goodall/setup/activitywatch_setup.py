"""Onboarding's part for ActivityWatch: give this account's copy a port of its own, and find its identifier (ADR 0016).

Who calls it: goodall.setup.onboard, for an eval whose config includes
ActivityWatch, in dedicated account mode only. The first sign-in setup runs the same
onboarding, so a new eval account ends its first sign-in with ActivityWatch
on its own port and its port and identifier in local settings.

In mixed account mode none of that is done: the ActivityWatch there is the
person's own, and goodall uses it as it is, on whatever port they run it,
writing neither of its settings files and no LaunchAgent (ADR 0021,
amended 2026-12-12). `goodall activitywatch add`
(goodall.setup.activitywatch_command) only reads which port it is on
(`port_in_own_settings`) and asks it for its identifier, starting nothing
(`find_identifier_as_it_is`).

What onboarding does with it, each step shown in the plan before it is made:

1. `read_port_setting` reads ActivityWatch's two settings files, the
   server's (`aw-server/aw-server.toml`) and the watchers'
   (`aw-client/aw-client.toml`), both in this account's
   `~/Library/Application Support/activitywatch/`, and works out the text
   that gives each `port = "<port>"` under `[server]`. Onboarding writes
   them through its own planned changes.
2. Onboarding then writes goodall's LaunchAgent for ActivityWatch, which
   starts it at sign-in and again after a crash
   (goodall.capture.activitywatch_launch_agent).
3. `find_identifier` then asks the server for `/api/0/info` on that port,
   starting ActivityWatch first if nothing answers there, through that
   LaunchAgent, and waiting a short bounded time
   (goodall.capture.activitywatch_running, the one way goodall starts ActivityWatch
   or asks it anything at a start). Onboarding records the port and the
   identifier in local settings.

Decisions a reader would otherwise reverse-engineer:

- The files are written before ActivityWatch ever starts in the account, so
  it never starts on 5600, where it would silently join another account's
  server (ADR 0016), and goodall never has to quit it. That works because
  ActivityWatch writes its own commented-out defaults only into a settings
  file that is missing, and otherwise reads the file and lays it over its
  defaults: `load_config_toml` in aw-core's `aw_core/config.py`, read at
  commit 14dd37ccbfc026836fca592b96b82b85fbda7322, the aw-core that
  ActivityWatch v0.14.3 (commit b1dbd358ef6e284baa33aa075a885716538f1e1a)
  builds with. So a file holding only the port keeps every other setting at
  ActivityWatch's default. aw-server reads the port with `int()`
  (`aw_server/main.py` at 277609e35de861399b0e831a4c1b494dbbde38a5), so the
  quoted string goodall writes, the form ActivityWatch's own defaults use,
  works; aw-client reads the same `[server] port` for the watchers
  (`aw_client/config.py` at 0fe5464a67132f8424e9e335f8e0cdee4ac689a2).
- ActivityWatch's files are not goodall's. In a file that exists, goodall
  changes one line: the commented-out `#port = ...` under `[server]` becomes
  `port = "<port>"`, or, without one, that line is added right below the
  `[server]` header (or a `[server]` table is added at the end when there is
  none). Every other line stays as it was, and the result must read back as
  the same settings plus the port, or goodall leaves the file alone.
- A file that already sets a port, or that goodall cannot read, is left
  alone, and onboarding then changes neither file and records nothing,
  with a warning saying what to do: the server and its watchers must agree
  on the port, or the watchers' data goes where no server listens.
- What answers on the port might be another account's ActivityWatch: ports
  are shared by every macOS user account on the Mac. So the identifier in
  the answer must be the one in this account's own ActivityWatch folder,
  in the file `aw-server/device_id`, which the server writes the first time
  it is asked `/api/0/info` (`get_device_id` in aw-server's
  `aw_server/api.py`, same commit). Another account's server writes that
  file in its own account, never here. This is the Python server's file,
  the one ActivityWatch runs on macOS by default (hand test of 2026-11-26);
  the Rust server keeps its settings and identifier elsewhere, and is not
  set up by goodall.
- Nothing here can make onboarding fail. When ActivityWatch is not
  installed, does not answer in time, or is not this account's, the result
  is a warning with a next step, and local settings are left without the
  port and identifier, as `goodall doctor` then reports.

Stays by hand, on purpose: installing ActivityWatch, and the macOS
Accessibility and Automation permissions its window watcher needs, which
only the person can grant.

What is never shown: the identifier, as in goodall.capture.activitywatch_server.
"""

import copy
import re
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from goodall.capture.activitywatch_running import WAIT_SECONDS, ask_opening_if_needed, device_id_in
from goodall.capture.activitywatch_server import INFO_PATH, curl_unavailable_failure, local_get
from goodall.core.local_settings import ACTIVITYWATCH_DEFAULT_PORT
from goodall.core.runner import CommandOutcome, Runner
from goodall.core.terminal import Failure
from goodall.setup.system_places import ACTIVITYWATCH_DOWNLOADS_ADDRESS

# This account's ActivityWatch folder, inside the home folder. On macOS
# ActivityWatch keeps its settings and its data in the same folder.
ACTIVITYWATCH_FOLDER_IN_HOME = Path("Library") / "Application Support" / "activitywatch"

# The server's settings file and the watchers' settings file, in that folder.
SERVER_SETTINGS_IN_FOLDER = Path("aw-server") / "aw-server.toml"
CLIENT_SETTINGS_IN_FOLDER = Path("aw-client") / "aw-client.toml"

# The file in which the server keeps its identifier, in that folder.
DEVICE_ID_IN_FOLDER = Path("aw-server") / "device_id"

# The port an eval account's ActivityWatch gets when the answers name none:
# not ActivityWatch's default, 5600, and the example the docs use.
DEFAULT_EVAL_ACCOUNT_PORT = 5610

# The table, in both files, that holds the port.
SETTINGS_TABLE = "server"

# A port line ActivityWatch wrote commented out: `#port = "5600"`.
COMMENTED_PORT_LINE = re.compile(r"\s*#\s*port\s*=")

# The comment at the top of a settings file goodall writes whole.
NEW_FILE_COMMENT = (
    "# Written by goodall onboard: this eval account's ActivityWatch uses a port of its own (goodall ADR 0016)."
)


def activitywatch_folder() -> Path:
    """This account's ActivityWatch folder. A function, so it follows the home folder of the moment."""
    return Path.home() / ACTIVITYWATCH_FOLDER_IN_HOME


def server_settings_file() -> Path:
    return activitywatch_folder() / SERVER_SETTINGS_IN_FOLDER


def client_settings_file() -> Path:
    return activitywatch_folder() / CLIENT_SETTINGS_IN_FOLDER


def device_id_file() -> Path:
    return activitywatch_folder() / DEVICE_ID_IN_FOLDER


class PortSettingState(StrEnum):
    """What one of ActivityWatch's settings files says about the port."""

    MISSING = "missing"  # no file: goodall writes one holding only the port
    NOT_SET = "not_set"  # a file that sets no port: goodall adds the one line
    SAME = "same"  # already the port wanted: nothing to do
    OTHER_PORT = "other_port"  # another port: left alone
    UNREADABLE = "unreadable"  # not TOML goodall can read or change on one line: left alone


@dataclass(frozen=True)
class PortSetting:
    """One settings file, what it says about the port, and the text that would give it the port wanted.

    `new_text` is set for MISSING and NOT_SET only. `port_set` is the port
    the file already names, as written, for SAME and OTHER_PORT.
    """

    path: Path
    state: PortSettingState
    new_text: str | None = None
    port_set: str | None = None


def read_port_setting(path: Path, port: int) -> PortSetting:
    """What the settings file at `path` says about ActivityWatch's port, and how to make it `port`."""
    try:
        # Read as bytes and decoded, not read_text(), which would turn "\r\n" into "\n" and change every line.
        existing_text = path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        new_text = f"{NEW_FILE_COMMENT}\n[{SETTINGS_TABLE}]\n{port_line(port)}\n"
        return PortSetting(path, PortSettingState.MISSING, new_text=new_text)
    except (OSError, UnicodeDecodeError):
        return PortSetting(path, PortSettingState.UNREADABLE)
    try:
        existing_table = tomllib.loads(existing_text)
    except tomllib.TOMLDecodeError:
        return PortSetting(path, PortSettingState.UNREADABLE)

    server_table = existing_table.get(SETTINGS_TABLE)
    if isinstance(server_table, dict) and "port" in server_table:
        # aw-server reads the port with int(), so "5610" and 5610 are the same port.
        port_set = str(server_table["port"])
        if port_set == str(port):
            return PortSetting(path, PortSettingState.SAME, port_set=port_set)
        return PortSetting(path, PortSettingState.OTHER_PORT, port_set=port_set)

    new_text = text_with_port(existing_text, port)
    if not only_the_port_added(existing_table, new_text, port):
        return PortSetting(path, PortSettingState.UNREADABLE)
    return PortSetting(path, PortSettingState.NOT_SET, new_text=new_text)


def port_line(port: int) -> str:
    """The one line goodall writes: the port quoted, as ActivityWatch's own defaults write it."""
    return f'port = "{port}"'


def text_with_port(existing_text: str, port: int) -> str:
    """`existing_text` with `port = "<port>"` under `[server]`, and every other line as it was.

    The commented-out port line under `[server]` is the one replaced; with
    none, the line goes right below the `[server]` header; with no such
    header, a `[server]` table is added at the end. The caller checks the
    result (`only_the_port_added`), because a file can be valid TOML in
    shapes this does not expect.
    """
    lines = existing_text.splitlines(keepends=True)
    header_position = None
    for position, line in enumerate(lines):
        if table_header_name(line) == SETTINGS_TABLE:
            header_position = position
            break

    if header_position is None:
        text = existing_text
        if text != "" and not text.endswith("\n"):
            text += "\n"
        if text != "":
            text += "\n"
        return text + f"[{SETTINGS_TABLE}]\n{port_line(port)}\n"

    for position in range(header_position + 1, len(lines)):
        if table_header_name(lines[position]) is not None:
            break
        if COMMENTED_PORT_LINE.match(lines[position]):
            lines[position] = port_line(port) + line_ending_of(lines[position])
            return "".join(lines)

    header_line = lines[header_position]
    line_ending = line_ending_of(header_line)
    if line_ending == "":
        # The header is the file's last line, with no new line after it.
        line_ending = "\n"
        lines[header_position] = header_line + line_ending
    lines.insert(header_position + 1, port_line(port) + line_ending)
    return "".join(lines)


def table_header_name(line: str) -> str | None:
    """The table a `[name]` header line opens, or None when the line is not a header."""
    content = line.split("#", 1)[0].strip()
    if not content.startswith("["):
        return None
    return content.strip("[]").strip()


def line_ending_of(line: str) -> str:
    """The new line `line` ends with, or nothing for a last line that has none."""
    if line.endswith("\r\n"):
        return "\r\n"
    if line.endswith("\n"):
        return "\n"
    return ""


def only_the_port_added(existing_table: dict[str, object], new_text: str, port: int) -> bool:
    """True when `new_text` reads as exactly `existing_table` with `[server] port` added, and nothing else changed."""
    try:
        new_table = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError:
        return False
    new_server_table = new_table.get(SETTINGS_TABLE)
    if not isinstance(new_server_table, dict) or new_server_table.get("port") != str(port):
        return False
    without_port = copy.deepcopy(new_table)
    del without_port[SETTINGS_TABLE]["port"]
    if not without_port[SETTINGS_TABLE] and SETTINGS_TABLE not in existing_table:
        del without_port[SETTINGS_TABLE]
    return without_port == existing_table


def find_identifier(runner: Runner, port: int, own_device_id_file: Path) -> str | Failure:
    """The identifier of this account's ActivityWatch on `port`, starting it first if nothing answers there.

    Returns it in lowercase, or a warning with a next step: ActivityWatch
    could not be opened, did not answer in time, answered as something
    else, or is another account's (its identifier is not the one in
    `own_device_id_file`, this account's own).
    """
    asked = ask_opening_if_needed(runner, port)
    if asked.open_problem is not None:
        return not_opened_warning(asked.open_problem, port)
    if asked.nothing_answered_after_waiting:
        return not_answering_warning(port)
    answer = asked.answer
    assert answer is not None
    if answer.outcome in [CommandOutcome.NOT_FOUND, CommandOutcome.COULD_NOT_START]:
        return curl_unavailable_failure()
    reported_device_id = None
    if answer.succeeded:
        reported_device_id = device_id_in(answer)
    if reported_device_id is None:
        return answer_unfamiliar_warning(port)
    if read_own_device_id(own_device_id_file) != reported_device_id:
        return another_accounts_warning(port)
    return reported_device_id


def port_in_own_settings() -> int:
    """The port this account's own ActivityWatch server listens on, read from its settings file and never changed.

    For mixed account mode, where goodall uses the person's ActivityWatch
    as it is. That is the `port` under `[server]` in its server's settings
    file when one is set, and otherwise ActivityWatch's default: a file
    that is missing, that goodall cannot read, or that sets no port leaves
    the server on its default. If the guess is wrong nothing answers there,
    or what answers is not this account's, and `find_identifier_as_it_is`
    says so.
    """
    try:
        settings_table = tomllib.loads(server_settings_file().read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return ACTIVITYWATCH_DEFAULT_PORT
    server_table = settings_table.get(SETTINGS_TABLE)
    if not isinstance(server_table, dict) or "port" not in server_table:
        return ACTIVITYWATCH_DEFAULT_PORT
    try:
        # aw-server reads the port with int(), so "5610" and 5610 are the same port.
        return int(server_table["port"])
    except (TypeError, ValueError):
        return ACTIVITYWATCH_DEFAULT_PORT


def find_identifier_as_it_is(runner: Runner, port: int, own_device_id_file: Path) -> str | Failure:
    """The identifier of this account's ActivityWatch on `port`, asked once and starting nothing.

    For mixed account mode. Returns it in lowercase, or a failure with a
    next step: nothing answered (the person opens ActivityWatch
    themselves), something else answered, or the ActivityWatch that
    answered is another account's (its identifier is not the one in
    `own_device_id_file`, this account's own).
    """
    answer = runner.run(local_get(port, INFO_PATH))
    if answer.outcome in [CommandOutcome.NOT_FOUND, CommandOutcome.COULD_NOT_START]:
        return curl_unavailable_failure()
    if not answer.succeeded:
        return not_running_in_mixed_account_failure(port)
    reported_device_id = device_id_in(answer)
    if reported_device_id is None:
        return answer_unfamiliar_in_mixed_account_failure(port)
    if read_own_device_id(own_device_id_file) != reported_device_id:
        return another_accounts_in_mixed_account_failure(port)
    return reported_device_id


def read_own_device_id(own_device_id_file: Path) -> str | None:
    """The identifier in this account's own ActivityWatch folder, in lowercase, or None when there is none."""
    try:
        return own_device_id_file.read_text(encoding="utf-8").strip().lower()
    except (OSError, UnicodeDecodeError):
        return None


# Warnings. Onboarding still succeeds after each; each says what to do next,
# and none shows the identifier.


def settings_left_alone_warning(setting: PortSetting, port: int) -> Failure:
    """The warning for a settings file goodall will not change: it sets another port, or cannot be read."""
    if setting.state == PortSettingState.OTHER_PORT:
        what_happened = (
            f"ActivityWatch's settings file {setting.path} already sets port {setting.port_set}, not {port}, so "
            "goodall changed neither of ActivityWatch's settings files and recorded neither its port nor its "
            "identifier."
        )
        choices = f'change the port line under [server] in that file to port = "{port}"'
        if setting.port_set != str(ACTIVITYWATCH_DEFAULT_PORT):
            # ActivityWatch's default port is never this account's own, so it is not offered.
            choices = f"set [activitywatch] port = {setting.port_set} in the answers file if that port is this "
            choices += f'account\'s own, or change the port line under [server] in that file to port = "{port}"'
    else:
        what_happened = (
            f"Goodall could not read ActivityWatch's settings file {setting.path}, or could not add a port to it "
            "on one line, so it changed neither of ActivityWatch's settings files and recorded neither its port "
            "nor its identifier."
        )
        choices = (
            f'correct that file so it sets port = "{port}" under [server], or move it away so ActivityWatch '
            "writes its default again"
        )
    return Failure(
        kind="activitywatch_settings_left_alone",
        what_happened=what_happened,
        why=(
            "Those files are ActivityWatch's, so goodall adds a port only where none is set. ActivityWatch's "
            "server and its watchers must use the same port, so goodall changes both files or neither, and this "
            "account's ActivityWatch needs a port no other account uses (ADR 0016)."
        ),
        what_to_do_next=(
            f"Either {choices}. Then quit ActivityWatch from its menu-bar icon if it is running, and run goodall "
            "onboard again with the same answers file. Until then goodall doctor reports the port and identifier "
            "missing."
        ),
    )


def not_opened_warning(problem: str, port: int) -> Failure:
    """The warning for an ActivityWatch that macOS could not open, most often because it is not installed."""
    return Failure(
        kind="activitywatch_setup_not_opened",
        what_happened=(
            f"Nothing answered on port {port}, and goodall could not open ActivityWatch: {problem}. Its port and "
            "identifier are not recorded in local settings yet."
        ),
        why=(
            "Goodall records the identifier this account's ActivityWatch reports, so it can tell it from another "
            "account's (ADR 0016), and ActivityWatch has to be running to report it. Its own settings already "
            f"name port {port}, so it starts there once it can be opened."
        ),
        what_to_do_next=(
            "Check that ActivityWatch is in the Applications folder and opens from there. If it is missing, ask "
            "whoever set up this Mac to install it (docs/setup/setup-by-hand.md). Then run goodall onboard again with "
            "the same answers file, which opens it and records them. In an eval account the administrator install "
            "set up, signing in again does the same: each sign-in tries until it is done."
        ),
    )


def not_answering_warning(port: int) -> Failure:
    """The warning for an ActivityWatch goodall started, or found running, and whose server still did not answer."""
    return Failure(
        kind="activitywatch_setup_not_answering",
        what_happened=(
            f"Goodall started ActivityWatch, or found it already running, but it did not answer on port {port} "
            f"within {WAIT_SECONDS} seconds. Its port and identifier are not recorded in local settings yet."
        ),
        why=(
            "ActivityWatch may still be starting. Or it was already running in this account before goodall set "
            "its port, and is still on its old one: it reads its port only when it starts."
        ),
        what_to_do_next=(
            "If ActivityWatch's icon is in the menu bar, quit it from its menu-bar icon and open it again from "
            "Applications. Then run goodall onboard again with the same answers file, which records its port and "
            "identifier. In an eval account the administrator install set up, signing in again does the same: each "
            "sign-in tries until it is done."
        ),
    )


def answer_unfamiliar_warning(port: int) -> Failure:
    """The warning for something on the port that did not answer as ActivityWatch does."""
    return Failure(
        kind="activitywatch_setup_answer_unfamiliar",
        what_happened=(
            f"Something answered on port {port}, but not as ActivityWatch answers {INFO_PATH}, so goodall recorded "
            "neither its port nor its identifier."
        ),
        why="Another program may be using the port. Goodall will not record an answer it cannot read.",
        what_to_do_next=(
            "Choose another port that is not 5600 for [activitywatch] port in the answers file, write it in place "
            f"of {port} on the port line under [server] in {server_settings_file()} and {client_settings_file()}, "
            "then quit ActivityWatch if it is running and run goodall onboard again with that answers file."
        ),
    )


def another_accounts_warning(port: int) -> Failure:
    """The warning for an answer on the port from an ActivityWatch that is not this account's."""
    return Failure(
        kind="activitywatch_setup_not_this_accounts",
        what_happened=(
            f"The ActivityWatch answering on port {port} is not this account's: the identifier it reports is not "
            "the one in this account's ActivityWatch folder. It is most likely another macOS user account's. "
            "Goodall recorded neither its port nor its identifier."
        ),
        why=(
            "Ports are shared by every account on the Mac, and ActivityWatch joins any copy of itself already "
            "answering on its port. Recording that identifier would mix another account's activity into this "
            "eval (ADR 0016)."
        ),
        what_to_do_next=(
            "Choose a port no other account uses, and not 5600, for [activitywatch] port in the answers file. "
            f"Write it in place of {port} on the port line under [server] in {server_settings_file()} and "
            f"{client_settings_file()}, quit ActivityWatch in this account if it is running, and run goodall "
            "onboard again with that answers file."
        ),
    )


def not_running_in_mixed_account_failure(port: int) -> Failure:
    """The failure for a mixed account whose own ActivityWatch does not answer when it is to be included."""
    return Failure(
        kind="activitywatch_not_running",
        what_happened=(
            f"Nothing answered as ActivityWatch on port {port}, the port this account's ActivityWatch uses. Nothing "
            "was changed."
        ),
        why=(
            "In an account you also use for other things, goodall uses your own ActivityWatch as it is and never "
            "starts it. It has to be running for goodall to learn which ActivityWatch is this account's, and to "
            "copy what it recorded during your earlier work blocks."
        ),
        what_to_do_next=(
            "Open ActivityWatch from the Applications folder (install it first if it is not there: "
            f"{ACTIVITYWATCH_DOWNLOADS_ADDRESS}), wait until its icon is in the menu bar, then run goodall "
            "activitywatch add again."
        ),
        commands_to_try=("goodall activitywatch add",),
    )


def answer_unfamiliar_in_mixed_account_failure(port: int) -> Failure:
    """The failure for something on the port of a mixed account's ActivityWatch that did not answer as it does."""
    return Failure(
        kind="activitywatch_setup_answer_unfamiliar",
        what_happened=(
            f"Something answered on port {port}, but not as ActivityWatch answers {INFO_PATH}. Nothing was changed."
        ),
        why="Another program may be using the port. Goodall will not record an answer it cannot read.",
        what_to_do_next=(
            f"Check which port your ActivityWatch uses: the port line under [server] in {server_settings_file()}, "
            "or 5600 when that line starts with #. Quit whatever else uses that port, open ActivityWatch, then run "
            "goodall activitywatch add again."
        ),
        commands_to_try=("goodall activitywatch add",),
    )


def another_accounts_in_mixed_account_failure(port: int) -> Failure:
    """The failure for an answer on the port from an ActivityWatch that is not this mixed account's own."""
    return Failure(
        kind="activitywatch_setup_not_this_accounts",
        what_happened=(
            f"The ActivityWatch answering on port {port} is not this account's: the identifier it reports is not "
            "the one in this account's ActivityWatch folder. It is most likely another macOS user account's. "
            "Nothing was changed."
        ),
        why=(
            "Ports are shared by every account on the Mac, and ActivityWatch joins any copy of itself already "
            "answering on its port. Including that one would copy another account's activity into this eval "
            "(ADR 0016)."
        ),
        what_to_do_next=(
            "Quit ActivityWatch in the other account (or sign that account out), open ActivityWatch in this one, "
            "then run goodall activitywatch add again."
        ),
        commands_to_try=("goodall activitywatch add",),
    )


def identifier_differs_warning(settings_file: Path) -> Failure:
    """The warning for this account's ActivityWatch reporting another identifier than the one already given."""
    return Failure(
        kind="activitywatch_setup_identifier_differs",
        what_happened=(
            "This account's ActivityWatch reports an identifier other than the one local settings or the answers "
            "file already give, so goodall recorded neither its port nor its identifier."
        ),
        why=(
            "The identifier changes when ActivityWatch is switched between its Python and Rust servers or its "
            "data folder is deleted. Goodall does not replace an identifier it was given without being told to."
        ),
        what_to_do_next=(
            "If you did either, remove device_id from [activitywatch] in the answers file and "
            f"activitywatch_device_id from {settings_file}, then run goodall onboard again with that answers file: "
            "it records the identifier ActivityWatch reports."
        ),
    )
