import type { ExplorerState } from "@/components/explorer/useExplorer";
import { Icon } from "@/components/ui/icon";
import { MenuItem, MenuSeparator } from "@/components/ui/menu";
import type { ModelListing } from "@/lib/api";
import type { Entry } from "@/lib/explorer/tree";
import type { NewModelStart } from "@/lib/models/requests";
import { pathIn } from "@/lib/paths";
import { copyText } from "@/lib/utils";

/** Context menu items for a model, folder, multi-selection, or empty background in Your models. */
export function ModelContextMenu({
  entry,
  explorer,
  listing,
  workable,
  onNew,
  onShow,
}: {
  entry: Entry | null;
  explorer: ExplorerState;
  listing: ModelListing | null;
  workable: ReadonlySet<string>;
  onNew: (start?: NewModelStart) => void;
  onShow: (entry: Entry | null) => void;
}) {
  const cutting = (path: string) => (
    <MenuItem disabled={!explorer.renames(path)} onClick={() => explorer.cut()}>
      <Icon name="cut" className="text-ink-muted" />
      <span className="flex-1">Cut</span>
      {!explorer.renames(path) && (
        <span className="pl-3 text-caption">Stop its run first</span>
      )}
    </MenuItem>
  );
  const renaming = (path: string) => (
    <MenuItem
      disabled={!explorer.renames(path)}
      onClick={() => explorer.rename(path)}
    >
      <Icon name="rename" className="text-ink-muted" />
      Rename
    </MenuItem>
  );
  const making = (path: string) => (
    <>
      <MenuItem onClick={() => onNew({ folder: explorer.folderAt(path) })}>
        <Icon name="add" className="text-ink-muted" />
        New model
      </MenuItem>
      <MenuItem onClick={() => explorer.newFolder(path)}>
        <Icon name="folder-add" className="text-ink-muted" />
        New folder
      </MenuItem>
      <MenuItem
        disabled={!explorer.pastes}
        onClick={() => explorer.paste(path)}
      >
        <Icon name="paste" className="text-ink-muted" />
        Paste
      </MenuItem>
    </>
  );
  const copyingPaths = (paths: string[]) =>
    listing && (
      <MenuItem
        onClick={() =>
          void copyText(
            paths
              .map((path) =>
                path ? pathIn(listing.directory, path) : listing.directory,
              )
              .join("\n"),
          )
        }
      >
        <Icon name="copy" className="text-ink-muted" />
        Copy as path
      </MenuItem>
    );
  const showing = (target: Entry | null) => (
    <MenuItem onClick={() => onShow(target)}>
      <Icon name="link-out" className="text-ink-muted" />
      Open folder
    </MenuItem>
  );
  const working = (names: string[]) => {
    const from = names.filter((name) => workable.has(name));
    return (
      <MenuItem
        disabled={from.length === 0}
        onClick={() => onNew({ models: from })}
      >
        <Icon name="model" className="text-ink-muted" />
        Use in a new model
      </MenuItem>
    );
  };
  const deleting = (
    <>
      <MenuSeparator />
      <MenuItem onClick={explorer.remove} className="text-danger">
        <Icon name="delete" />
        Delete
      </MenuItem>
    </>
  );

  if (entry === null) {
    return (
      <>
        {making("")}
        <MenuSeparator />
        {copyingPaths([""])}
        {showing(null)}
      </>
    );
  }
  const { path, folder } = entry;
  const picked = [...explorer.selection.paths];
  if (picked.length > 1) {
    return (
      <>
        {working(picked)}
        <MenuSeparator />
        {cutting(path)}
        {copyingPaths(picked)}
        {deleting}
      </>
    );
  }
  return (
    <>
      {folder ? making(path) : working([path])}
      <MenuSeparator />
      {cutting(path)}
      {renaming(path)}
      <MenuSeparator />
      {!folder && (
        <MenuItem onClick={() => void copyText(path)}>
          <Icon name="copy" className="text-ink-muted" />
          Copy name
        </MenuItem>
      )}
      {copyingPaths([path])}
      {showing(entry)}
      {deleting}
    </>
  );
}
