"""The GitHub issue forms ask how much a problem got in the person's way.

Goodall's public feedback channel is GitHub Issues (goodall-xnjl). Every
submission must answer the "how much" question, so blank issues are off and
each form has that dropdown as a required field. A later pipeline reads the
dropdown's answer, so its id (`impact`) is a contract.

PyYAML is not a goodall dependency, so these tests read the files as text.
"""

from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIRECTORY = REPOSITORY_ROOT / ".github" / "ISSUE_TEMPLATE"
FORMS = {"bug.yml": "bug", "feature.yml": "feature"}


def test_blank_issues_are_turned_off() -> None:
    config = (TEMPLATE_DIRECTORY / "config.yml").read_text()
    assert "blank_issues_enabled: false" in config


def test_each_form_applies_its_label() -> None:
    for name, label in FORMS.items():
        text = (TEMPLATE_DIRECTORY / name).read_text()
        assert f'labels: ["{label}"]' in text, name


def test_each_form_has_one_required_three_option_impact_dropdown() -> None:
    for name in FORMS:
        text = (TEMPLATE_DIRECTORY / name).read_text()
        assert text.count("id: impact") == 1, name
        block = text.split("id: impact")[1].split("- type:")[0]
        assert "required: true" in block, name
        assert block.count("        - ") == 3, f"{name} impact needs exactly three options"


def test_each_form_opens_with_the_privacy_note_and_lists_agent_apps() -> None:
    for name in FORMS:
        text = (TEMPLATE_DIRECTORY / name).read_text()
        assert text.index("do not paste transcripts") < text.index("id: impact"), name
        assert "id: agent_apps" in text and "type: checkboxes" in text, name
