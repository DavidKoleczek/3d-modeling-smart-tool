import type { CallToolResult } from "@modelcontextprotocol/client";

import type { Appearance } from "@/lib/appearance";
import { AppError, type FailureReason } from "@/lib/errors";
import { app } from "@/lib/host";
import { gotNoAnswer } from "@/lib/restart";

const LIST_TOOL = "list_3d_models";
const VIEW_TOOL = "view_3d_model";
const RENAME_TOOL = "rename_3d_model";
const DELETE_TOOL = "delete_3d_model";
const CREATE_FOLDER_TOOL = "create_folder";
const MOVE_FOLDER_TOOL = "move_folder";
const DELETE_FOLDER_TOOL = "delete_folder";
const SAVE_CLOSED_FOLDERS_TOOL = "save_closed_folders";
const CREATE_TOOL = "create_3d_model";
const RIG_TOOL = "rig_3d_model";
const COLOR_TOOL = "color_3d_model";
const DETAIL_TOOL = "detail_3d_model";
const CHECK_TOOL = "check_3d_model";
const UPLOAD_TOOL = "upload_reference";
const STEER_TOOL = "steer_3d_model";
const CANCEL_TOOL = "cancel_3d_model";
const ACTIVITY_TOOL = "read_3d_model_activity";
const TOOL_CALL_TOOL = "read_3d_model_tool_call";
const LIST_INTELLIGENCE_TOOL = "list_intelligence_models";
const CHOOSE_INTELLIGENCE_TOOL = "choose_intelligence_model";
const LIST_AGENT_PROVIDERS_TOOL = "list_agent_providers";
const READ_SETTINGS_TOOL = "read_app_settings";
const SAVE_SETTINGS_TOOL = "save_app_settings";
const READ_STEPS_TOOL = "read_activity_steps";
const SAVE_STEP_TOOL = "save_activity_step";
const READ_FOLDERS_TOOL = "read_app_folders";
const OPEN_FOLDER_TOOL = "open_app_folder";
const READ_WORKSPACES_TOOL = "read_app_workspaces";
const OPEN_WORKSPACE_TOOL = "open_app_workspace";
const CHOOSE_WORKSPACE_TOOL = "choose_app_workspace";
const FORGET_WORKSPACE_TOOL = "forget_app_workspace";
const CHOOSE_FILES_TOOL = "choose_reference_files";
const STAGE_FILES_TOOL = "stage_reference_files";
const CHOOSE_FOLDER_TOOL = "choose_reference_folder";
const READ_LIBRARY_TOOL = "read_app_library";
const SAVE_PINS_TOOL = "save_app_pins";
const LIST_FOLDER_TOOL = "list_reference_folder";
const KEEP_UPLOAD_TOOL = "keep_upload";
const READ_WINDOWS_APP_TOOL = "read_windows_app";
const CHANGE_WINDOWS_APP_TOOL = "change_windows_app";
const CHECK_FOR_UPDATE_TOOL = "check_for_update";
const INSTALL_UPDATE_TOOL = "install_update";
const INSTALL_AGENT_PROVIDER_TOOL = "install_agent_provider";
const LIST_SKILL_AGENTS_TOOL = "list_skill_agents";
const INSTALL_SKILL_TOOL = "install_skill";
const REMOVE_SKILL_TOOL = "remove_skill";
const MODEL_FILE_PREFIX = "modeling-3d://models/";
const REFERENCE_FILE_PREFIX = "modeling-3d://references/";
// Starting a run waits for its agent to start, which can take a while on a cold machine.
const CREATE_TIMEOUT_MS = 120_000;
// Longer than the server waits on a check before it says the check is still going.
const CHECK_TIMEOUT_MS = 60_000;
// Longer than deleting a model waits for a run it stopped to end, `STOP_WAIT_SECONDS` in models.py.
const DELETE_TIMEOUT_MS = 60_000;
// A folder's models are deleted one after another, each of which may have a run to stop.
const DELETE_FOLDER_TIMEOUT_MS = 10 * 60_000;
// The file dialog waits on the person, who may take a while to choose.
const CHOOSE_TIMEOUT_MS = 30 * 60_000;
// Longer than the Windows app gives the skills CLI to get ready, which can mean downloading Node.js first.
const SKILL_TIMEOUT_MS = 6 * 60_000;
// What a call fails with when the app no longer shows the workspace the view does.
const WORKSPACE_LOST: ReadonlySet<FailureReason | null> = new Set([
  "workspace-changed",
  "no-workspace",
  "no-such-workspace",
]);

