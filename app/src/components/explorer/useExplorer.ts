import { useState } from "react";

import {
  baseName,
  folderOf,
  foldersAbove,
  freeName,
  joined,
  topmost,
  within,
} from "@/lib/paths";
import {
  all,
  moved,
  NOTHING,
  only,
  ranged,
  showing,
  toggled,
  type Selection,
} from "@/lib/selection";
import {
  folderTree,
  foldersOf,
  rowsOf,
  type Entry,
  type Row,
} from "@/lib/tree";

export type View = "details" | "grid";

/** The name being typed in place: an entry's new one, or that of a folder which shows before it is made. */
export type Editing = { kind: "rename" | "new"; path: string };

const NEW_FOLDER = "new-folder";

/**
 * A file tree as a file manager has it: what shows, what is selected, the name being typed, and what was cut. It
 * changes nothing itself. What the person does is reported, and shows once the entries given have it.
 */
export function useExplorer({
  entries,
  every = entries,
  view,
  changed,
  current,
  closed,
  fixed,
  problemOf,
  onOpen,
  onToggle,
  onMove,
  onNewFolder,
  onDelete,
}: {
  /** The files, and the folders, which need not have a file in them. A file's folders need not be listed. */
  entries: Entry[];
  /** Everything there is, when `entries` is only some of it, so a name is known to be taken though it does not show. */
  every?: Entry[];
  view: View;
  /** When each file last changed, to list the latest first; left out, everything is in name order. */
  changed?: (file: string) => number;
  /** The file in view, which the selection goes to when something else brings another into view; none clears it. */
  current: string | null;
  /** The folders that are closed. In the grid, that folds away only the files directly in one. */
  closed: ReadonlySet<string>;
  /** The files that cannot be renamed or moved for now, nor a folder one of them is in. */
  fixed: ReadonlySet<string>;
  /** Why nothing can be given the name, a path's last part; null when something can. */
  problemOf: (name: string) => string | null;
  /** A file was picked alone, by a click, an arrow, or Enter. */
  onOpen: (path: string) => void;
  onToggle: (folder: string, open: boolean) => void;
  /** An entry was given another name, or put in another folder. `to` is free: a name taken there has a number. */
  onMove: (from: string, to: string, folder: boolean) => void;
  onNewFolder: (path: string) => void;
  onDelete: (entries: Entry[]) => void;
}) {
  const [kept, setKept] = useState<Selection>(() =>
    current === null ? NOTHING : only(current),
  );
  const [followed, setFollowed] = useState(current);
  const [editing, setEditing] = useState<Editing | null>(null);
  // What was cut, to be pasted somewhere.
  const [clip, setClip] = useState<string[] | null>(null);
  if (current !== followed) {
    setFollowed(current);
    if (current === null) {
      setKept(NOTHING);
    } else if (!kept.paths.has(current)) {
      setKept(only(current));
    }
  }

  const root = folderTree(
    editing?.kind === "new"
      ? [...entries, { path: editing.path, folder: true }]
      : entries,
    changed,
  );
  const folders = foldersOf(root);
  // The folders with only folders in them, which the grid has nothing to show under.
  const passed = new Set(
    view === "grid"
      ? folders
          .filter(
            (folder) =>
              folder.path !== "" &&
              folder.files.length === 0 &&
              folder.folders.length > 0,
          )
          .map((folder) => folder.path)
      : [],
  );
  const sections = folders
    .filter((folder) => !passed.has(folder.path))
    .map((folder, index, shown) => ({
      path: folder.path,
      files: folder.files,
      above: foldersAbove(folder.path).map((path) => ({
        path,
        // The sections in a folder are one after another, so the first is the one after a section outside it.
        own: passed.has(path) && !within(shown[index - 1]?.path ?? "", path),
      })),
    }));
  const rows: Row[] =
    view === "details"
      ? rowsOf(root, closed)
      : folders.flatMap((folder) => [
          ...(folder.path === ""
            ? []
            : [
                {
                  path: folder.path,
                  folder: true,
                  depth: 0,
                  open: !closed.has(folder.path),
                },
              ]),
          ...(closed.has(folder.path) ? [] : folder.files).map((path) => ({
            path,
            folder: false,
            depth: 0,
            open: false,
          })),
        ]);
  const order = rows.map((row) => row.path);
  const byPath = new Map(rows.map((row) => [row.path, row]));
  const selection = showing(kept, order);
  // Whether each thing there is is a folder, showing or not.
  const kinds = new Map([
    ...every.map((entry) => [entry.path, entry.folder] as const),
    ...folders.map((folder) => [folder.path, true] as const),
  ]);
  const taken = new Set(
    [...kinds.keys()]
      .filter((path) => path !== editing?.path)
      .map((path) => path.toLowerCase()),
  );

  const isFixed = (path: string) =>
    [...fixed].some((file) => within(file, path));

  /** Pick a file alone, which also brings it into view. A folder is only selected. */
  const pick = (path: string) => {
    setKept(only(path));
    if (byPath.get(path)?.folder === false) {
      onOpen(path);
    }
  };

  const toggle = (path: string) => {
    const row = byPath.get(path);
    // One with only folders in it has nothing of its own to fold away in the grid.
    if (row?.folder && !passed.has(path)) {
      onToggle(path, !row.open);
    }
  };

  /**
   * The selection stretched to the entry. A folder that is only named on the way to one in it is left out of what is
   * between, since it would take in what is past the ends too.
   */
  const stretched = (path: string, add = false) =>
    ranged(
      selection,
      order.filter(
        (each) =>
          !passed.has(each) || each === path || each === selection.anchor,
      ),
      path,
      add,
    );

  /** The folder something put on the entry lands in: a folder itself, and for a file the folder it is in. */
  const folderAt = (path: string) => (kinds.get(path) ? path : folderOf(path));

  /** The folder a new folder or a paste goes in when none is named: by the entry the keys move from, or the top. */
  const folderBy = (beside?: string) => {
    const by = beside ?? selection.lead;
    return by === null || !kinds.has(by) ? "" : folderAt(by);
  };

  /** Whether the entry would go anywhere, put into the folder. */
  const lands = (path: string, folder: string) => {
    // A folder cannot go into itself, or into a folder inside it.
    if (!kinds.has(path) || (kinds.get(path) && within(folder, path))) {
      return false;
    }
    return folderOf(path) !== folder;
  };

  /** What of the selection, or the entry alone when it is not in it, can be moved now. */
  const movable = (path?: string) => {
    const picked =
      path === undefined || selection.paths.has(path)
        ? order.filter((each) => selection.paths.has(each))
        : [path];
    return topmost(picked).filter((each) => !isFixed(each));
  };

  /** Move the entries into the folder. Each takes a number where its name is taken. */
  const putInto = (paths: string[], folder: string) => {
    const used = new Set(taken);
    const put: string[] = [];
    for (const path of topmost(paths)) {
      if (!lands(path, folder) || isFixed(path)) {
        continue;
      }
      const to = freeName(joined(folder, baseName(path)), (each) =>
        used.has(each.toLowerCase()),
      );
      used.add(to.toLowerCase());
      onMove(path, to, kinds.get(path) ?? false);
      put.push(to);
    }
    if (put.length === 0) {
      return;
    }
    // What was put somewhere is what is selected there, so a closed folder it went into opens to show it.
    if (byPath.get(folder)?.open === false) {
      onToggle(folder, true);
    }
    setKept({ paths: new Set(put), anchor: put[0], lead: put[put.length - 1] });
  };

  return {
    view,
    /** The path of every folder but the top, showing or not. */
    folders: folders.map((folder) => folder.path).filter(Boolean),
    /** Whether each folder that shows, and can be opened and closed there, is open. */
    opened: rows
      .filter((row) => row.folder && !passed.has(row.path))
      .map((row) => row.open),
    /**
     * What the grid shows, from the top down: each folder that has files in it, or nothing at all, and the folders
     * `above` it. One of those with only folders in it has no section, and its `own` place is in the first one inside.
     */
    sections,
    /** What shows, from top to bottom. */
    rows,
    order,
    selection,
    editing,
    row: (path: string): Row | undefined => byPath.get(path),
    /** The folder the selection is in, as a new file goes in: a folder picked, or the folder of a file; null for none. */
    here: selection.lead === null ? null : folderBy(),
    select: setKept,
    pick,
    toggle,
    folderAt,
    /** A click on an entry, as a file manager takes it with Ctrl or Shift held. */
    click(path: string, held: { toggle: boolean; range: boolean }) {
      if (held.range) {
        setKept(stretched(path, held.toggle));
      } else if (held.toggle) {
        setKept(toggled(selection, path));
      } else {
        pick(path);
        toggle(path);
      }
    },
    /** Move to an entry with the keys, or with `extend` stretch the selection to it. */
    go(path: string | null, extend: boolean) {
      if (path === null) {
        return;
      }
      if (extend) {
        setKept(stretched(path));
      } else {
        pick(path);
      }
    },
    selectAll: () => setKept(all(selection, order)),
    clear: () => setKept(NOTHING),
    /** Whether the entry can be renamed or moved now. */
    renames: (path: string) => !isFixed(path),
    /** Start typing another name for an entry, in place. */
    rename(path: string) {
      if (byPath.has(path) && !isFixed(path)) {
        setEditing({ kind: "rename", path });
        if (!selection.paths.has(path)) {
          setKept(only(path));
        }
      }
    },
    /**
     * Show a new folder with its name ready to type. It goes inside `beside` when that is a folder, and beside it
     * when it is a file. Without `beside` it goes by the entry the keys move from, or at the top when there is none.
     */
    newFolder(beside?: string) {
      const parent = folderBy(beside);
      if (byPath.get(parent)?.open === false) {
        onToggle(parent, true);
      }
      const path = freeName(joined(parent, NEW_FOLDER), (each) =>
        taken.has(each.toLowerCase()),
      );
      setEditing({ kind: "new", path });
      setKept(only(path));
    },
    /** Why the entry being named cannot be given the name typed; null when it can. */
    problemOf(typed: string): string | null {
      // The name it has stays, even one the tool would not give.
      if (editing === null || typed === baseName(editing.path)) {
        return null;
      }
      return (
        problemOf(typed) ??
        (taken.has(joined(folderOf(editing.path), typed).toLowerCase())
          ? `${typed} is already taken here.`
          : null)
      );
    },
    /**
     * Keep the name typed, and return the path the entry has with it. An empty name, or the name it has, leaves an
     * entry as it is, and a new folder with the name it was shown under.
     */
    keep(typed: string): string | null {
      if (editing === null) {
        return null;
      }
      setEditing(null);
      const { kind, path } = editing;
      const to = joined(folderOf(path), typed || baseName(path));
      if (kind === "new") {
        onNewFolder(to);
        setKept(only(to));
      } else if (to !== path) {
        onMove(path, to, byPath.get(path)?.folder ?? false);
        setKept(moved(selection, path, to));
      }
      return to;
    },
    /** Put the old name back, or drop the new folder. */
    drop() {
      setEditing(null);
    },
    /** Delete was asked for, of everything selected. */
    remove() {
      const picked = new Set(topmost([...selection.paths]));
      const asked = rows.filter((row) => picked.has(row.path));
      if (asked.length > 0) {
        onDelete(asked.map(({ path, folder }) => ({ path, folder })));
      }
    },
    /** What a drag that starts on the entry takes with it: the selection when the entry is in it, else the entry. */
    take: (path: string) => movable(path),
    /** Whether any of the entries would go anywhere, dropped into the folder. */
    allows: (paths: string[], folder: string) =>
      paths.some((path) => lands(path, folder)),
    putInto,
    /** Open the entry when it is a closed folder, as when something is held over it. */
    hold(path: string) {
      const row = byPath.get(path);
      if (row?.folder && !row.open && !passed.has(path)) {
        onToggle(path, true);
      }
    },
    /** Cut the selection, to be moved where it is pasted. */
    cut() {
      const paths = movable();
      if (paths.length > 0) {
        setClip(paths);
      }
    },
    /** Whether the entry was cut, or is in a folder that was, and waits to be pasted. */
    isCut: (path: string) => clip?.some((each) => within(path, each)) ?? false,
    /** Forget what was cut. Says whether anything was. */
    uncut() {
      setClip(null);
      return clip !== null;
    },
    /** Whether there is something to paste. */
    pastes: clip?.some((path) => kinds.has(path)) ?? false,
    /**
     * Move what was cut into the folder `beside` is or is in, or without it by the entry the keys move from, or to the
     * top.
     */
    paste(beside?: string) {
      if (clip !== null) {
        putInto(clip, folderBy(beside));
        setClip(null);
      }
    },
  };
}

export type Explorer = ReturnType<typeof useExplorer>;
