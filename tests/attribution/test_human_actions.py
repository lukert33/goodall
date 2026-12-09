"""Tests for goodall.attribution.human_actions: finding what the person did in a transcript.

Each test hands a hand-written transcript from tests/fixtures/ to
`parse_human_actions`, the module's one entry point, and checks the records
that come back. Every fixture is synthetic: invented text, placeholder paths
and ids, shaped like the entries Claude Code writes. Real transcripts hold a
contributor's private prompts and must never be copied into fixtures.
"""

import json
from pathlib import Path

from goodall.attribution.human_actions import (
    RULES_VERSION,
    BlockedPrompt,
    Interruption,
    PermissionModeChange,
    PermissionPromptDismissal,
    PlanApproval,
    QuestionAnswer,
    QueuedPrompt,
    RelayedPrompt,
    SdkPrompt,
    ShellCommand,
    SlashCommand,
    ToolCallApproval,
    ToolCallRejection,
    TypedPrompt,
    UnfamiliarEntry,
    WrappedPrompt,
    parse_human_actions,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "claude_code_transcripts"


def test_typed_prompts_are_found_with_their_entry_and_time() -> None:
    result = parse_human_actions(FIXTURES / "typed_prompts.jsonl")

    assert result.actions == [
        TypedPrompt(
            line_number=1,
            entry_id="u-0001",
            session_id="session-a",
            timestamp="2026-01-05T09:00:00.000Z",
            text="Please add a greeting function to the example module.",
            image_count=0,
        ),
        TypedPrompt(
            line_number=3,
            entry_id="u-0003",
            session_id="session-a",
            timestamp="2026-01-05T09:01:00.000Z",
            text="Here is a sketch of the layout I want.",
            image_count=1,
        ),
        # Lines 4 and 5: the harness put reminders in front of the typed text.
        # The prompt is kept, and its text is only what the person typed.
        TypedPrompt(
            line_number=4,
            entry_id="u-0004",
            session_id="session-a",
            timestamp="2026-01-05T09:02:00.000Z",
            text="Now add a farewell function too.",
            image_count=0,
        ),
        TypedPrompt(
            line_number=5,
            entry_id="u-0005",
            session_id="session-a",
            timestamp="2026-01-05T09:03:00.000Z",
            text="And a test for each.",
            image_count=0,
        ),
    ]
    assert result.unfamiliar_entries == []


def test_every_action_says_its_source_the_rule_that_found_it_and_its_file() -> None:
    # These fields let actions from different sources sit in one list and be
    # regrouped later: which raw record, which rule, which file.
    transcript_path = FIXTURES / "interruptions.jsonl"
    result = parse_human_actions(transcript_path)

    rules = [action.rule for action in result.actions]
    assert rules == [
        "is_typed_prompt",
        "interruption_from_marker",
        "is_typed_prompt",
        "interruption_from_tool_result",
        "is_typed_prompt",
        "interruption_from_marker",
    ]
    for action in result.actions:
        assert action.source == "claude_code_transcript"
        assert action.transcript_path == transcript_path
        # A transcript entry is a moment, not a stretch of time.
        assert action.duration_seconds is None
    assert result.rules_version == RULES_VERSION == "6"


def test_interruptions_say_what_was_interrupted() -> None:
    result = parse_human_actions(FIXTURES / "interruptions.jsonl")

    interruptions = [action for action in result.actions if isinstance(action, Interruption)]
    assert interruptions == [
        # Stopped while the model was writing its reply.
        Interruption(
            line_number=3,
            entry_id="u-0003",
            session_id="session-c",
            timestamp="2026-01-07T11:00:04.000Z",
            rule="interruption_from_marker",
            interrupted="generate",
            interrupted_tool_call_id=None,
        ),
        # Stopped a running tool; the canceled tool result names the call.
        Interruption(
            line_number=6,
            entry_id="u-0006",
            session_id="session-c",
            timestamp="2026-01-07T11:01:30.000Z",
            rule="interruption_from_tool_result",
            interrupted="tool_call",
            interrupted_tool_call_id="toolu_example_03",
            content_block=0,
        ),
        # Stopped during a tool call, recorded only by the marker text, which
        # does not name the call.
        Interruption(
            line_number=9,
            entry_id="u-0009",
            session_id="session-c",
            timestamp="2026-01-07T11:02:10.000Z",
            rule="interruption_from_marker",
            interrupted="tool_call",
            interrupted_tool_call_id=None,
        ),
    ]
    # The three prompts are still found, and the markers are not prompts.
    prompt_lines = [action.line_number for action in result.actions if isinstance(action, TypedPrompt)]
    assert prompt_lines == [1, 4, 7]
    assert result.unfamiliar_entries == []


def test_rejected_tool_calls_carry_the_call_id_and_any_feedback() -> None:
    result = parse_human_actions(FIXTURES / "rejections.jsonl")

    assert result.actions == [
        TypedPrompt(
            line_number=1,
            entry_id="u-0001",
            session_id="session-d",
            timestamp="2026-01-08T12:00:00.000Z",
            text="Tidy up the example configuration file.",
            image_count=0,
        ),
        ToolCallRejection(
            line_number=3,
            entry_id="u-0003",
            session_id="session-d",
            timestamp="2026-01-08T12:00:20.000Z",
            tool_call_id="toolu_example_05",
            tool_name="Write",
            feedback=None,
            content_block=0,
        ),
        # Line 4 is the interruption marker Claude Code writes after a
        # rejection without feedback. It is part of the rejection, not a
        # second action, so it is not counted.
        TypedPrompt(
            line_number=5,
            entry_id="u-0005",
            session_id="session-d",
            timestamp="2026-01-08T12:01:00.000Z",
            text="Only change the indentation.",
            image_count=0,
        ),
        ToolCallRejection(
            line_number=7,
            entry_id="u-0007",
            session_id="session-d",
            timestamp="2026-01-08T12:01:30.000Z",
            tool_call_id="toolu_example_06",
            tool_name="Edit",
            feedback="Use two spaces, not four.",
            content_block=0,
        ),
        # Line 9 was denied by a permission rule, not by the person.
    ]
    assert result.unfamiliar_entries == []


def test_a_prompt_typed_straight_after_a_rejection_is_still_counted() -> None:
    # Only the interruption marker is folded into a rejection; anything else
    # whose parent is the rejection entry is judged on its own.
    result = parse_human_actions(FIXTURES / "prompt_after_rejection.jsonl")

    kinds = [action.kind for action in result.actions]
    assert kinds == ["tool_call_rejection", "typed_prompt"]


def test_a_rejection_uses_inspects_decision_value() -> None:
    result = parse_human_actions(FIXTURES / "rejections.jsonl")

    rejection = result.actions[1]
    assert isinstance(rejection, ToolCallRejection)
    assert rejection.decision == "reject"
    assert rejection.kind == "tool_call_rejection"


def test_unfamiliar_and_malformed_entries_are_reported_and_parsing_continues() -> None:
    result = parse_human_actions(FIXTURES / "unfamiliar_and_malformed.jsonl")

    assert result.unfamiliar_entries == [
        UnfamiliarEntry(line_number=2, entry_id=None, reason="line is not valid JSON"),
        UnfamiliarEntry(line_number=4, entry_id=None, reason="line is JSON but not an object"),
        UnfamiliarEntry(line_number=5, entry_id="x-0005", reason="unknown entry type 'example-future-entry'"),
        UnfamiliarEntry(line_number=6, entry_id="x-0006", reason="entry has no type"),
        UnfamiliarEntry(line_number=7, entry_id="u-0007", reason="user entry has no message content"),
        UnfamiliarEntry(line_number=8, entry_id="u-0008", reason="unknown content block type 'example-future-block'"),
        UnfamiliarEntry(line_number=9, entry_id="u-0009", reason="unknown origin kind 'example-future-origin'"),
    ]
    # The blank line 3 is not an entry and is skipped. The prompt on line 8 is
    # still found despite its unfamiliar block; line 9 is not counted, because
    # only an origin of "human" counts as the person.
    prompt_lines = [action.line_number for action in result.actions]
    assert prompt_lines == [1, 8, 10]


def test_shell_commands_the_person_ran_are_found_with_a_link_to_their_output() -> None:
    result = parse_human_actions(FIXTURES / "shell_commands.jsonl")

    assert result.actions == [
        # Newer Claude Code writes the command and its output in one entry.
        ShellCommand(
            line_number=1,
            entry_id="u-0001",
            session_id="session-g",
            timestamp="2026-03-02T10:00:00.000Z",
            text="ls example-folder",
            output_line_number=1,
            output_entry_id="u-0001",
        ),
        # Older Claude Code writes the output as the next entry. The link
        # names that entry; the output itself is not copied.
        ShellCommand(
            line_number=3,
            entry_id="u-0003",
            session_id="session-g",
            timestamp="2026-03-02T10:01:00.000Z",
            text="make example",
            output_line_number=4,
            output_entry_id="u-0004",
        ),
        # Near miss: a prompt that mentions the tag part-way through is a prompt.
        TypedPrompt(
            line_number=5,
            entry_id="u-0005",
            session_id="session-g",
            timestamp="2026-03-02T10:02:00.000Z",
            text="Why does the text <bash-input> appear in the example log?",
            image_count=0,
        ),
        # Line 6 is marked meta, so the harness wrote it. Line 7 is output
        # with no command before it. Neither is the person.
        # A command with no output yet has no link.
        ShellCommand(
            line_number=8,
            entry_id="u-0008",
            session_id="session-g",
            timestamp="2026-03-02T10:05:00.000Z",
            text="git status",
            output_line_number=None,
            output_entry_id=None,
        ),
    ]
    assert result.actions[0].kind == "shell_command"
    assert result.actions[0].rule == "shell_command_from_bash_input"
    assert result.unfamiliar_entries == []


def test_slash_commands_keep_the_name_and_arguments_as_typed() -> None:
    result = parse_human_actions(FIXTURES / "slash_commands.jsonl")

    assert result.actions == [
        # A command Claude Code runs itself writes its name tag first, and
        # its output follows as harness text (line 2).
        SlashCommand(
            line_number=1,
            entry_id="u-0001",
            session_id="session-h",
            timestamp="2026-03-03T09:00:00.000Z",
            command_name="/model",
            arguments="example-model",
            command_type="local",
        ),
        # A command that expands into a prompt (a skill or custom command)
        # writes its message tag first. The arguments are kept as typed; the
        # prompt it expanded into (line 4) is not the person's words.
        SlashCommand(
            line_number=3,
            entry_id="u-0003",
            session_id="session-h",
            timestamp="2026-03-03T09:01:00.000Z",
            command_name="/example-skill",
            arguments="write the example  twice",
            command_type="prompt",
        ),
        # No arguments tag at all: no arguments, as opposed to empty ones.
        SlashCommand(
            line_number=5,
            entry_id="u-0005",
            session_id="session-h",
            timestamp="2026-03-03T09:02:00.000Z",
            command_name="/example-plugin:review",
            arguments=None,
            command_type="prompt",
        ),
        # Near miss: a prompt that mentions the tag part-way through.
        TypedPrompt(
            line_number=6,
            entry_id="u-0006",
            session_id="session-h",
            timestamp="2026-03-03T09:03:00.000Z",
            text="What does the <command-name> tag in the example log mean?",
            image_count=0,
        ),
        # Line 7 is on a subagent's sidechain, so the person did not type it.
        SlashCommand(
            line_number=8,
            entry_id="u-0008",
            session_id="session-h",
            timestamp="2026-03-03T09:05:00.000Z",
            command_name="/compact",
            arguments="",
            command_type="local",
        ),
    ]
    assert result.actions[0].kind == "slash_command"
    assert result.actions[0].rule == "slash_command_from_command_tags"
    assert result.unfamiliar_entries == []


def test_permission_decisions_keep_apart_approving_once_approving_always_and_dismissing() -> None:
    result = parse_human_actions(FIXTURES / "permission_decisions.jsonl")

    assert result.actions == [
        ToolCallApproval(
            line_number=2,
            entry_id="u-0002",
            session_id="session-p",
            timestamp="2026-03-04T09:00:05.000Z",
            kind="tool_call_approval_once",
            tool_call_id="toolu_example_21",
            tool_name="Bash",
            permission_source="user_temporary",
            grant_scope="once",
            rule_source=None,
        ),
        # "Always allow": the person added a standing rule.
        ToolCallApproval(
            line_number=4,
            entry_id="u-0004",
            session_id="session-p",
            timestamp="2026-03-04T09:01:07.000Z",
            kind="tool_call_approval_always",
            tool_call_id="toolu_example_22",
            tool_name="Edit",
            permission_source="user_permanent",
            grant_scope=None,
            rule_source="localSettings",
        ),
        # Line 6 was allowed by configuration and line 8 refused by a hook:
        # neither asked the person.
        PermissionPromptDismissal(
            line_number=10,
            entry_id="u-0010",
            session_id="session-p",
            timestamp="2026-03-04T09:04:09.000Z",
            tool_call_id="toolu_example_25",
            tool_name="Bash",
        ),
        # Some versions write no grant scope for a one-off approval.
        ToolCallApproval(
            line_number=12,
            entry_id="u-0012",
            session_id="session-p",
            timestamp="2026-03-04T09:05:04.000Z",
            kind="tool_call_approval_once",
            tool_call_id="toolu_example_26",
            tool_name="Bash",
            permission_source="user_temporary",
            grant_scope=None,
            rule_source=None,
        ),
    ]
    approval = result.actions[0]
    assert isinstance(approval, ToolCallApproval)
    assert approval.decision == "approve"
    assert approval.rule == "approval_from_permission_decision"
    # A source the rules do not know is reported, not guessed at.
    assert result.unfamiliar_entries == [
        UnfamiliarEntry(
            line_number=13, entry_id="u-0013", reason="unknown permission decision source 'example_future_source'"
        ),
    ]


def test_a_refusal_with_permission_source_user_reject_is_a_rejection_counted_once() -> None:
    # Claude Code 2.1.326 writes source "user_reject" when the person refuses
    # a call at the permission prompt. It is a known source, not unfamiliar.
    result = parse_human_actions(FIXTURES / "user_reject_decisions.jsonl")

    assert result.actions[0] == ToolCallRejection(
        line_number=2,
        entry_id="u-0002",
        session_id="session-r",
        timestamp="2026-04-02T10:00:09.000Z",
        tool_call_id="toolu_example_31",
        tool_name="Write",
        feedback="Write it somewhere else.",
        content_block=0,
    )
    # The rejection text found it first, so the decision is not counted again.
    lines_with_an_action = [action.line_number for action in result.actions]
    assert lines_with_an_action.count(2) == 1
    assert result.unfamiliar_entries == []


def test_a_user_reject_decision_is_a_rejection_even_when_the_text_is_unfamiliar() -> None:
    # The decision alone names the person, so a change in the refusal's
    # wording does not make the rejection disappear.
    result = parse_human_actions(FIXTURES / "user_reject_decisions.jsonl")

    assert result.actions[1] == ToolCallRejection(
        line_number=4,
        entry_id="u-0004",
        session_id="session-r",
        timestamp="2026-04-02T10:01:04.000Z",
        tool_call_id="toolu_example_32",
        tool_name="Bash",
        feedback=None,
        rule="rejection_from_permission_decision",
    )
    # Read from the line's permission decision, not from one block, so it has no content block.
    assert result.actions[1].content_block is None
    assert result.actions[1].decision == "reject"
    assert len(result.actions) == 2


def test_answers_to_the_agents_questions_and_plan_approvals_are_found() -> None:
    result = parse_human_actions(FIXTURES / "questions_and_plans.jsonl")

    assert result.actions == [
        # The answer dialog also writes a one-off approval; the answer is the
        # action, so the approval is not counted a second time.
        QuestionAnswer(
            line_number=2,
            entry_id="u-0002",
            session_id="session-q",
            timestamp="2026-03-05T09:00:30.000Z",
            tool_call_id="toolu_example_31",
            question_count=2,
            answers=("Blue", "Somewhere in between, please"),
            content_block=0,
        ),
        # Declining to answer is a refusal of the question tool.
        ToolCallRejection(
            line_number=4,
            entry_id="u-0004",
            session_id="session-q",
            timestamp="2026-03-05T09:01:20.000Z",
            tool_call_id="toolu_example_32",
            tool_name="AskUserQuestion",
            feedback=None,
            content_block=0,
        ),
        PlanApproval(
            line_number=6,
            entry_id="u-0006",
            session_id="session-q",
            timestamp="2026-03-05T09:02:40.000Z",
            tool_call_id="toolu_example_33",
            content_block=0,
        ),
        # Rejecting a plan is a refusal of the plan tool, with feedback.
        ToolCallRejection(
            line_number=8,
            entry_id="u-0008",
            session_id="session-q",
            timestamp="2026-03-05T09:03:30.000Z",
            tool_call_id="toolu_example_34",
            tool_name="ExitPlanMode",
            feedback="Make the example plan shorter.",
            content_block=0,
        ),
        # Line 10 is near miss: a command whose output begins with the plan
        # approval words is not a plan approval.
    ]
    plan_approval = result.actions[2]
    assert isinstance(plan_approval, PlanApproval)
    assert plan_approval.decision == "approve"
    assert plan_approval.rule == "plan_approval_from_tool_result"
    assert result.actions[0].rule == "question_answer_from_tool_result"
    assert result.unfamiliar_entries == []


def test_prompts_typed_while_the_agent_was_busy_are_found_in_queued_attachments() -> None:
    # A prompt typed while the agent is working is queued and reaches the
    # model inside an attachment entry, not a user entry.
    result = parse_human_actions(FIXTURES / "queued_prompts.jsonl")

    assert result.actions == [
        TypedPrompt(
            line_number=1,
            entry_id="u-0001",
            session_id="session-r",
            timestamp="2026-03-06T09:00:00.000Z",
            text="Write the example module.",
            image_count=0,
        ),
        # The time is when the person queued it, not when it was delivered.
        QueuedPrompt(
            line_number=3,
            entry_id="t-0003",
            session_id="session-r",
            timestamp="2026-03-06T09:00:20.000Z",
            text="Also update the example readme.",
            image_count=0,
        ),
        QueuedPrompt(
            line_number=4,
            entry_id="t-0004",
            session_id="session-r",
            timestamp="2026-03-06T09:00:40.000Z",
            text="Match this example layout.",
            image_count=1,
        ),
        # Lines 5 to 9: a task notification, a message from another session,
        # a queued reminder with no origin, a meta prompt and another kind of
        # attachment. None is the person typing.
    ]
    assert result.actions[1].rule == "queued_prompt_from_attachment"
    assert result.unfamiliar_entries == []


def test_prompts_a_hook_blocked_are_found_with_the_text_that_was_queued() -> None:
    # The prompt gate blocks a prompt in a UserPromptSubmit hook. No user
    # entry is written; a queued copy and a warning are.
    result = parse_human_actions(FIXTURES / "blocked_prompts.jsonl")

    assert result.actions == [
        BlockedPrompt(
            line_number=2,
            entry_id="s-0002",
            session_id="session-s",
            timestamp="2026-03-07T09:00:00.200Z",
            text="Start the example task.",
        ),
        # Line 4 is another warning, not a blocked prompt.
        TypedPrompt(
            line_number=7,
            entry_id="u-0007",
            session_id="session-s",
            timestamp="2026-03-07T09:02:00.020Z",
            text="Second example prompt.",
            image_count=0,
        ),
        # The prompt queued before line 7 was delivered, so it is not the
        # text of this blocked prompt; no queued text is left, so none is
        # given rather than a wrong one.
        BlockedPrompt(
            line_number=8,
            entry_id="s-0008",
            session_id="session-s",
            timestamp="2026-03-07T09:03:00.000Z",
            text=None,
        ),
    ]
    assert result.actions[0].rule == "blocked_prompt_from_hook_warning"
    assert result.unfamiliar_entries == []


def test_prompts_sent_through_the_sdk_are_kept_apart_from_typed_prompts() -> None:
    # Whether a prompt a program sent counts as the person is undecided, so
    # it is its own kind rather than a typed prompt or nothing.
    result = parse_human_actions(FIXTURES / "sdk_prompts.jsonl")

    assert result.actions == [
        # An app that drives Claude Code through the SDK sets promptSource to
        # "sdk" on prompts the person typed; the origin says it was a person.
        TypedPrompt(
            line_number=1,
            entry_id="u-0001",
            session_id="session-t",
            timestamp="2026-03-08T09:00:00.000Z",
            text="An example prompt typed in an app that drives Claude Code.",
            image_count=0,
        ),
        SdkPrompt(
            line_number=2,
            entry_id="u-0002",
            session_id="session-t",
            timestamp="2026-03-08T09:01:00.000Z",
            text="An example prompt a program sent.",
            image_count=0,
        ),
        # Lines 3 to 7 name another sender in turnOrigin and have no origin:
        # none is the person, and line 7's sender is reported below.
        # An older entry with neither field is still judged by its text.
        TypedPrompt(
            line_number=8,
            entry_id="u-0008",
            session_id="session-t",
            timestamp="2026-03-08T09:07:00.000Z",
            text="An example prompt from an older Claude Code.",
            image_count=0,
        ),
        SdkPrompt(
            line_number=9,
            entry_id="u-0009",
            session_id="session-t",
            timestamp="2026-03-08T09:08:00.000Z",
            text="A second example prompt a program sent.",
            image_count=0,
        ),
    ]
    assert result.actions[1].rule == "is_sdk_prompt"
    assert result.unfamiliar_entries == [
        UnfamiliarEntry(line_number=7, entry_id="u-0007", reason="unknown turn origin 'example-future-turn-origin'"),
    ]


def test_a_change_of_permission_mode_between_the_persons_prompts_is_found() -> None:
    result = parse_human_actions(FIXTURES / "permission_modes.jsonl")

    changes = [action for action in result.actions if isinstance(action, PermissionModeChange)]
    assert changes == [
        # Seen on the prompt after the change, with that prompt's place.
        PermissionModeChange(
            line_number=3,
            entry_id="u-0003",
            session_id="session-m",
            timestamp="2026-03-09T09:02:00.000Z",
            from_mode="default",
            to_mode="plan",
        ),
        # Line 4 was sent by a program, so its mode is not compared.
        PermissionModeChange(
            line_number=5,
            entry_id="u-0005",
            session_id="session-m",
            timestamp="2026-03-09T09:04:00.000Z",
            from_mode="plan",
            to_mode="acceptEdits",
        ),
        # Line 6 records no mode, so line 7 is compared with line 5.
    ]
    # The change comes just before the prompt it was seen on.
    kinds = [action.kind for action in result.actions]
    assert kinds[2:4] == ["permission_mode_change", "typed_prompt"]
    assert changes[0].rule == "permission_mode_change_between_prompts"


def test_text_the_harness_wrote_is_not_a_human_action() -> None:
    # Meta entries, command output, injected reminders, task notifications,
    # tool results, a tool failure, a compaction summary and a subagent's
    # instructions all sit in "user" entries, and none of them was typed by
    # the person.
    result = parse_human_actions(FIXTURES / "harness_lookalikes.jsonl")

    assert result.actions == []
    assert result.unfamiliar_entries == []


def test_an_action_read_from_one_tool_result_holds_that_blocks_place_so_two_on_one_line_differ(
    tmp_path: Path,
) -> None:
    rejected = "The user doesn't want to proceed with this tool use. The tool use was rejected."
    calls = [
        {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {}},
        {"type": "tool_use", "id": "toolu_2", "name": "Edit", "input": {}},
    ]
    content = [
        # Not a tool result, but Claude Code numbered it, so the results are blocks 1 and 2.
        {"type": "text", "text": "Synthetic text beside the results."},
        {"type": "tool_result", "tool_use_id": "toolu_1", "is_error": True, "content": rejected},
        {"type": "tool_result", "tool_use_id": "toolu_2", "is_error": True, "content": rejected},
    ]
    lines = [
        {"type": "assistant", "uuid": "a-1", "sessionId": "s", "message": {"content": calls}},
        {"type": "user", "uuid": "u-2", "sessionId": "s", "message": {"content": content}},
    ]
    transcript = tmp_path / "two_rejections.jsonl"
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))

    result = parse_human_actions(transcript)

    places = []
    for action in result.actions:
        assert isinstance(action, ToolCallRejection)
        places.append((action.line_number, action.kind, action.tool_name, action.content_block))
    assert places == [(2, "tool_call_rejection", "Bash", 1), (2, "tool_call_rejection", "Edit", 2)]


