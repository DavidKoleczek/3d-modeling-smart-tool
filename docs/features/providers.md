# Providers

Model-backed capabilities run an AI agent through an installed agent provider (`codex` or `claude`) behind the `Intelligence` protocol in `modeling_3d.intelligence.interface`. Deterministic capabilities load and run with no agent provider installed.

## Agent providers

Install one or both agent providers via optional package extras (`codex`, `claude`, or `all`). Each provider bundles its own runtime (`codex.exe` / `claude.exe`) and reads sign-in credentials from where Codex or Claude Code stores them, so neither CLI needs to be installed separately.

- `codex`: Built on the [OpenAI Codex SDK](https://github.com/openai/codex/tree/main/sdk/python). Uses Codex sign-in (ChatGPT, API key, Amazon Bedrock, or Google Cloud) and configuration. Steering is `mid-turn`. Writable workspaces run without a sandbox or approval prompts so tools such as Blender can write outside the workspace, and the user-question tool is disabled. Skills are injected for the run's lifetime via `skills/extraRoots/set`, writing nothing into the workspace. Sessions are stored where Codex keeps them and copied to the model's `sessions/` after each turn (resuming requires Codex's own store). Plain completions run read-only in `<state-dir>/codex`.
- `claude`: Built on the [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python). Uses Claude Code user, project, and local settings and any supported [authentication](https://code.claude.com/docs/en/agent-sdk/quickstart) method. Steering is `queued`. Agents receive only the file and shell tools needed (no `AskUserQuestion`). On Windows, Bash runs through Git Bash when installed where Claude Code expects it, falling back to Claude Code's `PowerShell` tool otherwise. Skills are loaded as a local `modeling-3d` plugin with the `Skill` tool enabled. Sessions are copied to the model's `sessions/` and can resume from that copy alone. Plain completions run in `<state-dir>/claude`.

Implementation layout:

- `capabilities/create_3d_model/agent_setup/agent_request.py`: Builds the `AgentRequest` (prompt, references, skills, and check follow-up).
- `intelligence/codex/client.py`: Translates `AgentRequest` into Codex SDK options and drives turns.
- `intelligence/claude/client.py`: Translates `AgentRequest` into Claude Agent SDK options and drives turns.

## Defaults and selection

- All four stages (`shape`, `rig`, `color`, `detail`) in `MODE_AGENT_PROVIDERS` default to `codex` with `gpt-6.3-astra` at `xhigh` reasoning effort (`DEFAULT_REASONING_EFFORT`).
- When a fresh run omits `agent_provider` and the stage's default provider is not installed, selection falls back across installed providers in `AGENT_PROVIDERS` order (`claude`, then `codex`), using that provider's entry in `DEFAULT_INTELLIGENCE_MODELS` (`claude-opus-5-6` for `claude`, `gpt-6.3-astra` for `codex`).
- Continuing an existing session always uses that session's agent provider; naming another raises `provider-mismatch`.
- Naming an uninstalled provider raises `agent-unavailable` with the install command.

## Intelligence models and reasoning efforts

`list-intelligence-models` returns the curated picker list (`INTELLIGENCE_MODELS` in `modeling_3d.schemas`) for installed providers and the default choice per mode:

- Reasoning efforts: `low`, `medium`, `high`, `xhigh` (default), and `max` on both providers; listed `codex` models also accept `ultra`, and `gpt-6.3-astra` accepts `persistent` for long tasks.
- Model-backed capabilities also accept any other model ID supported by the provider, with any reasoning effort in `PROVIDER_REASONING_EFFORTS` for that provider. Unsupported efforts raise `bad-reasoning-effort`.

## Intelligence protocol

Model-backed capabilities depend only on `modeling_3d.intelligence.interface`, never directly on an SDK:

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

- `preflight()` raises `Modeling3dError` naming what to configure when the provider cannot run.
- `start(request)` starts the agent and returns once running. `AgentRequest` carries the prompt, images, model, optional workspace, `skill_directories`, `resume`, `session_directory`, and an optional `follow_up` callback (invoked when a turn ends with nothing queued; returning text continues the same session, returning `None` ends the run). Failures after `start` end the run with `AgentResult.error` instead of raising.
- `events()` replays events from the start and then live until `terminal`. Each `AgentEvent` preserves the provider's native `type` and `data` payload without a forced shared schema.
- `steer(message, images)` delivers mid-run guidance according to `Intelligence.steering` (`mid-turn`, `queued`, or `restart`).
- `cancel()` stops the run and child commands immediately while keeping the session resumable.
- Helper functions in `modeling_3d.intelligence.interface`: `resolve_intelligence`, `select_intelligence` (prefers an injected `intelligence` and falls back to `DEFAULT_INTELLIGENCE_MODELS`), `agent_signed_in_with`, `agent_steps`, `agent_tool_call`, and `can_resume`.

## Python API

In `modeling_3d.lib`:

```python
def list_agent_providers() -> AgentProviders: ...
def list_intelligence_models() -> IntelligenceModels: ...
```

- `list_agent_providers` starts each installed runtime and queries sign-in status (taking a second or two), returning `AgentProviders` (`agent_providers` in `AGENT_PROVIDERS` order, each with `agent_provider`, `installed`, `signed_in`, `signed_in_with` in the runtime's own words without exposing email addresses, and `problem`).
- `list_intelligence_models` returns `IntelligenceModels`: `models` (installed providers' curated `IntelligenceModel` entries with `agent_provider`, `id`, `label`, `reasoning_efforts`) and `defaults` (per-mode `IntelligenceChoice` with `agent_provider`, `model`, `reasoning_effort`).

## CLI

See [CLI overview](../04-cli.md) for exit codes.

### `list-agent-providers`

Prints `AgentProviders` as JSON. Exits `0` whether or not any provider is signed in.

```bash
modeling-3d list-agent-providers
```

### `list-intelligence-models`

Prints `IntelligenceModels` as JSON.

```bash
modeling-3d list-intelligence-models
```
