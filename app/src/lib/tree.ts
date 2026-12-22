import { baseName, byName, folderOf } from "@/lib/paths";

/** A file, such as a model, or a folder, by its path with forward slashes from the top of what the tree shows. */
export type Entry = { path: string; folder: boolean };

/** A folder with the folders and the files directly in it, each in the tree's order. The top has the path "". */
export type Folder = {
  path: string;
  name: string;
  folders: Folder[];
  /** The paths of its files. */
  files: string[];
};

/** A line of the tree as it shows: an entry, how deep it is, and for a folder whether it is open. */
export type Row = Entry & { depth: number; open: boolean };

/** The files whose path has `query` in it, whatever its case; every entry for an empty query. */
export function matching(entries: Entry[], query: string): Entry[] {
  const wanted = query.trim().toLowerCase();
  return wanted
    ? entries.filter(
        (entry) => !entry.folder && entry.path.toLowerCase().includes(wanted),
      )
    : entries;
}

/**
 * The entries as a tree. A folder that only a file's path names is in it as well. Each folder is in name order, or
 * given `changed`, when each file last did, the latest first, with a folder as late as the latest file inside it.
 */
export function folderTree(
  entries: Entry[],
  changed?: (file: string) => number,
): Folder {
  const root: Folder = { path: "", name: "", folders: [], files: [] };
  const folders = new Map<string, Folder>([["", root]]);
  const folder = (path: string): Folder => {
    const known = folders.get(path);
    if (known) {
      return known;
    }
    const made = { path, name: baseName(path), folders: [], files: [] };
    folders.set(path, made);
    folder(folderOf(path)).folders.push(made);
    return made;
  };
  for (const entry of entries) {
    if (entry.folder) {
      folder(entry.path);
    } else {
      folder(folderOf(entry.path)).files.push(entry.path);
    }
  }
  const times = new Map<string, number>();
  if (changed) {
    const timed = (each: Folder): number => {
      for (const file of each.files) {
        times.set(file, changed(file));
      }
      const latest = Math.max(
        0,
        ...each.files.map((file) => times.get(file) ?? 0),
        ...each.folders.map(timed),
      );
      times.set(each.path, latest);
      return latest;
    };
    timed(root);
  }
  // Without times, or between two of the same time, by name.
  const compare = (a: string, b: string) =>
    (times.get(b) ?? 0) - (times.get(a) ?? 0) ||
    byName(baseName(a), baseName(b));
  for (const each of folders.values()) {
    each.folders.sort((a, b) => compare(a.path, b.path));
    each.files.sort(compare);
  }
  return root;
}

/**
 * The lines of the tree from top to bottom: in each folder its folders, then its files. What is in a folder named in
 * `closed` is left out.
 */
export function rowsOf(
  folder: Folder,
  closed: ReadonlySet<string>,
  depth = 0,
): Row[] {
  return [
    ...folder.folders.flatMap((inside) => {
      const open = !closed.has(inside.path);
      return [
        { path: inside.path, folder: true, depth, open },
        ...(open ? rowsOf(inside, closed, depth + 1) : []),
      ];
    }),
    ...folder.files.map((path) => ({
      path,
      folder: false,
      depth,
      open: false,
    })),
  ];
}

/** Every folder, the top first and then each with the folders in it, in the order the tree shows them. */
export function foldersOf(folder: Folder): Folder[] {
  return [folder, ...folder.folders.flatMap(foldersOf)];
}
