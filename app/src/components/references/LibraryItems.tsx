import {
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";

import { ModelThumb } from "@/components/models/ModelThumb";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { PinButton } from "@/components/ui/pin-button";
import type { ModelSummary } from "@/lib/api";
import { useThumbnail } from "@/lib/images";
import { baseName, folderOf } from "@/lib/paths";
import type { LibraryItem } from "@/lib/stores/library";
import { cn } from "@/lib/utils";

/** Whether an element has come near what shows of `scroller`, so a long list reads only the images it gets to. */
function useNear(
  element: RefObject<HTMLElement | null>,
  scroller: HTMLElement | null,
): boolean {
  const [near, setNear] = useState(false);
  useEffect(() => {
    if (near || !element.current || !scroller) {
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setNear(true);
        }
      },
      { root: scroller, rootMargin: "50% 0px" },
    );
    observer.observe(element.current);
    return () => observer.disconnect();
  }, [element, near, scroller]);
  return near;
}

export type ShownLibraryItem = {
  item: LibraryItem;
  /** What it is called where it shows: in a tree of folders, its name in its folder. */
  label: string;
  model: ModelSummary | undefined;
  picked: boolean;
  pinned: boolean;
  loading: boolean;
  /** What it scrolls in, near which it reads its image. */
  scroller: HTMLElement | null;
  onToggle: () => void;
  onPin: () => void;
  /** Shows it large, for an image. */
  onExpand?: () => void;
};

function pickTitle(item: LibraryItem, picked: boolean): string {
  return picked
    ? `${item.name}, picked; click to leave it out`
    : `Work from ${item.kind === "model" ? item.name : item.path}`;
}

export function LibraryPinButton({
  name,
  pinned,
  onPin,
}: {
  name: string;
  pinned: boolean;
  onPin: () => void;
}) {
  return (
    <PinButton
      pinned={pinned}
      aria-label={pinned ? `Unpin ${name}` : `Pin ${name}`}
      title={pinned ? "Unpin" : "Pin, to find it in Pinned"}
      onClick={onPin}
      className={cn(
        "size-6 group-hover/item:opacity-100 group-has-focus-visible/item:opacity-100",
        !pinned && "opacity-0",
      )}
    />
  );
}

function ExpandButton({
  name,
  onExpand,
}: {
  name: string;
  onExpand: () => void;
}) {
  return (
    <button
      type="button"
      aria-label={`See ${name} large`}
      title="See it large"
      onClick={onExpand}
      className="grid size-6 place-items-center rounded-sm text-ink-muted opacity-0 group-hover/item:opacity-100 group-has-focus-visible/item:opacity-100 hover:text-ink"
    >
      <Icon name="expand" />
    </button>
  );
}

export function LibraryTile({
  item,
  label,
  model,
  picked,
  pinned,
  loading,
  scroller,
  onToggle,
  onPin,
  onExpand,
}: ShownLibraryItem) {
  const tile = useRef<HTMLLIElement>(null);
  const near = useNear(tile, scroller);
  const thumbnail = useThumbnail(
    near && item.kind === "file" ? item.path : null,
  );
  return (
    <li ref={tile} className="group/item relative min-w-0">
      <button
        type="button"
        aria-pressed={picked}
        aria-label={item.name}
        onClick={onToggle}
        title={pickTitle(item, picked)}
        className={cn(
          "relative block aspect-square w-full overflow-hidden rounded-sm border bg-field transition-colors",
          picked
            ? "border-accent-ink ring-1 ring-accent-ink"
            : "border-line hover:border-ink-muted",
        )}
      >
        {model ? (
          <ModelThumb model={model} size="fill" />
        ) : thumbnail ? (
          <img src={thumbnail} alt="" className="size-full object-cover" />
        ) : (
          <span className="grid size-full place-items-center text-ink-muted">
            <Icon name={item.kind} size={24} />
          </span>
        )}
        {picked && (
          <span className="absolute right-1 bottom-1 grid size-4.5 place-items-center rounded-full bg-accent text-on-accent">
            <Icon name="check" />
          </span>
        )}
        {loading && (
          <span className="absolute inset-0 grid place-items-center bg-canvas/60">
            <LoadingMark size={12} />
          </span>
        )}
      </button>
      {/* Over the picture, so each has a ground of its own. */}
      <div className="absolute top-1 right-1 flex gap-1 *:bg-panel/90">
        {onExpand && <ExpandButton name={item.name} onExpand={onExpand} />}
        <LibraryPinButton name={item.name} pinned={pinned} onPin={onPin} />
      </div>
      <p
        title={item.name}
        className="mt-1 truncate mono-annotation text-ink-muted"
      >
        {label}
      </p>
    </li>
  );
}

