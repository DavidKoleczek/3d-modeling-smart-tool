import { OrbitControls } from "@react-three/drei";
import { Canvas, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { MOUSE, type Mesh, type Object3D } from "three";

import { Icon } from "@/components/ui/icon";
import { Notice } from "@/components/ui/notice";
import { ProgressBar } from "@/components/ui/progress-bar";
import {
  AxisGizmo,
  GizmoDriver,
  type GizmoApi,
} from "@/components/viewport/AxisGizmo";
import { Checks } from "@/components/viewport/Checks";
import { Dimensions } from "@/components/viewport/Dimensions";
import { Lighting } from "@/components/viewport/Lighting";
import {
  CaptureDriver,
  type CaptureApi,
} from "@/components/viewport/markup/CaptureDriver";
import { Markup } from "@/components/viewport/markup/Markup";
import { Renders } from "@/components/viewport/Renders";
import { RigOverlay } from "@/components/viewport/RigOverlay";
import { RigPanel } from "@/components/viewport/RigPanel";
import { Floor, Framing, RoomLighting } from "@/components/viewport/SceneSetup";
import { SurfacePanel } from "@/components/viewport/Surface";
import { useLoadedModel } from "@/components/viewport/useLoadedModel";
import { ViewportEmptyState } from "@/components/viewport/ViewportEmptyState";
import {
  ViewportToolbar,
  type ViewTool,
} from "@/components/viewport/ViewportToolbar";
import { Wireframe } from "@/components/viewport/Wireframe";
import {
  GLB,
  type ModelListing,
  type ModelMode,
  type ModelSummary,
} from "@/lib/api";
import { NO_MARKUP, type Markup as MarkupDraft } from "@/lib/markup";
import { backdrop, PRESETS } from "@/lib/scene/appearance";
import { useDetailView, type Layers } from "@/lib/scene/detail";
import {
  cellAt,
  intersectionUv,
  type Look,
  type Palette,
} from "@/lib/scene/palette";
import { pose, type Pose } from "@/lib/scene/rig";
import { dispose, type SceneStats } from "@/lib/scene/scene";
import { useSceneColors } from "@/lib/scene/tokens";
import { useColorView } from "@/lib/scene/useColorView";
import { useMaterials } from "@/lib/scene/useMaterials";
import {
  appearanceFor,
  updateSettings,
  useSettings,
} from "@/lib/stores/settings";
import { timeOfDay } from "@/lib/time";
import { cn } from "@/lib/utils";

export type ViewMode = "3d" | "renders" | "checks";

// Every button turns the model, and OrbitControls pans any of them held with shift.
const MOUSE_BUTTONS = {
  LEFT: MOUSE.ROTATE,
  MIDDLE: MOUSE.ROTATE,
  RIGHT: MOUSE.ROTATE,
};
const AT_REST: Pose = {};

/**
 * The model in view in 3D, reloaded each time its GLB is rebuilt, with its tools, or the renders the agent made of it,
 * or its latest check. The rig view poses it through the motions its parts declare, and the surface view shows its
 * colors and detail, its palette's roles in each scheme, and colors to try. A detail texture its materials declare
 * shades its original materials. `onStats` hears what the loaded model is made of.
 */
export function Viewport({
  listing,
  model,
  mode,
  onMode,
  compact,
  fit,
  onFit,
  onStats,
  onNew,
  onCompose,
}: {
  listing: ModelListing | null;
  model: ModelSummary | null;
  mode: ViewMode;
  onMode: (mode: ViewMode) => void;
  /** Where the top bar has no room for the 3D, Renders, and Checks switch, so the toolbar holds it. */
  compact: boolean;
  fit: number;
  onFit: () => void;
  onStats: (stats: SceneStats | null) => void;
  onNew: () => void;
  /** Put marked views and their notes, or colors tried, in the model's message to its agent, to send from there. */
  onCompose: (text: string, files: File[], mode?: ModelMode) => void;
}) {
  const { shown, scene, showing, failure, rig, palette, detail } =
    useLoadedModel(model, onStats);
  const { settings } = useSettings();
  const colors = useSceneColors();
  const view = shown ? appearanceFor(settings, shown.id) : PRESETS.Auto;
  const background = backdrop(view, colors.canvas);
  const moved = useRef(false);
  const gizmo = useRef<SVGSVGElement>(null);
  const look = useRef<GizmoApi | null>(null);
  const capture = useRef<CaptureApi | null>(null);
  // By model, what the person is marking up, which outlasts looking at another model or the renders for a while.
  const [markups, setMarkups] = useState<Record<string, MarkupDraft>>({});
  const id = model?.id;

  const toggle = (tool: ViewTool) =>
    updateSettings((current) => ({ ...current, [tool]: !current[tool] }));

  const in3d = mode === "3d";
  const markup = (id && markups[id]) || NO_MARKUP;
  const locked = in3d && markup.viewing !== null;

  // Where the person set each motion of the scene in view; a new build starts at rest.
  const [posed, setPosed] = useState<{ scene: Object3D; pose: Pose } | null>(
    null,
  );
  const rigging = settings.rig && in3d && showing;
  const posing = posed !== null && posed.scene === scene ? posed.pose : AT_REST;
  useLayoutEffect(() => {
    if (rig) {
      pose(rig, rigging ? posing : AT_REST);
    }
  }, [rig, rigging, posing]);

  const surfacing =
    settings.surface &&
    in3d &&
    showing &&
    (palette !== null || detail !== null);
  const coloring = surfacing && palette !== null;
  const [layers, setLayers] = useState<Layers>("both");
  const asBuilt = useMemo<Look>(
    () => ({ scheme: palette?.row ?? 0, focus: null, tried: {} }),
    [palette],
  );
  const [looked, setLooked] = useState<{ palette: Palette; look: Look } | null>(
    null,
  );
  const colorLook =
    looked !== null && looked.palette === palette ? looked.look : asBuilt;
  const [flat, setFlat] = useState(false);
  const [pointed, setPointed] = useState<number | null>(null);
  const pointAt = (event: ThreeEvent<PointerEvent>) => {
    event.stopPropagation();
    const uv = palette && event[intersectionUv(palette)];
    const cell =
      palette && uv && palette.meshes.includes(event.object as Mesh)
        ? cellAt(palette, uv.x, uv.y)
        : null;
    setPointed(cell?.column ?? null);
  };
  useDetailView(detail, surfacing ? layers : "both");
  const unlit = view.preset === "Flat" || (coloring && flat);
  useColorView(coloring ? palette : null, coloring, colorLook, unlit, detail);
  useMaterials(
    scene,
    view,
    detail,
    surfacing,
    coloring ? palette.meshes : undefined,
  );
  // After the surface view, so every mesh has its own material back before the scene it was in is freed.
  useEffect(
    () => () => {
      if (scene) {
        dispose(scene);
      }
    },
    [scene],
  );

  // Forgets a model's markup once nothing is left in it.
  const changeMarkup = (change: (markup: MarkupDraft) => MarkupDraft) =>
    setMarkups((current) => {
      if (!id) {
        return current;
      }
      const next = { ...current };
      const after = change(current[id] ?? NO_MARKUP);
      if (after.snapshots.length || after.message || after.marking) {
        next[id] = after;
      } else {
        delete next[id];
      }
      return next;
    });

  return (
    <section
      aria-label="Viewport"
      className="relative flex h-full min-h-48 flex-1 overflow-hidden bg-canvas"
    >
      {model?.status === "running" && <ProgressBar className="z-20" />}
      {showing && shown && model ? (
        <Markup
          model={model}
          onCompose={onCompose}
          active={in3d}
          tools={
            <ViewportToolbar
              modelId={shown.id}
              on={{
                grid: settings.grid,
                wireframe: settings.wireframe,
                dimensions: settings.dimensions,
                rig: settings.rig,
                surface: settings.surface,
              }}
              onToggle={toggle}
              onFit={onFit}
              locked={locked}
              compact={compact}
              onRenders={compact ? () => onMode("renders") : undefined}
              onChecks={compact ? () => onMode("checks") : undefined}
            />
          }
          compact={compact}
          markup={markup}
          onChange={changeMarkup}
          capture={capture}
        >
          <Canvas
            style={{
              background: `linear-gradient(${background.top}, ${background.bottom})`,
            }}
            camera={{ position: [2, 1.5, 2.5], fov: 45, near: 0.01, far: 1000 }}
            dpr={[1, 2]}
          >
            <RoomLighting />
            <Lighting view={view} />
            {/* Keyed by model, so switching models frames the new one however the camera was left. */}
            <group key={shown.id}>
              <primitive
                object={shown.scene}
                onPointerMove={coloring ? pointAt : undefined}
                onPointerOut={coloring ? () => setPointed(null) : undefined}
              />
              <Framing scene={shown.scene} movedRef={moved} fit={fit} />
              {(settings.wireframe || view.edges > 0) && (
                <Wireframe
                  scene={shown.scene}
                  color={settings.wireframe ? colors.accentInk : "#253443"}
                  opacity={settings.wireframe ? 1 : view.edges / 100}
                />
              )}
              {settings.dimensions && (
                <Dimensions scene={shown.scene} color={colors.accentInk} />
              )}
              {rigging && rig && (
                <RigOverlay
                  rig={rig}
                  scene={shown.scene}
                  color={colors.accentInk}
                />
              )}
              <Floor
                scene={shown.scene}
                pose={rigging ? posing : AT_REST}
                view={view}
                grid={settings.grid}
                cell={
                  view.background === "theme"
                    ? colors.gridCell
                    : background.dark
                      ? "#374355"
                      : "#788698"
                }
                section={
                  view.background === "theme"
                    ? colors.gridSection
                    : background.dark
                      ? "#617188"
                      : "#424955"
                }
                shadow={colors.shadow}
                dark={background.dark}
              />
            </group>
            {/* Still while marking, so a drag draws a box rather than turning the model. */}
            <OrbitControls
              makeDefault
              enabled={!(in3d && markup.marking)}
              mouseButtons={MOUSE_BUTTONS}
            />
            <GizmoDriver svgRef={gizmo} apiRef={look} movedRef={moved} />
            <CaptureDriver
              apiRef={capture}
              model={shown.scene}
              pose={rigging ? posing : AT_REST}
              background={background}
              occlusion={unlit ? 0 : view.occlusion}
              radius={view.radius}
            />
          </Canvas>
        </Markup>
      ) : (
        <ViewportEmptyState
          listing={listing}
          model={model}
          showing={showing}
          failure={failure}
          onNew={onNew}
        />
      )}
      {showing && shown && in3d && (
        <>
          {shown.rebuilt && !locked && (
            <div className="absolute top-3 right-3 z-10 flex h-7 items-center gap-1.5 rounded-md border border-line bg-panel px-2.5">
              <Icon name="check" />
              <span className="mono-annotation text-ink">
                Rebuilt {timeOfDay(shown.built, true)}
              </span>
            </div>
          )}
          {!locked && (
            <AxisGizmo
              svgRef={gizmo}
              onAxis={(axis) => look.current?.look(axis)}
            />
          )}
          {!locked && ((rigging && rig) || surfacing) && (
            <div className="absolute top-12 right-3 z-10 flex max-h-[calc(100%-11rem)] w-64 flex-col gap-2">
              {rigging && rig && (
                <RigPanel
                  rig={rig}
                  pose={posing}
                  onPose={(next) => scene && setPosed({ scene, pose: next })}
                />
              )}
              {surfacing && (
                <SurfacePanel
                  palette={palette}
                  detail={detail}
                  layers={layers}
                  onLayers={setLayers}
                  look={colorLook}
                  onLook={(next) => {
                    if (palette) {
                      setLooked({ palette, look: next });
                    }
                  }}
                  flat={unlit}
                  onFlat={view.preset === "Flat" ? undefined : setFlat}
                  pointed={pointed}
                  onSend={(text) => onCompose(text, [], "color")}
                />
              )}
            </div>
          )}
        </>
      )}
      {model && !in3d && (
        <div className="absolute inset-0 z-10 bg-canvas">
          {mode === "renders" ? (
            <Renders model={model} />
          ) : (
            <Checks model={model} />
          )}
          {compact && (
            <button
              type="button"
              onClick={() => onMode("3d")}
              className={cn(
                "absolute right-3 flex h-7 items-center gap-1.5 rounded-md border border-line-control bg-panel px-2.5 text-label hover:bg-hover",
                // Under the checks' own button, which sits where this does over the renders.
                mode === "renders" ? "top-3" : "bottom-3",
              )}
            >
              <Icon name="model" />
              Back to 3D
            </button>
          )}
        </div>
      )}
      {showing && shown && failure && (
        <Notice
          title={`Couldn't load the new ${GLB}.`}
          className="absolute right-24 bottom-3 left-3 z-20"
        >
          Showing the version from {timeOfDay(shown.built)}. Ask the agent to
          rebuild it. {failure}
        </Notice>
      )}
    </section>
  );
}
