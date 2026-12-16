"""Tests for the fixture scrubber (tests/fixture_scrubber.py, goodall-acp.14).

The scrubber turns an eval's real records into test fixtures that may be
made public. Every input here is made up: the real records never enter the
repository, and neither does anything read from them.
"""

import json
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from fixture_scrubber import (
    Fixture,
    FixtureFile,
    HarvestPlan,
    HarvestRules,
    LeakFound,
    harvest,
    load_plan,
    names_that_must_not_survive,
    placeholder_text,
    scrub_chunks,
    scrub_string,
    scrub_value,
)

SCRUBBER = Path(__file__).resolve().parent.parent / "fixture_scrubber.py"

RULES = HarvestRules(
    salt="made-up-salt", stand_ins={"pat-corp": "example-eval", "pat": "ada", "Pats-Mac.lan": "example-mac"}
)

CONVERSATION = "7d1c3b0e-5a2f-4c6d-9e8b-1f2a3b4c5d6e"

# A rollout named the way Codex names them, so the scrubber keeps its name.
ROLLOUT_PATH = f"log-directory/codex/sessions/2026/01/02/rollout-2026-01-02T10-00-00-{CONVERSATION}.jsonl"


def write_made_up_records(source: Path) -> None:
    """A tiny made-up log directory with one Codex rollout, one ActivityWatch copy and one step output."""
    rollout = (
        source
        / "log-directory"
        / "codex"
        / "sessions"
        / "2026"
        / "01"
        / "02"
        / "rollout-2026-01-02T10-00-00-7d1c3b0e-5a2f-4c6d-9e8b-1f2a3b4c5d6e.jsonl"
    )
    rollout.parent.mkdir(parents=True)
    lines = [
        {
            "timestamp": "2026-01-02T10:00:00.000Z",
            "type": "session_meta",
            "payload": {"id": CONVERSATION, "cwd": "/Users/pat-corp/Documents/Codex", "cli_version": "0.1.0"},
        },
        {
            "timestamp": "2026-01-02T10:00:01.000Z",
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "Is quietgarden.com free to register?"}],
            },
        },
        {
            "timestamp": "2026-01-02T10:00:02.000Z",
            "type": "response_item",
            "payload": {
                "type": "function_call",
                "name": "exec",
                "call_id": "call_0123456789abcdef",
                "arguments": '{"cmd":"whois quietgarden.com","workdir":"/Users/pat-corp/Documents/Codex"}',
            },
        },
        {"timestamp": "2026-01-02T10:00:03.000Z", "type": "event_msg", "payload": {"type": "task_complete"}},
    ]
    rollout.write_text("".join(json.dumps(line) + "\n" for line in lines))

    events = (
        source
        / "log-directory"
        / "activitywatch"
        / "20260102T100000.5Z"
        / "events"
        / "aw-watcher-window_Pats-Mac.lan.json"
    )
    events.parent.mkdir(parents=True)
    window_events = [
        {
            "id": 7,
            "timestamp": "2026-01-02T10:00:00+00:00",
            "duration": 4.5,
            "data": {"app": "Safari", "title": "Pat's search for a name", "url": "https://www.quietgarden.com/about"},
        }
    ]
    events.write_text(json.dumps(window_events))

    output = source / "log-directory" / "gemini" / "steps" / "5" / "output.txt"
    output.parent.mkdir(parents=True)
    output.write_text("Domain: quietgarden.com\nStatus: available\n")


def write_plan(plan_path: Path, lines: list[list[int]] | None = None) -> None:
    line_setting = "" if lines is None else f"lines = {json.dumps(lines)}\n"
    plan_path.write_text(
        'salt = "made-up-salt"\n'
        "[stand_ins]\n"
        '"pat-corp" = "example-eval"\n'
        '"pat" = "ada"\n'
        '"Pats-Mac.lan" = "example-mac"\n'
        "[[fixtures]]\n"
        'name = "codex_function_call"\n'
        "[[fixtures.files]]\n"
        f'source = "{ROLLOUT_PATH}"\n'
        f"{line_setting}"
        "[[fixtures]]\n"
        'name = "activitywatch_browser_window"\n'
        "[[fixtures.files]]\n"
        'source = "log-directory/activitywatch/20260102T100000.5Z/events/aw-watcher-window_Pats-Mac.lan.json"\n'
        "[[fixtures.files]]\n"
        'source = "log-directory/gemini/steps/5/output.txt"\n'
    )


def all_output_text(output: Path) -> str:
    texts = []
    for path in sorted(output.rglob("*")):
        if path.is_file():
            texts.append(str(path.relative_to(output)))
            texts.append(path.read_text())
    return "\n".join(texts)


