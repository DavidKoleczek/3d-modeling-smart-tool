import {
  CHECK_TIMEOUT_MS,
  CREATE_TIMEOUT_MS,
  DELETE_FOLDER_TIMEOUT_MS,
  DELETE_TIMEOUT_MS,
  MODEL_FILE_PREFIX,
  call,
  readResource,
  structuredFrom,
  structuredOnceAnswered,
} from "@/lib/api/client";
import type {
  IntelligenceChoice,
  ReasoningEffort,
} from "@/lib/api/intelligence";
import { AppError } from "@/lib/errors";
import { base64ToBytes } from "@/lib/utils";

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
const STEER_TOOL = "steer_3d_model";
const CANCEL_TOOL = "cancel_3d_model";

/** `ModelStatus` in schemas.py. */
export type ModelStatus =
  "running" | "crashed" | "done" | "failed" | "cancelled" | "timed-out";

/** `ModelMode` in schemas.py: the stage a run works on the model in, each a capability of its own. */
export type ModelMode = "shape" | "rig" | "color" | "detail";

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

export async function listModels(): Promise<ModelListing> {
  const structured = await structuredOnceAnswered(LIST_TOOL, {});
  if (!Array.isArray(structured.models)) {
    throw new AppError(
      `\`${LIST_TOOL}\` returned no models. Check that the server is this version of 3D Modeling.`,
    );
  }
  return structured as ModelListing;
}

export async function viewModel(name: string): Promise<ModelSummary> {
  return (await structuredFrom(VIEW_TOOL, { name })) as ModelSummary;
}

export async function renameModel(
  name: string,
  newName: string,
): Promise<ModelSummary> {
  return (await structuredFrom(RENAME_TOOL, {
    name,
    new_name: newName,
  })) as ModelSummary;
}

export async function deleteModel(name: string): Promise<void> {
  await call(DELETE_TOOL, { name }, DELETE_TIMEOUT_MS);
}

export async function createFolder(name: string): Promise<void> {
  await call(CREATE_FOLDER_TOOL, { name });
}

export async function moveFolder(name: string, newName: string): Promise<void> {
  await call(MOVE_FOLDER_TOOL, { name, new_name: newName });
}

export async function deleteFolder(name: string): Promise<string[]> {
  const structured = await structuredFrom(
    DELETE_FOLDER_TOOL,
    { name },
    DELETE_FOLDER_TIMEOUT_MS,
  );
  return structured.left as string[];
}

export async function saveClosedFolders(folders: string[]): Promise<void> {
  await call(SAVE_CLOSED_FOLDERS_TOOL, { folders });
}

export async function readModelFile(
  name: string,
  path: string,
): Promise<ModelFile> {
  const encoded = path.split("/").map(encodeURIComponent).join("/");
  const uri = `${MODEL_FILE_PREFIX}${encodeURIComponent(name)}/${encoded}`;
  const result = await readResource(uri);
  const content = result.contents[0];
  if (!content || !("blob" in content)) {
    throw new AppError(`${uri} came back without its file.`);
  }
  return { base64: content.blob, mimeType: content.mimeType ?? "" };
}

export async function createModel(
  request: ModelRequest,
): Promise<ModelSummary> {
  return (await structuredFrom(
    CREATE_TOOL,
    request,
    CREATE_TIMEOUT_MS,
  )) as ModelSummary;
}

export async function rigModel(
  request: BuiltModelRequest,
): Promise<ModelSummary> {
  return (await structuredFrom(
    RIG_TOOL,
    request,
    CREATE_TIMEOUT_MS,
  )) as ModelSummary;
}

export async function colorModel(
  request: BuiltModelRequest,
): Promise<ModelSummary> {
  return (await structuredFrom(
    COLOR_TOOL,
    request,
    CREATE_TIMEOUT_MS,
  )) as ModelSummary;
}

export async function detailModel(
  request: BuiltModelRequest,
): Promise<ModelSummary> {
  return (await structuredFrom(
    DETAIL_TOOL,
    request,
    CREATE_TIMEOUT_MS,
  )) as ModelSummary;
}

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

export async function readCheck(name: string): Promise<ModelCheck> {
  const file = await readModelFile(name, CHECK_REPORT);
  return JSON.parse(
    new TextDecoder().decode(base64ToBytes(file.base64)),
  ) as ModelCheck;
}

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

export async function cancelModel(name: string): Promise<void> {
  await call(CANCEL_TOOL, { name });
}
