import {
  CHOOSE_TIMEOUT_MS,
  REFERENCE_FILE_PREFIX,
  call,
  readResource,
  structuredFrom,
  structuredOnceAnswered,
} from "@/lib/api/client";
import type { ModelMode } from "@/lib/api/models";
import { AppError } from "@/lib/errors";
import { onceAnswered } from "@/lib/host/online";

const UPLOAD_TOOL = "upload_reference";
const CHOOSE_FILES_TOOL = "choose_reference_files";
const STAGE_FILES_TOOL = "stage_reference_files";
const CHOOSE_FOLDER_TOOL = "choose_reference_folder";
const READ_LIBRARY_TOOL = "read_app_library";
const SAVE_PINS_TOOL = "save_app_pins";
const LIST_FOLDER_TOOL = "list_reference_folder";
const KEEP_UPLOAD_TOOL = "keep_upload";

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

export async function uploadReference(
  upload: string,
  path: string,
  offset: number,
  data: string,
): Promise<void> {
  // A piece sent again lands where it did the first time.
  await onceAnswered(() => call(UPLOAD_TOOL, { upload, path, offset, data }));
}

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

export async function stageReferenceFiles(
  paths: string[],
): Promise<StagedReference[]> {
  const structured = await structuredFrom(STAGE_FILES_TOOL, { paths });
  return structured.files as StagedReference[];
}

export async function chooseReferenceFolder(): Promise<string | null> {
  const structured = await structuredFrom(
    CHOOSE_FOLDER_TOOL,
    {},
    CHOOSE_TIMEOUT_MS,
  );
  return (structured.path as string | null) ?? null;
}

export async function readAppLibrary(): Promise<AppLibrary> {
  return (await structuredOnceAnswered(READ_LIBRARY_TOOL, {})) as AppLibrary;
}

export async function saveAppPins(pins: AppPins): Promise<AppPins> {
  return (await structuredFrom(SAVE_PINS_TOOL, { pins })) as AppPins;
}

export async function listReferenceFolder(
  path: string,
  after: string | null = null,
): Promise<ReferenceFolderPage> {
  return (await structuredOnceAnswered(
    LIST_FOLDER_TOOL,
    after === null ? { path } : { path, after },
  )) as ReferenceFolderPage;
}

export async function keepUpload(upload: string): Promise<string> {
  const structured = await structuredFrom(KEEP_UPLOAD_TOOL, { upload });
  return structured.path as string;
}

export async function readReferenceFile(path: string): Promise<string> {
  const uri = `${REFERENCE_FILE_PREFIX}${encodeURIComponent(path)}`;
  const result = await readResource(uri);
  const content = result.contents[0];
  if (!content || !("blob" in content)) {
    throw new AppError(`${uri} came back without its file.`);
  }
  return `data:${content.mimeType ?? "image/png"};base64,${content.blob}`;
}
