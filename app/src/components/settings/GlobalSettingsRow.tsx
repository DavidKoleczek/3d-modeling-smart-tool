import { useEffect, useState } from "react";

import { Icon } from "@/components/ui/icon";
import { Notice } from "@/components/ui/notice";
import { openAppFolder, readAppFolders, type AppFolders } from "@/lib/api";
import { describe } from "@/lib/errors";

/**
 * The folder of the settings that are the same in every workspace, read each time Settings opens, which opens in the
 * person's file manager.
 */
export function GlobalSettingsRow() {
  const [folders, setFolders] = useState<AppFolders | null>(null);
  const [error, setError] = useState<string | null>(null);
  const path = folders?.settings;

  useEffect(() => {
    let current = true;
    readAppFolders().then(
      (read) => current && setFolders(read),
      (cause: unknown) =>
        current &&
        setError(
          `Could not read where the global settings are. ${describe(cause)}`,
        ),
    );
    return () => {
      current = false;
    };
  }, []);

  const open = () => {
    setError(null);
    openAppFolder("settings").catch((cause: unknown) =>
      setError(describe(cause)),
    );
  };

  return (
    <div className="px-2 py-1.5">
      <button
        type="button"
        disabled={!path}
        onClick={open}
        title={path && `Open ${path}`}
        className="-mx-1 flex w-[calc(100%+0.5rem)] cursor-default items-start gap-2 rounded-sm p-1 text-left hover:bg-hover disabled:hover:bg-transparent"
      >
        <Icon name="folder" className="mt-0.5 text-ink-muted" />
        <span className="min-w-0 flex-1">
          <span className="block">Global settings</span>
          <span className="mt-0.5 block mono-annotation break-all text-ink-muted">
            {path ?? "..."}
          </span>
        </span>
        <Icon name="link-out" className="mt-0.5 text-ink-muted" />
      </button>
      {error && <Notice className="mt-1">{error}</Notice>}
    </div>
  );
}
