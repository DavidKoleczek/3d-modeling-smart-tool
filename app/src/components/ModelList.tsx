import { useEffect, useState, type RefObject } from "react";

import { ConfirmDelete } from "@/components/ConfirmDelete";
import { Explorer, type Drawing } from "@/components/explorer/Explorer";
import { FolderButtons } from "@/components/explorer/FolderButtons";
import { useExplorer } from "@/components/explorer/useExplorer";
import { ModelThumb } from "@/components/ModelThumb";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Kbd } from "@/components/ui/kbd";
import { LoadingMark } from "@/components/ui/loading-mark";
import { MenuItem, MenuSeparator } from "@/components/ui/menu";
import { Notice } from "@/components/ui/notice";
import { Tooltip } from "@/components/ui/tooltip";
import { openAppFolder, type ModelListing, type ModelSummary } from "@/lib/api";
import { describe } from "@/lib/errors";
import { changeClosedFolders, useLibrary } from "@/lib/library";
import { namingProblem, shortDirectory, type Organize } from "@/lib/models";
import { pathIn, within } from "@/lib/paths";
import { referable } from "@/lib/references";
import { MODE_LABELS, type NewModelStart } from "@/lib/requests";
import { updateSettings, useSettings } from "@/lib/settings";
import { failed, statusLabel } from "@/lib/status";
import { ago, useElapsed } from "@/lib/time";
import { matching, type Entry } from "@/lib/tree";
import { copyText } from "@/lib/utils";

export type Picker = {
  listing: ModelListing | null;
  selected: string | null;
  onSelect: (name: string) => void;
  onNew: () => void;
};

// The detail columns, each showing once the pane is wide enough to leave the name room.
const COLUMNS = {
  changed: "hidden w-26 shrink-0 text-right @[280px]:block",
  stage: "hidden w-12 shrink-0 text-right @[360px]:block",
};
const NONE: ReadonlySet<string> = new Set();

function Elapsed({ since }: { since: string }) {
  return (
    <span className="mono-annotation text-ink-muted">{useElapsed(since)}</span>
  );
}

/** How a model stands, when its last run did not end as it should. */
function Trouble({ model }: { model: ModelSummary }) {
  return failed(model.status) ? (
    <Icon
      name="warning"
      label={statusLabel(model.status)}
      className="text-danger"
    />
  ) : null;
}

/** What follows a model's name in its line: how it stands, then its details as the pane widens. */
function Details({ model }: { model: ModelSummary }) {
  if (model.status === "running" && model.last_run) {
    return (
      <span className="flex shrink-0 items-center gap-1.5">
        <LoadingMark />
        <Elapsed since={model.last_run.started} />
      </span>
    );
  }
  return (
    <>
      <Trouble model={model} />
      <span className="contents mono-annotation text-ink-muted">
        <span className={COLUMNS.stage}>
          {model.last_run && MODE_LABELS[model.last_run.mode]}
        </span>
        <span className={COLUMNS.changed}>{ago(model.updated)}</span>
      </span>
    </>
  );
}

/**
 * Your models: the models of the app's workspace and the folders they are in, as a file manager shows them, over the
 * directory they are kept in.
 */
