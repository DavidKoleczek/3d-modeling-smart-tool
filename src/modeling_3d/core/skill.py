"""Skill: what the tool tells an agent that has decided to drive it."""

from importlib.metadata import metadata
from importlib.metadata import version as distribution_version
from pathlib import Path

from modeling_3d.core.manifest import MANIFEST_PATH, load_manifest
from modeling_3d.schemas import Capability, Modeling3dError

DISTRIBUTION = "modeling-3d"

# One table drives the skill's capability list, so it cannot drift from what the CLI exposes.
# Every capability added to the library gets a row here, naming the capability's own skill:
# the Markdown in its folder's skills, at `capabilities/<name>/skills/skill_<capability>.md`.
CAPABILITIES = (
    Capability(
        "manifest", "Print the tool's manifest as JSON.", model_backed=False, skill="core/skills/skill_manifest.md"
    ),
    Capability(
        "app",
        "Serve the app in a browser page on this machine, where the person creates, changes, and steers models.",
        model_backed=False,
        skill="capabilities/app/skills/skill_app.md",
    ),
    Capability(
        "create-3d-model",
        "Create a 3D model, or change one, as a Blender script, its GLB, and renders; streams events as JSON lines.",
        model_backed=True,
        skill="capabilities/create_3d_model/skills/skill_create_3d_model.md",
    ),
    Capability(
        "rig-3d-model",
        "Rig a built model so it can move: moving parts pivoted and declared, the rest joined, markers placed.",
        model_backed=True,
        skill="capabilities/create_3d_model/skills/skill_rig_3d_model.md",
    ),
    Capability(
        "color-3d-model",
        "Color a built model by role: one material, a palette with a row per scheme, each face on its role's swatch.",
        model_backed=True,
        skill="capabilities/create_3d_model/skills/skill_color_3d_model.md",
    ),
    Capability(
        "detail-3d-model",
        "Paint a built model's surface detail: a grayscale texture from its geometry, on its second UV set.",
        model_backed=True,
        skill="capabilities/create_3d_model/skills/skill_detail_3d_model.md",
    ),
    Capability(
        "check-3d-model",
        "Measure a model's model.glb against its budgets and the workflow, with renders to look at; prints JSON.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_check_3d_model.md",
    ),
    Capability(
        "steer-3d-model",
        "Send a message to the agent working on a model, from any process.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_steer_3d_model.md",
    ),
    Capability(
        "cancel-3d-model",
        "Stop the run working on a model at once, from any process; its session can still be resumed.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_cancel_3d_model.md",
    ),
    Capability(
        "list-3d-models",
        "List the models in a workspace, newest first, with their state, folders, and the one viewed last; prints JSON.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_list_3d_models.md",
    ),
    Capability(
        "read-3d-model-activity",
        "Print a model's summary and its activity: each request, steering message, agent step, and how runs ended.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_read_3d_model_activity.md",
    ),
    Capability(
        "read-3d-model-tool-call",
        "Print one tool call of a model's agent in full: the arguments it was called with and what came back.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_read_3d_model_tool_call.md",
    ),
    Capability(
        "view-3d-model",
        "Record a model as the one viewed last in its workspace and print its summary as JSON.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_view_3d_model.md",
    ),
    Capability(
        "rename-3d-model",
        "Rename a model or move it to another folder, with the records that name it; prints its summary as JSON.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_rename_3d_model.md",
    ),
    Capability(
        "delete-3d-model",
        "Delete a model and everything in its directory, for good, stopping a run working on it first.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_delete_3d_model.md",
    ),
    Capability(
        "create-folder",
        "Make a folder to organize a workspace's models in; prints its name.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_create_folder.md",
    ),
    Capability(
        "move-folder",
        "Rename a folder of models, or move it into another, with everything in it; prints its new name.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_move_folder.md",
    ),
    Capability(
        "delete-folder",
        "Delete a folder and every model in it, for good, stopping the runs working on them first.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_delete_folder.md",
    ),
    Capability(
        "list-intelligence-models",
        "List the AI models and reasoning efforts to pick from for create-3d-model; prints JSON.",
        model_backed=False,
        skill="capabilities/create_3d_model/skills/skill_list_intelligence_models.md",
    ),
    Capability(
        "list-agent-providers",
        "List the agent providers model-backed capabilities run through: installed, signed in, and how; prints JSON.",
        model_backed=False,
        skill="capabilities/agent_providers/skills/skill_list_agent_providers.md",
    ),
    Capability(
        "add-blender-to-path",
        "Make `blender` run an installed Blender from new terminals; building models does not need it.",
        model_backed=False,
        skill="capabilities/blender/skills/skill_add_blender_to_path.md",
    ),
    Capability(
        "mcp",
        "Serve the app over stdio as an MCP App, so a session can show it to the person inline or in a browser.",
        model_backed=False,
        skill="adapters/skills/skill_mcp.md",
    ),
)

