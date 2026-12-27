import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from "react";

import {
  DetailsRow,
  type EntryRenderContext,
} from "@/components/explorer/DetailsRow";
import { DragGhost } from "@/components/explorer/DragGhost";
import { GridSection } from "@/components/explorer/GridSection";
import { beside, focusedOn, itemOf } from "@/components/explorer/navigation";
import { useBox } from "@/components/explorer/useBox";
import { useDrag } from "@/components/explorer/useDrag";
import type { Explorer as Model } from "@/components/explorer/useExplorer";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuTrigger,
} from "@/components/ui/menu";
import { boxed, only, stepped } from "@/lib/explorer/selection";
import type { Entry } from "@/lib/explorer/tree";
import { folderOf } from "@/lib/paths";
import { cn } from "@/lib/utils";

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
  const { selection, order, view } = explorer;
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

  const context: EntryRenderContext = {
    explorer,
    current,
    stop,
    dragging,
    onFocus: focusOn,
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
          ? explorer.rows.map((row) => (
              <DetailsRow
                key={row.path}
                row={row}
                context={context}
                icon={draw.icon}
                detail={draw.detail}
              />
            ))
          : explorer.sections.map((section) => (
              <GridSection
                key={section.path}
                section={section}
                context={context}
                none={none}
                tile={draw.tile}
                mark={draw.mark}
              />
            ))}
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
      <DragGhost
        count={carried.length}
        single={one}
        icon={draw.icon}
        ghostRef={(element) => drag.ghost(element)}
      />
    </ContextMenu>
  );
}