export function ModelList({
  listing,
  selected,
  onSelect,
  onNew,
  error,
  search,
  hereRef,
  organize,
}: Omit<Picker, "onNew"> & {
  /** Starts a new model, from those named and in the folder given. */
  onNew: (start?: NewModelStart) => void;
  error: string | null;
  search: RefObject<HTMLInputElement | null>;
  /** Kept up to date with the folder the selection is in, where a new model goes; null while none is selected. */
  hereRef: RefObject<string | null>;
  organize: Organize;
}) {
  const [query, setQuery] = useState("");
  // What is being asked about, kept while its dialog closes so it does not empty as it goes.
  const [asked, setAsked] = useState<Entry[]>([]);
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { settings } = useSettings();
  const { library } = useLibrary();
  const grid = settings.models_view === "grid";
  const latest = settings.models_sort === "latest";
  const searching = query.trim() !== "";
  const all = listing?.models ?? [];
  const models = new Map(all.map((model) => [model.name, model]));
  const entries: Entry[] = [
    ...(listing?.folders ?? []).map((path) => ({ path, folder: true })),
    ...all.map((model) => ({ path: model.name, folder: false })),
  ];
  const found = matching(entries, query);
  const workable = new Set(referable(all).map((model) => model.name));

  const explorer = useExplorer({
    entries: found,
    every: entries,
    view: settings.models_view,
    changed: latest
      ? (name) => Date.parse(models.get(name)?.updated ?? "") || 0
      : undefined,
    current: selected,
    // A search opens every folder, since what it found may be in a closed one.
    closed: searching ? NONE : new Set(library.closed_folders),
    // A run works in its model's directory, which stays where it is until the run ends.
    fixed: new Set(
      all
        .filter((model) => model.status === "running")
        .map((model) => model.name),
    ),
    problemOf: namingProblem,
    onOpen: onSelect,
    onToggle: (folder, open) => {
      if (!searching) {
        changeClosedFolders((closed) =>
          closed.filter((each) => each !== folder).concat(open ? [] : [folder]),
        );
      }
    },
    onMove: organize.move,
    onNewFolder: organize.makeFolder,
    onDelete: (picked) => {
      setAsked(picked);
      setAsking(true);
    },
  });
  useEffect(() => {
    hereRef.current = explorer.here;
  }, [hereRef, explorer.here]);
  useEffect(
    () => () => {
      hereRef.current = null;
    },
    [hereRef],
  );

  const remove = async (picked: Entry[]) => {
    const going = (name: string) =>
      picked.some((entry) => within(name, entry.path));
    const files = explorer.rows.filter((row) => !row.folder);
    const at = files.findIndex((row) => row.path === selected);
    const next =
      files.slice(at + 1).find((row) => !going(row.path)) ??
      files
        .slice(0, Math.max(0, at))
        .reverse()
        .find((row) => !going(row.path));
    await organize.remove(picked);
    if (selected !== null && going(selected) && next) {
      onSelect(next.path);
    }
    setAsking(false);
  };

  const show = (entry: Entry | null) => {
    setProblem(null);
    const shown =
      entry === null
        ? openAppFolder("models")
        : openAppFolder(entry.folder ? "model-folder" : "model", entry.path);
    shown.catch((cause: unknown) => setProblem(describe(cause)));
  };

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
  const showing = (entry: Entry | null) => (
    <MenuItem onClick={() => show(entry)}>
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

  const menu = (entry: Entry | null) => {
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
  };

  const draw: Drawing = {
    icon: (path) => {
      const model = models.get(path);
      return model && <ModelThumb model={model} size={20} />;
    },
    detail: (path) => {
      const model = models.get(path);
      return model && <Details model={model} />;
    },
    tile: (path) => {
      const model = models.get(path);
      return (
        model && (
          <span className="block aspect-square w-full">
            <ModelThumb model={model} size="fill" />
          </span>
        )
      );
    },
    mark: (path) => {
      const model = models.get(path);
      return (
        model && (
          <>
            {model.status === "running" && <LoadingMark />}
            <Trouble model={model} />
          </>
        )
      );
    },
    menu,
  };
  const toggle = grid ? "Show as details" : "Show as a grid";
  const problems = [
    ...(error ? [error] : []),
    ...(problem ? [problem] : []),
    ...(listing?.unreadable ?? []),
  ];

  return (
    <nav
      aria-label="Your models"
      className="@container flex h-full min-h-0 min-w-0 flex-col bg-panel"
    >
      <header className="flex h-8 shrink-0 items-center gap-0.5 border-b border-line pr-1.5 pl-3 text-label">
        <h2 className="min-w-0 truncate">Your models</h2>
        {listing && (
          <span className="ml-1.5 mono-annotation text-ink-muted">
            {listing.models.length}
          </span>
        )}
        <span className="flex-1" />
        <Tooltip content="New folder">
          <Button
            size="sm"
            icon
            aria-label="New folder"
            onClick={() => explorer.newFolder()}
          >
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
          shown={explorer.opened}
          searching={searching}
          onToggleAll={(open) =>
            changeClosedFolders(() => (open ? [] : explorer.folders))
          }
        />
      </header>
      <div className="m-2 flex shrink-0 items-center gap-1.5">
        <Tooltip content="New model" keys="N">
          <Button
            variant="secondary"
            size="sm"
            aria-label="New model"
            onClick={() => onNew()}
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
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                setQuery("");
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
      {problems.length > 0 && (
        <ul className="flex max-h-40 shrink-0 flex-col gap-1 overflow-y-auto px-2 pb-2">
          {problems.map((each) => (
            <li key={each}>
              <Notice>{each}</Notice>
            </li>
          ))}
        </ul>
      )}
      {/* Remounted for each view, so the lines and the tiles each start scrolled to the top. */}
      <Explorer
        key={settings.models_view}
        explorer={explorer}
        label="Your models"
        current={selected}
        draw={draw}
        none="No models"
        header={
          <div
            role="none"
            className="sticky top-0 z-10 mb-0.5 hidden h-6 items-center gap-2 border-b border-line bg-panel pr-2 pl-6.5 mono-annotation text-ink-muted @[280px]:flex"
          >
            <span className="min-w-10 flex-1 truncate">Name</span>
            <span className={COLUMNS.stage}>Stage</span>
            <span className={COLUMNS.changed}>Changed</span>
          </div>
        }
      >
        {listing && found.length === 0 && (
          <p className="px-3 py-2 text-ink-muted">
            {searching
              ? `No models match ${query.trim()}.`
              : "No models here yet."}
          </p>
        )}
      </Explorer>
      {organize.problems.length > 0 && (
        <Notice
          onDismiss={organize.dismiss}
          className="m-2 max-h-32 shrink-0 overflow-y-auto"
        >
          {organize.problems.map((each, index) => (
            <p key={index}>{each}</p>
          ))}
        </Notice>
      )}
      {listing && (
        <footer
          title={listing.directory}
          className="shrink-0 truncate border-t border-line px-3 py-2 mono-annotation text-ink-muted"
        >
          {shortDirectory(listing.directory)}
        </footer>
      )}
      <ConfirmDelete
        asked={asked}
        open={asking}
        models={all}
        onConfirm={remove}
        onClose={() => setAsking(false)}
      />
    </nav>
  );
}
