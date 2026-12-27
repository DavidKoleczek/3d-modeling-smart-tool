"""End-to-end pipeline across shape, rig, color, and detail modes with a scripted agent."""

import json
from pathlib import Path

from fakes import SESSION, FakeIntelligence, builds, builds_nothing, record_of, run_to_end
import pytest
from typer.testing import CliRunner

from modeling_3d import lib
from modeling_3d.capabilities.create_3d_model.agent_setup import constants
from modeling_3d.cli import app
from modeling_3d.intelligence import interface
from modeling_3d.schemas import Modeling3dError

runner = CliRunner()
pytestmark = pytest.mark.usefixtures("working_directory")


async def test_rig_color_and_detail_pipeline_inherits_budgets_and_preserves_prior_stages() -> None:
    _, created, _, _ = await run_to_end(name="bear", max_triangles=2000, max_draw_calls=2, screen_size=(40, 240))

    rigging = FakeIntelligence(builds)
    rig_run = await lib.rig_3d_model("Bear", intelligence=rigging)
    rig_events = [event async for event in rig_run.events()]
    rig_result = await rig_run.result()

    coloring = FakeIntelligence(builds)
    color_run = await lib.color_3d_model("bear", intelligence=coloring)
    color_events = [event async for event in color_run.events()]
    color_result = await color_run.result()

    detailing = FakeIntelligence(builds)
    detail_run = await lib.detail_3d_model("bear", "Add wear", intelligence=detailing)
    detail_events = [event async for event in detail_run.events()]
    detail_result = await detail_run.result()

    _, _, reshaping, _ = await run_to_end(prompt="Taller", name="bear")
    recoloring = FakeIntelligence(builds)
    await (await lib.color_3d_model("bear", intelligence=recoloring)).result()

    assert (rig_events[0].data["mode"], color_events[0].data["mode"], detail_events[0].data["mode"]) == (
        "rig",
        "color",
        "detail",
    )
    assert rig_result.next == 'modeling-3d rig-3d-model "<what to change>" --name bear --resume-session true'
    assert color_result.next == 'modeling-3d color-3d-model "<what to change>" --name bear --resume-session true'
    assert detail_result.next == 'modeling-3d detail-3d-model "<what to change>" --name bear --resume-session true'
    assert "its rig" in coloring.runs[0].request.prompt
    assert "its rig, its colors, and its surface detail" in reshaping.runs[0].request.prompt
    assert "its rig and its surface detail" in recoloring.runs[0].request.prompt
    assert "2 draw calls" in rigging.runs[0].request.prompt
    assert "40 to 240 pixels" in detailing.runs[0].request.prompt

    runs = record_of(created.directory).runs
    assert [(entry.mode, entry.prompt) for entry in runs] == [
        ("shape", "A low poly bear"),
        ("rig", ""),
        ("color", ""),
        ("detail", "Add wear"),
        ("shape", "Taller"),
        ("color", ""),
    ]
    assert {(entry.max_triangles, entry.max_draw_calls, entry.screen_size) for entry in runs} == {(2000, 2, (40, 240))}
    activity = lib.read_3d_model_activity("bear")
    requests = [(entry.text, entry.data["mode"]) for entry in activity.entries if entry.kind == "request"]
    assert requests == [
        ("A low poly bear", "shape"),
        ("", "rig"),
        ("", "color"),
        ("Add wear", "detail"),
        ("Taller", "shape"),
        ("", "color"),
    ]


async def test_an_unasked_stage_follows_references_given_to_it_or_an_earlier_run(working_directory: Path) -> None:
    concept = working_directory / "concept.png"
    concept.write_bytes(b"concept")
    await run_to_end(name="bear")
    await run_to_end(name="fox", references=[concept])
    given = FakeIntelligence(builds)
    earlier = FakeIntelligence(builds)
    asked = FakeIntelligence(builds)

    await (await lib.color_3d_model("bear", references=[concept], intelligence=given)).result()
    await (await lib.color_3d_model("fox", intelligence=earlier)).result()
    await (await lib.color_3d_model("fox", "Make it orange", intelligence=asked)).result()

    for intelligence in (given, earlier):
        assert constants.UNASKED["color"].with_references in intelligence.runs[0].request.prompt
    assert constants.UNASKED["color"].with_references not in asked.runs[0].request.prompt


async def test_a_session_continuing_into_another_mode_receives_the_new_mode_instructions_and_budgets() -> None:
    _, created, _, _ = await run_to_end(name="bear", max_draw_calls=2, screen_size=(40, 240))

    rigging = FakeIntelligence(builds)
    await (await lib.rig_3d_model("bear", "The jaw opens", resume_session=True, intelligence=rigging)).result()
    again = FakeIntelligence(builds)
    await (await lib.rig_3d_model("bear", "Wider", resume_session=True, intelligence=again)).result()
    _, _, shaping, _ = await run_to_end(prompt="Taller", name="bear", resume_session=True)
    _, _, fresh, _ = await run_to_end(prompt="Longer", name="bear")

    rig_request = rigging.runs[0].request
    assert rig_request.resume == SESSION
    assert "The jaw opens" in rig_request.prompt
    assert "another stage" in rig_request.prompt
    assert "2 draw calls" in rig_request.prompt
    assert again.runs[0].request.prompt.strip() == "Wider"
    assert "another stage" in shaping.runs[0].request.prompt
    assert "its rig" in fresh.runs[0].request.prompt
    assert [entry.resumed for entry in record_of(created.directory).runs] == [False, True, True, True, False]


@pytest.mark.parametrize(
    ("command", "mode"),
    [("rig-3d-model", "rig"), ("color-3d-model", "color"), ("detail-3d-model", "detail")],
)
def test_the_cli_runs_each_stage_on_a_built_model_and_refuses_missing_or_unbuilt_ones(
    monkeypatch: pytest.MonkeyPatch, command: str, mode: str
) -> None:
    agents = iter([builds_nothing, builds, builds, builds])
    monkeypatch.setattr(interface, "resolve_intelligence", lambda *arguments: FakeIntelligence(next(agents)))
    runner.invoke(app, ["create-3d-model", "A fox", "--name", "fox"])
    runner.invoke(app, ["create-3d-model", "A bear", "--name", "bear"])

    missing = runner.invoke(app, [command, "--name", "wolf"])
    unbuilt = runner.invoke(app, [command, "--name", "fox"])
    unprompted = runner.invoke(app, [command, "--name", "bear"])
    prompted = runner.invoke(app, [command, "Polish it", "--name", "bear"])

    assert isinstance(missing.exception, Modeling3dError)
    assert missing.exception.reason == "no-such-model"
    assert isinstance(unbuilt.exception, Modeling3dError)
    assert (unbuilt.exception.reason, unbuilt.exception.model) == ("not-built", "fox")
    assert f"nothing to {mode}" in str(unbuilt.exception)
    assert unprompted.exit_code == prompted.exit_code == 0, unprompted.output + prompted.output
    first = json.loads(unprompted.stdout.splitlines()[0])
    second = json.loads(prompted.stdout.splitlines()[0])
    assert (first["kind"], first["data"]["mode"], first["data"]["prompt"]) == ("started", mode, "")
    assert (second["kind"], second["data"]["mode"], second["data"]["prompt"]) == ("started", mode, "Polish it")
    assert json.loads(unprompted.stdout.splitlines()[-1])["data"]["next"].startswith(f"modeling-3d {command}")
