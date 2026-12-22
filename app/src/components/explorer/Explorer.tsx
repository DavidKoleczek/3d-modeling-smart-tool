import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";

import { NameField } from "@/components/explorer/NameField";
import { useBox } from "@/components/explorer/useBox";
import { useDrag } from "@/components/explorer/useDrag";
import type { Explorer as Model } from "@/components/explorer/useExplorer";
import { Icon } from "@/components/ui/icon";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuTrigger,
} from "@/components/ui/menu";
import { baseName, folderOf } from "@/lib/paths";
import { boxed, only, stepped } from "@/lib/selection";
import type { Entry, Row } from "@/lib/tree";
import { cn } from "@/lib/utils";

const INDENT = 16;

/** How the files are drawn, each by its path. Folders are drawn the same everywhere. */
export type Drawing = {
  /** A file's small preview, before its name in a row. */
  icon: (path: string) => ReactNode;
  /** What follows a file's name in its row, at the row's far end. */
  detail: (path: string) => ReactNode;
  /** A file's preview in the grid, over its name. */
  tile: (path: string) => ReactNode;
  /** What goes before a file's name in the grid, such as a mark for its status. */
  mark: (path: string) => ReactNode;
  /**
   * The items of the menu a right click opens: on an entry, which is then in the selection, or with null on the
   * space under the entries.
   */
  menu: (entry: Entry | null) => ReactNode;
};

function itemOf(list: HTMLElement, path: string): HTMLElement | null {
  return list.querySelector(
    `[role="treeitem"][data-path="${CSS.escape(path)}"]`,
  );
}

/** Whether the focus is on the entry, wherever in the list it is named. */
function focusedOn(path: string): boolean {
  const focused = document.activeElement;
  return focused instanceof HTMLElement && focused.dataset.path === path;
}

/**
 * The entry above or below another as they are laid out, for the grid, where the next one in order is beside it.
 * It is the nearest line that way, and in that line whatever is closest across.
 */
function beside(list: HTMLElement, path: string, down: boolean): string | null {
  const from = (
    focusedOn(path) ? document.activeElement : itemOf(list, path)
  )?.getBoundingClientRect();
  if (!from) {
    return null;
  }
  let best: { path: string; away: number; across: number } | null = null;
  for (const each of list.querySelectorAll<HTMLElement>('[role="treeitem"]')) {
    const rect = each.getBoundingClientRect();
    if (down ? rect.top < from.bottom - 1 : rect.bottom > from.top + 1) {
      continue;
    }
    // By their tops, which a line's entries share, since a tall preview reaches further down than the ones beside it.
    const away = Math.abs(rect.top - from.top);
    const middle = from.left + from.width / 2;
    const across =
      middle < rect.left
        ? rect.left - middle
        : middle > rect.right
          ? middle - rect.right
          : 0;
    if (
      best === null ||
      away < best.away - 1 ||
      (Math.abs(away - best.away) <= 1 && across < best.across)
    ) {
      best = { path: each.dataset.path ?? "", away, across };
    }
  }
  return best?.path ?? null;
}

/**
 * A file tree, as details, one line an entry, or as a grid of the files under the folder each is in, whose heading
 * names the folders above it, each to work with there too. Folders open and close in both. Clicks, Ctrl and Shift, the
 * arrow keys, and a box drawn from blank space select as in a file manager. A name is typed in place, and entries are
 * dragged to another folder, or cut and pasted there. `useExplorer` holds what it shows.
 */
