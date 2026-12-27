"""Content-hashed local plugin packaging for Claude Code skills."""

import hashlib
from pathlib import Path
import secrets
import shutil

from modeling_3d.core.skill import DISTRIBUTION
from modeling_3d.intelligence.interface import state_directory

# Claude Code loads skills only from plugins, so a request's skills come as one, which names them `modeling-3d:<name>`.
PLUGIN_NAME = DISTRIBUTION
PLUGIN_HASH_LENGTH = 16


def scratch_directory() -> Path:
    """Where plain completions and cached skill plugins live, sharing a single ~/.claude/projects entry."""
    return state_directory("claude")


def skills_plugin(skill_directories: list[Path]) -> Path:
    """A local plugin holding a copy of every skill in the directories.

    Named by the skills' content, so a written plugin never changes and runs at once can share it. Of two skills with
    one name, the one in the earlier directory is kept.
    """
    skills: dict[str, Path] = {}
    for directory in skill_directories:
        for found in sorted(directory.glob("*/SKILL.md")):
            skills.setdefault(found.parent.name, found.parent)
    digest = hashlib.sha256()
    for name, folder in sorted(skills.items()):
        digest.update(f"{name}\0".encode())
        for path in sorted(each for each in folder.rglob("*") if each.is_file()):
            digest.update(f"{path.relative_to(folder).as_posix()}\0".encode())
            digest.update(path.read_bytes())
    root = scratch_directory() / "plugins" / digest.hexdigest()[:PLUGIN_HASH_LENGTH]
    plugin = root / PLUGIN_NAME
    if plugin.is_dir():
        return plugin
    # Written aside and renamed, so a run never loads half a plugin.
    partial = root.with_name(f"{root.name}.{secrets.token_hex(3)}.tmp")
    (partial / PLUGIN_NAME / "skills").mkdir(parents=True)
    for name, folder in skills.items():
        shutil.copytree(folder, partial / PLUGIN_NAME / "skills" / name)
    try:
        partial.rename(root)
    except OSError:
        # Another run wrote the same plugin first.
        shutil.rmtree(partial, ignore_errors=True)
        if not plugin.is_dir():
            raise
    return plugin
