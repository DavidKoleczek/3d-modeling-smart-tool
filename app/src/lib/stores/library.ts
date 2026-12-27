import { useEffect, useSyncExternalStore } from "react";

import {
  keepUpload,
  readAppLibrary,
  saveAppPins,
  saveClosedFolders,
  type AppLibrary,
  type AppPins,
  type ModelMode,
  type ModelSummary,
  type PinnedFolder,
  type ReferenceEntry,
} from "@/lib/api";
import { describe } from "@/lib/errors";
import { onceAnswered } from "@/lib/host/online";
import { baseName } from "@/lib/paths";
import {
  pathSource,
  sourceOf,
  type Reference,
} from "@/lib/references/references";
import { onWorkspaceReset } from "@/lib/stores/store";

const EMPTY: AppLibrary = {
  references: [],
  folders: [],
  prompts: [],
  used: [],
  last_prompt: null,
  closed_folders: [],
  default_prompts: {},
};

/** Something in the library to pick: a model here, or a file or folder on this machine by its path. */
export type LibraryItem =
  | { key: string; kind: "model"; name: string }
  | { key: string; kind: "file" | "folder"; name: string; path: string };

type State = { library: AppLibrary | null; error: string | null };

const listeners = new Set<() => void>();
let state: State = { library: null, error: null };
let reading: Promise<void> | null = null;
// Saves go one at a time, in order, so the last pin made is the one kept.
let saving: Promise<unknown> = Promise.resolve();
// Pinned or closed here and not yet saved: a read meanwhile would undo the change.
let unsaved = 0;
// Counts the workspaces shown, each with its own pins and uses, so what was read or pinned for one never lands in the
// next.
let generation = 0;

