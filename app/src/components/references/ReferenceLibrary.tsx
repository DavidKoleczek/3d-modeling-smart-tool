import { useState } from "react";

import { FolderButtons } from "@/components/explorer/FolderButtons";
import {
  FolderLine,
  LibraryPinButton,
  LibraryRow,
  LibraryTile,
  type ShownLibraryItem,
} from "@/components/references/LibraryItems";
import { LibraryRail } from "@/components/references/LibraryRail";
import { useReferenceBrowser } from "@/components/references/useReferenceBrowser";
import { Button } from "@/components/ui/button";
import { Help, SearchInput } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { HeldImageDialog } from "@/components/ui/image-dialog";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Tooltip } from "@/components/ui/tooltip";
import type { ModelSummary } from "@/lib/api";
import { isImagePath } from "@/lib/images";
import { baseName } from "@/lib/paths";
import type { References } from "@/lib/references/references";
import { togglePin, type LibraryItem } from "@/lib/stores/library";
import { updateSettings, useSettings } from "@/lib/stores/settings";
import { cn } from "@/lib/utils";

const INDENT = 16;

/**
 * What a request can work from, to pick with a click: what the person pinned, the models here, what was sent or
 * given to the models here before, and pinned folders, each showing what is in it or opening the file dialog there.
 * The models here and a pinned folder's files show in the folders they are in, all of them open at first, and a folder
 * of files can be picked whole. Other files and folders come in by the dialogs under them, or dropped or pasted onto
 * whatever holds it.
 */
