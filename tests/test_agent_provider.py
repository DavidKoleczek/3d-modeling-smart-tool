"""Picks the agent provider and the model with the installed SDKs faked, so it runs on a bare install."""

from importlib.machinery import ModuleSpec
from pathlib import Path

import fakes
import pytest

from modeling_3d import lib
from modeling_3d.capabilities.create_3d_model.record import load_record
from modeling_3d.intelligence import interface
from modeling_3d.schemas import (
    AGENT_PROVIDERS,
    DEFAULT_INTELLIGENCE_MODELS,
    DEFAULT_REASONING_EFFORT,
    MODES,
    AgentProvider,
    Modeling3dError,
)


def only_installed(monkeypatch: pytest.MonkeyPatch, *agent_providers: AgentProvider) -> None:
    modules = {interface.SDK_MODULES[agent_provider] for agent_provider in agent_providers}

    def find_spec(name: str) -> ModuleSpec | None:
        return ModuleSpec(name, None) if name in modules else None

    monkeypatch.setattr(interface, "find_spec", find_spec)


@pytest.mark.parametrize(
    ("providers", "provider"),
    [(AGENT_PROVIDERS, "codex"), (("claude",), "claude"), (("codex",), "codex")],
    ids=["both", "claude", "codex"],
)
@pytest.mark.usefixtures("working_directory")
async def test_every_mode_uses_the_default_provider_model_and_effort(
    monkeypatch: pytest.MonkeyPatch, providers: tuple[AgentProvider, ...], provider: AgentProvider
) -> None:
    only_installed(monkeypatch, *providers)
    monkeypatch.setattr(interface, "resolve_intelligence", lambda *arguments: fakes.FakeIntelligence(fakes.builds))

    await (await lib.create_3d_model("A bear", name="bear")).result()
    await (await lib.rig_3d_model("bear")).result()
    await (await lib.color_3d_model("bear")).result()
    await (await lib.detail_3d_model("bear")).result()

    runs = load_record(Path(".modeling-3d") / "bear").runs
    assert [(run.mode, run.agent_provider, run.model, run.reasoning_effort) for run in runs] == [
        (mode, provider, DEFAULT_INTELLIGENCE_MODELS[provider], DEFAULT_REASONING_EFFORT) for mode in MODES
    ]


@pytest.mark.parametrize(
    ("named", "extras"),
    [
        (None, ["all", "codex", "claude"]),
        ("codex", ["codex"]),
        ("claude", ["claude"]),
    ],
)
@pytest.mark.usefixtures("working_directory")
async def test_a_missing_agent_provider_names_the_install_command(
    monkeypatch: pytest.MonkeyPatch, named: AgentProvider | None, extras: list[str]
) -> None:
    only_installed(monkeypatch)
    monkeypatch.setattr(interface, "repository_url", lambda: "https://example.invalid/modeling-3d")

    with pytest.raises(Modeling3dError) as failure:
        await lib.create_3d_model("A bear", name="bear", agent_provider=named)

    message = str(failure.value)
    assert failure.value.reason == "agent-unavailable"
    assert f'uv tool install "modeling-3d[{extras[0]}] @ git+https://example.invalid/modeling-3d"' in message
    for extra in extras:
        assert f"[{extra}]" in message


@pytest.mark.parametrize("agent_provider", AGENT_PROVIDERS)
def test_every_installed_agent_provider_resolves_to_its_implementation(agent_provider: AgentProvider) -> None:
    pytest.importorskip(interface.SDK_MODULES[agent_provider])

    intelligence = interface.resolve_intelligence(agent_provider, DEFAULT_INTELLIGENCE_MODELS[agent_provider])

    assert type(intelligence).__module__ == f"modeling_3d.intelligence.{agent_provider}.client"
