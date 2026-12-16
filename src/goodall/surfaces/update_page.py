"""The page `goodall update --page` opens: what an administrator runs for an every-account install (goodall-oxkk.6).

Called by goodall.setup.update_command. The menu bar icon's "Update available…" item runs `goodall update --page`
when goodall is installed for every account (ADR 0022), where only an administrator can install a newer version and
`goodall update` changes nothing. The page names the newest version the daily check found and the three commands.

Decisions a reader would otherwise reverse-engineer:

- **The page is kept in goodall's local settings folder**, as `update-page.html`, written again each time. A browser
  reads a file page after the command that opened it has ended, so a page in a folder that command removes (as the
  forms' pages are) could vanish before the browser has read it. The folder is this account's own, and the page is
  readable by this account only, like every goodall page.
- **The commands name the tag with a `v`**, as goodall's release tags are written (`v0.2.0`), and are shown one to
  a line in a block that does not wrap, so each can be copied and run as it is.
- **The page can do nothing**: no script, form, button or link, and a policy that lets it load nothing.
"""

import html
from pathlib import Path

from goodall.surfaces import pages

VERSION_PLACE = "<!--GOODALL_UPDATE_VERSION-->"
COMMANDS_PLACE = "<!--GOODALL_UPDATE_COMMANDS-->"
PAGE_FILE_NAME = "update-page.html"
ADMINISTRATOR_SCRIPT = "scripts/install-for-every-account.sh"


def commands_for(version: str) -> list[str]:
    """The commands an administrator runs, in order, from the goodall folder they installed from."""
    return ["git fetch --tags", f"git switch --detach v{version}", ADMINISTRATOR_SCRIPT]


def page_for(version: str) -> str:
    """The whole page for the newest `version`, such as 0.2.0."""
    commands = html.escape("\n".join(commands_for(version)))
    return pages.filled_page("update_page.html", {VERSION_PLACE: html.escape(version), COMMANDS_PLACE: commands})


def write_page(folder: Path, version: str) -> Path:
    """Write the page for `version` into `folder`, replacing the last one, and return its path."""
    page = folder / PAGE_FILE_NAME
    page.unlink(missing_ok=True)
    return pages.write_private_page(folder, PAGE_FILE_NAME, page_for(version))
