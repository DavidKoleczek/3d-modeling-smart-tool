import type { ReactNode } from "react";

import { NameField } from "@/components/explorer/NameField";
import type { Dragging } from "@/components/explorer/useDrag";
import type { Explorer as Model } from "@/components/explorer/useExplorer";
import { Icon } from "@/components/ui/icon";
import type { Row } from "@/lib/explorer/tree";
import { baseName } from "@/lib/paths";
import { cn } from "@/lib/utils";

const INDENT = 16;

export type EntryRenderContext = {
  explorer: Model;
  current: string | null;
  stop: string | null;
  dragging: Dragging | null;
  onFocus: (path: string) => void;
};

/** Inline entry name, or NameField when the row is being renamed or created. */
export function EntryName({
  row,
  explorer,
  onFocus,
}: {
  row: Row;
  explorer: Model;
  onFocus: (path: string) => void;
}) {
  const name = baseName(row.path);
  const { editing } = explorer;
  if (editing?.path !== row.path) {
    return (
      <span data-name title={row.path} className="min-w-0 truncate">
        {name}
      </span>
    );
  }
  return (
    <NameField
      name={name}
      problemOf={explorer.problemOf}
      onKeep={(typed, byKey) => {
        const kept = explorer.keep(typed);
        if (byKey && kept !== null) {
          onFocus(kept);
        }
      }}
      onDrop={(byKey) => {
        explorer.drop();
        if (byKey && editing.kind === "rename") {
          onFocus(row.path);
        }
      }}
    />
  );
}

/** One line in details view for a folder or file entry. */
export function DetailsRow({
  row,
  context,
  icon,
  detail,
}: {
  row: Row;
  context: EntryRenderContext;
  icon: (path: string) => ReactNode;
  detail: (path: string) => ReactNode;
}) {
  const { explorer, current, stop, dragging, onFocus } = context;
  const selected = explorer.selection.paths.has(row.path);
  const naming = explorer.editing?.path === row.path;
  const viewed = row.path === current;
  return (
    <div
      role="treeitem"
      aria-selected={selected}
      aria-current={viewed || undefined}
      data-path={row.path}
      tabIndex={row.path === stop ? 0 : -1}
      aria-level={row.depth + 1}
      aria-expanded={row.folder ? row.open : undefined}
      style={{ paddingLeft: (row.folder ? 8 : 26) + row.depth * INDENT }}
      className={cn(
        "relative flex h-6.5 scroll-mt-7 items-center gap-2 rounded-sm pr-2 whitespace-nowrap -outline-offset-2",
        selected ? "bg-accent-soft" : "hover:bg-hover",
        explorer.isCut(row.path) && "opacity-50",
        row.folder &&
          dragging?.into === row.path &&
          "ring-1 ring-accent ring-inset",
      )}
    >
      {viewed && (
        <span className="absolute inset-y-1 left-0 w-0.5 rounded-sm bg-accent" />
      )}
      <span
        data-handle
        className={cn(
          "flex min-w-12 items-center",
          row.folder ? "gap-1" : "gap-2",
          naming && "flex-1",
          viewed && "font-medium",
        )}
      >
        {row.folder ? (
          <>
            <span data-toggle aria-hidden className="-m-1 p-1">
              <Icon
                name="chevron"
                className={cn(
                  "text-ink-muted transition-transform",
                  !row.open && "-rotate-90",
                )}
              />
            </span>
            <Icon name="folder" className="mr-0.5 text-ink-muted" />
          </>
        ) : (
          icon(row.path)
        )}
        <EntryName row={row} explorer={explorer} onFocus={onFocus} />
      </span>
      {!naming && (
        <>
          <span className="min-w-0 flex-1" />
          {!row.folder && detail(row.path)}
        </>
      )}
    </div>
  );
}
