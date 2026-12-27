import { useEffect, useState, type RefObject } from "react";

import { Explorer, type Drawing } from "@/components/explorer/Explorer";
import { useExplorer } from "@/components/explorer/useExplorer";
import { ConfirmDelete } from "@/components/models/ConfirmDelete";
import { ModelContextMenu } from "@/components/models/ModelContextMenu";
import { ModelListHeader } from "@/components/models/ModelListHeader";
import {
  ModelColumnsHeader,
  ModelRowDetails,
  ModelTrouble,
} from "@/components/models/ModelRowDetails";
import { ModelThumb } from "@/components/models/ModelThumb";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import { openAppFolder, type ModelListing } from "@/lib/api";
import { describe } from "@/lib/errors";
import { matching, type Entry } from "@/lib/explorer/tree";
import { type Organize } from "@/lib/models/models";
import { namingProblem } from "@/lib/models/naming";
import type { NewModelStart } from "@/lib/models/requests";
import { shortDirectory, within } from "@/lib/paths";
import { referable } from "@/lib/references/references";
import { changeClosedFolders, useLibrary } from "@/lib/stores/library";
import { useSettings } from "@/lib/stores/settings";

export type Picker = {
  listing: ModelListing | null;
  selected: string | null;
  onSelect: (name: string) => void;
  onNew: () => void;
};

const NONE: ReadonlySet<string> = new Set();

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

  const draw: Drawing = {
    icon: (path) => {
      const model = models.get(path);
      return model && <ModelThumb model={model} size={20} />;
    },
    detail: (path) => {
      const model = models.get(path);
      return model && <ModelRowDetails model={model} />;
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
            <ModelTrouble model={model} />
          </>
        )
      );
    },
    menu: (entry) => (
      <ModelContextMenu
        entry={entry}
        explorer={explorer}
        listing={listing}
        workable={workable}
        onNew={onNew}
        onShow={show}
      />
    ),
  };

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
      <ModelListHeader
        count={listing ? listing.models.length : null}
        grid={grid}
        latest={latest}
        searching={searching}
        opened={explorer.opened}
        folders={explorer.folders}
        query={query}
        onQuery={setQuery}
        search={search}
        onNew={() => onNew()}
        onNewFolder={() => explorer.newFolder()}
      />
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
        header={<ModelColumnsHeader />}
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
