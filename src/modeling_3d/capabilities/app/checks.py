"""Background check tracker for the app: runs slow Blender checks on worker threads and guards concurrent mutations."""

import asyncio
from collections.abc import Callable
import concurrent.futures
from pathlib import Path
import threading
from typing import Any

from modeling_3d.schemas import MODELS_FOLDER, ModelCheck, Modeling3dError

# How long a call to check a model waits for it. Blender can take longer than a host waits for a call, the first time
# above all, when uv downloads it, so a call returns before then and the view calls again for the same check.
CHECK_WAIT_SECONDS = 20


class CheckRunner:
    """Tracks at most one background check per model directory so view polls attach to the same run."""

    def __init__(self, check_model: Callable[[str, Path], ModelCheck], lock: threading.Lock) -> None:
        self._check_model = check_model
        self._lock = lock
        # By model directory, the check under way, or ended and not yet given to a call.
        self._checks: dict[Path, concurrent.futures.Future[ModelCheck]] = {}

    async def check(self, name: str, workspace: Path) -> dict[str, Any]:
        """Return `{"report": ...}` once the check finishes, or `{"checking": True}` if it is still running."""
        target = workspace / MODELS_FOLDER / name
        with self._lock:
            future = self._checks.get(target)
            if future is None:
                future = self._checks[target] = concurrent.futures.Future()
                threading.Thread(target=self._run, args=(name, workspace, future), daemon=True).start()
        done, _ = await asyncio.to_thread(concurrent.futures.wait, [future], CHECK_WAIT_SECONDS)
        if not done:
            return {"checking": True}
        with self._lock:
            if self._checks.get(target) is future:
                del self._checks[target]
        return {"report": future.result().model_dump(mode="json")}

    def require_not_checking(self, name: str, done: str, workspace: Path) -> None:
        """Refuse while the model's check runs, since it writes into the model's directory and cannot be stopped."""
        target = workspace / MODELS_FOLDER / name
        with self._lock:
            future = self._checks.get(target)
            if future is not None and not future.done():
                raise Modeling3dError(
                    f"Model {name} is being checked in the app, so it cannot be {done} now. Try again once the "
                    "check ends.",
                    "model-busy",
                    name,
                )
            # One that ended unread is of the model as it was, and must not answer for another by its name.
            self._checks.pop(target, None)

    def _run(self, name: str, workspace: Path, future: concurrent.futures.Future[ModelCheck]) -> None:
        try:
            future.set_result(self._check_model(name, workspace))
        except Exception as error:
            future.set_exception(error)
