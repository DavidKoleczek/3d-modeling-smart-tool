import type { RefObject } from "react";

import { FolderButtons } from "@/components/explorer/FolderButtons";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Kbd } from "@/components/ui/kbd";
import { Tooltip } from "@/components/ui/tooltip";
import { changeClosedFolders } from "@/lib/stores/library";
import { updateSettings } from "@/lib/stores/settings";

/** Header bar and search/new-model strip for Your models. */
export function ModelListHeader({
  count,
  grid,
  latest,
  searching,
  opened,
  folders,
  query,
  onQuery,
  search,
  onNew,
  onNewFolder,
}: {
  count: number | null;
  grid: boolean;
  latest: boolean;
  searching: boolean;
  opened: boolean[];
  folders: string[];
  query: string;
  onQuery: (value: string) => void;
  search: RefObject<HTMLInputElement | null>;
  onNew: () => void;
  onNewFolder: () => void;
}) {
  const toggle = grid ? "Show as details" : "Show as a grid";
  return (
    <>
      <header className="flex h-8 shrink-0 items-center gap-0.5 border-b border-line pr-1.5 pl-3 text-label">
        <h2 className="min-w-0 truncate">Your models</h2>
        {count !== null && (
          <span className="ml-1.5 mono-annotation text-ink-muted">{count}</span>
        )}
        <span className="flex-1" />
        <Tooltip content="New folder">
          <Button size="sm" icon aria-label="New folder" onClick={onNewFolder}>
            <Icon name="folder-add" />
          </Button>
        </Tooltip>
        <Tooltip content={latest ? "Sort by name" : "Sort by latest"}>
          <Button
            size="sm"
            icon
            aria-label="Sort by latest"
            aria-pressed={latest}
            onClick={() =>
              updateSettings((before) => ({
                ...before,
                models_sort: latest ? "name" : "latest",
              }))
            }
          >
            <Icon name="sort" />
          </Button>
        </Tooltip>
        <Tooltip content={toggle}>
          <Button
            size="sm"
            icon
            aria-label={toggle}
            onClick={() =>
              updateSettings((before) => ({
                ...before,
                models_view: grid ? "details" : "grid",
              }))
            }
          >
            <Icon name={grid ? "rows" : "grid"} />
          </Button>
        </Tooltip>
        <FolderButtons
          shown={opened}
          searching={searching}
          onToggleAll={(open) =>
            changeClosedFolders(() => (open ? [] : folders))
          }
        />
      </header>
      <div className="m-2 flex shrink-0 items-center gap-1.5">
        <Tooltip content="New model" keys="N">
          <Button
            variant="secondary"
            size="sm"
            aria-label="New model"
            onClick={onNew}
          >
            <Icon name="add" />
            {/* The pane can be dragged narrower than the label and the search field need. */}
            <span className="hidden @3xs:inline">New model</span>
          </Button>
        </Tooltip>
        <label className="flex h-6 min-w-0 flex-1 items-center gap-1.5 rounded-sm border border-line-control bg-field pr-1 pl-2 text-ink-muted focus-within:border-ink focus-within:bg-panel">
          <Icon name="search" />
          <input
            ref={search}
            type="search"
            value={query}
            onChange={(event) => onQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                onQuery("");
                event.currentTarget.blur();
              }
            }}
            placeholder="Search"
            aria-label="Search models"
            className="min-w-0 flex-1 bg-transparent text-label font-normal text-ink outline-none placeholder:text-ink-muted [&::-webkit-search-cancel-button]:hidden"
          />
          {!query && <Kbd>/</Kbd>}
        </label>
      </div>
    </>
  );
}
