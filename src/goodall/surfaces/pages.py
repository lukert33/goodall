"""Goodall's own pages: one written with a one-time code, opened in the browser, and the file it saves waited for.

Goodall asks a person for answers only on a page it writes and opens in
their browser, with nothing listening behind it (ADR 0012, ADR 0030). There
are three such pages: the setup page (goodall.surfaces.setup_page, for `goodall
onboard` and `goodall settings`), the note form (goodall.surfaces.note_form, for
`goodall annotate --page`) and the mistake form (goodall.surfaces.mistake_form,
for `goodall mistake mark --page`). This module holds what they share, so each of
those modules only says what its page asks and what goodall does with the
file it saves:

- the one-time code written into the page, so goodall uses only a file the
  page it opened saved;
- the private folder the page is written into, removed when the command
  ends however it ends, Control-C included;
- the page itself, filled in from a template shipped inside goodall, with
  the look the pages share (page_style.css, page_masthead.html) and the
  page's own places;
- the wait on the Downloads folder, with the names a browser may give the
  saved file.

A fourth page, the work block page (goodall.surfaces.work_block_page, for
`goodall summary`), is read-only except for the marked mistakes on it, whose
edits it hands to goodall as saved files (goodall.surfaces.retrospective),
so it uses the template, the look, the JSON helper and the Downloads wait
from here. It is also the one page
that must outlast its command, so it is kept in the log directory and not
in `private_page_folder`.

A fifth page, the teardown steps page (goodall.surfaces.teardown_steps_page, for
`goodall teardown --account-steps`), asks the person to confirm or skip each step
of winding an eval down that is their own, and is built like the note form.

Decisions a reader would otherwise reverse-engineer:

- Where the page is written. In a new folder made by `tempfile.mkdtemp`,
  which on macOS is inside this account's own temporary folder and can be
  opened by this account only; the page itself is readable by this account
  only too, because it carries the one-time code and may carry secret
  references. A browser that already has the page open keeps it after the
  folder is removed.
- Where the saved file arrives, and how it is found. A page opened from a
  file can only hand the browser a download: there is nothing listening to
  send it to, and the File System Access API, which could write to a
  folder goodall chose, is missing from Safari and Firefox. Every browser
  saves downloads to the Downloads folder unless the person changed that or
  it asks each time, so goodall looks in `~/Downloads`, once a second, for
  a file whose name starts as the page named it, followed by anything a
  browser adds to tell a second download from the first (`(1)`, `-2`), and
  ending as `SavedFileNames` lists. Goodall cannot read where each browser
  saves.
- Which files are read. Each is read again only when its size or time
  changes, so a download that lands in pieces is read once it is whole, and
  a file already there when the page opened is never read unless it
  changes: it cannot be from a page that was not open yet.
- How long it waits. Up to WAIT_LIMIT_SECONDS, counted in looks at the
  folder rather than by the clock, so time a Mac spends asleep does not
  count against the person. It prints a reminder every REMINDER_SECONDS.
  Tests replace `pause`, so they never wait.
"""

import json
import re
import secrets
import shutil
import stat
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from goodall.core.runner import Command, Runner
from goodall.core.terminal import Terminal

# Readable and writable by this macOS user account only.
PRIVATE_FILE = 0o600

# How often goodall looks in the Downloads folder, how long it waits in all,
# and how often it reminds the person it is still waiting.
POLL_SECONDS = 1.0
WAIT_LIMIT_SECONDS = 60 * 60.0
REMINDER_SECONDS = 10 * 60.0

# The marked places every page template holds, filled in the same way for
# each page: the look the pages share, and the masthead with the binoculars.
STYLE_PLACE = "/*GOODALL_PAGE_STYLE*/"
MASTHEAD_PLACE = "<!--GOODALL_MASTHEAD-->"


def pause(seconds: float) -> None:
    """Wait between two looks at the Downloads folder. Tests replace it, so they never wait."""
    time.sleep(seconds)


def new_one_time_code() -> str:
    """A fresh code for one page: 16 hexadecimal characters, which no key format goodall knows matches."""
    return secrets.token_hex(8)


def downloads_folder() -> Path:
    """Where browsers save downloads unless the person has changed it."""
    return Path.home() / "Downloads"


