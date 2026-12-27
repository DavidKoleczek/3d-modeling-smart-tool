import {
  folderTree,
  foldersOf,
  rowsOf,
  type Entry,
  type Row,
} from "@/lib/explorer/tree";
import { foldersAbove, within } from "@/lib/paths";

export type View = "details" | "grid";

/** The name being typed in place: an entry's new one, or that of a folder which shows before it is made. */
export type Editing = { kind: "rename" | "new"; path: string };

export type GridSectionData = {
  path: string;
  files: string[];
  above: { path: string; own: boolean }[];
};

/** Derive the tree folders, grid sections, visible rows, and lookup maps for Explorer. */
export function deriveLayout({
  entries,
  every,
  view,
  closed,
  editing,
  changed,
}: {
  entries: Entry[];
  every: Entry[];
  view: View;
  closed: ReadonlySet<string>;
  editing: Editing | null;
  changed?: (file: string) => number;
}) {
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
  const sections: GridSectionData[] = folders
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
  return { folders, passed, sections, rows, order, byPath, kinds, taken };
}
