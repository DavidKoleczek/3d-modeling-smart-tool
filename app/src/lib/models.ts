import { useCallback, useEffect, useRef, useState } from "react";

import {
  createFolder,
  deleteFolder,
  deleteModel,
  listModels,
  moveFolder,
  renameModel,
  viewModel,
  type ModelListing,
  type ModelSummary,
} from "@/lib/api";
import { describe } from "@/lib/errors";
import { refreshLibrary } from "@/lib/library";
import { baseName, freeName, joined, movedPath, within } from "@/lib/paths";
import type { Entry } from "@/lib/tree";

const POLL_MS = 1000;

/** The model in view: by its id, which a rename keeps, once a listing has it, and by its name until then. */
type Selection = { id: string | null; name: string };

function selectedIn(
  listing: ModelListing,
  selection: Selection | null,
): ModelSummary | undefined {
  if (selection === null) {
    return undefined;
  }
  return (
    listing.models.find((model) => model.id === selection.id) ??
    listing.models.find((model) => model.name === selection.name)
  );
}

/** Changes to the models and the folders they are in, made one at a time in the order they are asked for. */
export type Organize = {
  /** Rename a model or a folder, or move it to another folder; one that is refused is told of in `problems`. */
  move: (from: string, to: string, folder: boolean) => void;
  /** Make a folder, which shows at once; one that is refused is told of in `problems`. */
  makeFolder: (name: string) => void;
  /** Delete these models and folders; resolves once they are gone, and rejects with what refused one. */
  remove: (entries: Entry[]) => Promise<void>;
  /** What could not be done, until the next change or until they are dismissed. */
  problems: string[];
  dismiss: () => void;
};

/**
 * The models in the app's workspace, polled, which one is in view, and organizing them.
 *
 * The view opens on the model viewed last. After that it switches only when the person picks a model, or when the
 * model viewed last changes to one it did not pick itself, so `modeling-3d view-3d-model` from the host session brings
 * a model up. A model created or changed anywhere else never takes the view, so several can be worked on at once. It
 * follows the model in view by its id, so a rename, from here or anywhere else, keeps it in view.
 */
export function useModels(): {
  listing: ModelListing | null;
  model: ModelSummary | null;
  error: string | null;
  pick: (name: string) => Promise<void>;
  organize: Organize;
} {
  const [listing, setListing] = useState<ModelListing | null>(null);
  const [selected, setSelected] = useState<Selection | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  // The last `last_viewed` the view saw or set; undefined before the first listing.
  const followed = useRef<string | null | undefined>(undefined);
  // A listing asked for before or while a pick is recorded still carries the old `last_viewed`, which must not undo it.
  const picks = useRef({ pending: 0, generation: 0 });
  // Counts the changes made here, so a listing asked for before or during one never brings back what it changed.
  const edits = useRef(0);
  const changing = useRef<Promise<unknown>>(Promise.resolve());

  const apply = useCallback((fresh: ModelListing, canFollow: boolean) => {
    let target: ModelSummary | undefined;
    if (
      followed.current === undefined ||
      (canFollow && fresh.last_viewed !== followed.current)
    ) {
      followed.current = fresh.last_viewed;
      target = fresh.models.find((model) => model.name === fresh.last_viewed);
    }
    setListing(fresh);
    setError(null);
    setSelected((current) => {
      const next = target ?? selectedIn(fresh, current) ?? fresh.models[0];
      return next ? { id: next.id, name: next.name } : null;
    });
  }, []);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const poll = async () => {
      const asked = picks.current.generation;
      const edited = edits.current;
      try {
        const fresh = await listModels();
        const canFollow =
          picks.current.pending === 0 && asked === picks.current.generation;
        if (!stopped && edited === edits.current) {
          apply(fresh, canFollow);
        }
      } catch (cause) {
        if (!stopped) {
          setError(`Could not list the models: ${describe(cause)}`);
        }
      }
      if (!stopped) {
        timer = setTimeout(poll, POLL_MS);
      }
    };
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [apply]);

  const pick = useCallback(async (name: string) => {
    picks.current.pending += 1;
    followed.current = name;
    setSelected({ id: null, name });
    try {
      await viewModel(name);
    } catch (cause) {
      setError(`Could not record ${name} as viewed: ${describe(cause)}`);
    } finally {
      picks.current.pending -= 1;
      picks.current.generation += 1;
    }
  }, []);

  /** Make a change after those asked for before it, then show what is there; `after` is where a name went, if anywhere. */
  const change = useCallback(
    (make: () => Promise<unknown>, after: (name: string) => string | null) => {
      const made = changing.current.then(async () => {
        edits.current += 1;
        try {
          await make();
          if (followed.current) {
            followed.current = after(followed.current);
          }
        } finally {
          edits.current += 1;
          // One that cannot be read is read again by the next poll.
          await listModels().then(
            (fresh) => apply(fresh, false),
            () => {},
          );
          // The person's pins and closed folders follow what moved, which the server sees to.
          void refreshLibrary();
        }
      });
      changing.current = made.catch(() => {});
      return made;
    },
    [apply],
  );

  /** Make a change that nothing waits on, telling of it when it could not be made. */
  const attempt = useCallback(
    (
      make: () => Promise<unknown>,
      after: (name: string) => string | null,
      otherwise: string,
    ) => {
      setProblems([]);
      change(make, after).catch((cause: unknown) =>
        setProblems((current) => [
          ...current,
          `${otherwise} ${describe(cause)}`,
        ]),
      );
    },
    [change],
  );

  const move = useCallback(
    (from: string, to: string, folder: boolean) =>
      attempt(
        () => (folder ? moveFolder(from, to) : renameModel(from, to)),
        (name) => movedPath(name, from, to),
        `${baseName(from)} was not ${baseName(from) === baseName(to) ? "moved" : "renamed"}.`,
      ),
    [attempt],
  );

  const makeFolder = useCallback(
    (name: string) => {
      setListing(
        (current) =>
          current && { ...current, folders: [...current.folders, name] },
      );
      attempt(
        () => createFolder(name),
        (viewed) => viewed,
        `${baseName(name)} was not made.`,
      );
    },
    [attempt],
  );

  const remove = useCallback(
    async (entries: Entry[]) => {
      setProblems([]);
      const left: string[] = [];
      for (const { path, folder } of entries) {
        await change(
          async () => {
            if (folder) {
              left.push(...(await deleteFolder(path)));
            } else {
              await deleteModel(path);
            }
          },
          (name) => (within(name, path) ? null : name),
        );
      }
      if (left.length > 0) {
        setProblems([
          `The models were deleted. Files that aren't part of a model were left: ${left.join(", ")}.`,
        ]);
      }
    },
    [change],
  );

  const dismiss = useCallback(() => setProblems([]), []);

  const model = (listing && selectedIn(listing, selected)) ?? null;
  return {
    listing,
    model,
    error,
    pick,
    organize: { move, makeFolder, remove, problems, dismiss },
  };
}

