import { useCallback, useEffect, useRef, useState } from "react";

import { ActivityPanel } from "@/components/activity/ActivityPanel";
import { Disconnected } from "@/components/layout/Disconnected";
import { FirstStep } from "@/components/layout/FirstStep";
import { Panes } from "@/components/layout/Panes";
import { StatusBar } from "@/components/layout/StatusBar";
import { TopBar, type NarrowPane } from "@/components/layout/TopBar";
import { useNextRequest } from "@/components/layout/useNextRequest";
import { usePaneControls } from "@/components/layout/usePaneControls";
import { ModelList, type Picker } from "@/components/models/ModelList";
import {
  NewModelDialog,
  type NewModelRequest,
} from "@/components/models/NewModelDialog";
import { ShortcutsDialog } from "@/components/settings/ShortcutsDialog";
import { ErrorBoundary } from "@/components/ui/error-boundary";
import { Segmented } from "@/components/ui/segmented";
import { Viewport, type ViewMode } from "@/components/viewport/Viewport";
import type { ViewTool } from "@/components/viewport/ViewportToolbar";
import type { ModelMode } from "@/lib/api";
import { counted, dimensions } from "@/lib/format";
import { onDisplay, requestDisplayMode } from "@/lib/host/host";
import { useOnline } from "@/lib/host/online";
import { useBreakpoint } from "@/lib/layout";
import { useModels } from "@/lib/models/models";
import type { Handoff, NewModelStart } from "@/lib/models/requests";
import { type SceneStats } from "@/lib/scene/scene";
import { useShortcuts } from "@/lib/shortcuts";
import { updateSettings } from "@/lib/stores/settings";
import { loadSteps } from "@/lib/stores/steps";
import { useWorkspaces, useWorkspaceWait } from "@/lib/stores/workspaces";
import { cn } from "@/lib/utils";

type Display = { fullscreen: boolean; expandable: boolean };

/**
 * The workspace the app shows, or picking one first when it shows none. Everything of a workspace mounts afresh for
 * each, so nothing of the last one shows in the next.
 */
function App() {
  const [display, setDisplay] = useState<Display>({
    fullscreen: false,
    expandable: false,
  });
  const { shown } = useWorkspaces();
  useWorkspaceWait(shown === null);
  const online = useOnline();
  const [dismissed, setDismissed] = useState(false);
  // The next time the server stops is shown again.
  if (online && dismissed) {
    setDismissed(false);
  }

  useEffect(
    () =>
      onDisplay(({ mode, available }) =>
        setDisplay({
          fullscreen: mode === "fullscreen",
          expandable: mode !== "fullscreen" && available.includes("fullscreen"),
        }),
      ),
    [],
  );

  return (
    <>
      {shown === null ? (
        <FirstStep fullscreen={display.fullscreen} />
      ) : (
        <InWorkspace key={shown} display={display} />
      )}
      <Disconnected
        open={!online && !dismissed}
        onClose={() => setDismissed(true)}
      />
    </>
  );
}

