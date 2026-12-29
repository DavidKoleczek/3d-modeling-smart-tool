"""
Run a task on one AI model and keep what it made in `results/<task>/<model>-<effort>/`.

    uv run evaluations/run.py 01-asphalt-super-late-model --model gpt-6.3-astra --reasoning-effort low

A task is a file in `tasks/`: the calls to make to the tool, one after another, each in a fresh session. Running the
same task, model, and effort again replaces that result once every call is done.

The agent works in a new, empty folder in the system's temporary folder. Agents read the instructions of the
repository they are in, so inside this one they would get those for developing the tool, and see other results.
"""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
import shutil
import tempfile
import time
import tomllib
from typing import Annotated, Any

from pydantic import BaseModel, field_validator
import typer

from modeling_3d import lib
from modeling_3d.schemas import IntelligenceModel, ModelCheck, Modeling3dError, ModelMode, ReasoningEffort

HERE = Path(__file__).resolve().parent
TASKS = HERE / "tasks"
RESULTS = HERE / "results"
RESULT = "result.json"
STAGES_DIR = "stages"
STAGES = {
    "shape": ("create-3d-model", lib.create_3d_model),
    "rig": ("rig-3d-model", lib.rig_3d_model),
    "color": ("color-3d-model", lib.color_3d_model),
    "detail": ("detail-3d-model", lib.detail_3d_model),
}


class Budgets(BaseModel):
    """The first call's budgets, which the model keeps for the rest; `none`, as on the command line, is no budget."""

    max_triangles: int | None
    max_draw_calls: int | None
    screen_size: tuple[int, int] | None

    @field_validator("*", mode="before")
    @classmethod
    def none(cls, value: Any) -> Any:
        return None if value == "none" else value


class TaskCall(BaseModel):
    """One call to make to the tool, with any references by their path in tasks/."""

    mode: ModelMode
    prompt: str
    references: list[str] = []


class Task(BaseModel):
    """A file in tasks/. Its seeds are the models in the workspace from the start, by their folders' paths in tasks/."""

    title: str
    name: str
    timeout_seconds: int
    seeds: list[str] = []
    budgets: Budgets
    calls: list[TaskCall]


class Call(BaseModel):
    """One call made to the tool, and the model as it left it."""

    capability: str
    mode: ModelMode
    prompt: str
    references: list[str]
    seconds: float
    input_tokens: int | None
    cached_input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    reply: str
    glb: str
    detail: str | None
    triangles: int
    draw_calls: int | None


class Result(BaseModel):
    """result.json: all that showing a result needs, with the files it names beside it, apart from the references."""

    task: str
    title: str
    name: str
    agent_provider: str
    model: str
    label: str
    reasoning_effort: ReasoningEffort
    budgets: Budgets
    tool_version: str
    finished: datetime
    calls: list[Call]


def main(
    task: Annotated[str, typer.Argument(help="A file in tasks/, without its .toml.")],
    model: Annotated[str, typer.Option(help="An AI model `modeling-3d list-intelligence-models` lists.")],
    reasoning_effort: Annotated[ReasoningEffort, typer.Option()],
) -> None:
    try:
        made = asyncio.run(evaluate(task, model, reasoning_effort))
    except Modeling3dError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    kept = keep(made, RESULTS / task / slug(find_model(model), reasoning_effort))
    typer.echo(f"Kept in {kept}")


async def evaluate(task_name: str, model: str, reasoning_effort: ReasoningEffort) -> Path:
    """Make the task's calls in a new workspace, and return the folder holding the result."""
    task = load_task(task_name)
    intelligence = find_model(model)
    workspace = Path(tempfile.mkdtemp(prefix="modeling-3d-")).resolve()
    made = Path(tempfile.mkdtemp(prefix="modeling-3d-")).resolve()
    typer.echo(f"Working in {workspace}")
    for seed in task.seeds:
        shutil.copytree(TASKS / seed, workspace / ".modeling-3d" / Path(seed).name)
    calls: list[Call] = []
    for asked in task.calls:
        last = len(calls) == len(task.calls) - 1
        earlier = sum(call.mode == asked.mode for call in calls)
        stage = f"{asked.mode}-{earlier + 1}" if earlier else asked.mode
        glb_rel = Path("model.glb") if last else Path(STAGES_DIR) / f"{stage}.glb"
        typer.echo(f"{asked.mode} started at {datetime.now():%H:%M:%S}")
        call = await make_call(task, asked, intelligence, reasoning_effort, workspace, made, glb_rel)
        calls.append(call)
        typer.echo(f"{asked.mode} done in {call.seconds:.0f} s, {call.triangles} triangles")
    shutil.copyfile(workspace / ".modeling-3d" / task.name / "model.py", made / "model.py")
    result = Result(
        task=task_name,
        title=task.title,
        name=task.name,
        agent_provider=intelligence.agent_provider,
        model=intelligence.id,
        label=intelligence.label,
        reasoning_effort=reasoning_effort,
        budgets=task.budgets,
        tool_version=lib.version(),
        finished=datetime.now(UTC),
        calls=calls,
    )
    (made / RESULT).write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    for text in (made / RESULT, made / "model.py"):
        text.write_text(without_path(text.read_text(encoding="utf-8"), workspace), encoding="utf-8", newline="\n")
    return made