// The workspace the view shows, which every call names, so the server refuses one sent as the app switched rather
// than make it in the other workspace; null before one is picked.
let shown: string | null = null;
let lost: () => void = () => {};

/** Name `workspace` in every call from now on. */
export function showWorkspace(workspace: string | null) {
  shown = workspace;
}

/** Call `listener` whenever a call finds the app shows another workspace, none, or one whose folder is gone. */
export function onWorkspaceLost(listener: () => void) {
  lost = listener;
}

/** `ModelStatus` in schemas.py. */
export type ModelStatus =
  "running" | "crashed" | "done" | "failed" | "cancelled" | "timed-out";

/** `ModelMode` in schemas.py: the stage a run works on the model in, each a capability of its own. */
export type ModelMode = "shape" | "rig" | "color" | "detail";

/** `ReasoningEffort` in schemas.py. */
export type ReasoningEffort =
  "low" | "medium" | "high" | "xhigh" | "max" | "ultra" | "persistent";

/** The fields of `ModelRunRecord` in schemas.py that the view reads. */
export type ModelRun = {
  id: string;
  mode: ModelMode;
  /** Empty for a rig, coloring, or detailing left to work it out. */
  prompt: string;
  agent_provider: string;
  model: string;
  reasoning_effort: ReasoningEffort;
  max_triangles: number | null;
  max_draw_calls: number | null;
  /** The smallest and largest the model is on screen, in pixels along its longest side at 1080p. */
  screen_size: [number, number] | null;
  session_id: string | null;
  origin: string | null;
  /** The model's directory as the run worked in it; null for runs from before it was kept. */
  directory?: string | null;
  resumed: boolean;
  started: string;
  finished: string | null;
};

/** `ModelSummary` in schemas.py. */
export type ModelSummary = {
  /** After the folders it is in, with forward slashes, such as `animals/bear`. */
  name: string;
  id: string;
  directory: string;
  created: string;
  updated: string;
  built: string | null;
  /** When its latest check, checks/report.json, was written. */
  checked: string | null;
  status: ModelStatus | null;
  last_run: ModelRun | null;
  /** The latest run with a session, the one a request continues when it resumes. */
  last_session: ModelRun | null;
  /** Whether a run on this machine can continue `last_session`. */
  resumable: boolean;
  files: string[];
  references: string[];
};

/** `ModelListing` in schemas.py. */
export type ModelListing = {
  workspace: string;
  directory: string;
  models: ModelSummary[];
  /** The folders the models are organized in, by name, those with no model included. */
  folders: string[];
  last_viewed: string | null;
  unreadable: string[];
};

/** `ActivityKind` in schemas.py. */
export type ActivityKind =
  | "request"
  | "said"
  | "reasoning"
  | "thought"
  | "composing"
  | "tool"
  | "tool-result"
  | "usage"
  | "steered"
  | "checked"
  | "ended";

/** `ActivityEntry` in schemas.py. */
export type ActivityEntry = {
  time: string;
  run_id: string;
  kind: ActivityKind;
  text: string;
  origin: string | null;
  data: Record<string, unknown>;
};

/** `ModelActivity` in schemas.py. */
export type ModelActivity = {
  model: ModelSummary;
  entries: ActivityEntry[];
  cursor: string;
};

/** `CheckName` in schemas.py. */
export type CheckName =
  | "triangles"
  | "sub-pixel"
  | "round-parts"
  | "buried-faces"
  | "on-screen"
  | "draw-calls"
  | "static-parts"
  | "moving-parts"
  | "skeleton"
  | "markers"
  | "poses"
  | "palette"
  | "face-roles"
  | "emission"
  | "schemes"
  | "detail-texture"
  | "detail-uvs"
  | "detail-colors"
  | "detail-renders";

/** `CHECK_GROUPS` in schemas.py, in the order the report gives them. */
export const CHECK_GROUPS: { group: string; checks: CheckName[] }[] = [
  {
    group: "Shape",
    checks: [
      "triangles",
      "sub-pixel",
      "round-parts",
      "buried-faces",
      "on-screen",
    ],
  },
  {
    group: "Rig",
    checks: [
      "draw-calls",
      "static-parts",
      "moving-parts",
      "skeleton",
      "markers",
      "poses",
    ],
  },
  {
    group: "Color",
    checks: ["palette", "face-roles", "emission", "schemes"],
  },
  {
    group: "Detail",
    checks: ["detail-texture", "detail-uvs", "detail-colors", "detail-renders"],
  },
];

