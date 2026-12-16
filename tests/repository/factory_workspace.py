"""What the tests of the factory share: stand-ins on PATH and the files they keep.

The factory (`tools/factory.py`, ADR 0035) runs four other programs: `bd`,
`claude`, `tmux` and `gh`. No test may reach the real Beads database, start
a real agent, or touch GitHub, so a workspace puts a stand-in for each on
PATH (`fake_bd.py`, `fake_claude.py` and, where a test asks for them, the
others) and points each at a file inside the test's own temporary folder.

`git` is real. The runner makes a worktree for each agent session, so its
tests work in a small repository of their own, with a second one beside it
standing in for GitHub as `origin`.

Each test runs the factory as a separate process, the way the owner does.
A test that needs one of the owner's settings (`tools/factory/factory_settings.py`)
to hold another value says so in `setting_changes`: the process then sets
it before the factory starts, and the file itself is never changed.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import threading
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
FACTORY_COMMAND = REPOSITORY_ROOT / "tools" / "factory" / "main.py"
sys.path.insert(0, str(REPOSITORY_ROOT / "tools"))  # the factory modules import `seat`, which lives there
STAND_INS_DIRECTORY = Path(__file__).resolve().parent
SYSTEM_PYTHON = Path("/usr/bin/python3")

SECONDS_TO_WAIT_FOR_BACKGROUND_READS = 30


def wait_for_the_servers_background_reads() -> None:
    """Join the threads a closed history server leaves reading Beads (goodall-fyth).

    `server_close` stops the change watcher but not a read it has already started, which runs a
    string of `bd` calls and is a daemon so Ctrl-C need not wait for it. A test that lets it run on
    gives its later calls to the next test's environment: the stand-in `bd` is gone by then, so
    they start whatever `bd` is on PATH. Call this after `server_close`, before the test's
    environment is restored.
    """
    # The watcher first: while it lives it can start one more read.
    for suffix in ("(run)", "(read_once)"):
        for thread in threading.enumerate():
            if thread.name.endswith(suffix):
                thread.join(timeout=SECONDS_TO_WAIT_FOR_BACKGROUND_READS)


# Run as `python -c SETTING_CHANGES_PROGRAM <settings as JSON> <factory.py> <arguments>`: set each setting in
# `factory_settings`, which the other modules read when they need a value, then run the factory as its
# own `__main__`, with the arguments it would have had.
SETTING_CHANGES_PROGRAM = """
import json
import runpy
import sys
factory_command = sys.argv[2]
sys.path.insert(0, factory_command.rsplit("/", 1)[0])
import factory_settings
for name, value in json.loads(sys.argv[1]).items():
    setattr(factory_settings, name, value)