export function Explorer({
  explorer,
  label,
  current,
  draw,
  none,
  header,
  children,
}: {
  explorer: Model;
  /** Names the tree, for a screen reader. */
  label: string;
  /** The file in view, which is marked whether or not it is selected. */
  current: string | null;
  draw: Drawing;
  /** What the grid says of a folder with nothing in it. */
  none: string;
  /** Stays at the top of the details view, over the lines, such as the names of what `detail` shows. */
  header?: ReactNode;
  /** Shows under the entries. */
  children?: ReactNode;
}) {
  const list = useRef<HTMLDivElement>(null);
  const { selection, order, editing, view } = explorer;
  const { box, start, drew } = useBox(list, (adding) => {
    const kept = adding ? selection : null;
    return (touched) => explorer.select(boxed(kept, touched));
  });
  const drag = useDrag(list, {
    take: explorer.take,
    folderAt: explorer.folderAt,
    allows: explorer.allows,
    onHold: explorer.hold,
    onDrop: explorer.putInto,
  });
  const { dragging } = drag;
  // What the menu is about: the entry that was right clicked, or none for the space under the entries.
  const [menuOn, setMenuOn] = useState<Entry | null>(null);
  // The one stop the Tab key makes in the tree: where the keys last were, or the top.
  const stop = selection.lead ?? order[0] ?? null;
  const lead = selection.lead;

  // The keys move the focus with the selection, while the focus is in the tree and not in a name being typed.
  useEffect(() => {
    const element = list.current;
    const focused = document.activeElement;
    if (
      lead !== null &&
      element?.contains(focused) &&
      !(focused instanceof HTMLInputElement) &&
      !focusedOn(lead)
    ) {
      itemOf(element, lead)?.focus();
    }
  }, [lead]);

  const focusOn = (path: string) =>
    requestAnimationFrame(() => {
      if (list.current) {
        itemOf(list.current, path)?.focus();
      }
    });

  /** The entry an event in the tree is for. One from a menu, which React passes up from outside the tree, has none. */
  const entryOf = (event: MouseEvent | KeyboardEvent): string | null => {
    const target = event.target as HTMLElement;
    return event.currentTarget.contains(target)
      ? (target.closest<HTMLElement>("[data-path]")?.dataset.path ?? null)
      : null;
  };
  const inTree = (event: MouseEvent | KeyboardEvent) =>
    event.currentTarget.contains(event.target as Node) &&
    (event.target as HTMLElement).closest("input") === null;

  const clicked = (event: MouseEvent) => {
    if (!inTree(event) || drew() || drag.dragged()) {
      return;
    }
    const path = entryOf(event);
    if (path === null) {
      explorer.clear();
      list.current?.focus();
    } else if ((event.target as HTMLElement).closest("[data-toggle]")) {
      explorer.toggle(path);
    } else {
      explorer.click(path, {
        toggle: event.ctrlKey || event.metaKey,
        range: event.shiftKey,
      });
    }
  };

  // A double click on a name renames it, as in a file manager.
  const doubleClicked = (event: MouseEvent) => {
    const path = entryOf(event);
    if (
      path !== null &&
      inTree(event) &&
      (event.target as HTMLElement).closest("[data-name]")
    ) {
      explorer.rename(path);
    }
  };

  const menuOpened = (event: MouseEvent) => {
    // A name being typed keeps the menu a field has, to paste into it.
    if ((event.target as HTMLElement).closest("input") !== null) {
      event.stopPropagation();
      return;
    }
    const row = explorer.row(entryOf(event) ?? "");
    setMenuOn(row ? { path: row.path, folder: row.folder } : null);
    // A right click on an entry outside the selection selects it first, so the menu is about what looks picked.
    if (row && !selection.paths.has(row.path)) {
      explorer.select(only(row.path));
    }
  };

  const keys = (event: KeyboardEvent) => {
    if (!inTree(event) || event.altKey) {
      return;
    }
    const command = event.ctrlKey || event.metaKey;
    const at = lead === null ? undefined : explorer.row(lead);
    const grid = view === "grid";
    const step = (by: number) => stepped(selection, order, by);
    const key = command ? `Mod+${event.key}` : event.key;
    switch (key) {
      case "ArrowDown":
      case "ArrowUp": {
        const down = key === "ArrowDown";
        explorer.go(
          grid && lead !== null && list.current
            ? beside(list.current, lead, down)
            : step(down ? 1 : -1),
          event.shiftKey,
        );
        break;
      }
      case "ArrowRight":
        if (grid) {
          explorer.go(step(1), event.shiftKey);
        } else if (at?.folder && !at.open) {
          explorer.toggle(at.path);
        } else if (at?.folder && folderOf(step(1) ?? "") === at.path) {
          explorer.go(step(1), false);
        }
        break;
      case "ArrowLeft":
        if (grid) {
          explorer.go(step(-1), event.shiftKey);
        } else if (at?.folder && at.open) {
          explorer.toggle(at.path);
        } else if (at && folderOf(at.path) !== "") {
          explorer.go(folderOf(at.path), false);
        }
        break;
      case "Home":
        explorer.go(order[0] ?? null, event.shiftKey);
        break;
      case "End":
        explorer.go(order.at(-1) ?? null, event.shiftKey);
        break;
      case "Enter":
        if (at) {
          explorer.pick(at.path);
          explorer.toggle(at.path);
        }
        break;
      case "Mod+a":
      case "Mod+A":
        explorer.selectAll();
        break;
      case "Mod+x":
      case "Mod+X":
        explorer.cut();
        break;
      case "Mod+v":
      case "Mod+V":
        explorer.paste();
        break;
      case "Escape":
        if (explorer.uncut()) {
          break;
        }
        if (selection.paths.size === 0) {
          return;
        }
        explorer.clear();
        break;
      case "F2":
        if (lead !== null) {
          explorer.rename(lead);
        }
        break;
      // Keyboards without a Delete key, as on many Macs, delete with Command and Backspace, as Finder does.
      case "Delete":
      case "Mod+Backspace":
        if (event.shiftKey || (command && !event.metaKey)) {
          return;
        }
        explorer.remove();
        break;
      default:
        return;
    }
    event.preventDefault();
  };

  const nameOf = (row: Row) => {
    const name = baseName(row.path);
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
            focusOn(kept);
          }
        }}
        onDrop={(byKey) => {
          explorer.drop();
          if (byKey && editing.kind === "rename") {
            focusOn(row.path);
          }
        }}
      />
    );
  };

  const itemProps = (row: Row) => {
    const selected = selection.paths.has(row.path);
    return {
      props: {
        role: "treeitem",
        "aria-selected": selected,
        "aria-current": row.path === current || undefined,
        "data-path": row.path,
        tabIndex: row.path === stop ? 0 : -1,
      },
      selected,
      naming: editing?.path === row.path,
      // What was cut shows faded until it is pasted.
      cut: explorer.isCut(row.path) && "opacity-50",
      // The folder a drop would land in is outlined.
      target:
        row.folder &&
        dragging?.into === row.path &&
        "ring-1 ring-accent ring-inset",
    };
  };

  const line = (row: Row) => {
    const { props, selected, naming, cut, target } = itemProps(row);
    const viewed = row.path === current;
    return (
      <div
        key={row.path}
        {...props}
        aria-level={row.depth + 1}
        aria-expanded={row.folder ? row.open : undefined}
        style={{ paddingLeft: (row.folder ? 8 : 26) + row.depth * INDENT }}
        className={cn(
          "relative flex h-6.5 scroll-mt-7 items-center gap-2 rounded-sm pr-2 whitespace-nowrap -outline-offset-2",
          selected ? "bg-accent-soft" : "hover:bg-hover",
          cut,
          target,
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
            draw.icon(row.path)
          )}
          {nameOf(row)}
        </span>
        {!naming && (
          <>
            <span className="min-w-0 flex-1" />
            {!row.folder && draw.detail(row.path)}
          </>
        )}
      </div>
    );
  };

  /** What a folder is as a part of a heading, whether it is the one headed or one on the way to it. */
  const part = (row: Row) => {
    const { props, selected, naming, cut, target } = itemProps(row);
    return {
      props: { ...props, "aria-level": 1, "aria-label": row.path },
      naming,
      className: cn(
        "flex h-7 scroll-mt-1 items-center rounded-sm -outline-offset-2",
        selected ? "bg-accent-soft text-ink" : "hover:bg-hover",
        cut,
        target,
      ),
    };
  };

  /** A folder on the way to the one headed. Only its `own` place is its entry in the tree, and has its name typed. */
  const crumb = (row: Row, own: boolean, first: boolean) => {
    const { props, naming, className } = part(row);
    return (
      <span
        key={row.path}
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
            nameOf(row)
          ) : (
            <span title={row.path} className="min-w-0 truncate">
              {baseName(row.path)}
            </span>
          )}
          <span className={cn("shrink-0", naming && own && "pl-1.5")}>/</span>
        </span>
      </span>
    );
  };

  const heading = (row: Row, section: Model["sections"][number]) => {
    const { props, naming, className } = part(row);
    const nested = section.above.length > 0;
    return (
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
          return above ? crumb(above, own, index === 0) : null;
        })}
        <div
          {...props}
          aria-expanded={row.open}
          className={cn(
            className,
            "min-w-16 flex-1 pr-2",
            nested ? "pl-0.5" : "pl-1",
          )}
        >
          <span
            data-handle
            className={cn(
              "flex min-w-0 items-center gap-1.5",
              naming && "flex-1",
            )}
          >
            {!nested && <Icon name="folder" />}
            {nameOf(row)}
          </span>
          {section.files.length === 0 && !naming && (
            <span className="ml-auto shrink-0 pl-3 text-ink-faint">{none}</span>
          )}
        </div>
      </div>
    );
  };

  const tile = (row: Row) => {
    const { props, selected, naming, cut } = itemProps(row);
    return (
      <div
        key={row.path}
        {...props}
        aria-level={2}
        data-handle
        className={cn(
          "flex min-w-0 scroll-mt-1 flex-col gap-1 rounded-md p-1 -outline-offset-2",
          selected ? "bg-accent-soft" : "hover:bg-hover",
          row.path === current && "ring-1 ring-accent ring-inset",
          cut,
        )}
      >
        {draw.tile(row.path)}
        <span className="flex min-w-0 items-center gap-1 text-caption font-medium">
          {!naming && draw.mark(row.path)}
          {nameOf(row)}
        </span>
      </div>
    );
  };

  const carried = dragging?.paths ?? [];
  const one = carried.length === 1 ? explorer.row(carried[0]) : undefined;

  return (
    <ContextMenu>
      <ContextMenuTrigger
        ref={list}
        role="tree"
        aria-label={label}
        aria-multiselectable
        tabIndex={-1}
        onClick={clicked}
        onDoubleClick={doubleClicked}
        onContextMenuCapture={menuOpened}
        onKeyDown={keys}
        onPointerDown={(event) => {
          start(event);
          drag.start(event);
        }}
        className={cn(
          "relative min-h-0 flex-1 overflow-y-auto px-1.5 pb-2 outline-none select-none",
          dragging?.into === "" && "ring-1 ring-accent ring-inset",
        )}
      >
        {view === "details" && header}
        {view === "details"
          ? explorer.rows.map(line)
          : explorer.sections.map((section) => {
              const row = explorer.row(section.path);
              return (
                <div key={section.path} role="none" data-folder={section.path}>
                  {row && heading(row, section)}
                  {(row?.open ?? true) && section.files.length > 0 && (
                    <div
                      role="none"
                      className="grid grid-cols-[repeat(auto-fill,minmax(96px,1fr))] items-start gap-1.5 p-0.5"
                    >
                      {section.files.map((path) => {
                        const file = explorer.row(path);
                        return file ? tile(file) : null;
                      })}
                    </div>
                  )}
                </div>
              );
            })}
        {children}
        {box && (
          <div
            aria-hidden
            style={box}
            className="pointer-events-none absolute z-10 rounded-[2px] border border-accent bg-accent/15"
          />
        )}
      </ContextMenuTrigger>
      <ContextMenuContent>{draw.menu(menuOn)}</ContextMenuContent>
      {carried.length > 0 &&
        // Over everything, where nothing the tree is in can clip it.
        createPortal(
          <div
            ref={(element) => drag.ghost(element)}
            aria-hidden
            className="pointer-events-none fixed top-0 left-0 z-50 flex h-7 max-w-56 items-center gap-2 rounded-sm border border-line bg-raised px-2 text-body whitespace-nowrap text-ink shadow-popover"
          >
            {one ? (
              <>
                {one.folder ? (
                  <Icon name="folder" className="text-ink-muted" />
                ) : (
                  draw.icon(one.path)
                )}
                <span className="min-w-0 truncate">{baseName(one.path)}</span>
              </>
            ) : (
              `${carried.length} items`
            )}
          </div>,
          document.body,
        )}
    </ContextMenu>
  );
}