/** The models of the workspace the app shows, the one in view, and its activity. */
function InWorkspace({ display }: { display: Display }) {
  const [root, breakpoint, width] = useBreakpoint();
  const [creating, setCreating] = useState(false);
  const [request, setRequest] = useState<NewModelRequest>({ id: 0 });
  const [narrowPane, setNarrowPane] = useState<NarrowPane>("model");
  const [shortcuts, setShortcuts] = useState(false);
  const [viewMode, setViewMode] = useState<ViewMode>("3d");
  const [fits, setFits] = useState(0);
  const [stats, setStats] = useState<SceneStats | null>(null);
  const { listing, model, error, pick, organize } = useModels();
  useEffect(() => void loadSteps(), []);

  const next = useNextRequest(model);
  const {
    panes,
    layoutKey,
    layout,
    layouts,
    saveLayout,
    togglePane,
    expandActivity,
  } = usePaneControls(breakpoint);

  // Marked views on their way into a model's composer, which may not be showing until its pane opens.
  const [handoff, setHandoff] = useState<Handoff | null>(null);
  // Only ever counts up, so a composer that took one handoff never mistakes the next for it.
  const handoffs = useRef(0);
  const search = useRef<HTMLInputElement>(null);
  // Goes in the folder picked in Your models, or the one the model picked there is in, unless given another.
  const here = useRef<string | null>(null);

  const select = (name: string) => {
    setCreating(false);
    void pick(name);
  };
  const startNew = (start: NewModelStart = {}) => {
    setRequest((before) => ({
      id: before.id + 1,
      folder: here.current ?? "",
      ...start,
    }));
    setCreating(true);
  };
  const picker: Picker = {
    listing,
    selected: model?.name ?? null,
    onSelect: select,
    onNew: () => startNew(),
  };
  const models = listing?.models ?? [];

  // Shows the composer the marks went into: Activity alone where there is room for one pane, else its pane, opened.
  // Colors tried in the viewer come with the mode they are asked for in.
  const compose = (text: string, files: File[], mode?: ModelMode) => {
    if (!model) {
      return;
    }
    if (mode && mode !== next.mode) {
      next.onMode(mode);
    }
    handoffs.current += 1;
    setHandoff({ id: handoffs.current, model: model.id, text, files });
    if (breakpoint === "narrow") {
      setNarrowPane("activity");
    } else {
      expandActivity();
    }
  };
  const taken = useCallback(
    (id: number) =>
      setHandoff((current) => (current?.id === id ? null : current)),
    [],
  );

  const toggleTool = (tool: ViewTool) =>
    updateSettings((current) => ({ ...current, [tool]: !current[tool] }));

  useShortcuts({
    f: () => setFits((count) => count + 1),
    g: () => toggleTool("grid"),
    w: () => toggleTool("wireframe"),
    d: () => toggleTool("dimensions"),
    r: () => toggleTool("rig"),
    s: () => toggleTool("surface"),
    "1": () => setViewMode("3d"),
    "2": () => setViewMode("renders"),
    "3": () => setViewMode("checks"),
    "[": () => breakpoint === "wide" && togglePane("models"),
    "]": () => breakpoint !== "narrow" && togglePane("activity"),
    n: () => startNew(),
    "/": () => {
      if (breakpoint !== "wide") {
        return;
      }
      if (!layout.models.open) {
        togglePane("models");
      }
      requestAnimationFrame(() => search.current?.focus());
    },
    "?": () => setShortcuts(true),
  });

  const viewport = (
    <Viewport
      listing={listing}
      model={model}
      mode={viewMode}
      onMode={setViewMode}
      compact={breakpoint !== "wide"}
      fit={fits}
      onFit={() => setFits((count) => count + 1)}
      onStats={setStats}
      onNew={() => startNew()}
      onCompose={compose}
    />
  );
  const side = (
    <ActivityPanel
      model={model}
      models={models}
      next={next}
      handoff={handoff}
      onTaken={taken}
    />
  );

  return (
    <div
      ref={root}
      className={cn(
        "flex flex-col overflow-hidden bg-canvas text-ink",
        display.fullscreen ? "h-dvh" : "h-[560px]",
      )}
    >
      <TopBar
        breakpoint={breakpoint}
        picker={picker}
        model={model}
        panes={{ models: layout.models.open, activity: layout.activity.open }}
        onTogglePane={togglePane}
        narrowPane={narrowPane}
        onNarrowPane={setNarrowPane}
        onExpand={
          display.expandable
            ? () => void requestDisplayMode("fullscreen")
            : undefined
        }
        onShortcuts={() => setShortcuts(true)}
        center={
          model?.built && (
            <Segmented
              label="Show"
              value={viewMode}
              onChange={setViewMode}
              options={[
                { value: "3d", label: "3D", icon: "model" },
                { value: "renders", label: "Renders", icon: "image" },
                { value: "checks", label: "Checks", icon: "report" },
              ]}
            />
          )
        }
      />
      <main className="flex min-h-0 flex-1">
        <ErrorBoundary what="This view" className="m-4 flex-1">
          {breakpoint === "narrow" ? (
            <div className="flex min-w-0 flex-1 flex-col">
              {narrowPane === "model" ? (
                <>
                  <div className="flex min-h-0 flex-1">{viewport}</div>
                  <ActivityPanel
                    model={model}
                    models={models}
                    next={next}
                    liveOnly
                  />
                </>
              ) : (
                side
              )}
            </div>
          ) : (
            <Panes
              key={`${layoutKey}-${layouts}`}
              wide={breakpoint === "wide"}
              layout={layout}
              width={width}
              panes={panes}
              models={
                <ModelList
                  listing={listing}
                  selected={picker.selected}
                  onSelect={select}
                  onNew={startNew}
                  error={error}
                  search={search}
                  hereRef={here}
                  organize={organize}
                />
              }
              viewport={viewport}
              activity={side}
              onChanged={saveLayout}
            />
          )}
        </ErrorBoundary>
      </main>
      {breakpoint === "wide" && display.fullscreen && (
        <StatusBar
          listing={listing}
          model={model}
          stats={
            stats && (
              <>
                <span>{counted(stats.triangles, "tri", "tris")}</span>
                <span>{counted(stats.meshes, "mesh", "meshes")}</span>
                <span>{counted(stats.materials, "material", "materials")}</span>
                <span>{dimensions(stats.size)}</span>
              </>
            )
          }
        />
      )}
      <NewModelDialog
        open={creating}
        onOpenChange={setCreating}
        request={request}
        models={models}
        folders={listing?.folders ?? []}
        directory={listing?.directory ?? null}
        onCreated={select}
      />
      <ShortcutsDialog open={shortcuts} onOpenChange={setShortcuts} />
    </div>
  );
}

export default App;
