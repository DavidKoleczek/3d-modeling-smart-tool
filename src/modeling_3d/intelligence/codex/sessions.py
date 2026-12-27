"""Codex session rollout lookup, kept SDK-free so listings check resumability without openai-codex installed."""

import os
from pathlib import Path

# Codex sessions found already, by Codex home: listings ask every second, and Codex keeps a session until it is deleted.
_CODEX_SESSIONS: set[tuple[Path, str]] = set()


def codex_keeps(session_id: str) -> bool:
    """Whether Codex has the session's rollout file where its resume looks for it, by the name Codex gives it."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    if (home, session_id) in _CODEX_SESSIONS:
        return True
    pattern = f"rollout-*-{session_id}*.jsonl*"
    if any(next((home / folder).rglob(pattern), None) for folder in ("sessions", "archived_sessions")):
        _CODEX_SESSIONS.add((home, session_id))
        return True
    return False