export function LibraryRow({
  item,
  label,
  model,
  picked,
  pinned,
  loading,
  scroller,
  onToggle,
  onPin,
  onExpand,
  indent,
}: ShownLibraryItem & {
  /** How far in it starts. */
  indent: number;
}) {
  const row = useRef<HTMLLIElement>(null);
  const near = useNear(row, scroller);
  const thumbnail = useThumbnail(
    near && item.kind === "file" ? item.path : null,
  );
  return (
    <li ref={row} className="group/item relative">
      <button
        type="button"
        aria-pressed={picked}
        onClick={onToggle}
        title={pickTitle(item, picked)}
        style={{ paddingLeft: indent }}
        className={cn(
          "flex h-6.5 w-full min-w-0 items-center gap-2 rounded-sm pr-15 text-left -outline-offset-2",
          picked ? "bg-accent-soft" : "hover:bg-hover",
        )}
      >
        {model ? (
          <ModelThumb model={model} size={20} />
        ) : thumbnail ? (
          <img
            src={thumbnail}
            alt=""
            className="size-5 shrink-0 rounded-sm border border-line object-cover"
          />
        ) : (
          <span className="grid size-5 shrink-0 place-items-center text-ink-muted">
            <Icon name={item.kind} />
          </span>
        )}
        <span className={cn("min-w-0 truncate", picked && "font-medium")}>
          {label}
        </span>
        {loading ? (
          <LoadingMark />
        ) : (
          picked && <Icon name="check" className="text-accent-ink" />
        )}
      </button>
      <div className="absolute top-px right-1 flex">
        {onExpand && <ExpandButton name={item.name} onExpand={onExpand} />}
        <LibraryPinButton name={item.name} pinned={pinned} onPin={onPin} />
      </div>
    </li>
  );
}

/** What heads a folder in a tree of them: it opens and closes it, and may offer all of it to work from. */
export function FolderLine({
  path,
  whole,
  open,
  picked,
  indent,
  children,
  onToggle,
}: {
  path: string;
  /** Whether to name the folders it is in too, where they do not show over it. */
  whole: boolean;
  open: boolean;
  /** Whether all of it is picked to work from. */
  picked: boolean;
  indent: number;
  /** What can be done with it. */
  children?: ReactNode;
  onToggle: () => void;
}) {
  const above = folderOf(path);
  return (
    <div className="group/item relative">
      <button
        type="button"
        aria-expanded={open}
        title={path}
        onClick={onToggle}
        style={{ paddingLeft: indent }}
        className={cn(
          "flex h-6.5 w-full min-w-0 items-center gap-1 rounded-sm pr-15 text-left whitespace-nowrap -outline-offset-2",
          picked ? "bg-accent-soft font-medium" : "hover:bg-hover",
        )}
      >
        <Icon
          name="chevron"
          className={cn(
            "text-ink-muted transition-transform",
            !open && "-rotate-90",
          )}
        />
        <Icon name="folder" className="mr-0.5 text-ink-muted" />
        {whole && above && (
          <span className="-mr-1 truncate text-ink-muted">{above}/</span>
        )}
        <span className="min-w-0 truncate">{baseName(path)}</span>
      </button>
      {children && (
        <div className="absolute top-px right-1 flex">{children}</div>
      )}
    </div>
  );
}