sys.argv = sys.argv[2:]
runpy.run_path(factory_command, run_name="__main__")
"""

LOG_ISSUE_ID = "goodall-factory"


class FactoryWorkspace:
    """Stand-ins for `bd` and `claude` on PATH, and the files they keep."""

    def __init__(self, base_directory: Path) -> None:
        self.base_directory = base_directory
        self.fake_bin = base_directory / "fake-bin"
        self.fake_bin.mkdir()
        self.install_stand_in("bd", "fake_bd.py")
        self.install_stand_in("claude", "fake_claude.py")
        # Always: a pass looks at GitHub and may notify the owner, and a test reaches neither for real.
        self.install_stand_in("gh", "fake_gh.py")
        self.install_stand_in("osascript", "fake_osascript.py")
        self.notifications_file = base_directory / "osascript-calls.jsonl"
        self.state_file = base_directory / "bd-state.json"
        self.state_file.write_text(json.dumps({"issues": {}, "comments": {}}))
        # What `bd where` points the factory's views at: a Dolt journal whose size changes on every write.
        journal_folder = base_directory / "beads" / "embeddeddolt" / "fake" / ".dolt" / "noms"
        journal_folder.mkdir(parents=True)
        (journal_folder / "journal").symlink_to(self.state_file)
        self.answers_file = base_directory / "claude-answers.json"
        self.answers_file.write_text("{}")
        self.calls_file = base_directory / "claude-calls.jsonl"
        self.tmux_state_file = base_directory / "tmux-state.json"
        self.gh_state_file = base_directory / "gh-state.json"
        self.gh_state_file.write_text(json.dumps({"pull_requests": {}, "comments": {}}))
        self.extra_environment: dict[str, str] = {}
        # The shadow period's tests were written with the seats' peer reviews on. The owner paused them
        # (PEER_REVIEWS_PAUSED), so these tests turn them back on, and a test of the pause sets it to True.
        self.setting_changes: dict[str, object] = {"PEER_REVIEWS_PAUSED": False}
        # Where the factory is run from. The runner's tests change it to a repository of their own.
        self.working_directory = base_directory

    def install_stand_in(self, command_name: str, stand_in_file: str) -> None:
        installed = self.fake_bin / command_name
        shutil.copy(STAND_INS_DIRECTORY / stand_in_file, installed)
        installed.chmod(installed.stat().st_mode | stat.S_IXUSR)

    def environment(self) -> dict[str, str]:
        environment = dict(os.environ)
        environment["PATH"] = str(self.fake_bin) + os.pathsep + environment["PATH"]
        environment["FAKE_BD_STATE"] = str(self.state_file)
        environment["FAKE_CLAUDE_ANSWERS"] = str(self.answers_file)
        environment["FAKE_CLAUDE_CALLS"] = str(self.calls_file)
        environment["FAKE_TMUX_STATE"] = str(self.tmux_state_file)
        environment["FAKE_GH_STATE"] = str(self.gh_state_file)
        environment["FAKE_OSASCRIPT_CALLS"] = str(self.notifications_file)
        # A test must behave the same whether or not it is run from inside a seat's own agent session.
        environment.pop("GOODALL_SEAT", None)
        environment.update(self.extra_environment)
        return environment

    def factory(self, *arguments: str, python: Path = Path(sys.executable)) -> subprocess.CompletedProcess[str]:
        command = [str(python), str(FACTORY_COMMAND), *arguments]
        if self.setting_changes:
            command = [str(python), "-c", SETTING_CHANGES_PROGRAM, json.dumps(self.setting_changes), *command[1:]]
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            cwd=self.working_directory,
            env=self.environment(),
            timeout=120,
            check=False,
        )

    # --- Beads ---------------------------------------------------------------

    def state(self) -> dict[str, dict[str, object]]:
        state: dict[str, dict[str, object]] = json.loads(self.state_file.read_text())
        return state

    def add_issue(self, issue_id: str, **fields: object) -> None:
        """Add an open task, with any field of a Beads issue given by name."""
        issue: dict[str, object] = {
            "id": issue_id,
            "title": f"The title of {issue_id}",
            "description": f"The description of {issue_id}.",
            "status": "open",
            "priority": 2,
            "issue_type": "task",
            "created_at": "2026-12-01T09:00:00Z",
        }
        issue.update(fields)
        state = self.state()
        state["issues"][issue_id] = issue
        self.state_file.write_text(json.dumps(state))

    def issue(self, issue_id: str) -> dict[str, object]:
        issue = self.state()["issues"][issue_id]
        assert isinstance(issue, dict)
        return issue

    def labels(self, issue_id: str) -> list[str]:
        labels = self.issue(issue_id).get("labels") or []
        assert isinstance(labels, list)
        return labels

    def metadata(self, issue_id: str) -> dict[str, str]:
        metadata = self.issue(issue_id).get("metadata") or {}
        assert isinstance(metadata, dict)
        return metadata

    def comment_texts(self, issue_id: str) -> list[str]:
        comments = self.state()["comments"].get(issue_id, [])
        assert isinstance(comments, list)
        return [comment["text"] for comment in comments]

    def log_entries(self) -> list[dict[str, object]]:
        """Every entry in the calibration log, oldest first, as the factory wrote it."""
        entries: list[dict[str, object]] = []
        for text in self.comment_texts(LOG_ISSUE_ID):
            first_line = text.splitlines()[0]
            assert first_line.startswith("[factory] ")
            entries.append(json.loads(first_line[len("[factory] ") :]))
        return entries

    def add_log_entry(self, **entry: object) -> None:
        """Put an entry in the calibration log, the way the factory writes one."""
        state = self.state()
        if LOG_ISSUE_ID not in state["issues"]:
            state["issues"][LOG_ISSUE_ID] = {"id": LOG_ISSUE_ID, "title": "The log", "status": "deferred"}
        comments = state["comments"].setdefault(LOG_ISSUE_ID, [])
        assert isinstance(comments, list)
        versioned_entry: dict[str, object] = {"version": 1}
        versioned_entry.update(entry)
        comments.append({"text": "[factory] " + json.dumps(versioned_entry) + "\nA sentence for a person.\n"})
        self.state_file.write_text(json.dumps(state))

    def pushes(self) -> int:
        return len(self.state().get("pushes", {}))

    def bd_calls(self) -> list[list[str]]:
        """Every call made to the stand-in `bd`, as its arguments, oldest first."""
        calls_file = self.base_directory / "bd-calls.jsonl"
        if not calls_file.exists():
            return []
        return [json.loads(line) for line in calls_file.read_text().splitlines()]

    def forget_bd_calls(self) -> None:
        (self.base_directory / "bd-calls.jsonl").unlink(missing_ok=True)

    def make_bd_fail(self) -> None:
        (self.base_directory / "bd-fails").write_text("")

    def make_next_bd_update_fail(self) -> None:
        """Make the next `bd update` fail, as one does when another process holds the database lock."""
        (self.base_directory / "bd-update-fails-once").write_text("")

    def make_bd_slow(self, seconds: float) -> None:
        """Make every `bd` call wait this long, as it does while another process holds the database lock."""
        (self.base_directory / "bd-slow").write_text(str(seconds))

    def make_push_fail(self) -> None:
        (self.base_directory / "bd-push-fails").write_text("")

    # --- The agent -----------------------------------------------------------

    def answer(self, piece_of_text: str, answer: object) -> None:
        """Prepare what the agent says to a question that holds this text.

        An answer that is not text is given as JSON, which is what the
        factory asks an agent for.
        """
        answers = json.loads(self.answers_file.read_text())
        answers[piece_of_text] = answer if isinstance(answer, str) else json.dumps(answer)
        self.answers_file.write_text(json.dumps(answers))

    def agent_calls(self) -> list[dict[str, object]]:
        if not self.calls_file.exists():
            return []
        calls: list[dict[str, object]] = []
        for line in self.calls_file.read_text().splitlines():
            calls.append(json.loads(line))
        return calls

    # --- Seats ---------------------------------------------------------------

    def seat_issue(self, seat_key: str) -> dict[str, object]:
        """The Beads issue that holds a seat's state, made the way `tools/seat.py` makes it."""
        issue_id = f"goodall-seat-{seat_key}"
        if issue_id not in self.state()["issues"]:
            self.add_issue(
                issue_id, title=f"The {seat_key} seat (not yet named)", status="deferred", issue_type="chore"
            )
        return self.issue(issue_id)

    def set_metadata(self, issue_id: str, **values: str) -> None:
        state = self.state()
        issue = state["issues"][issue_id]
        assert isinstance(issue, dict)
        metadata = issue.setdefault("metadata", {})
        metadata.update(values)
        self.state_file.write_text(json.dumps(state))

    def update_issue(self, issue_id: str, **fields: object) -> None:
        state = self.state()
        issue = state["issues"][issue_id]
        assert isinstance(issue, dict)
        issue.update(fields)
        self.state_file.write_text(json.dumps(state))

    def hold_seat(self, seat_key: str, session: str) -> None:
        """Mark a seat as held, the way waking it does."""
        self.seat_issue(seat_key)
        self.set_metadata(
            f"goodall-seat-{seat_key}",
            held_session=session,
            held_since="2026-12-04T09:00:00Z",
            held_worktree="/somewhere",
        )

    def free_seat(self, seat_key: str) -> None:
        state = self.state()
        issue = state["issues"][f"goodall-seat-{seat_key}"]
        assert isinstance(issue, dict)
        metadata = issue.get("metadata") or {}
        for key in ["held_session", "held_since", "held_worktree"]:
            metadata.pop(key, None)
        self.state_file.write_text(json.dumps(state))

    def add_seat_comment(self, seat_key: str, text: str) -> None:
        """Add a comment to a seat's record: a handoff note, or one of the seat command's markers."""
        self.seat_issue(seat_key)
        state = self.state()
        comments = state["comments"].setdefault(f"goodall-seat-{seat_key}", [])
        assert isinstance(comments, list)
        comments.append({"text": text, "created_at": f"2026-12-04T10:00:{len(comments):02d}Z"})
        self.state_file.write_text(json.dumps(state))

    # --- tmux and git --------------------------------------------------------

    def install_tmux(self) -> None:
        self.install_stand_in("tmux", "fake_tmux.py")

    def tmux_sessions(self) -> dict[str, dict[str, str]]:
        if not self.tmux_state_file.exists():
            return {}
        sessions: dict[str, dict[str, str]] = json.loads(self.tmux_state_file.read_text())["sessions"]
        return sessions

    def end_tmux_session(self, name: str) -> None:
        """What happens when the agent in a tmux session finishes: the session is gone."""
        state = json.loads(self.tmux_state_file.read_text())
        del state["sessions"][name]
        self.tmux_state_file.write_text(json.dumps(state))

    def git(self, *arguments: str, folder: Path | None = None) -> str:
        completed = subprocess.run(
            ["git", *arguments],
            capture_output=True,
            text=True,
            cwd=folder or self.working_directory,
            check=True,
        )
        return completed.stdout.strip()

    def make_repository(self) -> Path:
        """Make a repository with one commit on `main` and an `origin` to fetch it from."""
        origin = self.base_directory / "origin.git"
        repository = self.base_directory / "repository"
        self.git("init", "--bare", "--initial-branch", "main", str(origin), folder=self.base_directory)
        self.git("init", "--initial-branch", "main", str(repository), folder=self.base_directory)
        self.working_directory = repository
        self.git("config", "user.name", "A Test")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "commit.gpgsign", "false")
        (repository / "README.md").write_text("A repository for a test.\n")
        self.git("add", "README.md")
        self.git("commit", "--no-verify", "-m", "The first commit")
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "origin", "main")
        return repository

    def start_a_run(self, started_at: str) -> None:
        """Leave the file that says a run is going, the way `start` does."""
        folder = self.working_directory / ".git" / "goodall-factory"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "run.json").write_text(json.dumps({"started_at": started_at}))

    # --- GitHub --------------------------------------------------------------

    def install_gh(self) -> None:
        self.install_stand_in("gh", "fake_gh.py")

    def add_pull_request(self, number: int, files: list[str], **fields: object) -> None:
        """Add an open pull request that changes these files, or replace the one with this number."""
        pull_request: dict[str, object] = {
            "number": number,
            "url": f"https://github.com/example/goodall/pull/{number}",
            "title": f"The title of pull request {number}",
            "isDraft": False,
            "state": "OPEN",
            "files": [{"path": path, "additions": 1, "deletions": 0} for path in files],
        }
        pull_request.update(fields)
        state = json.loads(self.gh_state_file.read_text())
        state["pull_requests"][str(number)] = pull_request
        self.gh_state_file.write_text(json.dumps(state))

    def add_github_issue(self, number: int, impact: str, author: str = "stranger", **fields: object) -> None:
        """Add an open GitHub issue as the issue form's page makes it: a body with a heading for each answer."""
        github_issue: dict[str, object] = {
            "number": number,
            "url": f"https://github.com/example/goodall/issues/{number}",
            "title": f"A title written by a stranger, number {number}",
            "author": {"login": author},
            "body": (
                "### What were you trying to do, and what happened?\n\nI ran goodall start.\n\n"
                "### What would you have liked instead?\n\nIt to work.\n\n"
                f"### How much did it get in your way?\n\n{impact}\n\n"
                "### Which agent apps were you using?\n\n- [x] Claude Code\n"
            ),
        }
        github_issue.update(fields)
        state = json.loads(self.gh_state_file.read_text())
        state.setdefault("issues", {})[str(number)] = github_issue
        self.gh_state_file.write_text(json.dumps(state))

    def put_issue_form_in_repository(self) -> None:
        """Copy the real issue form into the test repository, where the factory reads its answers from."""
        form = Path(__file__).resolve().parents[2] / ".github" / "ISSUE_TEMPLATE" / "issue.yml"
        folder = self.working_directory / ".github" / "ISSUE_TEMPLATE"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "issue.yml").write_text(form.read_text())

    def notifications(self) -> list[list[str]]:
        """The arguments of each call to `osascript`, oldest first."""
        if not self.notifications_file.exists():
            return []
        calls: list[list[str]] = []
        for line in self.notifications_file.read_text().splitlines():
            calls.append(json.loads(line))
        return calls

    def add_pull_request_comment(self, number: int, body: str, created_at: str, login: str = "owner") -> None:
        """Add a comment to a pull request as `gh pr view --json comments` shows it.

        Every comment has the owner's login, because the seats post with the owner's account.
        """
        state = json.loads(self.gh_state_file.read_text())
        pull_request = state["pull_requests"][str(number)]
        comments = pull_request.setdefault("comments", [])
        comments.append(
            {
                "author": {"login": login},
                "body": body,
                "createdAt": created_at,
                "url": f"https://github.com/example/goodall/pull/{number}#issuecomment-{len(comments) + 1}",
            }
        )
        self.gh_state_file.write_text(json.dumps(state))

    def add_review_comment(
        self,
        number: int,
        body: str,
        created_at: str,
        path: str = "src/goodall/capture/hook.py",
        line: int = 3,
        in_reply_to: int | None = None,
        login: str = "owner",
    ) -> int:
        """Add an inline review comment, as `gh api .../pulls/<number>/comments` shows it. Returns its id.

        `in_reply_to` is the id of the comment that starts the thread, as GitHub gives it on a reply.
        """
        state = json.loads(self.gh_state_file.read_text())
        pull_request = state["pull_requests"][str(number)]
        comments = pull_request.setdefault("review_comments", [])
        comment_id = 4000 + len(comments) + 1
        comments.append(
            {
                "id": comment_id,
                "in_reply_to_id": in_reply_to,
                "user": {"login": login},
                "body": body,
                "created_at": created_at,
                "html_url": f"https://github.com/example/goodall/pull/{number}#discussion_r{comment_id}",
                "path": path,
                "line": line,
            }
        )
        self.gh_state_file.write_text(json.dumps(state))
        return comment_id

    def add_review(self, number: int, body: str, submitted_at: str, login: str = "owner") -> None:
        """Add a submitted review, as `gh api .../pulls/<number>/reviews` shows it."""
        state = json.loads(self.gh_state_file.read_text())
        pull_request = state["pull_requests"][str(number)]
        reviews = pull_request.setdefault("reviews", [])
        review_id = 6000 + len(reviews) + 1
        reviews.append(
            {
                "id": review_id,
                "user": {"login": login},
                "body": body,
                "state": "COMMENTED",
                "submitted_at": submitted_at,
                "html_url": f"https://github.com/example/goodall/pull/{number}#pullrequestreview-{review_id}",
            }
        )
        self.gh_state_file.write_text(json.dumps(state))

    def gh_calls(self) -> list[list[str]]:
        """Every call made to the fake `gh`, oldest first."""
        calls_file = self.base_directory / "gh-calls.jsonl"
        if not calls_file.exists():
            return []
        return [json.loads(line) for line in calls_file.read_text().splitlines()]

    def make_gh_api_fail(self) -> None:
        (self.base_directory / "gh-api-fails").write_text("")

    def pull_request(self, number: int) -> dict[str, object]:
        pull_request: dict[str, object] = json.loads(self.gh_state_file.read_text())["pull_requests"][str(number)]
        return pull_request

    def pull_request_comments(self, number: int) -> list[str]:
        comments: list[str] = json.loads(self.gh_state_file.read_text())["comments"].get(str(number), [])
        return comments
