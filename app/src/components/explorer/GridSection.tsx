import type { ReactNode } from "react";

import {
  EntryName,
  type EntryRenderContext,
} from "@/components/explorer/DetailsRow";
import type { GridSectionData } from "@/components/explorer/layout";
import { Icon } from "@/components/ui/icon";
import type { Row } from "@/lib/explorer/tree";
import { baseName } from "@/lib/paths";
import { cn } from "@/lib/utils";

function folderPart(row: Row, context: EntryRenderContext) {
  const { explorer, current, stop, dragging } = context;
  const selected = explorer.selection.paths.has(row.path);
  return {
    props: {
      role: "treeitem",
      "aria-selected": selected,
      "aria-current": row.path === current || undefined,
      "data-path": row.path,
      tabIndex: row.path === stop ? 0 : -1,
      "aria-level": 1,
      "aria-label": row.path,
    },
    naming: explorer.editing?.path === row.path,
    className: cn(
      "flex h-7 scroll-mt-1 items-center rounded-sm -outline-offset-2",
      selected ? "bg-accent-soft text-ink" : "hover:bg-hover",
      explorer.isCut(row.path) && "opacity-50",
      row.folder &&
        dragging?.into === row.path &&
        "ring-1 ring-accent ring-inset",
    ),
  };
}

/** A folder on the way to the one headed. Only its `own` place is its entry in the tree, and has its name typed. */
function FolderCrumb({
  row,
  own,
  first,
  context,
}: {
  row: Row;
  own: boolean;
  first: boolean;
  context: EntryRenderContext;
}) {
  const { props, naming, className } = folderPart(row, context);
  return (
    <span
      {...(own ? props : { "data-path": row.path, tabIndex: -1 })}
      data-crumb
      className={cn(className, "min-w-6 pr-px", first ? "pl-1" : "pl-0.5")}
    >
      <span
        data-handle
        className={cn("flex min-w-0 items-center", naming && own && "w-40")}
      >
        {first && <Icon name="folder" className="mr-1.5" />}
        {own ? (
          <EntryName
            row={row}
            explorer={context.explorer}
            onFocus={context.onFocus}
          />
        ) : (
          <span title={row.path} className="min-w-0 truncate">
            {baseName(row.path)}
          </span>
        )}
        <span className={cn("shrink-0", naming && own && "pl-1.5")}>/</span>
      </span>
    </span>
  );
}

/** One folder section in grid view: its breadcrumb heading and its grid of file tiles. */
export function GridSection({
  section,
  context,
  none,
  tile,
  mark,
}: {
  section: GridSectionData;
  context: EntryRenderContext;
  none: string;
  tile: (path: string) => ReactNode;
  mark: (path: string) => ReactNode;
}) {
  const { explorer, current, stop, onFocus } = context;
  const row = explorer.row(section.path);
  const headingPart = row ? folderPart(row, context) : null;
  const nested = section.above.length > 0;

  return (
    <div role="none" data-folder={section.path}>
      {row && headingPart && (
        <div
          role="none"
          className="mt-1 flex h-7 mono-annotation whitespace-nowrap text-ink-muted"
        >
          {/* Beside the names rather than in one, since the first may be of a folder on the way. */}
          <span
            data-path={row.path}
            data-crumb
            data-toggle
            aria-hidden
            className="grid w-6 shrink-0 place-items-center hover:text-ink"
          >
            <Icon
              name="chevron"
              className={cn("transition-transform", !row.open && "-rotate-90")}
            />
          </span>
          {section.above.map(({ path, own }, index) => {
            const above = explorer.row(path);
            return above ? (
              <FolderCrumb
                key={above.path}
                row={above}
                own={own}
                first={index === 0}
                context={context}
              />
            ) : null;
          })}
          <div
            {...headingPart.props}
            aria-expanded={row.open}
            className={cn(
              headingPart.className,
              "min-w-16 flex-1 pr-2",
              nested ? "pl-0.5" : "pl-1",
            )}
          >
            <span
              data-handle
              className={cn(
                "flex min-w-0 items-center gap-1.5",
                headingPart.naming && "flex-1",
              )}
            >
              {!nested && <Icon name="folder" />}
              <EntryName row={row} explorer={explorer} onFocus={onFocus} />
            </span>
            {section.files.length === 0 && !headingPart.naming && (
              <span className="ml-auto shrink-0 pl-3 text-ink-faint">
                {none}
              </span>
            )}
          </div>
        </div>
      )}
      {(row?.open ?? true) && section.files.length > 0 && (
        <div
          role="none"
          className="grid grid-cols-[repeat(auto-fill,minmax(96px,1fr))] items-start gap-1.5 p-0.5"
        >
          {section.files.map((path) => {
            const file = explorer.row(path);
            if (!file) {
              return null;
            }
            const selected = explorer.selection.paths.has(file.path);
            const naming = explorer.editing?.path === file.path;
            return (
              <div
                key={file.path}
                role="treeitem"
                aria-selected={selected}
                aria-current={file.path === current || undefined}
                data-path={file.path}
                tabIndex={file.path === stop ? 0 : -1}
                aria-level={2}
                data-handle
                className={cn(
                  "flex min-w-0 scroll-mt-1 flex-col gap-1 rounded-md p-1 -outline-offset-2",
                  selected ? "bg-accent-soft" : "hover:bg-hover",
                  file.path === current && "ring-1 ring-accent ring-inset",
                  explorer.isCut(file.path) && "opacity-50",
                )}
              >
                {tile(file.path)}
                <span className="flex min-w-0 items-center gap-1 text-caption font-medium">
                  {!naming && mark(file.path)}
                  <EntryName row={file} explorer={explorer} onFocus={onFocus} />
                </span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
