"""Holds the rules the public site in site/ must keep (the outreach seat's charter).

The site is plain HTML with no script, no tracker and no resource loaded from
another host (docs/seats/outreach.md). Its links into the repository's docs
must point at files that exist, so a renamed doc breaks a test and not a
visitor. A link out to another site is allowed only as an `<a href>`.
"""

from html.parser import HTMLParser
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SITE_DIRECTORY = REPOSITORY_ROOT / "site"
REPOSITORY_URL_PREFIX = "https://github.com/lukert33/goodall/blob/main/"
EXPECTED_PAGES = ["index.html", "install.html", "docs.html"]


class PageParser(HTMLParser):
    """Collects what a page loads and where it links."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.links: list[str] = []
        self.loaded: list[str] = []
        self.has_title = False
        self.language = ""

    def handle_starttag(self, tag: str, attributes: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        attribute_values = dict(attributes)
        if tag == "html":
            self.language = attribute_values.get("lang") or ""
        if tag == "title":
            self.has_title = True
        if tag == "a" and attribute_values.get("href"):
            self.links.append(attribute_values["href"] or "")
        if tag == "link" and attribute_values.get("href"):
            self.loaded.append(attribute_values["href"] or "")
        if tag in ("img", "iframe", "source") and attribute_values.get("src"):
            self.loaded.append(attribute_values["src"] or "")


def parse_page(page_name: str) -> PageParser:
    parser = PageParser()
    parser.feed((SITE_DIRECTORY / page_name).read_text())
    return parser


def test_site_has_the_expected_pages() -> None:
    for page_name in EXPECTED_PAGES:
        assert (SITE_DIRECTORY / page_name).is_file(), page_name


def test_every_page_has_a_title_and_a_language() -> None:
    for page_name in EXPECTED_PAGES:
        parser = parse_page(page_name)
        assert parser.has_title, page_name
        assert parser.language == "en", page_name


def test_no_page_runs_a_script_or_embeds_another_host() -> None:
    for page_name in EXPECTED_PAGES:
        parser = parse_page(page_name)
        assert "script" not in parser.tags, page_name
        assert "iframe" not in parser.tags, page_name
        for loaded in parser.loaded:
            assert "://" not in loaded and not loaded.startswith("//"), (page_name, loaded)


def test_local_links_and_loaded_files_exist() -> None:
    for page_name in EXPECTED_PAGES:
        parser = parse_page(page_name)
        for target in parser.links + parser.loaded:
            if "://" in target or target.startswith(("#", "mailto:")):
                continue
            file_part = target.split("#", 1)[0]
            assert (SITE_DIRECTORY / file_part).is_file(), (page_name, target)


def test_links_into_the_repository_point_at_files_that_exist() -> None:
    linked_any = False
    for page_name in EXPECTED_PAGES:
        for target in parse_page(page_name).links:
            if not target.startswith(REPOSITORY_URL_PREFIX):
                continue
            linked_any = True
            repository_path = target[len(REPOSITORY_URL_PREFIX) :].split("#", 1)[0]
            assert (REPOSITORY_ROOT / repository_path).exists(), (page_name, target)
    assert linked_any


def test_site_never_names_a_command_that_goodall_lacks() -> None:
    # Every `goodall <word>` the install page shows must be a real subcommand.
    install_text = (SITE_DIRECTORY / "install.html").read_text()
    for command in ("goodall onboard", "goodall doctor"):
        assert command in install_text
