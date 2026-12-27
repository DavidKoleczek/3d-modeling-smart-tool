import {
  CHOOSE_TIMEOUT_MS,
  call,
  structuredFrom,
  structuredOnceAnswered,
} from "@/lib/api/client";
import type { Appearance } from "@/lib/scene/appearance";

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

/** `RecentWorkspace` in schemas.py. */
export type RecentWorkspace = { path: string; missing: boolean };

/** `AppWorkspaces` in schemas.py. */
export type AppWorkspaces = {
  /** Null before one is picked, or once its folder is gone. */
  current: string | null;
  /** Newest first. */
  recent: RecentWorkspace[];
};

export async function readAppSettings(): Promise<AppSettings> {
  return (await structuredOnceAnswered(READ_SETTINGS_TOOL, {})) as AppSettings;
}

export async function saveAppSettings(
  settings: AppSettings,
): Promise<AppSettings> {
  return (await structuredFrom(SAVE_SETTINGS_TOOL, {
    settings,
  })) as AppSettings;
}

export async function readActivitySteps(): Promise<AppSteps> {
  return (await structuredOnceAnswered(READ_STEPS_TOOL, {})) as AppSteps;
}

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

export async function readAppFolders(): Promise<AppFolders> {
  return (await structuredOnceAnswered(READ_FOLDERS_TOOL, {})) as AppFolders;
}

export async function openAppFolder(
  folder: "settings" | "workspace" | "models" | "model" | "model-folder",
  name?: string,
): Promise<void> {
  await call(
    OPEN_FOLDER_TOOL,
    name === undefined ? { folder } : { folder, name },
  );
}

export async function readAppWorkspaces(): Promise<AppWorkspaces> {
  return (await structuredOnceAnswered(
    READ_WORKSPACES_TOOL,
    {},
  )) as AppWorkspaces;
}

export async function openAppWorkspace(path: string): Promise<AppWorkspaces> {
  return (await structuredFrom(OPEN_WORKSPACE_TOOL, { path })) as AppWorkspaces;
}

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

export async function forgetAppWorkspace(path: string): Promise<AppWorkspaces> {
  return (await structuredFrom(FORGET_WORKSPACE_TOOL, {
    path,
  })) as AppWorkspaces;
}