def test_the_script_writes_scrubbed_fixtures_that_keep_structure_and_lose_every_private_word(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "review"
    plan_path = tmp_path / "plan.toml"
    write_made_up_records(source)
    write_plan(plan_path)

    completed = subprocess.run(
        [sys.executable, str(SCRUBBER), str(plan_path), "--source", str(source), "--output", str(output)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    everything = all_output_text(output).lower()
    for private_word in ["quietgarden", "pat-corp", "pats-mac", "pat's", "search for a name"]:
        assert private_word not in everything
    rollout = output / "codex_function_call" / ROLLOUT_PATH
    records = [json.loads(line) for line in rollout.read_text().splitlines()]
    assert [record["type"] for record in records] == ["session_meta", "response_item", "response_item", "event_msg"]
    assert records[0]["payload"]["id"] == CONVERSATION
    assert records[0]["payload"]["cwd"].startswith("/Users/example-eval/Documents/")
    assert records[2]["payload"]["call_id"] == "call_0123456789abcdef"
    assert records[2]["payload"]["name"] == "exec"
    arguments = json.loads(records[2]["payload"]["arguments"])
    assert arguments["workdir"] == records[0]["payload"]["cwd"], "the same path scrubs to the same placeholder"
    assert (
        output
        / "activitywatch_browser_window"
        / "log-directory/activitywatch/20260102T100000.5Z/events/aw-watcher-window_example-mac.json"
    ).exists()
    assert "Wrote 3 files" in completed.stdout


def test_a_line_selection_keeps_only_those_lines_in_order(tmp_path: Path) -> None:
    source = tmp_path / "source"
    plan_path = tmp_path / "plan.toml"
    write_made_up_records(source)
    write_plan(plan_path, lines=[[1, 1], [3, 4]])

    harvest(load_plan(plan_path), source, tmp_path / "review")

    rollout = tmp_path / "review" / "codex_function_call" / ROLLOUT_PATH
    timestamps = [json.loads(line)["timestamp"] for line in rollout.read_text().splitlines()]
    assert timestamps == ["2026-01-02T10:00:00.000Z", "2026-01-02T10:00:02.000Z", "2026-01-02T10:00:03.000Z"]


def test_activitywatch_titles_and_urls_are_replaced_and_app_names_kept(tmp_path: Path) -> None:
    source = tmp_path / "source"
    plan_path = tmp_path / "plan.toml"
    write_made_up_records(source)
    write_plan(plan_path)

    harvest(load_plan(plan_path), source, tmp_path / "review")

    events_path = next((tmp_path / "review" / "activitywatch_browser_window").rglob("aw-watcher-window_*.json"))
    event = json.loads(events_path.read_text())[0]
    assert event["id"] == 7 and event["duration"] == 4.5 and event["timestamp"] == "2026-01-02T10:00:00+00:00"
    assert event["data"]["app"] == "Safari"
    assert len(event["data"]["title"]) == len("Pat's search for a name")
    assert event["data"]["url"] != "https://www.quietgarden.com/about"


def test_harvest_refuses_and_writes_nothing_when_a_private_word_would_survive(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "review"
    plan_path = tmp_path / "plan.toml"
    write_made_up_records(source)
    write_plan(plan_path)
    # A brand considered, with no domain ending, that the owner lists as forbidden.
    plan = replace(load_plan(plan_path), extra_forbidden=("quietgarden",))
    # Kept by the rules, because tool names are kept and this one looks like a name.
    rollout = source / ROLLOUT_PATH
    rollout.write_text(rollout.read_text().replace('"name": "exec"', '"name": "quietgarden_lookup"'))

    with pytest.raises(LeakFound) as raised:
        harvest(plan, source, output)

    assert "quietgarden in codex_function_call" in str(raised.value)
    assert not output.exists()


def test_placeholder_text_keeps_shape_and_is_the_same_for_the_same_text() -> None:
    original = "Call it Quiet Garden, 2 words.\nOr not."

    replaced = placeholder_text(original, "made-up-salt")

    assert len(replaced) == len(original)
    assert replaced.count("\n") == 1 and replaced.count(" ") == original.count(" ")
    assert replaced[0].isupper() and replaced[8].isupper() and replaced[22].isdigit() and replaced[20] == ","
    assert replaced != original
    assert replaced == placeholder_text(original, "made-up-salt")
    assert replaced != placeholder_text(original, "another-salt")


@pytest.mark.parametrize(
    "key, value",
    [
        ("type", "response_item"),
        ("id", "7d1c3b0e-5a2f-4c6d-9e8b-1f2a3b4c5d6e"),
        ("anything", "2026-01-02T10:00:00.000Z"),
        ("anything", "0123456789abcdef"),
        ("anything", "12.5"),
        ("anything", ""),
        ("model", "gpt-example-1"),
        ("kind", "web.search"),
        ("originator", "Codex Desktop"),
        ("name", "search_service.web_run"),
    ],
)
def test_ids_times_and_names_of_kinds_are_kept(key: str, value: str) -> None:
    assert scrub_string(value, key, RULES) == value


@pytest.mark.parametrize(
    "key, value",
    [
        ("text", "Is it free?"),
        ("title", "Notes"),
        ("type", "quietgarden.com"),
        ("model", "https://example.org/model"),
        ("name", "pat@example.org"),
    ],
)
def test_written_text_and_anything_that_names_a_site_or_a_person_is_replaced(key: str, value: str) -> None:
    assert scrub_string(value, key, RULES) != value


def test_stand_ins_replace_private_names_inside_ids_that_are_kept() -> None:
    assert scrub_string("20260102T100000Z-pat-0a1b2c3d", "id", RULES) == "20260102T100000Z-ada-0a1b2c3d"
    assert scrub_string("Pats-Mac.lan", "hostname", RULES) == "example-mac"


def test_a_string_holding_json_is_scrubbed_inside_and_stays_json() -> None:
    scrubbed = scrub_string('{"task_name":"/root/first_round","page_id":null}', "output", RULES)

    parsed = json.loads(scrubbed)
    assert parsed["page_id"] is None
    assert parsed["task_name"].startswith("/root/")
    assert parsed["task_name"] != "/root/first_round"
    assert ", " not in scrubbed, "compact JSON stays compact"


def test_a_line_that_is_not_json_is_kept_as_placeholder_of_the_same_shape(tmp_path: Path) -> None:
    source = tmp_path / "source"
    broken = source / "half.jsonl"
    broken.parent.mkdir(parents=True)
    half_line = '{"step_index":3,"content":"Quiet garden is avail'
    broken.write_text('{"step_index":2,"type":"GENERIC"}\n' + half_line)
    plan = HarvestPlan(rules=RULES, fixtures=(Fixture("half_line", (FixtureFile("half.jsonl"),)),))

    harvest(plan, source, tmp_path / "review")

    written = next((tmp_path / "review" / "half_line").rglob("*.jsonl")).read_text().split("\n")
    assert json.loads(written[0]) == {"step_index": 2, "type": "GENERIC"}
    assert len(written[1]) == len(half_line) and "Quiet" not in written[1]


def test_a_folder_of_chunks_is_scrubbed_as_one_and_cut_where_the_original_was_cut(tmp_path: Path) -> None:
    """Antigravity may cut one step across two chunk files; scrubbed halves still join into one step."""
    source = tmp_path / "source"
    chunks = source / "chunks" / "transcript_full"
    chunks.mkdir(parents=True)
    first_step = json.dumps({"step_index": 0, "type": "USER_INPUT", "content": "Find a name"}, separators=(",", ":"))
    second_step = json.dumps({"step_index": 1, "type": "GENERIC", "content": "Some names"}, separators=(",", ":"))
    (chunks / "00000000.jsonl").write_text(first_step + "\n" + second_step[:20])
    (chunks / "00000001.jsonl").write_text(second_step[20:] + "\n")
    plan = HarvestPlan(rules=RULES, fixtures=(Fixture("chunks", (FixtureFile("chunks/transcript_full"),)),))

    harvest(plan, source, tmp_path / "review")

    written_folder = tmp_path / "review" / "chunks" / "chunks" / "transcript_full"
    first_chunk = (written_folder / "00000000.jsonl").read_text()
    second_chunk = (written_folder / "00000001.jsonl").read_text()
    assert not first_chunk.endswith("\n") and first_chunk.count("\n") == 1
    joined_steps = [json.loads(line) for line in (first_chunk + second_chunk).splitlines()]
    assert [step["step_index"] for step in joined_steps] == [0, 1]
    assert joined_steps[1]["content"] != "Some names"


def test_relative_paths_under_folder_and_file_keep_layout_names_with_stand_ins() -> None:
    assert scrub_string("activitywatch/20260102T100000.5Z", "folder", RULES) == "activitywatch/20260102T100000.5Z"
    assert (
        scrub_string("events/aw-watcher-window_Pats-Mac.lan.json", "file", RULES)
        == "events/aw-watcher-window_example-mac.json"
    )
    assert scrub_string("/Users/pat-corp/naming_round_one", "path", RULES).startswith("/Users/example-eval/")
    assert "naming" not in scrub_string("/Users/pat-corp/naming_round_one", "path", RULES)


def test_a_long_placeholder_never_spells_a_short_forbidden_name() -> None:
    long_text = " ".join(["abc"] * 5000)

    replaced = placeholder_text(long_text, "made-up-salt", forbidden=("pat", "ada"))

    assert len(replaced) == len(long_text)
    for word in replaced.split(" "):
        assert word not in {"pat", "ada"}


def test_only_real_hosts_are_listed_as_names_that_must_not_survive() -> None:
    plan = HarvestPlan(rules=RULES, fixtures=())

    names = names_that_must_not_survive(["See https://, or https://` and https://www.quietgarden.com/x."], plan)

    assert "quietgarden.com" in names
    assert "," not in names and "`" not in names


def test_keys_get_stand_ins_and_a_key_holding_json_is_scrubbed_inside() -> None:
    record = {
        "aw-watcher-window_Pats-Mac.lan": {"type": "currentwindow"},
        '["host","/Users/pat-corp/.codex/skills/naming/SKILL.md"]': 1,
        "quietgarden.com": 2,
    }

    scrubbed = scrub_value(record, None, RULES)

    keys = list(scrubbed)
    assert keys[0] == "aw-watcher-window_example-mac"
    assert scrubbed[keys[0]] == {"type": "currentwindow"}
    assert json.loads(keys[1])[1].startswith("/Users/example-eval/.codex/skills/")
    assert "naming" not in keys[1]
    assert keys[2] != "quietgarden.com" and scrubbed[keys[2]] == 2


def test_a_compact_line_stays_compact_when_its_text_holds_a_spaced_comma() -> None:
    compact = json.dumps({"step_index": 1, "content": 'say "a", "b": done'}, separators=(",", ":"))

    scrubbed = scrub_string(compact, "anything", RULES)

    assert scrubbed.startswith('{"step_index":1,"content":')


def test_a_file_named_by_an_agent_gets_the_same_placeholder_on_disk_as_in_the_records(tmp_path: Path) -> None:
    source = tmp_path / "source"
    scratch = source / "log-directory" / "gemini" / "brain" / CONVERSATION / "scratch" / "check_names.py"
    scratch.parent.mkdir(parents=True)
    scratch.write_text("print('quiet garden')\n")
    plan = HarvestPlan(rules=RULES, fixtures=(Fixture("scratch", (FixtureFile(str(scratch.relative_to(source))),)),))

    harvest(plan, source, tmp_path / "review")

    written = next((tmp_path / "review" / "scratch").rglob("*.py"))
    named_in_a_record = scrub_string(f"/Users/pat-corp/brain/{CONVERSATION}/scratch/check_names.py", "path", RULES)
    assert "check_names" not in str(written)
    assert named_in_a_record.endswith("/scratch/" + written.name)
    assert f"log-directory/gemini/brain/{CONVERSATION}/scratch/" in str(written)


@pytest.mark.parametrize("key", ["device_id", "creator_account_id", "client_id"])
def test_ids_of_a_real_account_or_device_are_replaced_by_the_same_id_everywhere(key: str) -> None:
    real_id = "c9122ae2-45cb-451a-a6b1-de2339c53647"

    replaced = scrub_string(real_id, key, RULES)

    assert replaced != real_id
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", replaced)
    assert replaced == scrub_string(real_id, "device_id", RULES)


def test_a_work_block_id_is_kept_under_any_key_so_links_between_blocks_hold() -> None:
    assert scrub_string("20260102T100000Z-pat-0a1b2c3d", "continues_work_block_id", RULES) == (
        "20260102T100000Z-ada-0a1b2c3d"
    )


def test_a_path_part_that_begins_with_a_digit_is_kept_only_when_it_is_a_date_or_an_id() -> None:
    scrubbed = scrub_string("/Users/pat-corp/2026 Quiet Launch/1st-draft.md", "path", RULES)

    assert "Quiet" not in scrubbed and "draft" not in scrubbed
    assert scrub_string("/Users/pat-corp/2026-01-02/20260102T100000.5Z", "path", RULES) == (
        "/Users/example-eval/2026-01-02/20260102T100000.5Z"
    )
    assert scrub_string("copies/20260102T100000.5Z.json", "file", RULES) == "copies/20260102T100000.5Z.json"


def test_two_cuts_in_one_line_of_chunks_are_each_kept() -> None:
    whole = json.dumps({"content": "ggggqqqqzzzz"}, separators=(",", ":")) + "\n"

    pieces = scrub_chunks([whole[:16], whole[16:20], whole[20:]], RULES)

    assert [len(piece) for piece in pieces] == [16, 4, len(whole) - 20]
    assert json.loads("".join(pieces))["content"] != "ggggqqqqzzzz"


def test_the_harvest_lists_every_value_it_kept_for_the_owner_to_read(tmp_path: Path) -> None:
    source = tmp_path / "source"
    plan_path = tmp_path / "plan.toml"
    write_made_up_records(source)
    write_plan(plan_path)

    harvest(load_plan(plan_path), source, tmp_path / "review")

    kept_values = (tmp_path / "review.kept-values.txt").read_text()
    assert "name: exec" in kept_values
    assert "app: Safari" in kept_values
    assert CONVERSATION not in kept_values, "ids and times are not listed: there are too many and they say nothing"
