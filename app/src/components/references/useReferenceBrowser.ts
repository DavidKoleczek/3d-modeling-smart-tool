import { useEffect, useState } from "react";

import type { HeldImage } from "@/components/ui/image-dialog";
import {
  chooseReferenceFolder,
  listReferenceFolder,
  readReferenceFile,
  stageReferenceFiles,
  type FolderReference,
  type ModelSummary,
  type PinnedFolder,
  type StagedReference,
} from "@/lib/api";
import { describe } from "@/lib/errors";
import { folderTree, foldersOf, rowsOf } from "@/lib/explorer/tree";
import { baseName, joined, pathIn } from "@/lib/paths";
import {
  referable,
  sourceOf,
  type References,
} from "@/lib/references/references";
import {
  entryItem,
  keepOrder,
  modelItem,
  pinFolder,
  pinnedItems,
  pinnedKeys,
  pinsKept,
  useLibrary,
  type LibraryItem,
} from "@/lib/stores/library";

const NONE: ReadonlySet<string> = new Set();

export type LibrarySource = "pinned" | "models" | "used" | `folder:${string}`;

/** An item with where it is in the folders its list has: its path there, with forward slashes. */
type Placed = { item: LibraryItem; at: string };

/** State, folder pagination, tree derivation, and staging actions for ReferenceLibrary. */
export function useReferenceBrowser({
  open,
  references,
  models,
  exclude,
}: {
  open: boolean;
  references: References;
  models: ModelSummary[];
  exclude?: string;
}) {
  const { library, error } = useLibrary();
  const [source, setSource] = useState<LibrarySource>("pinned");
  const [query, setQuery] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [loading, setLoading] = useState<string[]>([]);
  const [choosing, setChoosing] = useState<string | null>(null);
  // What was used before in the order it first showed, so nothing moves under the pointer until the library next opens.
  const [usedOrder, setUsedOrder] = useState<string[]>([]);
  // What is in the pinned folder last opened, as far as it is listed.
  const [inFolder, setInFolder] = useState<{
    path: string;
    entries: FolderReference[];
    /** Where its next page starts; null once every file is listed. */
    after: string | null;
  } | null>(null);
  // Counts the times a pinned folder was clicked, each of which reads it again.
  const [reads, setReads] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  // The folders closed in each source's list, by the source.
  const [closedIn, setClosedIn] = useState<
    ReadonlyMap<LibrarySource, ReadonlySet<string>>
  >(new Map());
  const [large, setLarge] = useState<HeldImage | null>(null);

  const byName = new Map(models.map((model) => [model.name, model]));
  const pinned = pinnedKeys(library, models);
  const picked = new Map(
    references.items.map((reference) => [sourceOf(reference), reference]),
  );
  const offered = (item: LibraryItem) =>
    !(item.kind === "model" && item.name === exclude);
  const pins = pinnedItems(library, models).filter(offered);
  const modelItems = referable(models)
    .map((model) => modelItem(model.name))
    .filter(offered);
  const used = keepOrder(library.used.map(entryItem), usedOrder);
  if (used.some((item, index) => item.key !== usedOrder[index])) {
    setUsedOrder(used.map((item) => item.key));
  }
  const folder = library.folders.find(
    (entry) => entry.shows === "files" && source === `folder:${entry.path}`,
  );
  const folderPath = folder?.path ?? null;
  const showing: LibrarySource =
    folder || !source.startsWith("folder:") ? source : "pinned";
  const listed =
    inFolder !== null && inFolder.path === folderPath ? inFolder : null;
  const more = listed?.after ?? null;

  useEffect(() => {
    if (!open || folderPath === null) {
      return;
    }
    let current = true;
    // The server lists only a folder it knows is pinned, so the pin is kept first.
    pinsKept()
      .then(() => listReferenceFolder(folderPath))
      .then(
        (page) => current && setInFolder({ path: folderPath, ...page }),
        (cause: unknown) => {
          if (current) {
            setProblem(describe(cause));
            setInFolder({ path: folderPath, entries: [], after: null });
          }
        },
      );
    return () => {
      current = false;
    };
  }, [open, folderPath, reads]);

  const loadMore = async () => {
    if (listed === null || listed.after === null) {
      return;
    }
    const { path, after } = listed;
    setLoadingMore(true);
    try {
      const page = await listReferenceFolder(path, after);
      setInFolder((before) =>
        before?.path === path && before.after === after
          ? {
              path,
              entries: [...before.entries, ...page.entries],
              after: page.after,
            }
          : before,
      );
    } catch (cause) {
      setProblem(describe(cause));
    } finally {
      setLoadingMore(false);
    }
  };

  // The models here and a pinned folder's files are in folders. What is pinned or was used comes from anywhere.
  const placed: Placed[] | null =
    showing === "models"
      ? modelItems.map((item) => ({ item, at: item.name }))
      : folderPath !== null
        ? (listed?.entries ?? []).map((entry) => ({
            item: entryItem(entry),
            at: joined(entry.folder, entry.name),
          }))
        : null;
  const items =
    placed?.map(({ item }) => item) ?? (showing === "pinned" ? pins : used);
  const needle = query.trim().toLowerCase();
  // In folders, a filter finds what is in a folder of that name too, as the list of models does.
  const shownPlaced = (placed ?? []).filter(
    ({ at }) => !needle || at.toLowerCase().includes(needle),
  );
  const shown = placed
    ? shownPlaced.map(({ item }) => item)
    : items.filter((item) => item.name.toLowerCase().includes(needle));

  const tree = placed
    ? folderTree(shownPlaced.map(({ at }) => ({ path: at, folder: false })))
    : null;
  const byPlace = new Map(shownPlaced.map(({ item, at }) => [at, item]));
  // A filter opens every folder, since what it found may be in a closed one.
  const closed = needle ? NONE : (closedIn.get(showing) ?? NONE);
  const nested = tree !== null && tree.folders.length > 0;
  const rows = tree ? rowsOf(tree, closed) : [];
  const folders = tree ? foldersOf(tree) : [];
  // In the grid each folder is headed by its whole path, and closing one folds away only the files directly in it.
  const groups = folders.filter(({ files }) => files.length > 0);

  const toggleFolder = (path: string) => {
    if (needle) {
      return;
    }
    setClosedIn((before) => {
      const next = new Set(before.get(showing));
      if (!next.delete(path)) {
        next.add(path);
      }
      return new Map(before).set(showing, next);
    });
  };

  const toggleFolders = (openAll: boolean) =>
    setClosedIn((before) =>
      new Map(before).set(
        showing,
        new Set(openAll ? [] : folders.map(({ path }) => path).filter(Boolean)),
      ),
    );

  /** Run `work` with `id` showing as busy, adding what it staged. */
  const runBusy = (
    id: string,
    work: () => Promise<StagedReference[] | void>,
  ) => {
    if (choosing) {
      return;
    }
    setProblem(null);
    setChoosing(id);
    work()
      .then((staged) => {
        if (staged && staged.length > 0) {
          references.addStaged(staged);
        }
      })
      .catch((cause: unknown) => setProblem(describe(cause)))
      .finally(() => setChoosing(null));
  };

  const toggle = (item: LibraryItem) => {
    setProblem(null);
    const reference = picked.get(item.key);
    if (reference) {
      references.remove(reference.key);
      return;
    }
    if (item.kind === "model") {
      references.addModel(item.name);
      return;
    }
    if (loading.includes(item.key)) {
      return;
    }
    setLoading((current) => [...current, item.key]);
    stageReferenceFiles([item.path])
      .then((staged) => references.addStaged(staged))
      .catch((cause: unknown) => setProblem(describe(cause)))
      .finally(() =>
        setLoading((current) => current.filter((key) => key !== item.key)),
      );
  };

  const expand = (name: string, path: string) => {
    setProblem(null);
    readReferenceFile(path).then(
      (url) => setLarge({ name, url }),
      (cause: unknown) => setProblem(describe(cause)),
    );
  };

  const pinChosenFolder = (shows: PinnedFolder["shows"]) =>
    runBusy(`pin-${shows}`, async () => {
      const path = await chooseReferenceFolder();
      if (path) {
        pinFolder(path, shows);
        if (shows === "files") {
          setSource(`folder:${path}`);
        }
      }
    });

  const openFolderSource = (path: string) => {
    setProblem(null);
    setSource(`folder:${path}`);
    setReads((count) => count + 1);
  };

  /** The folder at `at` in the pinned one that shows, to work from all of it; null in a list of models. */
  const folderItem = (at: string) =>
    folderPath === null
      ? null
      : entryItem({
          name: baseName(at),
          path: pathIn(folderPath, at),
          kind: "folder",
        });

  const title =
    showing === "pinned"
      ? "Pinned"
      : showing === "models"
        ? "Models here"
        : showing === "used"
          ? "Used before"
          : baseName(folderPath ?? "");

  const empty =
    needle && items.length > 0
      ? `Nothing ${more === null ? "" : "listed so far "}in ${title} matches ${query.trim()}.`
      : showing === "pinned"
        ? "Nothing pinned yet. Pin a reference to keep it here for the next model."
        : showing === "models"
          ? "No model here has a script to work from yet."
          : showing === "used"
            ? "Nothing used here yet. Files sent to work from show here."
            : `${title} has nothing to work from${more === null ? "" : " so far"}.`;

  return {
    library,
    showing,
    setSource,
    openFolderSource,
    query,
    setQuery,
    needle,
    choosing,
    loading,
    loadingMore,
    shownProblem: problem ?? error,
    large,
    setLarge,
    byName,
    pinned,
    picked,
    pins,
    modelItems,
    used,
    folderPath,
    listed,
    more,
    items,
    shown,
    tree,
    byPlace,
    closed,
    nested,
    rows,
    groups,
    title,
    empty,
    toggleFolder,
    toggleFolders,
    runBusy,
    toggle,
    expand,
    pinChosenFolder,
    folderItem,
    loadMore,
  };
}