/** `CheckResult` in schemas.py: what one check measured, for whoever reads it to judge. */
export type CheckResult = {
  name: CheckName;
  summary: string;
  skipped: boolean;
  lines: string[];
  figures: Record<string, unknown>;
  /** Its renders, relative to the model's directory. */
  files: string[];
};

/** `ModelCheck` in schemas.py. */
export type ModelCheck = {
  name: string;
  directory: string;
  checked: string;
  glb_sha256: string;
  max_triangles: number | null;
  max_draw_calls: number | null;
  screen_size: [number, number] | null;
  /** In meters, along glTF's x, y, and z. */
  dimensions: [number, number, number];
  bounds: [[number, number, number], [number, number, number]];
  triangles: number;
  mesh_objects: number;
  materials: number;
  checks: CheckResult[];
};

/** `ToolCall` in schemas.py. */
export type ToolCall = {
  name: string;
  input: Record<string, unknown>;
  output: string | null;
  failed: boolean;
};

/** `IntelligenceModel` in schemas.py. */
export type IntelligenceModel = {
  agent_provider: string;
  id: string;
  label: string;
  reasoning_efforts: ReasoningEffort[];
};

/** `IntelligenceChoice` in schemas.py. */
export type IntelligenceChoice = {
  agent_provider: string;
  model: string;
  reasoning_effort: ReasoningEffort;
};

/** `AppIntelligence` in schemas.py. */
export type AppIntelligence = {
  models: IntelligenceModel[];
  defaults: Record<ModelMode, IntelligenceChoice>;
  chosen: Partial<Record<ModelMode, IntelligenceChoice>>;
};

/** `PaneLayout` in schemas.py. */
export type PaneLayout = { size: number | null; open: boolean };

/** `AppLayout` in schemas.py. */
export type AppLayout = { models: PaneLayout; activity: PaneLayout };

/** `DialogSize` in schemas.py: in pixels, null for the dialog's own size that way. */
export type DialogSize = { width: number | null; height: number | null };

/** `FilesView` in schemas.py. */
export type FilesView = "details" | "grid";

/** `FilesSort` in schemas.py: by name, or the latest changed first. */
export type FilesSort = "name" | "latest";

/** `AppSettings` in schemas.py. */
export type AppSettings = {
  theme: "system" | "light" | "dark";
  grid: boolean;
  wireframe: boolean;
  dimensions: boolean;
  rig: boolean;
  surface: boolean;
  appearances: Record<string, Appearance>;
  wide: AppLayout;
  medium: AppLayout;
  /** By dialog, the size the person gave it. */
  dialogs: Record<string, DialogSize>;
  models_view: FilesView;
  models_sort: FilesSort;
  references_view: FilesView;
};

/** `AppSteps` in schemas.py. */
export type AppSteps = {
  /** By model id, the groups of steps in its activity the person opened or closed, and which. */
  steps: Record<string, Record<string, boolean>>;
};

/** `AppFolders` in schemas.py. */
export type AppFolders = {
  settings: string;
  /** Null, as is `models`, before a workspace is picked. */
  workspace: string | null;
  models: string | null;
};

/** `AgentProviderStatus` in schemas.py. */
export type AgentProviderStatus = {
  agent_provider: string;
  installed: boolean;
  signed_in: boolean;
  /** How, in the runtime's own words; null when not signed in. */
  signed_in_with: string | null;
  /** What keeps it from running and how to fix that, worded for an agent; null when it can run. */
  problem: string | null;
};

/** `SkillMode` in schemas.py: how an agent with a folder of its own gets the skill, a link or a copy of its own. */
export type SkillMode = "symlink" | "copy";

/** `WindowsApp` in schemas.py: the Windows app by the clock, when it is what started the server. */
export type WindowsApp = {
  version: string;
  /** The newer version there is to update to. */
  update: string | null;
  updating: boolean;
  start_at_sign_in: boolean;
  /** Its Agent Skill, when it is installed. */
  skill: {
    /** The agents it is for, as the skills CLI names them. */
    agents: string[];
    mode: SkillMode;
  } | null;
};

