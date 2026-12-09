"""Tests for turning the factory on and off from its history page (goodall-gt7).

The page's button runs the same code as `factory.py start` and
`factory.py stop`, so these tests drive the server the way the owner's
browser does: a post to /, with the server's own Origin. The server runs in
this test process, so the workspace's stand-ins (`bd`, `tmux`) are put on
this process's PATH, and the process works inside the workspace's own small
repository. Nothing here reaches the real tmux, Beads or factory.
"""

from __future__ import annotations

import http.client
import json
import sys
import threading
import urllib.parse
from collections.abc import Iterator
from pathlib import Path

import pytest
from factory_workspace import FACTORY_COMMAND, FactoryWorkspace, wait_for_the_servers_background_reads

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_changes  # noqa: E402
import factory_history  # noqa: E402


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FactoryWorkspace:
    """A workspace whose stand-ins this test process uses too, for the server it runs."""
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()
    for name, value in workspace.environment().items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(workspace.working_directory)
    return workspace


@pytest.fixture
def server(workspace: FactoryWorkspace) -> Iterator[object]:
    running = factory_history.make_factory_server(0)
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    yield running
    running.shutdown()
    running.server_close()
    wait_for_the_servers_background_reads()


def own_origin(server: object) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}"  # type: ignore[attr-defined]


def post(server: object, fields: dict[str, str], origin: str | None = "own") -> tuple[int, str]:
    port = server.server_address[1]  # type: ignore[attr-defined]
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if origin == "own":
        headers["Origin"] = own_origin(server)
    elif origin is not None:
        headers["Origin"] = origin
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    connection.request("POST", "/", body=urllib.parse.urlencode(fields), headers=headers)
    response = connection.getresponse()
    body = response.read().decode()
    connection.close()
    return response.status, body


def get(server: object) -> str:
    port = server.server_address[1]  # type: ignore[attr-defined]
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    connection.request("GET", "/")
    body = connection.getresponse().read().decode()
    connection.close()
    return body


# --- What the page says ------------------------------------------------------------


def test_the_page_says_the_factory_is_off_and_offers_start(workspace: FactoryWorkspace, server: object) -> None:
    page = get(server)

    assert "The factory is off." in page
    assert 'name="action" value="start"' in page
    assert 'value="stop"' not in page


def test_the_page_says_since_when_the_factory_is_on_and_offers_stop(
    workspace: FactoryWorkspace, server: object
) -> None:
    workspace.factory("start")

    page = get(server)

    run_file = workspace.working_directory / ".git" / "goodall-factory" / "run.json"
    started_at = json.loads(run_file.read_text())["started_at"]
    assert f"The factory is on. This run started at {started_at}." in page
    assert 'name="action" value="stop"' in page
    assert 'value="start"' not in page


def test_the_stop_button_says_what_stopping_means(workspace: FactoryWorkspace, server: object) -> None:
    workspace.factory("start")

    page = get(server)

    assert "No new agent session starts" in page
    assert "finishes the issue it has in hand" in page


def test_the_page_says_when_a_stop_has_been_asked_for_and_the_loop_is_still_ending(
    workspace: FactoryWorkspace, server: object
) -> None:
    workspace.factory("start")
    workspace.factory("stop")

    page = get(server)

    assert "The factory is stopping" in page
    assert 'name="action"' not in page


def test_the_page_says_how_to_switch_from_the_terminal_too() -> None:
    """Every other action is a typed command; start and stop are typed commands as well."""
    words = factory_history.switch_in_html(running=False, started_at="", stopping=False, notice=None)

    assert "python3 tools/factory.py start" in words


# --- The button -----------------------------------------------------------------


def test_start_from_the_page_begins_a_run_and_shows_what_start_prints(
    workspace: FactoryWorkspace, server: object
) -> None:
    status, page = post(server, {"action": "start"})

    assert status == 200
    loop = workspace.tmux_sessions()["goodall-factory"]
    assert loop["shell_command"].endswith(" run")
    assert "factory.py" in loop["shell_command"]
    assert "The factory is on. This run started at" in page
    assert "turn it off with" in page
    assert 'name="action" value="stop"' in page