def as_written_for_people(path: Path) -> str:
    """`path` with the home folder written as ~, as the pages and the terminal show paths."""
    home = Path.home()
    if path == home or home in path.parents:
        return "~/" + str(path.relative_to(home))
    return str(path)


def packaged_text(file_name: str) -> str:
    """One of the files shipped inside goodall in this module's directory, such as a page template."""
    return resources.files("goodall.surfaces").joinpath(file_name).read_text(encoding="utf-8")


def json_for_a_script_element(document: dict[str, object]) -> str:
    """`document` as JSON that cannot end the <script> element it is written into.

    Trap: a value holding "</script>" would end the element early and let the
    rest be read as page code. Writing every <, > and & as a \\u escape keeps
    the JSON the same to JSON.parse and leaves no tag in the page's text.
    """
    text = json.dumps(document, ensure_ascii=False, indent=1)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def filled_page(template_name: str, places: dict[str, str], masthead_tagline: bool = True) -> str:
    """The template `template_name` with the shared look and each of `places` filled in.

    Every place must be in the template exactly once: a template edited
    without its place would otherwise give a page that silently lacks its
    one-time code or its script. Each place is checked in the template as
    shipped, before anything is filled in, and all are filled in one pass,
    because a filled-in script or document could itself hold text that
    looks like another place.

    `masthead_tagline=False` leaves the masthead's tagline line out: a page
    for a person sharing their own incident (goodall-iw02) has no use for
    the line about observing apes, which comes from goodall's eval background.
    """
    template = packaged_text(template_name)
    masthead = packaged_text("page_masthead.html")
    if not masthead_tagline:
        masthead = re.sub(r'[ \t]*<div class="tagline"[^\n]*</div>\n', "", masthead)
    all_places = {STYLE_PLACE: packaged_text("page_style.css"), MASTHEAD_PLACE: masthead}
    all_places.update(places)
    for place in all_places:
        if template.count(place) != 1:
            raise ValueError(f"{template_name} must hold {place} exactly once")
    # One pass over the template, so text filled into one place is never
    # searched for another place. The setup page's history holds transcript
    # text (goodall.surfaces.history_share), and a transcript of work on
    # goodall itself holds these very marks.
    any_place = re.compile("|".join(re.escape(place) for place in all_places))
    return any_place.sub(lambda match: all_places[match.group(0)], template)


def write_private_page(folder: Path, file_name: str, page_text: str) -> Path:
    """Write `page_text` as `file_name` in `folder`, readable by this account only, and return its path."""
    page = folder / file_name
    # Made private before anything is written into it.
    page.touch(mode=PRIVATE_FILE)
    page.chmod(PRIVATE_FILE)
    page.write_text(page_text, encoding="utf-8")
    return page


@contextmanager
def private_page_folder(prefix: str) -> Iterator[Path]:
    """A new folder only this account can open, for one page, removed when the `with` block ends however it ends."""
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def open_in_browser(runner: Runner, page: Path) -> str | None:
    """Ask macOS to show `page` in the default browser; why it could not, or None when it did."""
    return runner.run(Command(["open", str(page)])).problem


@dataclass(frozen=True)
class SavedFileNames:
    """The names a browser may give the file one kind of page saves.

    `start` is the name the page asks for, without its ending; `endings`
    are the endings that count, the page's own and the one a browser adds
    to text of its own accord (`.txt`).
    """

    start: str
    endings: tuple[str, ...]

    def candidates_in(self, folder: Path) -> list[Path]:
        """The files in `folder` a browser may have saved under these names; none if there is no folder."""
        candidates: list[Path] = []
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            return candidates
        for entry in entries:
            if not entry.name.startswith(self.start):
                continue
            if not self.has_ending(entry.name):
                continue
            if not entry.is_file():
                continue
            candidates.append(entry)
        return candidates

    def has_ending(self, name: str) -> bool:
        """True when `name` ends as a file saved by the page does."""
        for ending in self.endings:
            if name.endswith(ending):
                return True
        return False


def file_signature(path: Path) -> tuple[int, int] | None:
    """The size and modification time of `path`, to tell when it has changed; None when it cannot be read."""
    try:
        status = path.stat()
    except OSError:
        return None
    if not stat.S_ISREG(status.st_mode):
        return None
    return status.st_size, status.st_mtime_ns


