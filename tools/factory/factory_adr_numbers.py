"""Names two open pull requests that add an ADR with the same number (goodall-eptj).

Why this exists. On 2026-12-09 two pull requests each added `docs/adr/0040-...`.
Each passed its checks alone, so only a person noticing by chance caught it.
`tests/repository/test_adr_numbers.py` fails the second merge, but by then both
are ready; this module says so while both are still open.

Who calls it. `tools/factory.py status`, which prints the clashes and adds them
to `status --json` as `adr_number_clashes`.

Design decisions a reader would otherwise have to reverse-engineer:

- A pull request "adds" an ADR when it changes a file in `docs/adr/` whose
  name is not on `origin/main`. `gh` lists changed files without saying
  whether each is new, so main is the judge: two pull requests that edit the
  same old ADR are not a clash. When main's list cannot be read, every changed
  ADR counts, which at worst names a clash that is not one.
- A failed `gh` read says nothing: no clashes, never an error, so `status`
  keeps working without GitHub.
- Standard library only (it runs under whichever `python3` is found).
"""

from __future__ import annotations

import json

import factory_runner

ADR_FOLDER = "docs/adr/"


def adr_names_on_main() -> set[str] | None:
    """File names in docs/adr/ on origin/main, or None when git could not say."""
    succeeded, output, _complaint = factory_runner.run_program(
        ["git", "ls-tree", "--name-only", "origin/main", ADR_FOLDER]
    )
    if not succeeded:
        return None
    return {line.rsplit("/", 1)[-1] for line in output.splitlines()}


def clashes() -> list[dict[str, object]]:
    """Each ADR number two or more open pull requests add, with those pull requests' addresses, in number order."""
    succeeded, output, _complaint = factory_runner.run_program(
        ["gh", "pr", "list", "--state", "open", "--json", "number,url,files", "--limit", "100"]
    )
    if not succeeded:
        return []
    already_on_main = adr_names_on_main() or set()
    addresses_by_number: dict[str, list[str]] = {}
    for pull_request in json.loads(output):
        numbers_added: set[str] = set()
        for changed in pull_request.get("files") or []:
            path = str(changed.get("path"))
            name = path[len(ADR_FOLDER) :]
            if not path.startswith(ADR_FOLDER) or "/" in name or name in already_on_main:
                continue
            number = name.split("-")[0]
            if number.isdigit():
                numbers_added.add(number)
        for number in numbers_added:
            addresses_by_number.setdefault(number, []).append(str(pull_request.get("url")))
    found: list[dict[str, object]] = []
    for number in sorted(addresses_by_number):
        if len(addresses_by_number[number]) > 1:
            found.append({"number": number, "pull_requests": sorted(addresses_by_number[number])})
    return found


def in_words(found: list[dict[str, object]]) -> str:
    """One line for each clash, saying which to renumber, or "" when there is none."""
    lines: list[str] = []
    for clash in found:
        addresses = clash["pull_requests"]
        assert isinstance(addresses, list)
        lines.append(
            f"- ADR {clash['number']} is added by {', '.join(addresses)}. "
            "Renumber the one that merges second to the next free number."
        )
    return "\n".join(lines)
