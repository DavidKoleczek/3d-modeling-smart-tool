import type { ReactNode } from "react";

import type { LibrarySource } from "@/components/references/useReferenceBrowser";
import { Button } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { GROUP_LABEL } from "@/components/ui/popup";
import {
  chooseReferenceFiles,
  chooseReferenceFolder,
  stageReferenceFiles,
  type PinnedFolder,
  type StagedReference,
} from "@/lib/api";
import { baseName } from "@/lib/paths";
import { unpinFolder } from "@/lib/stores/library";
import { cn } from "@/lib/utils";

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

/** Left source rail for ReferenceLibrary: Pinned, Models here, Used before, pinned folders, and file dialogs. */
export function LibraryRail({
  showing,
  pinsCount,
  modelsCount,
  usedCount,
  folders,
  choosing,
  onSource,
  onOpenFolder,
  onPinFolder,
  onBusy,
}: {
  showing: LibrarySource;
  pinsCount: number;
  modelsCount: number;
  usedCount: number;
  folders: PinnedFolder[];
  choosing: string | null;
  onSource: (source: LibrarySource) => void;
  onOpenFolder: (path: string) => void;
  onPinFolder: (shows: PinnedFolder["shows"]) => void;
  onBusy: (id: string, work: () => Promise<StagedReference[] | void>) => void;
}) {
  return (
    <nav
      aria-label="Library"
      className="flex w-44 shrink-0 flex-col overflow-y-auto border-r border-line p-1"
    >
      <ul className="flex flex-col gap-px">
        <RailItem
          icon="pinned"
          label="Pinned"
          count={pinsCount}
          active={showing === "pinned"}
          onClick={() => onSource("pinned")}
        />
        <RailItem
          icon="model"
          label="Models here"
          count={modelsCount}
          active={showing === "models"}
          onClick={() => onSource("models")}
        />
        <RailItem
          icon="image"
          label="Used before"
          title="What was sent to work from here, and what the models here were given"
          count={usedCount}
          active={showing === "used"}
          onClick={() => onSource("used")}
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
            <MenuItem onClick={() => onPinFolder("files")}>
              <Icon name="folder" className="text-ink-muted" />
              Folder to browse here...
            </MenuItem>
            <MenuItem onClick={() => onPinFolder("dialog")}>
              <Icon name="file" className="text-ink-muted" />
              Folder to choose files from...
            </MenuItem>
          </MenuContent>
        </Menu>
      </div>
      <ul className="flex flex-col gap-px">
        {folders.map((entry) => (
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
                onBusy(entry.path, () => chooseReferenceFiles(entry.path));
                return;
              }
              onOpenFolder(entry.path);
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
          onClick={() => onBusy("files", () => chooseReferenceFiles())}
        />
        <RailItem
          icon="folder"
          label="Choose folder"
          busy={choosing === "folder"}
          onClick={() =>
            onBusy("folder", async () => {
              const path = await chooseReferenceFolder();
              return path ? stageReferenceFiles([path]) : [];
            })
          }
        />
      </ul>
    </nav>
  );
}