def test_stop_from_the_page_ends_the_run_and_shows_what_stop_prints(
    workspace: FactoryWorkspace, server: object
) -> None:
    workspace.factory("start")

    status, page = post(server, {"action": "stop"})

    assert status == 200
    assert (workspace.working_directory / ".git" / "goodall-factory" / "stop-requested").exists()
    assert "no new agent session will start" in page


def test_a_refused_start_shows_why_and_what_to_do_next(
    workspace: FactoryWorkspace, server: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    (workspace.fake_bin / "tmux").unlink()
    # Only the stand-ins are on PATH, so a tmux that happens to be installed (CI's Linux runner has one in
    # /usr/bin) is not found.
    monkeypatch.setenv("PATH", str(workspace.fake_bin))

    status, page = post(server, {"action": "start"})

    assert status == 200
    assert "brew install tmux" in page
    assert 'class="notice refused"' in page
    assert "The factory is off." in page


def test_a_start_while_running_is_refused_as_the_command_refuses_it(
    workspace: FactoryWorkspace, server: object
) -> None:
    workspace.factory("start")

    _status, page = post(server, {"action": "start"})

    assert "already running" in page
    assert 'class="notice refused"' in page


def test_an_action_the_page_does_not_offer_is_refused(workspace: FactoryWorkspace, server: object) -> None:
    _status, page = post(server, {"action": "explode"})

    assert 'class="notice refused"' in page
    assert workspace.tmux_sessions() == {}


def test_a_start_from_another_page_is_refused_and_starts_nothing(workspace: FactoryWorkspace, server: object) -> None:
    status, _page = post(server, {"action": "start"}, origin="http://evil.example")
    missing_status, _page = post(server, {"action": "start"}, origin=None)

    assert status == 403
    assert missing_status == 403
    assert workspace.tmux_sessions() == {}


def test_a_start_when_beads_fails_shows_why_rather_than_dropping_the_page(
    workspace: FactoryWorkspace, server: object
) -> None:
    workspace.make_bd_fail()

    status, page = post(server, {"action": "start"})

    assert status == 200
    assert 'class="notice refused"' in page
    assert "The factory is" in page


def test_while_stopping_the_page_links_to_itself_rather_than_asking_for_a_reload(
    workspace: FactoryWorkspace, server: object
) -> None:
    """A reload after a post sends the post again, so the page offers a plain link instead."""
    workspace.factory("start")
    workspace.factory("stop")

    page = get(server)

    assert '<a href="/">' in page
    assert "Reload" not in page


def test_two_starts_at_once_start_one_run_and_keep_its_start_time(workspace: FactoryWorkspace, server: object) -> None:
    results: list[tuple[int, str]] = []

    def click() -> None:
        results.append(post(server, {"action": "start"}))

    clicks = [threading.Thread(target=click) for _ in range(2)]
    for each_click in clicks:
        each_click.start()
    for each_click in clicks:
        each_click.join()

    pages = [page for _status, page in results]
    assert sum("already running" in page for page in pages) == 1
    run_file = workspace.working_directory / ".git" / "goodall-factory" / "run.json"
    assert json.loads(run_file.read_text())["started_at"].endswith("Z")


def test_closing_the_server_stops_its_change_watcher(
    workspace: FactoryWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A watcher left running keeps starting `bd` in the next test's home folder (goodall-1z00)."""
    watchers: list[factory_changes.ChangeWatcher] = []
    original_start = factory_changes.ChangeWatcher.start

    def remember_and_start(self: factory_changes.ChangeWatcher) -> None:
        watchers.append(self)
        original_start(self)

    monkeypatch.setattr(factory_changes.ChangeWatcher, "start", remember_and_start)
    running = factory_history.make_factory_server(0)

    running.server_close()
    wait_for_the_servers_background_reads()

    assert len(watchers) == 1
    assert watchers[0].stopped.is_set()
