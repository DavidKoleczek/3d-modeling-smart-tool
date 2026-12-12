`list-intelligence-models` lists the AI models to pick from for `create-3d-model`, each with the
reasoning efforts it takes, and the default each mode runs with when given none of them. The app's
picker offers the same. Pass a pick to `create-3d-model` as `--agent-provider`, `--model`, and `--reasoning-effort`.

```bash
modeling-3d list-intelligence-models
```

```python
from modeling_3d.lib import list_intelligence_models

[model.id for model in list_intelligence_models().models]
```

The models are those of the installed agent providers. `create-3d-model` also takes any other
model the agent provider knows by name, with any reasoning effort that agent provider has.

## Result

JSON on stdout:

```json
{
  "models": [
    {"agent_provider": "claude", "id": "claude-sonnet-5-5", "label": "Sonnet 5.5",
     "reasoning_efforts": ["low", "medium", "high", "xhigh", "max"]},
    {"agent_provider": "claude", "id": "claude-opus-5-5", "label": "Opus 5.5",
     "reasoning_efforts": ["low", "medium", "high", "xhigh", "max"]},
    {"agent_provider": "claude", "id": "claude-fable-5-2", "label": "Fable 5.2",
     "reasoning_efforts": ["low", "medium", "high", "xhigh", "max"]},
    {"agent_provider": "codex", "id": "gpt-6.1-sol", "label": "Sol 6.1",
     "reasoning_efforts": ["low", "medium", "high", "xhigh", "max", "ultra"]},
    {"agent_provider": "codex", "id": "gpt-6-astra", "label": "Astra 6",
     "reasoning_efforts": ["low", "medium", "high", "xhigh", "max", "ultra"]},
    {"agent_provider": "codex", "id": "gpt-6.2-sol", "label": "Sol 6.2",
     "reasoning_efforts": ["low", "medium", "high", "xhigh", "max", "ultra"]},
    {"agent_provider": "codex", "id": "gpt-6.2-astra", "label": "Astra 6.2",
     "reasoning_efforts": ["low", "medium", "high", "xhigh", "max", "ultra"]},
    {"agent_provider": "codex", "id": "gpt-6.3-astra", "label": "Astra 6.3",
     "reasoning_efforts": ["low", "medium", "high", "xhigh", "max", "ultra", "persistent"]}
  ],
  "defaults": {
    "shape": {"agent_provider": "codex", "model": "gpt-6.3-astra", "reasoning_effort": "xhigh"},
    "rig": {"agent_provider": "codex", "model": "gpt-6.3-astra", "reasoning_effort": "xhigh"},
    "color": {"agent_provider": "codex", "model": "gpt-6.3-astra", "reasoning_effort": "xhigh"},
    "detail": {"agent_provider": "codex", "model": "gpt-6.3-astra", "reasoning_effort": "xhigh"}
  }
}
```