# Paths relative to the skill directory. Both ship inside the package, so both resolve after installation.
SKILL_RESOURCES = ("SMART_TOOL.md", "lib.py")


def skill_directory() -> Path:
    """The installed package root, resolved at runtime, where the tool's own files live."""
    return MANIFEST_PATH.parent.resolve()


def version() -> str:
    """The installed package's version, from its metadata."""
    return distribution_version(DISTRIBUTION)


def repository_url() -> str | None:
    """The tool's canonical source, from the package metadata, or None when the package declares none."""
    for entry in metadata(DISTRIBUTION).get_all("Project-URL") or []:
        label, _, url = str(entry).partition(",")
        if label.strip().lower() == "repository":
            return url.strip()
    return None


def capability(name: str) -> Capability:
    """The capability that answers to `name`, as the skill and the CLI both present it."""
    for entry in CAPABILITIES:
        if entry.name == name:
            return entry
    known = ", ".join(entry.name for entry in CAPABILITIES)
    raise Modeling3dError(f"'{name}' is not a capability of this tool. The capabilities are: {known}.")


def skill_resources() -> list[str]:
    """The files the skill lists, as paths relative to the skill directory."""
    return _installed(SKILL_RESOURCES)


def capability_skill_resources(name: str) -> list[str]:
    """The files a capability's skill lists, as paths relative to the skill directory."""
    return _installed(capability(name).resources)


def skill(capability: str | None = None) -> str:
    """The tool's skill, or one capability's skill when named."""
    if capability is None:
        return _tool_skill()
    return _capability_skill(capability)


def _tool_skill() -> str:
    """The tool's skill: the manifest body, the capability list, and where the tool's files are."""
    manifest = load_manifest()
    body = [
        manifest.body,
        "",
        "## Capabilities",
        "",
        f"Each has its own skill: `{manifest.name} <capability> --help`.",
        "",
    ]
    for entry in CAPABILITIES:
        kind = "model-backed" if entry.model_backed else "deterministic"
        body.append(f"- `{entry.name}` [{kind}] -- {entry.summary}")
    return _document(manifest.name, [], manifest.name, body, skill_resources())


def _capability_skill(name: str) -> str:
    """One capability's skill: the same shape as the tool's, scoped to what it takes, returns, and fails on."""
    entry = capability(name)
    tool = load_manifest().name
    # The body and the resources are checked together, so neither can name a file the package does not ship.
    body_path, *resources = _installed((entry.skill, *entry.resources))
    kind = "Model-backed." if entry.model_backed else "Deterministic."
    body = [kind, "", (skill_directory() / body_path).read_text(encoding="utf-8").strip()]
    return _document(
        f"{tool} {entry.name}",
        [f"Part of `{tool}`; `{tool} --help` is the tool's skill."],
        f"{tool} {entry.name}",
        body,
        resources,
    )


def _document(name: str, header: list[str], heading: str, body: list[str], resources: list[str]) -> str:
    """Render one skill, so the tool's and a capability's cannot drift apart in shape."""
    repository = repository_url()
    lines = [f'<skill_content name="{name}">', f"Skill directory: {skill_directory()}"]
    # A caller that can run the tool cannot always read its files, so the canonical source stands in for them.
    if repository:
        lines.append(f"Repository: {repository}")
    lines.append(f"Version: {version()}")
    lines.append("Relative paths in this skill are relative to the skill directory.")
    lines += header
    lines += ["", f"# {heading}", "", *body]
    if resources:
        lines += ["", "<skill_resources>"]
        lines += [f"  <file>{path}</file>" for path in resources]
        lines.append("</skill_resources>")
    lines.append("</skill_content>")
    return "\n".join(lines)


def _installed(paths: tuple[str, ...]) -> list[str]:
    """The given paths, checked against the installed package so a skill can never name a file that is not there."""
    root = skill_directory()
    missing = [path for path in paths if not (root / path).is_file()]
    if missing:
        raise Modeling3dError(
            f"The skill names files that are not in the installed package: {', '.join(missing)}. "
            f"Ship them under {root} or drop them from the skill."
        )
    return list(paths)
