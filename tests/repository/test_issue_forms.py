"""The GitHub issue form asks how much a problem got in the person's way.

Goodall's public feedback channel is GitHub Issues (goodall-xnjl). The owner
decided on 2026-12-15 that there is one form, not a bug form and a feature
form: a person often cannot tell which they have. Every submission must answer
the "how much" question, so blank issues are off and the form has that
dropdown as a required field. A later pipeline reads the dropdown's answer, so
its id (`impact`) is a contract.

PyYAML is not a goodall dependency, so these tests read the files as text.
"""

from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIRECTORY = REPOSITORY_ROOT / ".github" / "ISSUE_TEMPLATE"
FORM = TEMPLATE_DIRECTORY / "issue.yml"
# Labels that exist in the repository today. A label GitHub does not know is
# silently dropped, so the form may name only these.
EXISTING_LABELS = {
    "accessibility",
    "bug",
    "documentation",
    "duplicate",
    "enhancement",
    "good first issue",
    "help wanted",
    "invalid",
    "question",
    "wontfix",
}


def option_lines(text: str) -> list[str]:
    """Return the dropdown options of the impact field, quotes included."""
    block = text.split("id: impact")[1].split("- type:")[0]
    options_part = block.split("options:")[1]
    lines = []
    for line in options_part.splitlines():
        if line.startswith("        - "):
            lines.append(line[len("        - ") :])
    return lines


def test_blank_issues_are_turned_off() -> None:
    config = (TEMPLATE_DIRECTORY / "config.yml").read_text()
    assert "blank_issues_enabled: false" in config


def test_there_is_one_form_and_no_other() -> None:
    forms = sorted(path.name for path in TEMPLATE_DIRECTORY.glob("*.yml") if path.name != "config.yml")
    assert forms == ["issue.yml"]


def test_the_form_applies_only_labels_that_exist() -> None:
    for line in FORM.read_text().splitlines():
        if line.startswith("labels:"):
            names = line.split("[")[1].split("]")[0]
            for name in names.split(","):
                cleaned = name.strip().strip('"')
                if cleaned:
                    assert cleaned in EXISTING_LABELS, cleaned


def test_the_form_asks_its_questions_in_order() -> None:
    text = FORM.read_text()
    questions = [
        "What were you trying to do, and what happened?",
        "What would you have liked instead?",
        "How much did it get in your way?",
        "Which agent apps were you using?",
        "Versions",
    ]
    positions = []
    for question in questions:
        assert question in text, question
        positions.append(text.index(question))
    assert positions == sorted(positions)


def test_impact_is_a_required_dropdown_with_four_answers() -> None:
    text = FORM.read_text()
    assert text.count("id: impact") == 1
    block = text.split("id: impact")[1].split("- type:")[0]
    assert text.split("id: impact")[0].split("- type:")[-1].strip().startswith("dropdown")
    assert "required: true" in block
    options = option_lines(text)
    assert len(options) == 4
    assert options == [
        '"I could not go on with what I was doing."',
        '"Part of what I was doing broke, but I found a way around it."',
        '"It was confusing or awkward, but nothing was lost."',
        '"Nothing went wrong. I have an idea to share."',
    ]


def test_every_option_that_holds_a_colon_is_quoted() -> None:
    # Unquoted, an answer such as "It stopped me: I could not go on." is read as a mapping
    # (key "It stopped me"), and GitHub refuses the form.
    for option in option_lines(FORM.read_text()):
        if ": " in option:
            assert option.startswith('"') and option.endswith('"'), option


def test_every_text_value_with_a_colon_is_quoted() -> None:
    # The same trap anywhere a value follows `key: `: label, description,
    # name and option text. Block scalars (`|`) are exempt.
    for path in TEMPLATE_DIRECTORY.glob("*.yml"):
        in_block_scalar = False
        block_indent = 0
        for line in path.read_text().splitlines():
            stripped = line.strip()
            if in_block_scalar:
                if stripped and len(line) - len(line.lstrip()) > block_indent:
                    continue
                in_block_scalar = False
            if stripped.endswith(": |"):
                in_block_scalar = True
                block_indent = len(line) - len(line.lstrip())
                continue
            if stripped.startswith("#"):
                continue
            if stripped.startswith("- label:"):
                value = stripped[len("- label:") :].strip()
            elif stripped.startswith("- ") and not stripped.startswith("- type:"):
                value = stripped[2:].strip()
            elif ": " in stripped:
                value = stripped.split(": ", 1)[1].strip()
            else:
                continue
            if ": " in value and value[0] not in "\"'[{":
                raise AssertionError(f"{path.name}: unquoted colon in: {stripped}")


def test_the_form_opens_with_the_privacy_note_and_lists_agent_apps() -> None:
    text = FORM.read_text()
    assert (
        "This page is public, so please describe what happened in your own words "
        "and leave out transcripts, prompts, file contents and secrets."
    ) in text
    assert text.index("leave out transcripts") < text.index("id: impact")
    assert ("If something went wrong, please give the output of goodall --version and your macOS version.") in text
    assert "id: agent_apps" in text and "type: checkboxes" in text
