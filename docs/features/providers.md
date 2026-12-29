# Providers

Model-backed capabilities run through an installed agent provider (`codex` or `claude`) behind the `Intelligence` protocol in `modeling_3d.intelligence.interface`. Deterministic capabilities run with no agent provider installed.

## Agent providers

Install one or both providers via package extras (`[codex]`, `[claude]`, or `[all]`). Each bundles its own runtime and reads credentials from the standard Codex or Claude Code locations, so neither CLI needs to be installed separately.

- `codex`: Uses the [OpenAI Codex SDK](https://github.com/openai/codex/tree/main/sdk/python) with your Codex sign-in (ChatGPT, API key, Bedrock, or Google Cloud) and config. Supports `mid-turn` steering. Sessions live in Codex's store and are copied to the model's `sessions/` directory for inspection; resuming requires Codex's own store.
- `claude`: Uses the [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python) with Claude Code settings and any supported [authentication](https://code.claude.com/docs/en/agent-sdk/quickstart) method. Supports `queued` steering. On Windows, runs shell commands through Git Bash when available and falls back to PowerShell otherwise. Sessions are copied to `sessions/` and can resume from that copy alone.

## Defaults and model selection

- All four stages (`shape`, `rig`, `color`, `detail`) default to `codex`, falling back to `claude` if `codex` is not installed.
- Continuing a session always uses that session's provider.
- Run `modeling-3d list-intelligence-models` to see curated model IDs, default choices per stage, and supported reasoning efforts for your installed providers.
- Model-backed capabilities also accept any other model ID supported by the provider with any reasoning effort supported by that provider (`low`, `medium`, `high`, `xhigh`, `max`, plus `ultra` and `persistent` where supported on `codex`).

## Intelligence protocol

Model-backed capabilities depend only on `modeling_3d.intelligence.interface` and never call an SDK directly:

```python
class Intelligence(Protocol):
    implementation: str
    steering: Steering

    def preflight(self) -> None: ...
    async def start(self, request: AgentRequest) -> AgentRun: ...


class AgentRun(Protocol):
    session_id: str | None

    def events(self) -> AsyncIterator[AgentEvent]: ...
    async def steer(self, message: str, images: list[Path] | None = None) -> None: ...
    async def cancel(self) -> None: ...
    async def result(self) -> AgentResult: ...
```

- `preflight()`: Verifies the provider is configured and raises `Modeling3dError` if not.
- `start(request)`: Starts the agent with the prompt, images, skills, session directory, and optional follow-up callback. Failures after startup return an error in `AgentResult` instead of raising.
- `events()`: Replays native provider events from the start, then streams live until completion.
- `steer(message, images)`: Delivers mid-run guidance according to `Intelligence.steering` (`mid-turn`, `queued`, or `restart`).
- `cancel()`: Stops the run and child processes while keeping the session resumable.

## Python API

In `modeling_3d.lib`:

```python
def list_agent_providers() -> AgentProviders: ...
def list_intelligence_models() -> IntelligenceModels: ...
```

- `list_agent_providers`: Queries each installed runtime for sign-in status (takes a second or two) without exposing email addresses.
- `list_intelligence_models`: Returns curated models, supported reasoning efforts, and default per-stage choices for installed providers.

## CLI

See [CLI overview](../04-cli.md) for exit codes.

- `modeling-3d list-agent-providers`: Prints `AgentProviders` as JSON (exits `0` regardless of sign-in status).
- `modeling-3d list-intelligence-models`: Prints `IntelligenceModels` as JSON.