@dataclass
class DownloadsWatch:
    """What one page's wait has seen in the Downloads folder. Mutable on purpose: the waiting loop updates it.

    `seen` holds the signature each saved file had when it was last read,
    so an unchanged file is not read twice.
    """

    downloads: Path
    names: SavedFileNames
    seen: dict[Path, tuple[int, int]]

    def note_earlier_files(self) -> list[Path]:
        """Mark every matching file already in the Downloads folder as seen, and return them.

        Called before the page opens. Those files cannot be from this page,
        so they are never read unless one changes later.
        """
        earlier_files = []
        for candidate in self.names.candidates_in(self.downloads):
            signature = file_signature(candidate)
            if signature is not None:
                self.seen[candidate] = signature
                earlier_files.append(candidate)
        return earlier_files

    def new_files(self) -> list[Path]:
        """The matching files that are new or have changed since they were last seen, now marked as seen."""
        new_files = []
        for candidate in self.names.candidates_in(self.downloads):
            signature = file_signature(candidate)
            if signature is None or self.seen.get(candidate) == signature:
                continue
            self.seen[candidate] = signature
            new_files.append(candidate)
        return new_files


class NewerFormOpened(Exception):
    """Another command opened a newer form of the same kind, so this command's wait is over."""


def newest_form_marker(kind: str) -> Path:
    """The file naming the newest form of `kind` ("note", "mistake") this account opened.

    It lives in the account's own temporary folder, which macOS makes per
    user, so one account never reads another's.
    """
    return Path(tempfile.gettempdir()) / "goodall-newest-forms" / kind


def mark_as_newest_form(kind: str, one_time_code: str) -> None:
    """Record that the form with `one_time_code` is now the newest of its kind.

    A form is a file with no server, so goodall cannot tell that the person
    closed it without saving (goodall-8ulb). Opening a new form is how they
    say so: every earlier command still waiting for that kind of form sees
    this code change and ends. A marker goodall cannot write only means an
    earlier wait keeps running until it runs out, as it did before.
    """
    marker = newest_form_marker(kind)
    try:
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        marker.write_text(one_time_code)
    except OSError:
        pass


def is_newest_form(kind: str, one_time_code: str) -> bool:
    """False only when a newer form of `kind` has been opened since this one."""
    try:
        newest_code = newest_form_marker(kind).read_text()
    except OSError:
        return True
    return newest_code == one_time_code


def wait_for_saved_file(
    terminal: Terminal,
    watch: DownloadsWatch,
    use_file: Callable[[Path], int | None],
    reminder: Callable[[int], str],
    is_newest: Callable[[], bool] | None = None,
    limit_seconds: float = WAIT_LIMIT_SECONDS,
) -> int | None:
    """Hand each new saved file to `use_file` until one ends the wait; None when the wait runs out.

    `use_file` returns the command's exit code once a file has settled
    things, or None to keep waiting: for a file that is not this page's,
    or one goodall refused and the person can correct on the page, which is
    still open. `reminder` gives the words for "still waiting", given the
    minutes left. When `is_newest` is given and says False, a newer form
    has been opened and this wait raises NewerFormOpened. `limit_seconds`
    is how long to wait in all; a command that lets the person choose
    (the insights command's --wait-minutes) passes its own.
    """
    waited_seconds = 0.0
    next_reminder = REMINDER_SECONDS
    while waited_seconds < limit_seconds:
        if is_newest is not None and not is_newest():
            raise NewerFormOpened
        for saved_file in watch.new_files():
            exit_code = use_file(saved_file)
            if exit_code is not None:
                return exit_code
        pause(POLL_SECONDS)
        waited_seconds += POLL_SECONDS
        if waited_seconds >= next_reminder and waited_seconds < limit_seconds:
            terminal.show_paragraph(reminder(round((limit_seconds - waited_seconds) / 60)))
            next_reminder += REMINDER_SECONDS
    return None


def wait_limit_minutes() -> int:
    """WAIT_LIMIT_SECONDS in whole minutes, as messages say it."""
    return round(WAIT_LIMIT_SECONDS / 60)
