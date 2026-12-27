"""Detached run process launcher: starts a model run in a separate process group so it outlives the caller."""

import asyncio
from collections.abc import Callable
import json
from pathlib import Path
import subprocess
import sys
import threading
from typing import IO, Any

from pydantic import BaseModel

from modeling_3d.capabilities.create_3d_model.runs import DetachedRun
from modeling_3d.schemas import MODELS_FOLDER, AgentProvider, Modeling3dError, ModelMode, NotGiven, ReasoningEffort

# What starts a detached run, given its request on stdin. Tests swap it for a command that fakes the agent.
BACKGROUND_COMMAND = [sys.executable, "-m", "modeling_3d.capabilities.create_3d_model.background"]


class DetachedRequest(BaseModel):
    """What `start_run` hands the process a detached run runs in."""

    mode: ModelMode
    prompt: str
    name: str
    workspace: Path
    references: list[Path]
    max_triangles: int | NotGiven | None
    max_draw_calls: int | NotGiven | None
    screen_size: tuple[int, int] | NotGiven | None
    resume_session: bool | str
    agent_provider: AgentProvider | None
    model: str | None
    reasoning_effort: ReasoningEffort
    timeout_seconds: int | None
    origin: str | None


async def start_detached(request: DetachedRequest, next_command: Callable[[ModelMode, str, Path], str]) -> DetachedRun:
    report = await asyncio.to_thread(_start_process, request)
    if report.get("error"):
        raise Modeling3dError(report["error"], report.get("reason"), report.get("model"))
    target = request.workspace / MODELS_FOLDER / report["name"]
    return DetachedRun(
        target, report["run_id"], request.origin, next_command(request.mode, report["name"], request.workspace)
    )


def _start_process(request: DetachedRequest) -> dict[str, Any]:
    """Start the process a detached run runs in, and return what it reports once its agent runs or cannot."""
    process = detached_process(BACKGROUND_COMMAND, subprocess.PIPE, subprocess.PIPE)
    # It only starts the run's own process and exits; waited on here so it leaves no zombie.
    threading.Thread(target=process.wait, daemon=True).start()
    assert process.stdin is not None
    assert process.stdout is not None
    with process.stdin:
        process.stdin.write(request.model_dump_json().encode("utf-8"))
    with process.stdout:
        line = process.stdout.readline()
    if not line:
        return {
            "error": "The process that runs the model ended before its agent ran, without saying why. Run the request "
            "without detach to see why.",
            "reason": "start-failed",
            "model": request.name,
        }
    return json.loads(line)


def detached_process(
    command: list[str], stdin: int | IO[Any], stdout: int | IO[Any], environment: dict[str, str] | None = None
) -> subprocess.Popen[bytes]:
    """Start `command` apart from this process's console, session, and job, so ending them leaves it running."""
    if sys.platform != "win32":
        return _popen(command, stdin, stdout, environment, start_new_session=True)
    # A console of its own without a window, which the agent's processes share, so none of them opens one.
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        # Out of the caller's job as well, since a host may end everything in its job when it exits.
        return _popen(command, stdin, stdout, environment, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB)
    except PermissionError:
        # The job allows no breaking away. Hosts built on Node let the children of their children leave it anyway.
        return _popen(command, stdin, stdout, environment, creationflags=flags)


def _popen(
    command: list[str],
    stdin: int | IO[Any],
    stdout: int | IO[Any],
    environment: dict[str, str] | None,
    start_new_session: bool = False,
    creationflags: int = 0,
) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        command,
        stdin=stdin,
        stdout=stdout,
        stderr=subprocess.DEVNULL,
        env=environment,
        start_new_session=start_new_session,
        creationflags=creationflags,
    )