async def make_call(
    task: Task,
    asked: TaskCall,
    intelligence: IntelligenceModel,
    reasoning_effort: ReasoningEffort,
    workspace: Path,
    made: Path,
    glb_rel: Path,
) -> Call:
    capability, start = STAGES[asked.mode]
    prompt = asked.prompt.strip()
    budgets = task.budgets.model_dump() if asked is task.calls[0] else {}
    began = time.perf_counter()
    run = await start(
        prompt=prompt,
        name=task.name,
        workspace=workspace,
        references=[TASKS / reference for reference in asked.references],
        agent_provider=intelligence.agent_provider,
        model=intelligence.id,
        reasoning_effort=reasoning_effort,
        timeout_seconds=task.timeout_seconds,
        **budgets,
    )
    with lib.stopped_by_signals(run):
        ended = await run.result()
    seconds = time.perf_counter() - began
    if ended.status != "done":
        raise Modeling3dError(
            f"The {asked.mode} call ended {ended.status}: {ended.error}. Its files are in {workspace}"
        )
    glb = made / glb_rel
    glb.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(run.directory / "model.glb", glb)
    detail = glb.with_name(f"{glb.stem}-detail.png")
    if (run.directory / "model-detail.png").is_file():
        shutil.copyfile(run.directory / "model-detail.png", detail)
    # Every run leaves a check of the model.glb it ends with.
    report = ModelCheck.model_validate_json((run.directory / "checks" / "report.json").read_text(encoding="utf-8"))
    used = usage(task.name, workspace, run.run_id)
    if used.get("input_tokens") is None or used.get("output_tokens") is None:
        typer.echo(f"The {asked.mode} call's tokens were not reported, so its result has none.", err=True)
    return Call(
        capability=capability,
        mode=asked.mode,
        prompt=prompt,
        references=asked.references,
        seconds=round(seconds, 1),
        input_tokens=used.get("input_tokens"),
        cached_input_tokens=used.get("cached_input_tokens"),
        output_tokens=used.get("output_tokens"),
        cost_usd=used.get("cost_usd"),
        reply=ended.text,
        glb=glb_rel.as_posix(),
        detail=detail.relative_to(made).as_posix() if detail.is_file() else None,
        triangles=report.triangles,
        draw_calls=next(
            (check.figures.get("draw_calls") for check in report.checks if check.name == "draw-calls"), None
        ),
    )


def usage(name: str, workspace: Path, run_id: str) -> dict[str, Any]:
    """What the run's session had used when it ended: its tokens, and on claude what they cost."""
    entries = lib.read_3d_model_activity(name, workspace=workspace).entries
    return next((entry.data for entry in reversed(entries) if entry.run_id == run_id and entry.kind == "usage"), {})


def load_task(name: str) -> Task:
    path = TASKS / f"{name}.toml"
    if not path.is_file():
        tasks = ", ".join(sorted(task.stem for task in TASKS.glob("*.toml")))
        raise Modeling3dError(f"No task is named {name}. The tasks are: {tasks}.")
    task = Task.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
    # Found missing here rather than by the call that needs it, after the earlier ones have run.
    for given in [*task.seeds, *(reference for call in task.calls for reference in call.references)]:
        if not (TASKS / given).exists():
            raise Modeling3dError(f"{path.name} names {given}, which is not in {TASKS}.")
    return task


def find_model(model: str) -> IntelligenceModel:
    models = lib.list_intelligence_models().models
    found = next((each for each in models if each.id == model), None)
    if found is None:
        raise Modeling3dError(f"No AI model is named {model}. Pick from: {', '.join(each.id for each in models)}.")
    return found


def slug(model: IntelligenceModel, reasoning_effort: ReasoningEffort) -> str:
    return f"{model.label.lower().replace(' ', '-')}-{reasoning_effort}"


def spellings(path: Path) -> list[str]:
    """How a path may be written in a file: with either slash, and with backslashes escaped."""
    return [str(path).replace("\\", "\\\\"), str(path), path.as_posix()]


def without_path(text: str, workspace: Path) -> str:
    for spelling in spellings(workspace):
        text = text.replace(spelling, "<workspace>")
    return text


def keep(made: Path, kept: Path) -> Path:
    """Move a result into the repository, unless a file in it names a folder of the person who ran it."""
    homes = [spelling.lower().encode() for spelling in spellings(Path.home())]
    for path in made.rglob("*"):
        if not path.is_file():
            continue
        content = path.read_bytes().lower()
        if any(home in content for home in homes):
            typer.echo(f"{path} names your home folder, so nothing was kept. The result is in {made}", err=True)
            raise typer.Exit(1)
    shutil.rmtree(kept, ignore_errors=True)
    kept.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(made, kept)
    return kept


if __name__ == "__main__":
    typer.run(main)