def test_an_action_read_from_the_line_as_a_whole_has_no_content_block() -> None:
    for fixture in ["typed_prompts.jsonl", "interruptions.jsonl", "permission_decisions.jsonl", "shell_commands.jsonl"]:
        for action in parse_human_actions(FIXTURES / fixture).actions:
            if getattr(action, "rule", None) == "interruption_from_tool_result":
                continue
            assert getattr(action, "content_block", None) is None, (fixture, action.kind)


def test_a_prompt_relayed_from_elsewhere_and_prompts_an_app_wrapped_are_kinds_of_their_own() -> None:
    result = parse_human_actions(FIXTURES / "relayed_and_side_sessions.jsonl")

    kinds = []
    for action in result.actions:
        kinds.append((action.line_number, action.kind, getattr(action, "wrapper", None)))
    assert kinds == [
        (1, "typed_prompt", None),
        # textNotTyped: the person's words, sent from somewhere other than this prompt box.
        (2, "relayed_prompt", None),
        (3, "relayed_prompt", "wake"),
        # An app composed these around the person's words.
        (4, "wrapped_prompt", "artifact-view-context"),
        (5, "wrapped_prompt", "pasted_content"),
        (6, "wrapped_prompt", "create-pr-command"),
        # A tag that only begins like a wrapper's is a typed prompt.
        (7, "typed_prompt", None),
        # Lines 8 to 10 are an agent and the harness, and lines 11 to 13 bookkeeping.
    ]
    assert result.actions[1] == RelayedPrompt(
        line_number=2,
        entry_id="u-0002",
        session_id="session-r",
        timestamp="2026-03-10T09:02:00.000Z",
        text="An example prompt relayed from another app.",
        image_count=0,
        wrapper=None,
    )
    assert result.actions[1].rule == "is_relayed_prompt"
    assert isinstance(result.actions[3], WrappedPrompt)
    assert result.actions[3].rule == "is_wrapped_prompt"
    assert result.unfamiliar_entries == []