export function ReferenceLibrary({
  open,
  references,
  models,
  exclude,
}: {
  /** Whether it is in view, since what is in a folder is read again each time it comes into view. */
  open: boolean;
  references: References;
  models: ModelSummary[];
  /** The model the request is on, which is not offered to work from. */
  exclude?: string;
}) {
  const { settings } = useSettings();
  const [scroller, setScroller] = useState<HTMLDivElement | null>(null);
  const browser = useReferenceBrowser({ open, references, models, exclude });
  const grid = settings.references_view === "grid";

  const shownProps = (item: LibraryItem, at?: string): ShownLibraryItem => ({
    item,
    label: at === undefined ? item.name : baseName(at),
    model: item.kind === "model" ? browser.byName.get(item.name) : undefined,
    picked: browser.picked.has(item.key),
    pinned: browser.pinned.has(item.key),
    loading: browser.loading.includes(item.key),
    scroller,
    onToggle: () => browser.toggle(item),
    onPin: () => togglePin(item, models),
    onExpand:
      item.kind === "file" && isImagePath(item.path)
        ? () => browser.expand(item.name, item.path)
        : undefined,
  });

  const folderPicked = (at: string) =>
    browser.picked.has(browser.folderItem(at)?.key ?? "");

  /** What can be done with a folder inside a pinned one: work from all of it, or pin it. */
  const folderActions = (at: string) => {
    const item = browser.folderItem(at);
    if (item === null) {
      return null;
    }
    const isPicked = browser.picked.has(item.key);
    return (
      <>
        <button
          type="button"
          aria-pressed={isPicked}
          aria-label={
            isPicked
              ? `Leave out ${item.name}`
              : `Work from all of ${item.name}`
          }
          title={
            isPicked ? "Picked; click to leave it out" : "Work from all of it"
          }
          onClick={() => browser.toggle(item)}
          className={cn(
            "grid size-6 place-items-center rounded-sm group-hover/item:opacity-100 group-has-focus-visible/item:opacity-100 hover:text-ink",
            isPicked ? "text-accent-ink" : "text-ink-muted opacity-0",
          )}
        >
          {browser.loading.includes(item.key) ? (
            <LoadingMark />
          ) : (
            <Icon name={isPicked ? "check" : "add"} />
          )}
        </button>
        <LibraryPinButton
          name={item.name}
          pinned={browser.pinned.has(item.key)}
          onPin={() => togglePin(item, models)}
        />
      </>
    );
  };

  const tiles = (list: { item: LibraryItem; at?: string }[]) => (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(96px,1fr))] gap-2">
      {list.map(({ item, at }) => (
        <LibraryTile key={item.key} {...shownProps(item, at)} />
      ))}
    </ul>
  );

  const viewLabel = grid ? "Show as details" : "Show as a grid";

  return (
    <div className="flex min-h-0 flex-1">
      <LibraryRail
        showing={browser.showing}
        pinsCount={browser.pins.length}
        modelsCount={browser.modelItems.length}
        usedCount={browser.used.length}
        folders={browser.library.folders}
        choosing={browser.choosing}
        onSource={browser.setSource}
        onOpenFolder={browser.openFolderSource}
        onPinFolder={browser.pinChosenFolder}
        onBusy={browser.runBusy}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-9 shrink-0 items-center gap-1.5 border-b border-line pr-1.5 pl-3">
          <span
            title={browser.folderPath ?? undefined}
            className="min-w-0 flex-1 truncate text-label"
          >
            {browser.title}
          </span>
          <SearchInput
            value={browser.query}
            onChange={browser.setQuery}
            onKeyDown={(event) => {
              if (event.key === "Escape" && browser.query) {
                event.stopPropagation();
                browser.setQuery("");
              }
            }}
            placeholder="Filter"
            aria-label={`Filter ${browser.title}`}
            className="h-6 w-36 min-w-0"
          />
          <Tooltip content={viewLabel}>
            <Button
              size="sm"
              icon
              aria-label={viewLabel}
              onClick={() =>
                updateSettings((before) => ({
                  ...before,
                  references_view: grid ? "details" : "grid",
                }))
              }
            >
              <Icon name={grid ? "rows" : "grid"} />
            </Button>
          </Tooltip>
          <FolderButtons
            shown={(grid
              ? browser.groups
              : browser.rows.filter((row) => row.folder)
            )
              .filter(({ path }) => path)
              .map(({ path }) => !browser.closed.has(path))}
            searching={browser.needle !== ""}
            onToggleAll={browser.toggleFolders}
          />
        </header>
        <div
          ref={setScroller}
          className={cn(
            "min-h-0 flex-1 overflow-y-auto",
            grid ? "p-2.5" : "p-1.5",
          )}
        >
          {browser.shownProblem && (
            <Help error className="mt-0 mb-2">
              {browser.shownProblem}
            </Help>
          )}
          {browser.folderPath !== null && browser.listed === null ? (
            <p className="flex items-center justify-center gap-2 px-1 py-6 text-caption text-ink-muted">
              <LoadingMark />
              Looking in {browser.title}...
            </p>
          ) : browser.shown.length === 0 ? (
            <p className="px-1 py-6 text-center text-caption text-ink-muted">
              {browser.empty}
            </p>
          ) : browser.tree === null ? (
            grid ? (
              tiles(browser.shown.map((item) => ({ item })))
            ) : (
              <ul className="flex flex-col gap-px">
                {browser.shown.map((item) => (
                  <LibraryRow key={item.key} {...shownProps(item)} indent={8} />
                ))}
              </ul>
            )
          ) : grid ? (
            <div className="flex flex-col gap-3">
              {browser.groups.map(({ path, files }) => (
                <section key={path} aria-label={path || browser.title}>
                  {path && (
                    <div className={cn(!browser.closed.has(path) && "mb-1.5")}>
                      <FolderLine
                        path={path}
                        whole
                        open={!browser.closed.has(path)}
                        picked={folderPicked(path)}
                        indent={0}
                        onToggle={() => browser.toggleFolder(path)}
                      >
                        {folderActions(path)}
                      </FolderLine>
                    </div>
                  )}
                  {!browser.closed.has(path) &&
                    tiles(
                      files.flatMap((at) => {
                        const item = browser.byPlace.get(at);
                        return item ? [{ item, at }] : [];
                      }),
                    )}
                </section>
              ))}
            </div>
          ) : (
            <ul className="flex flex-col gap-px">
              {browser.rows.map((row) => {
                if (row.folder) {
                  return (
                    <li key={row.path}>
                      <FolderLine
                        path={row.path}
                        whole={false}
                        open={row.open}
                        picked={folderPicked(row.path)}
                        indent={4 + row.depth * INDENT}
                        onToggle={() => browser.toggleFolder(row.path)}
                      >
                        {folderActions(row.path)}
                      </FolderLine>
                    </li>
                  );
                }
                const item = browser.byPlace.get(row.path);
                return (
                  item && (
                    <LibraryRow
                      key={item.key}
                      {...shownProps(item, row.path)}
                      indent={(browser.nested ? 24 : 8) + row.depth * INDENT}
                    />
                  )
                );
              })}
            </ul>
          )}
          {browser.more !== null && (
            <div className="flex items-center justify-center gap-3 py-4">
              <span className="mono-annotation text-ink-muted">
                {browser.items.length} files listed
              </span>
              <Button
                size="sm"
                variant="secondary"
                disabled={browser.loadingMore}
                onClick={() => void browser.loadMore()}
              >
                {browser.loadingMore && <LoadingMark />}
                Load more
              </Button>
            </div>
          )}
        </div>
      </div>
      <HeldImageDialog
        image={browser.large}
        onClose={() => browser.setLarge(null)}
      />
    </div>
  );
}
