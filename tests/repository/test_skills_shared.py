"""Every Claude Code skill is also visible to other harnesses.

`.claude/skills/` is the one copy of each skill. Antigravity and Codex read
`.agents/skills/`, so each skill there is a relative symlink back to the
Claude folder: a skill added to one place and not linked would silently
vanish for those tools.
"""

from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def test_every_claude_skill_is_linked_from_agents_skills() -> None:
    claude_skills = REPOSITORY_ROOT / ".claude" / "skills"
    agents_skills = REPOSITORY_ROOT / ".agents" / "skills"
    problems: list[str] = []
    for skill in sorted(claude_skills.iterdir()):
        if not skill.is_dir():
            continue
        link = agents_skills / skill.name
        expected_target = f"../../.claude/skills/{skill.name}"
        if not link.is_symlink():
            problems.append(f"{link} is not a symlink to {expected_target}")
        elif link.readlink().as_posix() != expected_target:
            problems.append(f"{link} points at {link.readlink()}, not {expected_target}")
    assert problems == [], (
        "Link each skill with: ln -s ../../.claude/skills/<name> .agents/skills/<name>\n" + "\n".join(problems)
    )