function set(next: Partial<State>) {
  state = { ...state, ...next };
  for (const listener of listeners) {
    listener();
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Read the library again, as once a request was sent, whose files it now offers as used before. */
export function refreshLibrary(): Promise<void> {
  const asked = generation;
  reading = readAppLibrary().then(
    (library) => {
      if (asked === generation) {
        const kept = unsaved > 0 ? state.library : null;
        set({
          library: kept
            ? {
                ...library,
                ...pinsOf(kept),
                closed_folders: kept.closed_folders,
              }
            : library,
          error: null,
        });
      }
    },
    (cause: unknown) => {
      if (asked === generation) {
        set({ error: `Could not read the library: ${describe(cause)}` });
      }
    },
  );
  return reading;
}

/** Forget the library, for a workspace shown next, which reads its own. */
export function forgetLibrary() {
  generation += 1;
  reading = null;
  saving = Promise.resolve();
  unsaved = 0;
  set({ library: null, error: null });
}

onWorkspaceReset(forgetLibrary);

/**
 * What the app offers to start a request from: what was pinned and used in its workspace, and the last prompt a model
 * was created from there, read once and kept current as the person pins.
 */
export function useLibrary(): { library: AppLibrary; error: string | null } {
  const current = useSyncExternalStore(subscribe, () => state);
  useEffect(() => {
    if (reading === null) {
      void refreshLibrary();
    }
  }, []);
  return { library: current.library ?? EMPTY, error: current.error };
}

function pinsOf({ references, folders, prompts }: AppLibrary): AppPins {
  return { references, folders, prompts };
}

/** Save what was changed here after what was changed before it, for the workspace it was changed in. */
function keep(save: () => Promise<unknown>): Promise<unknown> {
  const asked = generation;
  unsaved += 1;
  return saving
    .then(() =>
      onceAnswered(async () => (asked === generation ? save() : undefined)),
    )
    .finally(() => {
      if (asked === generation) {
        unsaved -= 1;
      }
    });
}

/** Show the pins `change` makes at once, and keep them, reading them again should they not be kept. */
function changePins(change: (pins: AppPins) => AppPins) {
  const library = state.library;
  // Saved over the ones kept before, which would be lost with a pin made before they were read.
  if (library === null) {
    return;
  }
  const pins = change(pinsOf(library));
  set({ library: { ...library, ...pins }, error: null });
  const asked = generation;
  saving = keep(() => saveAppPins(pins)).catch((cause: unknown) => {
    if (asked === generation) {
      set({ error: describe(cause) });
      return refreshLibrary();
    }
  });
}

/** Resolves once the pins made so far are kept, as the server lists only a folder it knows is pinned. */
export function pinsKept(): Promise<unknown> {
  return saving;
}

/** Close folders of models in the list, or open them, at once, and keep it for the workspace. */
export function changeClosedFolders(change: (closed: string[]) => string[]) {
  const library = state.library;
  if (library === null) {
    return;
  }
  const closed = change(library.closed_folders);
  set({ library: { ...library, closed_folders: closed } });
  // Losing which folders were closed costs only closing them again.
  saving = keep(() => saveClosedFolders(closed)).catch(() => {});
}

export function modelItem(name: string): LibraryItem {
  return { key: `model:${name}`, kind: "model", name };
}

export function entryItem(entry: ReferenceEntry): LibraryItem {
  return {
    key: pathSource(entry.path),
    kind: entry.kind,
    name: entry.name,
    path: entry.path,
  };
}

/** `items` in the order of their keys in `order`, with those not in it first, as the newest. */
export function keepOrder(
  items: LibraryItem[],
  order: string[],
): LibraryItem[] {
  const at = new Map(order.map((key, index) => [key, index]));
  return [
    ...items.filter((item) => !at.has(item.key)),
    ...items
      .filter((item) => at.has(item.key))
      .sort((a, b) => (at.get(a.key) ?? 0) - (at.get(b.key) ?? 0)),
  ];
}

/** The pinned references as items to pick, leaving out models pinned in another directory. */
export function pinnedItems(
  library: AppLibrary,
  models: ModelSummary[],
): LibraryItem[] {
  return library.references.flatMap((pinned): LibraryItem[] => {
    if (pinned.kind !== "model") {
      return [
        entryItem({
          name: baseName(pinned.path),
          path: pinned.path,
          kind: pinned.kind,
        }),
      ];
    }
    const model = models.find((entry) => entry.directory === pinned.path);
    return model ? [modelItem(model.name)] : [];
  });
}

/** The keys of the pinned items, as `pinnedItems` gives them. */
export function pinnedKeys(
  library: AppLibrary,
  models: ModelSummary[],
): Set<string> {
  return new Set(pinnedItems(library, models).map((item) => item.key));
}

function pathOf(item: LibraryItem, models: ModelSummary[]): string | null {
  if (item.kind !== "model") {
    return item.path;
  }
  return models.find((model) => model.name === item.name)?.directory ?? null;
}

/** Pin the item, or unpin it when it is pinned. */
export function togglePin(item: LibraryItem, models: ModelSummary[]) {
  const path = pathOf(item, models);
  if (path === null) {
    return;
  }
  changePins((pins) => {
    const kept = pins.references.filter((pinned) => pinned.path !== path);
    return {
      ...pins,
      references:
        kept.length < pins.references.length
          ? kept
          : [{ path, kind: item.kind }, ...kept],
    };
  });
}

/** The library item a reference is, when it can be pinned as it is; one dropped or pasted has to be kept first. */
export function itemOf(reference: Reference): LibraryItem | null {
  if (reference.kind === "model") {
    return modelItem(reference.name);
  }
  const source = sourceOf(reference);
  return source.startsWith("path:")
    ? entryItem({
        name: reference.name,
        path: source.slice("path:".length),
        kind: reference.kind,
      })
    : null;
}

/**
 * Pin a reference, or unpin it, keeping a copy of one dropped or pasted first, since it has no path of its own;
 * resolves with what identifies the copy, for the reference to carry, when one was kept.
 */
export async function togglePinOf(
  reference: Reference,
  models: ModelSummary[],
): Promise<string | null> {
  const item = itemOf(reference);
  if (item) {
    togglePin(item, models);
    return null;
  }
  const path = await keepUpload(reference.key);
  const kind = reference.kind === "folder" ? "folder" : "file";
  togglePin(entryItem({ name: reference.name, path, kind }), models);
  return pathSource(path);
}

export function pinFolder(path: string, shows: PinnedFolder["shows"]) {
  changePins((pins) => ({
    ...pins,
    folders: [
      ...pins.folders.filter((folder) => folder.path !== path),
      { path, shows },
    ],
  }));
}

export function unpinFolder(path: string) {
  changePins((pins) => ({
    ...pins,
    folders: pins.folders.filter((folder) => folder.path !== path),
  }));
}

export function isPinnedPrompt(
  library: AppLibrary,
  text: string,
  mode: ModelMode,
): boolean {
  return library.prompts.some(
    (prompt) => prompt.text === text.trim() && prompt.mode === mode,
  );
}

export function pinPrompt(text: string, mode: ModelMode) {
  const trimmed = text.trim();
  changePins((pins) =>
    !trimmed ||
    pins.prompts.some(
      (prompt) => prompt.text === trimmed && prompt.mode === mode,
    )
      ? pins
      : { ...pins, prompts: [...pins.prompts, { text: trimmed, mode }] },
  );
}

export function unpinPrompt(text: string, mode: ModelMode) {
  changePins((pins) => ({
    ...pins,
    prompts: pins.prompts.filter(
      (prompt) => !(prompt.text === text.trim() && prompt.mode === mode),
    ),
  }));
}
