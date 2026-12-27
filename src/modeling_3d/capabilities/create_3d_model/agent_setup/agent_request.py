"""Everything a 3D modeling agent is started with: its prompt, budgets, images, skills, workspace, and follow-up hook."""

from collections.abc import Awaitable, Callable
from pathlib import Path

from modeling_3d.capabilities.create_3d_model.agent_setup import prompting
from modeling_3d.capabilities.create_3d_model.references import attached
from modeling_3d.intelligence.schemas import AgentRequest, HostWorkspace
from modeling_3d.schemas import ModelMode, ModelRunRecord, NotGiven, ReasoningEffort

# The agent's own timeout outlasts the run's, so the run is what stops it and can say it timed out.
AGENT_TIMEOUT_GRACE_SECONDS = 60


def agent_request(
    run: ModelRunRecord,
    target: Path,
    workspace: Path,
    resumed: ModelRunRecord | None,
    created: bool,
    kept: list[ModelMode],
    referenced: bool,
    requested_triangles: int | NotGiven | None,
    requested_draw_calls: int | NotGiven | None,
    requested_screen_size: tuple[int, int] | NotGiven | None,
    model: str,
    reasoning_effort: ReasoningEffort,
    timeout_seconds: int | None,
    skills: Path,
    follow_up: Callable[[], Awaitable[str | None]],
) -> AgentRequest:
    """Assemble the provider-agnostic `AgentRequest` for a model run."""
    if resumed is not None and resumed.mode == run.mode:
        # The session has the model's budgets already, so it hears only those this request sets.
        budgets = prompting.changed_budgets_block(
            run.mode, requested_triangles, requested_draw_calls, requested_screen_size
        )
    else:
        # A session going on in another mode has the budgets, but not how this mode keeps to them.
        budgets = prompting.budgets_block(run.mode, run.max_triangles, run.max_draw_calls, run.screen_size)
    return AgentRequest(
        prompt=prompting.prompt(run, target, workspace, budgets, resumed, created, kept, referenced),
        model=model,
        images=[target / path for path in run.references if attached(path)],
        # The project's top-level directory, so the agent finds its context and instructions there; the prompt
        # keeps what it writes in the model's directory.
        workspace=HostWorkspace(path=workspace),
        writable=True,
        reasoning_effort=reasoning_effort,
        timeout_seconds=None if timeout_seconds is None else timeout_seconds + AGENT_TIMEOUT_GRACE_SECONDS,
        resume=resumed.session_id if resumed is not None else None,
        session_directory=target / "sessions",
        skill_directories=[skills],
        follow_up=follow_up,
    )
