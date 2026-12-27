"""Skills provided to a 3D modeling agent, written into a content-hashed directory so runs share them safely."""

import hashlib
from pathlib import Path
import secrets
import shutil
import sys

import yaml

from modeling_3d.capabilities.create_3d_model.agent_setup.constants import AGENT_SKILL, AGENT_SKILL_DESCRIPTION
from modeling_3d.core.skill import skill
from modeling_3d.intelligence.interface import state_root

SKILLS = Path(__file__).parent / "skills"
# What the check skill runs: this install's Python, since `modeling-3d` may not be on the agent's PATH.
CHECK_COMMAND = [sys.executable, "-m", "modeling_3d.cli", "check-3d-model"]
SKILL_HASH_LENGTH = 16


def agent_skills() -> Path:
    """A directory of skills for a model's agent, holding the check's, with the command that runs it from here.

    Named by its content, so a written skill never changes and runs at once can share it.
    """
    command = " ".join(f'"{part}"' if " " in part or "\\" in part else part for part in CHECK_COMMAND)
    frontmatter = yaml.safe_dump(
        {"name": AGENT_SKILL, "description": AGENT_SKILL_DESCRIPTION}, width=1000, sort_keys=False
    )
    body = (SKILLS / "check_skill.md").read_text(encoding="utf-8").format(command=command, skill=skill(AGENT_SKILL))
    text = f"---\n{frontmatter}---\n\n{body}"
    root = state_root() / "skills" / hashlib.sha256(text.encode("utf-8")).hexdigest()[:SKILL_HASH_LENGTH]
    if (root / AGENT_SKILL / "SKILL.md").is_file():
        return root
    # Written aside and renamed, so a run never finds half a skill.
    partial = root.with_name(f"{root.name}.{secrets.token_hex(3)}.tmp")
    (partial / AGENT_SKILL).mkdir(parents=True)
    (partial / AGENT_SKILL / "SKILL.md").write_text(text, encoding="utf-8")
    try:
        partial.rename(root)
    except OSError:
        # Another run wrote the same skill first.
        shutil.rmtree(partial, ignore_errors=True)
        if not (root / AGENT_SKILL / "SKILL.md").is_file():
            raise
    return root