def write_lines(transcript: Path, lines: list[dict[str, object]]) -> Path:
    """Write made-up entries as one transcript, making its folders; return its path."""
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return transcript


def prompt_entry(entry_id: str, session_id: str, minute: int) -> dict[str, object]:
    """A made-up prompt the person typed, in the shape Claude Code writes."""
    return {
        "type": "user",
        "uuid": entry_id,
        "sessionId": session_id,
        "timestamp": f"2026-03-11T09:{minute:02d}:00.000Z",
        "origin": {"kind": "human"},
        "message": {"role": "user", "content": f"Example prompt {entry_id}."},
    }


def test_an_entry_copied_from_the_session_a_session_was_forked_from_is_counted_only_where_it_was_written(
    tmp_path: Path,
) -> None:
    # A forked or side session's file starts with copies of its parent's
    # entries, each still naming the parent's session.
    parent = write_lines(tmp_path / "project" / "parent-session.jsonl", [prompt_entry("u-1", "parent-session", 1)])
    fork = write_lines(
        tmp_path / "project" / "fork-session.jsonl",
        [prompt_entry("u-1", "parent-session", 1), prompt_entry("u-2", "fork-session", 2)],
    )

    found = []
    for transcript in (parent, fork):
        for action in parse_human_actions(transcript).actions:
            found.append((transcript.stem, action.entry_id))

    assert found == [("parent-session", "u-1"), ("fork-session", "u-2")]
    assert parse_human_actions(fork).unfamiliar_entries == []