/** `SkillAgent` in schemas.py: an agent the skills CLI knows, which the Agent Skill can be installed for. */
export type SkillAgent = {
  id: string;
  name: string;
  /** Where it reads its skills from. */
  folder: string;
  /** Whether it reads the shared folder, which always has the skill. */
  shares: boolean;
  /** Whether it is on this computer. */
  detected: boolean;
};

/** `SkillAgents` in schemas.py. */
export type SkillAgents = {
  /** The person's folder, which the agents' folders are in. */
  home: string;
  shared: string;
  agents: SkillAgent[];
  /** The ids of the agents on this computer that have the skill. */
  installed: string[];
};

/** `RecentWorkspace` in schemas.py. */
export type RecentWorkspace = { path: string; missing: boolean };

/** `AppWorkspaces` in schemas.py. */
export type AppWorkspaces = {
  /** Null before one is picked, or once its folder is gone. */
  current: string | null;
  /** Newest first. */
  recent: RecentWorkspace[];
};

/** What a request on a model asks for; a name a model has already changes that model. */
export type ModelRequest = {
  prompt: string;
  name: string;
  /** Left out for the default, or the model's own for a change; null for no budget. */
  max_triangles?: number | null;
  max_draw_calls?: number | null;
  screen_size?: [number, number] | null;
  resume_session?: boolean | string;
  uploads?: string[];
  reference_models?: string[];
} & Partial<IntelligenceChoice>;

/** What a request to rig, color, or detail a built model asks for; it works to the model's own budgets. */
export type BuiltModelRequest = {
  /** Left out, the agent works out what moves, the roles and colors, or what to paint. */
  prompt?: string;
  name: string;
  resume_session?: boolean | string;
  uploads?: string[];
  reference_models?: string[];
} & Partial<IntelligenceChoice>;

/** `ReferenceEntry` in schemas.py: a file or folder on this machine the app offers to work from. */
export type ReferenceEntry = {
  name: string;
  path: string;
  kind: "file" | "folder";
};

/** `FolderReference` in schemas.py: a file in a pinned folder, or in a folder inside it. */
export type FolderReference = ReferenceEntry & {
  /** The folder it is in, by its path in the pinned one, with forward slashes; "" for that one itself. */
  folder: string;
};

/** `ReferenceFolderPage` in schemas.py. */
export type ReferenceFolderPage = {
  entries: FolderReference[];
  /** Where the next page starts; null once everything is listed. */
  after: string | null;
};

/** `StagedReference` in schemas.py; `preview` is a data URL of an image. */
export type StagedReference = ReferenceEntry & {
  upload: string;
  size: number;
  files: number;
  preview: string | null;
};

/** `PinnedReference` in schemas.py. */
export type PinnedReference = {
  path: string;
  kind: "file" | "folder" | "model";
};

/** `PinnedFolder` in schemas.py. */
export type PinnedFolder = { path: string; shows: "files" | "dialog" };

/** `PinnedPrompt` in schemas.py. */
export type PinnedPrompt = { text: string; mode: ModelMode };

/** `AppPins` in schemas.py. */
export type AppPins = {
  references: PinnedReference[];
  folders: PinnedFolder[];
  prompts: PinnedPrompt[];
};

/** `DefaultPrompt` in schemas.py. */
export type DefaultPrompt = {
  with_references: string;
  without_references: string;
};

/** `AppLibrary` in schemas.py. */
export type AppLibrary = AppPins & {
  used: ReferenceEntry[];
  last_prompt: string | null;
  /** The folders of models the person closed in the list, by name. */
  closed_folders: string[];
  default_prompts: Partial<Record<ModelMode, DefaultPrompt>>;
};

/** One of a model's files as the server gives it: base64, with its media type. */
export type ModelFile = { base64: string; mimeType: string };

export const GLB = "model.glb";
const CHECK_REPORT = "checks/report.json";
const RENDER = /^renders\/.+\.(png|jpe?g|webp)$/i;

// The views the agent usually renders, in the order the app shows them; others follow by name.
const VIEWS = ["three_quarter", "front", "side", "back", "top"];

