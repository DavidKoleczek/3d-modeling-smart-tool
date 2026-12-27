"""Staged uploads for the app: chunked browser uploads, local file staging, previews, and TTL cleanup."""

import asyncio
import base64
import binascii
import contextlib
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
import uuid

from modeling_3d.schemas import Modeling3dError, StagedReference
from modeling_3d.shared.files import SKIPPED_FOLDERS

# Where references the view sends wait for the request that takes them, shared by every app on this machine. Each upload
# has a folder of its own there, under the view's id for it.
UPLOADS = Path(tempfile.gettempdir()) / "modeling-3d-uploads"
UPLOAD_ID = re.compile(r"[0-9a-f]{16,64}")
# An upload never taken, such as one whose app was killed, is cleared by the next app to start after this long.
UPLOAD_LIFETIME_SECONDS = 24 * 60 * 60
# Image types the view previews inline, up to PREVIEW_BYTES.
PREVIEW_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
PREVIEW_BYTES = 8 * 1024 * 1024
# What a folder staged from this machine leaves out: hidden entries and tool caches.
STAGE_SKIPPED = shutil.ignore_patterns(".*", *SKIPPED_FOLDERS)


class UploadStore:
    """Tracks uploads staged by the app until a model request consumes them or the app closes."""

    def __init__(self, lock: threading.Lock) -> None:
        self._lock = lock
        # Each upload no request took yet, with the local source path it was staged from (None for browser uploads).
        self._uploads: dict[str, Path | None] = {}
        clear_old_uploads(time.time())

    def receive(self, upload: str, path: str, offset: int, data: str) -> int:
        """Write a piece of an upload's file at `offset`, and return how much of the file has arrived."""
        folder = upload_folder(upload)
        parts = re.split(r"[\\/]", path)
        if any(part in ("", ".", "..") or ":" in part or "\0" in part for part in parts):
            raise Modeling3dError(
                f"The reference {path!r} is not a file's name or its path in a folder. Add it again.", "bad-upload"
            )
        try:
            piece = base64.b64decode(data, validate=True)
        except binascii.Error:
            raise Modeling3dError(
                f"The reference {path} did not arrive as base64. Add it again.", "bad-upload"
            ) from None
        target = folder.joinpath(*parts)
        try:
            arrived = target.stat().st_size if target.is_file() else 0
            if offset > arrived:
                raise Modeling3dError(
                    f"A piece of {path} arrived at byte {offset}, but only {arrived} bytes had. Send it from byte "
                    f"{arrived}.",
                    "bad-upload",
                )
            with self._lock:
                self._uploads.setdefault(upload, None)
            target.parent.mkdir(parents=True, exist_ok=True)
            # A piece sent again, after a reply that never came back, lands where it did the first time.
            with target.open("r+b" if offset > 0 else "wb") as file:
                file.seek(offset)
                file.write(piece)
                file.truncate()
                return file.tell()
        except OSError as error:
            raise Modeling3dError(
                f"Could not keep the reference {path}: {error}. Add it again.", "bad-upload"
            ) from None

    def stage(self, path: Path) -> StagedReference:
        """Stage a file or folder on this machine as an upload of its own, with a preview when it is an image."""
        source = path.expanduser().resolve()
        if not source.is_file() and not source.is_dir():
            raise Modeling3dError(
                f"{path} is not a file or a folder on this machine. If it moved, add it again from where it is now.",
                "missing-reference",
            )
        upload = uuid.uuid4().hex
        target = upload_folder(upload) / source.name
        try:
            target.parent.mkdir(parents=True)
            with self._lock:
                self._uploads[upload] = source
            if source.is_dir():
                shutil.copytree(source, target, ignore=STAGE_SKIPPED)
                held = [file for file in target.rglob("*") if file.is_file()]
                size, files, preview = sum(file.stat().st_size for file in held), len(held), None
            else:
                shutil.copy2(source, target)
                size, files = target.stat().st_size, 1
                kind = PREVIEW_TYPES.get(source.suffix.lower())
                preview = (
                    f"data:{kind};base64,{base64.b64encode(target.read_bytes()).decode('ascii')}"
                    if kind and size <= PREVIEW_BYTES
                    else None
                )
        except OSError as error:
            raise Modeling3dError(f"Could not take {path}: {error}. Add it again, or drop it onto the app.") from None
        return StagedReference(
            upload=upload,
            name=source.name,
            path=source,
            kind="folder" if source.is_dir() else "file",
            size=size,
            files=files,
            preview=preview,
        )

    def sources_for(self, uploads: list[str]) -> list[Path]:
        """The local paths that `uploads` were staged from, for remembering as used once sent."""
        with self._lock:
            return [source for upload in uploads if (source := self._uploads.get(upload)) is not None]

    async def clear(self, uploads: list[str]) -> None:
        for upload in uploads:
            await asyncio.to_thread(shutil.rmtree, UPLOADS / upload, True)
            with self._lock:
                self._uploads.pop(upload, None)

    def clear_all(self) -> None:
        with self._lock:
            for upload in self._uploads:
                shutil.rmtree(UPLOADS / upload, ignore_errors=True)
            self._uploads.clear()


def upload_folder(upload: str) -> Path:
    if not UPLOAD_ID.fullmatch(upload):
        raise Modeling3dError(
            f"{upload!r} is not an upload id: name each upload with 16 to 64 lowercase hex digits.", "bad-upload"
        )
    return UPLOADS / upload


def staged(upload: str) -> Path:
    """The file or folder an upload holds, as a reference to work from."""
    folder = upload_folder(upload)
    held = list(folder.iterdir()) if folder.is_dir() else []
    if len(held) != 1:
        raise Modeling3dError(
            f"The upload {upload} holds {'more than one file or folder' if held else 'nothing'}; uploads are cleared "
            "when the app closes. Add the reference again.",
            "bad-upload",
        )
    return held[0]


def clear_old_uploads(now: float) -> None:
    """Clear the uploads apps left behind, such as one that was killed, once they are past their lifetime at `now`."""
    if not UPLOADS.is_dir():
        return
    for folder in UPLOADS.iterdir():
        with contextlib.suppress(OSError):
            if now - folder.stat().st_mtime > UPLOAD_LIFETIME_SECONDS:
                shutil.rmtree(folder, ignore_errors=True)