def test_a_parse_names_the_session_and_uuid_of_each_entry_it_counts_and_none_it_takes_for_a_copy(
    tmp_path: Path,
) -> None:
    # Readers of several transcripts use these to count an entry kept in two
    # files once. Every entry the file counts is named, with or without an
    # action, and a copy from another session is not.
    fork = write_lines(
        tmp_path / "project" / "fork-session.jsonl",
        [
            prompt_entry("u-1", "parent-session", 1),
            prompt_entry("u-2", "fork-session", 2),
            {"type": "assistant", "uuid": "a-3", "sessionId": "fork-session", "message": {"content": []}},
            {"type": "user", "sessionId": "fork-session", "message": {"content": "An entry with no uuid."}},
        ],
    )

    result = parse_human_actions(fork)

    assert result.counted_entries_by_line == {2: ("fork-session", "u-2"), 3: ("fork-session", "a-3")}


def test_a_subagents_transcript_belongs_to_the_session_in_the_folder_above_it(tmp_path: Path) -> None:
    # Claude Code keeps a subagent's transcript in <session>/subagents/, and
    # its entries name that session, so none of them is a copy.
    subagent = write_lines(
        tmp_path / "project" / "main-session" / "subagents" / "agent-a1.jsonl",
        [prompt_entry("u-1", "other-session", 1), prompt_entry("u-2", "main-session", 2)],
    )

    entry_ids = []
    for action in parse_human_actions(subagent).actions:
        entry_ids.append(action.entry_id)

    assert entry_ids == ["u-2"]