/** A directory as the app shows it, by its last two folders, such as `toys\.modeling-3d`. */
export function shortDirectory(path: string): string {
  const separator = path.includes("\\") ? "\\" : "/";
  return path.split(separator).filter(Boolean).slice(-2).join(separator);
}

const PASTELS = [
  "bg-pastel-blue",
  "bg-pastel-lilac",
  "bg-pastel-rose",
  "bg-pastel-peach",
  "bg-pastel-butter",
  "bg-pastel-mint",
  "bg-pastel-sage",
  "bg-pastel-stone",
];

/** The same pastel for a name every time, in any folder, so a model without a render keeps its color. */
export function pastelFor(name: string): string {
  let hash = 0;
  for (const character of baseName(name)) {
    hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
  }
  return PASTELS[hash % PASTELS.length];
}

// `NAME_PATTERN` in record.py, which each part of a name in folders keeps to.
const NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const FILLER = new Set(
  "a an and the of with like in on for to from make me create build model 3d please this that it".split(
    " ",
  ),
);

/** A name for what `prompt` describes, from its first words, that nothing in `folder` has yet, "" for the top. */
export function suggestName(
  prompt: string,
  folder: string,
  models: ModelSummary[],
  folders: string[],
): string {
  const words = prompt.toLowerCase().match(/[a-z0-9]+/g) ?? [];
  const telling = words.filter((word) => !FILLER.has(word));
  const base =
    (telling.length > 0 ? telling : words).slice(0, 3).join("-").slice(0, 40) ||
    "model";
  // Ignoring case, as the directory does on Windows and macOS.
  const taken = new Set(
    [...models.map((model) => model.name), ...folders].map((name) =>
      name.toLowerCase(),
    ),
  );
  return freeName(joined(folder, base), (name) =>
    taken.has(name.toLowerCase()),
  );
}

/** Why a model or a folder cannot be named `name`, which has no folders in it; null when it can. */
export function namingProblem(name: string): string | null {
  return NAME.test(name)
    ? null
    : "Use letters, digits, dots, dashes, and underscores, starting with a letter or digit.";
}

/** Why a model cannot be asked for by `name`, which may put it in folders; null when it can. */
export function modelNameProblem(
  name: string,
  models: ModelSummary[],
  folders: string[],
): string | null {
  const among = (names: string[], wanted: string) =>
    names.find((each) => each.toLowerCase() === wanted.toLowerCase());
  const modelNames = models.map((model) => model.name);
  const parts = name.split("/");
  let folder = "";
  for (const part of parts.slice(0, -1)) {
    folder = joined(folder, part);
    if (among(modelNames, folder)) {
      return `${folder} is a model, so nothing can go in it.`;
    }
    // One that is there may have been named by hand, however it likes.
    if (!among(folders, folder) && namingProblem(part)) {
      return namingProblem(part);
    }
  }
  return among(folders, name)
    ? `${name} is a folder. Choose another name.`
    : namingProblem(parts[parts.length - 1]);
}