/** The renders the agent left, three-quarter view first. */
export function rendersOf(model: ModelSummary): string[] {
  const rank = (file: string) => {
    const view = VIEWS.indexOf(
      file.replace(/^renders\//, "").replace(/\.\w+$/, ""),
    );
    return view === -1 ? VIEWS.length : view;
  };
  return model.files
    .filter((file) => RENDER.test(file))
    .sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

/** The render a model's thumbnail shows, if the agent has left any. */
export function firstRender(model: ModelSummary): string | undefined {
  return rendersOf(model)[0];
}

function textOf(result: CallToolResult): string {
  return result.content
    .flatMap((block) => (block.type === "text" ? [block.text] : []))
    .join(" ");
}

async function call(
  name: string,
  args: Record<string, unknown>,
  timeout?: number,
): Promise<CallToolResult> {
  let result: CallToolResult;
  try {
    result = await app.callServerTool(
      {
        name,
        arguments: shown === null ? args : { ...args, workspace: shown },
      },
      timeout ? { timeout } : undefined,
    );
  } catch (cause) {
    gotNoAnswer();
    throw cause;
  }
  if (result.isError) {
    const failure = result.structuredContent as
      { reason?: FailureReason | null; model?: string | null } | undefined;
    if (WORKSPACE_LOST.has(failure?.reason ?? null)) {
      lost();
    }
    throw new AppError(
      textOf(result) || `\`${name}\` failed.`,
      failure?.reason ?? null,
      failure?.model ?? null,
    );
  }
  return result;
}

async function structuredFrom(
  name: string,
  args: Record<string, unknown>,
  timeout?: number,
): Promise<Record<string, unknown>> {
  const result = await call(name, args, timeout);
  if (!result.structuredContent) {
    throw new AppError(
      `\`${name}\` returned nothing. Check that the server is 3D Modeling.`,
    );
  }
  return result.structuredContent as Record<string, unknown>;
}

/** The models in the app's workspace, newest first, and the one viewed last. */
export async function listModels(): Promise<ModelListing> {
  const structured = await structuredFrom(LIST_TOOL, {});
  if (!Array.isArray(structured.models)) {
    throw new AppError(
      `\`${LIST_TOOL}\` returned no models. Check that the server is this version of 3D Modeling.`,
    );
  }
  return structured as ModelListing;
}

/** Record `name` as the model viewed last, so the app opens on it next time. */
export async function viewModel(name: string): Promise<ModelSummary> {
  return (await structuredFrom(VIEW_TOOL, { name })) as ModelSummary;
}

/** Rename the model `name`, or move it to the folder in `newName`, and return its summary there. */
export async function renameModel(
  name: string,
  newName: string,
): Promise<ModelSummary> {
  return (await structuredFrom(RENAME_TOOL, {
    name,
    new_name: newName,
  })) as ModelSummary;
}

/** Delete the model `name` and everything in its folder, for good, stopping a run working on it first. */
export async function deleteModel(name: string): Promise<void> {
  await call(DELETE_TOOL, { name }, DELETE_TIMEOUT_MS);
}

/** Make the folder `name`, and those above it, to put models in. */
export async function createFolder(name: string): Promise<void> {
  await call(CREATE_FOLDER_TOOL, { name });
}

/** Give the folder `name` another name, which moves everything in it. */
export async function moveFolder(name: string, newName: string): Promise<void> {
  await call(MOVE_FOLDER_TOOL, { name, new_name: newName });
}

/** Delete the folder `name` and every model in it, for good, returning the other files in it, which stay. */
export async function deleteFolder(name: string): Promise<string[]> {
  const structured = await structuredFrom(
    DELETE_FOLDER_TOOL,
    { name },
    DELETE_FOLDER_TIMEOUT_MS,
  );
  return structured.left as string[];
}

/** Keep which folders of models the person closed in the app's workspace. */
export async function saveClosedFolders(folders: string[]): Promise<void> {
  await call(SAVE_CLOSED_FOLDERS_TOOL, { folders });
}

/** One of a model's files, `path` relative to its directory, read through the host. */
export async function readModelFile(
  name: string,
  path: string,
): Promise<ModelFile> {
  const encoded = path.split("/").map(encodeURIComponent).join("/");
  const uri = `${MODEL_FILE_PREFIX}${encodeURIComponent(name)}/${encoded}`;
  const result = await app.readServerResource({ uri });
  const content = result.contents[0];
  if (!content || !("blob" in content)) {
    throw new AppError(`${uri} came back without its file.`);
  }
  return { base64: content.blob, mimeType: content.mimeType ?? "" };
}

/** Start a run that creates the model, or changes it when it exists; resolves with its summary once its agent runs. */
export async function createModel(
  request: ModelRequest,
): Promise<ModelSummary> {
  return (await structuredFrom(
    CREATE_TOOL,
    request,
    CREATE_TIMEOUT_MS,
  )) as ModelSummary;
}

/** Start a run that rigs the built model; resolves with its summary once its agent runs. */
export async function rigModel(
  request: BuiltModelRequest,
): Promise<ModelSummary> {
  return (await structuredFrom(
    RIG_TOOL,
    request,
    CREATE_TIMEOUT_MS,
  )) as ModelSummary;
}

/** Start a run that colors the built model by role; resolves with its summary once its agent runs. */
export async function colorModel(
  request: BuiltModelRequest,
): Promise<ModelSummary> {
  return (await structuredFrom(
    COLOR_TOOL,
    request,
    CREATE_TIMEOUT_MS,
  )) as ModelSummary;
}

/** Start a run that paints the built model's surface detail; resolves with its summary once its agent runs. */
export async function detailModel(
  request: BuiltModelRequest,
): Promise<ModelSummary> {
  return (await structuredFrom(
    DETAIL_TOOL,
    request,
    CREATE_TIMEOUT_MS,
  )) as ModelSummary;
}

/** Check the model against its own budgets, asking again while the server says the check is still going. */
export async function checkModel(name: string): Promise<ModelCheck> {
  for (;;) {
    const structured = await structuredFrom(
      CHECK_TOOL,
      { name },
      CHECK_TIMEOUT_MS,
    );
    if (structured.report) {
      return structured.report as ModelCheck;
    }
  }
}

/** The model's latest check, as checks/report.json keeps it. */
export async function readCheck(name: string): Promise<ModelCheck> {
  const file = await readModelFile(name, CHECK_REPORT);
  const bytes = Uint8Array.from(atob(file.base64), (character) =>
    character.charCodeAt(0),
  );
  return JSON.parse(new TextDecoder().decode(bytes)) as ModelCheck;
}

/** Send a piece of a file to work from, `data` in base64, to land at `offset` in `path` of the upload. */
export async function uploadReference(
  upload: string,
  path: string,
  offset: number,
  data: string,
): Promise<void> {
  await call(UPLOAD_TOOL, { upload, path, offset, data });
}

/** Tell the agent working on `name` something, as the person in the app, with any uploads to send with it. */
export async function steerModel(
  name: string,
  message: string,
  uploads: string[] = [],
): Promise<void> {
  await call(
    STEER_TOOL,
    uploads.length ? { name, message, uploads } : { name, message },
  );
}

/** Stop the run working on `name`; its session can still be resumed. */
export async function cancelModel(name: string): Promise<void> {
  await call(CANCEL_TOOL, { name });
}

/** The model's summary and its activity, or only what came after `after`. */
export async function readActivity(
  name: string,
  after?: string,
): Promise<ModelActivity> {
  const structured = await structuredFrom(
    ACTIVITY_TOOL,
    after ? { name, after } : { name },
  );
  if (!Array.isArray(structured.entries)) {
    throw new AppError(
      `\`${ACTIVITY_TOOL}\` returned no entries. Check that the server is this version of 3D Modeling.`,
    );
  }
  return structured as ModelActivity;
}

/** One tool call of the agent on `name` in full, by the run and id of its entry in the activity. */
export async function readToolCall(
  name: string,
  runId: string,
  callId: string,
): Promise<ToolCall> {
  return (await structuredFrom(TOOL_CALL_TOOL, {
    name,
    run_id: runId,
    call_id: callId,
  })) as ToolCall;
}

/** The AI models and reasoning efforts to pick from, and the ones picked last in the app's workspace. */
export async function listIntelligenceModels(): Promise<AppIntelligence> {
  return (await structuredFrom(LIST_INTELLIGENCE_TOOL, {})) as AppIntelligence;
}

/** Remember the model and effort as the ones picked last for `mode`, so the app starts it on them next time. */
export async function chooseIntelligenceModel(
  mode: ModelMode,
  model: string,
  reasoningEffort: ReasoningEffort,
): Promise<AppIntelligence> {
  return (await structuredFrom(CHOOSE_INTELLIGENCE_TOOL, {
    mode,
    model,
    reasoning_effort: reasoningEffort,
  })) as AppIntelligence;
}

/** Each agent provider, whether it is installed, and whether and how it is signed in. */
export async function listAgentProviders(): Promise<AgentProviderStatus[]> {
  const structured = await structuredFrom(LIST_AGENT_PROVIDERS_TOOL, {});
  if (!Array.isArray(structured.agent_providers)) {
    throw new AppError(
      `\`${LIST_AGENT_PROVIDERS_TOOL}\` returned no agent providers. Check that the server is this version of 3D Modeling.`,
    );
  }
  return structured.agent_providers as AgentProviderStatus[];
}

/** How the person set up the app, the same in every workspace. */
export async function readAppSettings(): Promise<AppSettings> {
  return (await structuredFrom(READ_SETTINGS_TOOL, {})) as AppSettings;
}

/** Keep the app's settings for the person, replacing the ones kept before. */
export async function saveAppSettings(
  settings: AppSettings,
): Promise<AppSettings> {
  return (await structuredFrom(SAVE_SETTINGS_TOOL, {
    settings,
  })) as AppSettings;
}

/** The groups of steps the person opened or closed in each model's activity in the app's workspace. */
export async function readActivitySteps(): Promise<AppSteps> {
  return (await structuredFrom(READ_STEPS_TOOL, {})) as AppSteps;
}

/** Keep the group of steps `group` in the activity of the model `modelId` as opened or closed. */
export async function saveActivityStep(
  modelId: string,
  group: string,
  open: boolean,
): Promise<AppSteps> {
  return (await structuredFrom(SAVE_STEP_TOOL, {
    model_id: modelId,
    group,
    open,
  })) as AppSteps;
}

/** Where the app keeps the person's settings, the workspace it shows, and that workspace's models. */
export async function readAppFolders(): Promise<AppFolders> {
  return (await structuredFrom(READ_FOLDERS_TOOL, {})) as AppFolders;
}

/** The workspace the app shows, and those opened in it, newest first. */
export async function readAppWorkspaces(): Promise<AppWorkspaces> {
  return (await structuredFrom(READ_WORKSPACES_TOOL, {})) as AppWorkspaces;
}

/** Show the models in the workspace at `path`, keeping it as the one opened last. */
export async function openAppWorkspace(path: string): Promise<AppWorkspaces> {
  return (await structuredFrom(OPEN_WORKSPACE_TOOL, { path })) as AppWorkspaces;
}

/**
 * Ask the person for a workspace in their folder dialog, or with `isNew` for a folder to pick or make for a new one;
 * null if they cancel.
 */
export async function chooseAppWorkspace(
  isNew = false,
): Promise<string | null> {
  const structured = await structuredFrom(
    CHOOSE_WORKSPACE_TOOL,
    { new: isNew },
    CHOOSE_TIMEOUT_MS,
  );
  return (structured.path as string | null) ?? null;
}

/** Drop the workspace at `path` from those offered, leaving its folder as it is. */
export async function forgetAppWorkspace(path: string): Promise<AppWorkspaces> {
  return (await structuredFrom(FORGET_WORKSPACE_TOOL, {
    path,
  })) as AppWorkspaces;
}

/**
 * Show the folder of the person's settings, the workspace, its models, the model `name`, or the folder of models
 * `name` in their file manager.
 */
export async function openAppFolder(
  folder: "settings" | "workspace" | "models" | "model" | "model-folder",
  name?: string,
): Promise<void> {
  await call(
    OPEN_FOLDER_TOOL,
    name === undefined ? { folder } : { folder, name },
  );
}

/**
 * Ask the person for files in their file dialog, opened at `directory` or where they last chose from, each staged as
 * an upload, which is remembered as used once sent; none if they cancel.
 */
export async function chooseReferenceFiles(
  directory?: string,
): Promise<StagedReference[]> {
  const structured = await structuredFrom(
    CHOOSE_FILES_TOOL,
    directory ? { directory } : {},
    CHOOSE_TIMEOUT_MS,
  );
  return structured.files as StagedReference[];
}

/** Stage files and folders on this machine, by path, each as an upload, which is remembered as used once sent. */
export async function stageReferenceFiles(
  paths: string[],
): Promise<StagedReference[]> {
  const structured = await structuredFrom(STAGE_FILES_TOOL, { paths });
  return structured.files as StagedReference[];
}

/** Ask the person for a folder in their folder dialog; null if they cancel. */
export async function chooseReferenceFolder(): Promise<string | null> {
  const structured = await structuredFrom(
    CHOOSE_FOLDER_TOOL,
    {},
    CHOOSE_TIMEOUT_MS,
  );
  return (structured.path as string | null) ?? null;
}

/** What was pinned and used in the app's workspace, and what the last model created there was asked. */
export async function readAppLibrary(): Promise<AppLibrary> {
  return (await structuredFrom(READ_LIBRARY_TOOL, {})) as AppLibrary;
}

/** Keep the person's pins for the app's workspace, replacing the ones kept before. */
export async function saveAppPins(pins: AppPins): Promise<AppPins> {
  return (await structuredFrom(SAVE_PINS_TOOL, { pins })) as AppPins;
}

/** A page of the files in a folder the person pinned to show its files, and in the folders in it, past `after`. */
export async function listReferenceFolder(
  path: string,
  after: string | null = null,
): Promise<ReferenceFolderPage> {
  return (await structuredFrom(
    LIST_FOLDER_TOOL,
    after === null ? { path } : { path, after },
  )) as ReferenceFolderPage;
}

/** Keep a copy of an upload to pin, returning where it is kept. */
export async function keepUpload(upload: string): Promise<string> {
  const structured = await structuredFrom(KEEP_UPLOAD_TOOL, { upload });
  return structured.path as string;
}

/** An image the app's library offers, by its path, as a data URL. */
export async function readReferenceFile(path: string): Promise<string> {
  const uri = `${REFERENCE_FILE_PREFIX}${encodeURIComponent(path)}`;
  const result = await app.readServerResource({ uri });
  const content = result.contents[0];
  if (!content || !("blob" in content)) {
    throw new AppError(`${uri} came back without its file.`);
  }
  return `data:${content.mimeType ?? "image/png"};base64,${content.blob}`;
}

/** The Windows app, or null when the server was started any other way. */
export async function readWindowsApp(): Promise<WindowsApp | null> {
  const structured = await structuredFrom(READ_WINDOWS_APP_TOOL, {});
  return (structured.windows_app as WindowsApp | null) ?? null;
}

/** Change the Windows app's settings that are given, leaving the others. */
export async function changeWindowsApp(changes: {
  start_at_sign_in?: boolean;
}): Promise<WindowsApp> {
  return (await structuredFrom(CHANGE_WINDOWS_APP_TOOL, changes)) as WindowsApp;
}

/** Have the Windows app look for a newer version now. */
export async function checkForUpdate(): Promise<WindowsApp> {
  return (await structuredFrom(CHECK_FOR_UPDATE_TOOL, {})) as WindowsApp;
}

/** Ends the server once the newer version is downloaded, and starts the new one on the same port. */
export async function installUpdate(): Promise<WindowsApp> {
  return (await structuredFrom(INSTALL_UPDATE_TOOL, {})) as WindowsApp;
}

/** Ends the server, installs the tool again with the agent provider in a window of its own, and starts it again. */
export async function installAgentProvider(
  agentProvider: string,
): Promise<WindowsApp> {
  return (await structuredFrom(INSTALL_AGENT_PROVIDER_TOOL, {
    agent_provider: agentProvider,
  })) as WindowsApp;
}

/** The first time, the Windows app gets the skills CLI ready first, which can take minutes. */
export async function listSkillAgents(): Promise<SkillAgents> {
  return (await structuredFrom(
    LIST_SKILL_AGENTS_TOOL,
    {},
    SKILL_TIMEOUT_MS,
  )) as SkillAgents;
}

/** Install the skill in the shared folder and for these agents, and take it from the others. */
export async function installSkill(
  agents: string[],
  mode: SkillMode,
): Promise<WindowsApp> {
  return (await structuredFrom(
    INSTALL_SKILL_TOOL,
    { agents, mode },
    SKILL_TIMEOUT_MS,
  )) as WindowsApp;
}

export async function removeSkill(): Promise<WindowsApp> {
  return (await structuredFrom(
    REMOVE_SKILL_TOOL,
    {},
    SKILL_TIMEOUT_MS,
  )) as WindowsApp;
}