def test_a_transcript_holding_no_entry_of_the_session_its_name_says_keeps_every_entry(tmp_path: Path) -> None:
    # Claude Code names a transcript for its session. A file named otherwise
    # gives no way to tell a copy from the original, so nothing is dropped.
    renamed = write_lines(
        tmp_path / "renamed.jsonl", [prompt_entry("u-1", "session-a", 1), prompt_entry("u-2", "session-b", 2)]
    )

    entry_ids = []
    for action in parse_human_actions(renamed).actions:
        entry_ids.append(action.entry_id)

    assert entry_ids == ["u-1", "u-2"]


def line_nested_too_deep_to_read(innermost: str = "0") -> str:
    """A JSON line nested so deep that Python's reader raises RecursionError rather than reading it."""
    return "[" * 200_000 + innermost + "]" * 200_000 + "\n"


def test_a_line_nested_too_deep_to_read_is_reported_as_unreadable_and_parsing_continues(tmp_path: Path) -> None:
    transcript = write_lines(tmp_path / "session-a.jsonl", [prompt_entry("u-1", "session-a", 1)])
    with transcript.open("a") as transcript_file:
        transcript_file.write(line_nested_too_deep_to_read())
        transcript_file.write(json.dumps(prompt_entry("u-3", "session-a", 3)) + "\n")

    result = parse_human_actions(transcript)

    entry_ids = []
    for action in result.actions:
        entry_ids.append(action.entry_id)
    assert entry_ids == ["u-1", "u-3"]
    assert result.unfamiliar_entries == [
        UnfamiliarEntry(line_number=2, entry_id=None, reason="line is JSON nested too deep to read")
    ]


def test_a_line_nested_too_deep_to_read_that_names_the_session_does_not_stop_the_search_for_it(
    tmp_path: Path,
) -> None:
    # The cheap search for the session's id finds it in this line, so the line is read.
    transcript = tmp_path / "session-a.jsonl"
    transcript.write_text(
        line_nested_too_deep_to_read('"session-a"') + json.dumps(prompt_entry("u-2", "session-a", 2)) + "\n"
    )

    entry_ids = []
    for action in parse_human_actions(transcript).actions:
        entry_ids.append(action.entry_id)

    assert entry_ids == ["u-2"]
