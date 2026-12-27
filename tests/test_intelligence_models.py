"""Lists the AI models to pick from, which needs no agent to run."""

import pytest

from modeling_3d import lib
from modeling_3d.capabilities.create_3d_model import intelligence_models
from modeling_3d.schemas import (
    AGENT_PROVIDERS,
    DEFAULT_INTELLIGENCE_MODELS,
    DEFAULT_REASONING_EFFORT,
    INTELLIGENCE_MODELS,
    MODES,
    AgentProvider,
    IntelligenceChoice,
)


@pytest.mark.parametrize(
    ("providers", "provider"),
    [(("claude",), "claude"), (AGENT_PROVIDERS, "codex"), (("codex",), "codex"), ((), "codex")],
    ids=["claude", "both", "codex", "none"],
)
def test_it_offers_the_models_of_the_installed_agent_providers_and_defaults_each_mode_to_its_own_when_installed(
    monkeypatch: pytest.MonkeyPatch, providers: tuple[AgentProvider, ...], provider: AgentProvider
) -> None:
    monkeypatch.setattr(intelligence_models, "installed", lambda agent_provider: agent_provider in providers)

    options = lib.list_intelligence_models()

    assert options.models == [model for model in INTELLIGENCE_MODELS if model.agent_provider in providers]
    assert options.defaults == {
        mode: IntelligenceChoice(
            agent_provider=provider,
            model=DEFAULT_INTELLIGENCE_MODELS[provider],
            reasoning_effort=DEFAULT_REASONING_EFFORT,
        )
        for mode in MODES
    }
