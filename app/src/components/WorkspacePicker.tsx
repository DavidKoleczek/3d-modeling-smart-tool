import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Notice } from "@/components/ui/notice";
import { Tooltip } from "@/components/ui/tooltip";
import { baseName } from "@/lib/paths";
import { cn } from "@/lib/utils";
import {
  chooseWorkspace,
  forgetWorkspace,
  openWorkspace,
  useWorkspaces,
} from "@/lib/workspaces";

/** The folder that holds `path`, as the path to it. */
function parentOf(path: string): string {
  const name = baseName(path);
  return path.slice(0, path.lastIndexOf(name)).replace(/[\\/]$/, "") || path;
}

/** A path cut from the start, since where folders differ is nearest the end. */
function TailPath({ path }: { path: string }) {
  return (
    <span title={path} className="truncate text-left [direction:rtl]">
      <bdi>{path}</bdi>
    </span>
  );
}

/**
 * The workspaces opened in the app, newest first, each by its folder's name and path, to switch to; Open Folder, which
 * shows the folder dialog for another; and New Folder, which shows it for a folder to pick or make there. One whose
 * folder is gone is marked and can be forgotten.
 */
export function WorkspacePicker({
  onPicked,
  className,
}: {
  /** Once a workspace is picked, whether or not it is another. */
  onPicked?: () => void;
  className?: string;
}) {
  const { workspaces, shown, error, switching } = useWorkspaces();
  const recent = workspaces?.recent ?? [];
  const picked = (switched: boolean) => switched && onPicked?.();
  const open = (path: string) => void openWorkspace(path).then(picked);

  return (
    <div className={cn("flex min-w-0 flex-col gap-2", className)}>
      {recent.length > 0 && (
        <ol aria-label="Recent workspaces" className="flex flex-col">
          {recent.map((workspace) => {
            const name = baseName(workspace.path);
            const current = workspace.path === shown;
            return (
              <li key={workspace.path} className="group/row relative">
                <button
                  type="button"
                  disabled={workspace.missing || switching}
                  onClick={() =>
                    current ? onPicked?.() : open(workspace.path)
                  }
                  aria-current={current ? "true" : undefined}
                  title={workspace.path}
                  className={cn(
                    "flex w-full min-w-0 items-center gap-2.5 rounded-sm py-1.5 pr-9 pl-2 text-left -outline-offset-2",
                    current ? "bg-accent-soft" : "hover:bg-hover",
                    "disabled:hover:bg-transparent",
                  )}
                >
                  <Icon
                    name={workspace.missing ? "warning" : "folder"}
                    className="text-ink-muted"
                  />
                  <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span
                      className={cn(
                        "truncate font-medium",
                        workspace.missing && "text-ink-muted",
                      )}
                    >
                      {name}
                    </span>
                    <span className="flex min-w-0 mono-annotation text-ink-muted">
                      {workspace.missing && (
                        <span className="shrink-0">Missing,&nbsp;</span>
                      )}
                      <TailPath path={parentOf(workspace.path)} />
                    </span>
                  </span>
                </button>
                <div
                  className={cn(
                    "absolute top-1/2 right-1.5 -translate-y-1/2",
                    !workspace.missing &&
                      !current &&
                      "opacity-0 group-focus-within/row:opacity-100 group-hover/row:opacity-100",
                  )}
                >
                  {current ? (
                    <Icon name="check" className="mr-1 text-accent-ink" />
                  ) : (
                    <Tooltip content="Forget">
                      <Button
                        size="sm"
                        icon
                        aria-label={`Forget ${name}`}
                        onClick={() => void forgetWorkspace(workspace.path)}
                      >
                        <Icon name="close" />
                      </Button>
                    </Tooltip>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          variant="primary"
          disabled={switching}
          onClick={() => void chooseWorkspace().then(picked)}
        >
          <Icon name="folder" />
          Open Folder
        </Button>
        <Button
          variant="secondary"
          disabled={switching}
          onClick={() => void chooseWorkspace(true).then(picked)}
        >
          <Icon name="add" />
          New Folder
        </Button>
      </div>
      {error && <Notice>{error}</Notice>}
    </div>
  );
}
