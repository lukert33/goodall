"""Finding the accessible name of every field in a page's HTML, for the tests of goodall's pages.

A review of the setup page in a real browser found radio buttons announced
by their values, checkboxes as "on" and text boxes by their placeholder.
tests/surfaces/test_setup_page_accessibility.py and tests/surfaces/test_note_form_accessibility.py
use this module to catch that without a browser and without a new
dependency: Python's own html.parser builds just enough of a tree, and every
input, select and textarea must have a name a screen reader can find:
`aria-labelledby` pointing at text on the page, `aria-label`, a
`<label for=...>`, or a `<label>` around it that holds only inline content
(a `<div>` or a heading inside a label is not valid HTML, and browsers then
give the field no name). A name that is only the placeholder does not count.
"""

from dataclasses import dataclass, field
from html.parser import HTMLParser

# Elements that have no end tag.
VOID_ELEMENTS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}

# Elements a <label> may not hold: a label holds phrasing content only.
NOT_INSIDE_A_LABEL = {"div", "p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "section", "label"}

FIELD_ELEMENTS = {"input", "select", "textarea"}


@dataclass
class Element:
    tag: str
    attributes: dict[str, str]
    parent: "Element | None" = None
    children: list["Element | str"] = field(default_factory=list)

    def text(self) -> str:
        """The element's text, as a screen reader would read it, with spaces collapsed."""
        pieces = []
        for child in self.children:
            if isinstance(child, str):
                pieces.append(child)
            elif child.attributes.get("aria-hidden") != "true":
                pieces.append(child.text())
        return " ".join(" ".join(pieces).split())

    def descendants(self) -> list["Element"]:
        found = []
        for child in self.children:
            if isinstance(child, Element):
                found.append(child)
                found.extend(child.descendants())
        return found


class TreeBuilder(HTMLParser):
    """Python's html.parser, building just enough of a tree to find each field's name."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Element("root", {})
        self.current = self.root

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {}
        for name, value in attrs:
            attributes[name] = value or ""
        element = Element(tag, attributes, parent=self.current)
        self.current.children.append(element)
        if tag not in VOID_ELEMENTS:
            self.current = element

    def handle_endtag(self, tag: str) -> None:
        walker: Element | None = self.current
        while walker is not None and walker.tag != tag:
            walker = walker.parent
        if walker is not None and walker.parent is not None:
            self.current = walker.parent

    def handle_data(self, data: str) -> None:
        self.current.children.append(data)


def parse(html: str) -> Element:
    builder = TreeBuilder()
    builder.feed(html)
    builder.close()
    return builder.root


def accessible_name(field_element: Element, everything: list[Element]) -> str:
    """The name a screen reader announces for `field_element`, or "" when it has none."""
    by_id = {}
    for element in everything:
        if "id" in element.attributes:
            by_id[element.attributes["id"]] = element
    labelled_by = field_element.attributes.get("aria-labelledby", "").split()
    if labelled_by:
        pieces = []
        for label_id in labelled_by:
            if label_id in by_id:
                pieces.append(by_id[label_id].text())
        return " ".join(pieces).strip()
    if field_element.attributes.get("aria-label", "").strip():
        return field_element.attributes["aria-label"].strip()
    field_id = field_element.attributes.get("id")
    if field_id:
        for element in everything:
            if element.tag == "label" and element.attributes.get("for") == field_id:
                return element.text()
    ancestor = field_element.parent
    while ancestor is not None:
        if ancestor.tag == "label":
            for inside in ancestor.descendants():
                if inside.tag in NOT_INSIDE_A_LABEL:
                    return ""
            return ancestor.text()
        ancestor = ancestor.parent
    return ""


def fields_without_a_name(html: str) -> list[str]:
    """Each field in `html` with no accessible name, or named only by its placeholder, described for a person."""
    root = parse(html)
    everything = root.descendants()
    nameless = []
    for element in everything:
        if element.tag not in FIELD_ELEMENTS or element.attributes.get("type") == "hidden":
            continue
        name = accessible_name(element, everything)
        placeholder = element.attributes.get("placeholder", "").strip()
        if not name or name == placeholder:
            nameless.append(f"<{element.tag} {element.attributes}>")
    return nameless
