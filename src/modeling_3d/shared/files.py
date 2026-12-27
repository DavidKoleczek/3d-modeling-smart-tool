"""Shared filesystem helpers used across capabilities and intelligence providers."""

from pathlib import Path
import tempfile
import time

# Folders never traversed when copying or browsing project references.
SKIPPED_FOLDERS = frozenset({"node_modules", "__pycache__"})

# Windows briefly refuses to open or replace a file another process is reading or replacing.
REPLACE_ATTEMPTS = 20
REPLACE_WAIT_SECONDS = 0.05


def read_atomically(path: Path) -> str:
    """Read UTF-8 text from `path`, waiting out the brief moment another process replaces it on Windows."""
    for _ in range(REPLACE_ATTEMPTS - 1):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            time.sleep(REPLACE_WAIT_SECONDS)
    return path.read_text(encoding="utf-8")


def write_atomically(path: Path, text: str) -> None:
    """Write `text` to a sibling temp file and rename it into place, so concurrent readers never see half a file.

    Retries the replace briefly on Windows `PermissionError` while another process finishes reading `path`.
    """
    temporary: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as file:
            temporary = Path(file.name)
            file.write(text)
        for attempt in range(REPLACE_ATTEMPTS):
            try:
                temporary.replace(path)
                return
            except PermissionError:
                if attempt == REPLACE_ATTEMPTS - 1:
                    raise
                time.sleep(REPLACE_WAIT_SECONDS)
    except OSError:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise
