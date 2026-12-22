import {
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";

import { FolderButtons } from "@/components/explorer/FolderButtons";
import { HeldImageDialog, type HeldImage } from "@/components/ImageDialog";
import { ModelThumb } from "@/components/ModelThumb";
import { Button } from "@/components/ui/button";
import { Help } from "@/components/ui/field";
import { Icon, type IconName } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { GROUP_LABEL } from "@/components/ui/popup";
import { Tooltip } from "@/components/ui/tooltip";
import {
  chooseReferenceFiles,
  chooseReferenceFolder,
  listReferenceFolder,
  readReferenceFile,
  stageReferenceFiles,
  type FolderReference,
  type ModelSummary,
  type PinnedFolder,
  type StagedReference,
} from "@/lib/api";
import { describe } from "@/lib/errors";
import {
  entryItem,
  isImage,
  keepOrder,
  modelItem,
  pinFolder,
  pinnedItems,
  pinnedKeys,
  pinsKept,
  togglePin,
  unpinFolder,
  useLibrary,
  useThumbnail,
  type LibraryItem,
} from "@/lib/library";
import { baseName, folderOf, joined, pathIn } from "@/lib/paths";
import { referable, sourceOf, type References } from "@/lib/references";
import { updateSettings, useSettings } from "@/lib/settings";
import { folderTree, foldersOf, rowsOf } from "@/lib/tree";
import { cn } from "@/lib/utils";

const INDENT = 16;
const NONE: ReadonlySet<string> = new Set();

type Source = "pinned" | "models" | "used" | `folder:${string}`;

/** An item with where it is in the folders its list has: its path there, with forward slashes. */
type Placed = { item: LibraryItem; at: string };

function RailItem({
  icon,
  label,
  count,
  active,
  title,
  busy = false,
  onClick,
  actions,
}: {
  icon: IconName;
  label: string;
  count?: number;
  active?: boolean;
  title?: string;
  /** Working on what a click asked for, which shows in place of the count and actions. */
  busy?: boolean;
  onClick: () => void;
  actions?: ReactNode;
}) {
  const acts = !busy && actions;
  return (
    <li className="group/rail relative">
      <button
        type="button"
        onClick={onClick}
        aria-current={active ? "true" : undefined}
        title={title ?? label}
        className={cn(
          "flex h-7 w-full min-w-0 items-center gap-2 rounded-sm pr-1.5 pl-2 text-left text-label -outline-offset-2",
          active ? "bg-accent-soft text-ink" : "text-ink hover:bg-hover",
          acts && "group-hover/rail:pr-8 group-has-focus-visible/rail:pr-8",
        )}
      >
        <Icon name={icon} className="text-ink-muted" />
        <span className="min-w-0 flex-1 truncate">{label}</span>
        {busy && <LoadingMark />}
        {!busy && count !== undefined && (
          <span className="mono-annotation text-ink-muted">{count}</span>
        )}
      </button>
      {acts && (
        <div className="absolute top-1/2 right-0.5 flex -translate-y-1/2 opacity-0 group-hover/rail:opacity-100 group-has-focus-visible/rail:opacity-100">
          {actions}
        </div>
      )}
    </li>
  );
}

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

type Shown = {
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

function PinButton({
  name,
  pinned,
  onPin,
}: {
  name: string;
  pinned: boolean;
  onPin: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={pinned}
      aria-label={pinned ? `Unpin ${name}` : `Pin ${name}`}
      title={pinned ? "Unpin" : "Pin, to find it in Pinned"}
      onClick={onPin}
      className={cn(
        "grid size-6 place-items-center rounded-sm group-hover/item:opacity-100 group-has-focus-visible/item:opacity-100 hover:text-ink",
        pinned ? "text-accent-ink" : "text-ink-muted opacity-0",
      )}
    >
      <Icon name={pinned ? "pinned" : "pin"} />
    </button>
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

function Tile({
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
}: Shown) {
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
        <PinButton name={item.name} pinned={pinned} onPin={onPin} />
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

function Row({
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
}: Shown & {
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
        <PinButton name={item.name} pinned={pinned} onPin={onPin} />
      </div>
    </li>
  );
}

/** What heads a folder in a tree of them: it opens and closes it, and may offer all of it to work from. */
function FolderLine({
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
  const { library, error } = useLibrary();
  const { settings } = useSettings();
  const [source, setSource] = useState<Source>("pinned");
  const [query, setQuery] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [loading, setLoading] = useState<string[]>([]);
  const [choosing, setChoosing] = useState<string | null>(null);
  const [scroller, setScroller] = useState<HTMLDivElement | null>(null);
  // What was used before in the order it first showed, so nothing moves under the pointer until the library next opens.
  const [usedOrder, setUsedOrder] = useState<string[]>([]);
  // What is in the pinned folder last opened, as far as it is listed.
  const [inFolder, setInFolder] = useState<{
    path: string;
    entries: FolderReference[];
    /** Where its next page starts; null once every file is listed. */
    after: string | null;
  } | null>(null);
  // Counts the times a pinned folder was clicked, each of which reads it again.
  const [reads, setReads] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  // The folders closed in each source's list, by the source.
  const [closedIn, setClosedIn] = useState<
    ReadonlyMap<Source, ReadonlySet<string>>
  >(new Map());
  const [large, setLarge] = useState<HeldImage | null>(null);

  const grid = settings.references_view === "grid";
  const byName = new Map(models.map((model) => [model.name, model]));
  const pinned = pinnedKeys(library, models);
  const picked = new Map(
    references.items.map((reference) => [sourceOf(reference), reference]),
  );
  const offered = (item: LibraryItem) =>
    !(item.kind === "model" && item.name === exclude);
  const pins = pinnedItems(library, models).filter(offered);
  const modelItems = referable(models)
    .map((model) => modelItem(model.name))
    .filter(offered);
  const used = keepOrder(library.used.map(entryItem), usedOrder);
  if (used.some((item, index) => item.key !== usedOrder[index])) {
    setUsedOrder(used.map((item) => item.key));
  }
  const folder = library.folders.find(
    (entry) => entry.shows === "files" && source === `folder:${entry.path}`,
  );
  const folderPath = folder?.path ?? null;
  const showing: Source =
    folder || !source.startsWith("folder:") ? source : "pinned";
  const listed =
    inFolder !== null && inFolder.path === folderPath ? inFolder : null;
  const more = listed?.after ?? null;

  useEffect(() => {
    if (!open || folderPath === null) {
      return;
    }
    let current = true;
    // The server lists only a folder it knows is pinned, so the pin is kept first.
    pinsKept()
      .then(() => listReferenceFolder(folderPath))
      .then(
        (page) => current && setInFolder({ path: folderPath, ...page }),
        (cause: unknown) => {
          if (current) {
            setProblem(describe(cause));
            setInFolder({ path: folderPath, entries: [], after: null });
          }
        },
      );
    return () => {
      current = false;
    };
  }, [open, folderPath, reads]);

  const loadMore = async () => {
    if (listed === null || listed.after === null) {
      return;
    }
    const { path, after } = listed;
    setLoadingMore(true);
    try {
      const page = await listReferenceFolder(path, after);
      setInFolder((before) =>
        before?.path === path && before.after === after
          ? {
              path,
              entries: [...before.entries, ...page.entries],
              after: page.after,
            }
          : before,
      );
    } catch (cause) {
      setProblem(describe(cause));
    } finally {
      setLoadingMore(false);
    }
  };

  // The models here and a pinned folder's files are in folders. What is pinned or was used comes from anywhere.
  const placed: Placed[] | null =
    showing === "models"
      ? modelItems.map((item) => ({ item, at: item.name }))
      : folderPath !== null
        ? (listed?.entries ?? []).map((entry) => ({
            item: entryItem(entry),
            at: joined(entry.folder, entry.name),
          }))
        : null;
  const items =
    placed?.map(({ item }) => item) ?? (showing === "pinned" ? pins : used);
  const needle = query.trim().toLowerCase();
  // In folders, a filter finds what is in a folder of that name too, as the list of models does.
  const shownPlaced = (placed ?? []).filter(
    ({ at }) => !needle || at.toLowerCase().includes(needle),
  );
  const shown = placed
    ? shownPlaced.map(({ item }) => item)
    : items.filter((item) => item.name.toLowerCase().includes(needle));

  const tree = placed
    ? folderTree(shownPlaced.map(({ at }) => ({ path: at, folder: false })))
    : null;
  const byPlace = new Map(shownPlaced.map(({ item, at }) => [at, item]));
  // A filter opens every folder, since what it found may be in a closed one.
  const closed = needle ? NONE : (closedIn.get(showing) ?? NONE);
  const nested = tree !== null && tree.folders.length > 0;
  const rows = tree ? rowsOf(tree, closed) : [];
  const folders = tree ? foldersOf(tree) : [];
  // In the grid each folder is headed by its whole path, and closing one folds away only the files directly in it.
  const groups = folders.filter(({ files }) => files.length > 0);

  const toggleFolder = (path: string) => {
    if (needle) {
      return;
    }
    setClosedIn((before) => {
      const folders = new Set(before.get(showing));
      if (!folders.delete(path)) {
        folders.add(path);
      }
      return new Map(before).set(showing, folders);
    });
  };
  const toggleFolders = (open: boolean) =>
    setClosedIn((before) =>
      new Map(before).set(
        showing,
        new Set(open ? [] : folders.map(({ path }) => path).filter(Boolean)),
      ),
    );

  /** Run `work` with `id` showing as busy, adding what it staged. */
  const busy = (id: string, work: () => Promise<StagedReference[] | void>) => {
    if (choosing) {
      return;
    }
    setProblem(null);
    setChoosing(id);
    work()
      .then((staged) => {
        if (staged && staged.length > 0) {
          references.addStaged(staged);
        }
      })
      .catch((cause: unknown) => setProblem(describe(cause)))
      .finally(() => setChoosing(null));
  };

  const toggle = (item: LibraryItem) => {
    setProblem(null);
    const reference = picked.get(item.key);
    if (reference) {
      references.remove(reference.key);
      return;
    }
    if (item.kind === "model") {
      references.addModel(item.name);
      return;
    }
    if (loading.includes(item.key)) {
      return;
    }
    setLoading((current) => [...current, item.key]);
    stageReferenceFiles([item.path])
      .then((staged) => references.addStaged(staged))
      .catch((cause: unknown) => setProblem(describe(cause)))
      .finally(() =>
        setLoading((current) => current.filter((key) => key !== item.key)),
      );
  };

  const expand = (name: string, path: string) => {
    setProblem(null);
    readReferenceFile(path).then(
      (url) => setLarge({ name, url }),
      (cause: unknown) => setProblem(describe(cause)),
    );
  };

  const pinChosenFolder = (shows: PinnedFolder["shows"]) =>
    busy(`pin-${shows}`, async () => {
      const path = await chooseReferenceFolder();
      if (path) {
        pinFolder(path, shows);
        if (shows === "files") {
          setSource(`folder:${path}`);
        }
      }
    });

  const shownProps = (item: LibraryItem, at?: string): Shown => ({
    item,
    label: at === undefined ? item.name : baseName(at),
    model: item.kind === "model" ? byName.get(item.name) : undefined,
    picked: picked.has(item.key),
    pinned: pinned.has(item.key),
    loading: loading.includes(item.key),
    scroller,
    onToggle: () => toggle(item),
    onPin: () => togglePin(item, models),
    onExpand:
      item.kind === "file" && isImage(item.path)
        ? () => expand(item.name, item.path)
        : undefined,
  });

  /** The folder at `at` in the pinned one that shows, to work from all of it; null in a list of models. */
  const folderItem = (at: string) =>
    folderPath === null
      ? null
      : entryItem({
          name: baseName(at),
          path: pathIn(folderPath, at),
          kind: "folder",
        });
  const folderPicked = (at: string) => picked.has(folderItem(at)?.key ?? "");

  /** What can be done with a folder inside a pinned one: work from all of it, or pin it. */
  const folderActions = (at: string) => {
    const item = folderItem(at);
    if (item === null) {
      return null;
    }
    const isPicked = picked.has(item.key);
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
          onClick={() => toggle(item)}
          className={cn(
            "grid size-6 place-items-center rounded-sm group-hover/item:opacity-100 group-has-focus-visible/item:opacity-100 hover:text-ink",
            isPicked ? "text-accent-ink" : "text-ink-muted opacity-0",
          )}
        >
          {loading.includes(item.key) ? (
            <LoadingMark />
          ) : (
            <Icon name={isPicked ? "check" : "add"} />
          )}
        </button>
        <PinButton
          name={item.name}
          pinned={pinned.has(item.key)}
          onPin={() => togglePin(item, models)}
        />
      </>
    );
  };

  const tiles = (list: { item: LibraryItem; at?: string }[]) => (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(96px,1fr))] gap-2">
      {list.map(({ item, at }) => (
        <Tile key={item.key} {...shownProps(item, at)} />
      ))}
    </ul>
  );

  const title =
    showing === "pinned"
      ? "Pinned"
      : showing === "models"
        ? "Models here"
        : showing === "used"
          ? "Used before"
          : baseName(folderPath ?? "");
  const empty =
    needle && items.length > 0
      ? `Nothing ${more === null ? "" : "listed so far "}in ${title} matches ${query.trim()}.`
      : showing === "pinned"
        ? "Nothing pinned yet. Pin a reference to keep it here for the next model."
        : showing === "models"
          ? "No model here has a script to work from yet."
          : showing === "used"
            ? "Nothing used here yet. Files sent to work from show here."
            : `${title} has nothing to work from${more === null ? "" : " so far"}.`;
  const shownProblem = problem ?? error;
  const viewLabel = grid ? "Show as details" : "Show as a grid";

  return (
    <div className="flex min-h-0 flex-1">
      <nav
        aria-label="Library"
        className="flex w-44 shrink-0 flex-col overflow-y-auto border-r border-line p-1"
      >
        <ul className="flex flex-col gap-px">
          <RailItem
            icon="pinned"
            label="Pinned"
            count={pins.length}
            active={showing === "pinned"}
            onClick={() => setSource("pinned")}
          />
          <RailItem
            icon="model"
            label="Models here"
            count={modelItems.length}
            active={showing === "models"}
            onClick={() => setSource("models")}
          />
          <RailItem
            icon="image"
            label="Used before"
            title="What was sent to work from here, and what the models here were given"
            count={used.length}
            active={showing === "used"}
            onClick={() => setSource("used")}
          />
        </ul>
        <div className="mt-2 flex items-center justify-between">
          <span className={GROUP_LABEL}>Folders</span>
          <Menu>
            <MenuTrigger
              render={
                <Button
                  size="sm"
                  icon
                  aria-label="Pin a folder"
                  title="Pin a folder"
                />
              }
            >
              {choosing?.startsWith("pin-") ? (
                <LoadingMark />
              ) : (
                <Icon name="add" />
              )}
            </MenuTrigger>
            <MenuContent align="start" className="w-64">
              <MenuItem onClick={() => pinChosenFolder("files")}>
                <Icon name="folder" className="text-ink-muted" />
                Folder to browse here...
              </MenuItem>
              <MenuItem onClick={() => pinChosenFolder("dialog")}>
                <Icon name="file" className="text-ink-muted" />
                Folder to choose files from...
              </MenuItem>
            </MenuContent>
          </Menu>
        </div>
        <ul className="flex flex-col gap-px">
          {library.folders.map((entry) => (
            <RailItem
              key={entry.path}
              icon="folder"
              label={baseName(entry.path)}
              title={
                entry.shows === "dialog"
                  ? `Choose files from ${entry.path}`
                  : entry.path
              }
              busy={choosing === entry.path}
              active={showing === `folder:${entry.path}`}
              onClick={() => {
                if (entry.shows === "dialog") {
                  busy(entry.path, () => chooseReferenceFiles(entry.path));
                  return;
                }
                setProblem(null);
                setSource(`folder:${entry.path}`);
                setReads((count) => count + 1);
              }}
              actions={
                <Button
                  size="sm"
                  icon
                  aria-label={`Unpin ${baseName(entry.path)}`}
                  title="Unpin"
                  onClick={() => unpinFolder(entry.path)}
                >
                  <Icon name="close" />
                </Button>
              }
            />
          ))}
        </ul>
        <ul className="mt-auto flex flex-col gap-px border-t border-line pt-1">
          <RailItem
            icon="file"
            label="Choose files"
            busy={choosing === "files"}
            onClick={() => busy("files", () => chooseReferenceFiles())}
          />
          <RailItem
            icon="folder"
            label="Choose folder"
            busy={choosing === "folder"}
            onClick={() =>
              busy("folder", async () => {
                const path = await chooseReferenceFolder();
                return path ? stageReferenceFiles([path]) : [];
              })
            }
          />
        </ul>
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-9 shrink-0 items-center gap-1.5 border-b border-line pr-1.5 pl-3">
          <span
            title={folderPath ?? undefined}
            className="min-w-0 flex-1 truncate text-label"
          >
            {title}
          </span>
          <label className="flex h-6 w-36 min-w-0 items-center gap-1.5 rounded-sm border border-line-control bg-field pr-1 pl-2 text-ink-muted focus-within:border-ink focus-within:bg-panel">
            <Icon name="search" />
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Escape" && query) {
                  event.stopPropagation();
                  setQuery("");
                }
              }}
              placeholder="Filter"
              aria-label={`Filter ${title}`}
              className="min-w-0 flex-1 bg-transparent text-label font-normal text-ink outline-none placeholder:text-ink-muted [&::-webkit-search-cancel-button]:hidden"
            />
          </label>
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
            shown={(grid ? groups : rows.filter((row) => row.folder))
              .filter(({ path }) => path)
              .map(({ path }) => !closed.has(path))}
            searching={needle !== ""}
            onToggleAll={toggleFolders}
          />
        </header>
        <div
          ref={setScroller}
          className={cn(
            "min-h-0 flex-1 overflow-y-auto",
            grid ? "p-2.5" : "p-1.5",
          )}
        >
          {shownProblem && (
            <Help error className="mt-0 mb-2">
              {shownProblem}
            </Help>
          )}
          {folderPath !== null && listed === null ? (
            <p className="flex items-center justify-center gap-2 px-1 py-6 text-caption text-ink-muted">
              <LoadingMark />
              Looking in {title}...
            </p>
          ) : shown.length === 0 ? (
            <p className="px-1 py-6 text-center text-caption text-ink-muted">
              {empty}
            </p>
          ) : tree === null ? (
            grid ? (
              tiles(shown.map((item) => ({ item })))
            ) : (
              <ul className="flex flex-col gap-px">
                {shown.map((item) => (
                  <Row key={item.key} {...shownProps(item)} indent={8} />
                ))}
              </ul>
            )
          ) : grid ? (
            <div className="flex flex-col gap-3">
              {groups.map(({ path, files }) => (
                <section key={path} aria-label={path || title}>
                  {path && (
                    <div className={cn(!closed.has(path) && "mb-1.5")}>
                      <FolderLine
                        path={path}
                        whole
                        open={!closed.has(path)}
                        picked={folderPicked(path)}
                        indent={0}
                        onToggle={() => toggleFolder(path)}
                      >
                        {folderActions(path)}
                      </FolderLine>
                    </div>
                  )}
                  {!closed.has(path) &&
                    tiles(
                      files.flatMap((at) => {
                        const item = byPlace.get(at);
                        return item ? [{ item, at }] : [];
                      }),
                    )}
                </section>
              ))}
            </div>
          ) : (
            <ul className="flex flex-col gap-px">
              {rows.map((row) => {
                if (row.folder) {
                  return (
                    <li key={row.path}>
                      <FolderLine
                        path={row.path}
                        whole={false}
                        open={row.open}
                        picked={folderPicked(row.path)}
                        indent={4 + row.depth * INDENT}
                        onToggle={() => toggleFolder(row.path)}
                      >
                        {folderActions(row.path)}
                      </FolderLine>
                    </li>
                  );
                }
                const item = byPlace.get(row.path);
                return (
                  item && (
                    <Row
                      key={item.key}
                      {...shownProps(item, row.path)}
                      indent={(nested ? 24 : 8) + row.depth * INDENT}
                    />
                  )
                );
              })}
            </ul>
          )}
          {more !== null && (
            <div className="flex items-center justify-center gap-3 py-4">
              <span className="mono-annotation text-ink-muted">
                {items.length} files listed
              </span>
              <Button
                size="sm"
                variant="secondary"
                disabled={loadingMore}
                onClick={() => void loadMore()}
              >
                {loadingMore && <LoadingMark />}
                Load more
              </Button>
            </div>
          )}
        </div>
      </div>
      <HeldImageDialog image={large} onClose={() => setLarge(null)} />
    </div>
  );
}
