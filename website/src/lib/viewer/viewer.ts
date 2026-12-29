import {
  BufferGeometry,
  Float32BufferAttribute,
  Group,
  Line,
  LineDashedMaterial,
  MOUSE,
  PerspectiveCamera,
  Quaternion,
  Scene,
  Vector3,
  type Object3D,
} from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import {
  applyPose,
  BACKDROP,
  createAutoLighting,
  createConfiguredRenderer,
  createFloorGrid,
  createFloorShadow,
  createOcclusionPass,
  disposeLoadedAsset,
  loadModelAsset,
  SCENE_COLORS,
  SurfaceController,
  swapKey,
  unitOf,
  type LoadedModelAsset,
  type Motion,
  type Pose,
} from "./scene-core";

export interface EvalViewerHandle {
  dispose: () => void;
  resize: () => void;
}

const VIEW_DIRECTION = new Vector3(0.8, 0.55, 1).normalize();
const FRAME_MARGIN = 1.1;
const SLIDER_STEPS = 200;
const MAX_PIXEL_RATIO = 2;
// This many frames in a row this far apart, and the device can't keep up at full quality.
const SLOW_FRAMES = 4;
const SLOW_FRAME_MS = 34;
const AS_BUILT = "as-built";
const AXES = ["x", "y", "z"] as const;
type Axis = (typeof AXES)[number];
const AXIS_DIRS: Record<Axis, Vector3> = {
  x: new Vector3(1, 0, 0),
  y: new Vector3(0, 1, 0),
  z: new Vector3(0, 0, 1),
};
const Y_LEAN = new Vector3(0, 0, 1e-4);
const GIZMO_SIZE = 72;
const GIZMO_CENTER = GIZMO_SIZE / 2;
const GIZMO_REACH = GIZMO_SIZE / 2 - 12;

const ICONS = {
  fit: ["M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5", "M8.5 8.5h7v7h-7z"],
  rig: [
    "M4 20l5.25-5.25M14.75 9.25L20 4",
    "M14.5 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z",
    "M4 4v5M4 4h5",
  ],
  surface: ["M12 3.5l9 5-9 5-9-5z", "M3 13l9 5 9-5", "M3 17.5l9 5 9-5"],
  color: [
    "M12 3a9 9 0 1 0 0 18h1.5a2.5 2.5 0 0 0 0-5H12a2 2 0 0 1 0-4h4.5A4.5 4.5 0 0 0 12 3z",
  ],
  grid: ["M3 3h18v18H3z", "M9 3v18M15 3v18M3 9h18M3 15h18"],
} as const;

function makeIconSvg(paths: readonly string[], size = 15): SVGSVGElement {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.5");
  svg.setAttribute("stroke-linecap", "square");
  svg.setAttribute("stroke-linejoin", "miter");
  svg.setAttribute("aria-hidden", "true");
  for (const d of paths) {
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", d);
    svg.appendChild(path);
  }
  return svg;
}

function formatMotionValue(value: number, motion: Motion): string {
  return motion.kind === "slide"
    ? `${Number(value.toFixed(3))} ${unitOf(motion)}`
    : `${Math.round(value)} ${unitOf(motion)}`;
}

function createRigOverlayGroup(asset: LoadedModelAsset) {
  const group = new Group();
  group.visible = false;
  group.userData.inStills = false;

  const entries: Array<{ parent: Object3D; holder: Group }> = [];
  const geometries: BufferGeometry[] = [];
  const axisSize = asset.reach * 0.14;
  const material = new LineDashedMaterial({
    color: SCENE_COLORS.accentInk,
    dashSize: Math.max(axisSize / 16, 0.004),
    gapSize: Math.max(axisSize / 24, 0.003),
    depthTest: false,
    transparent: true,
    opacity: 0.9,
  });

  for (const motion of asset.rig.motions) {
    if (!("axis" in motion) || !motion.part.parent) continue;
    const rest = asset.rig.rest.get(motion.part);
    if (!rest) continue;
    const [from, to] =
      motion.kind === "slide" ? motion.range : [-axisSize / 2, axisSize / 2];
    const start = rest.position.clone().addScaledVector(motion.axis, from);
    const end = rest.position.clone().addScaledVector(motion.axis, to);
    const geometry = new BufferGeometry();
    geometry.setAttribute(
      "position",
      new Float32BufferAttribute(
        [start.x, start.y, start.z, end.x, end.y, end.z],
        3,
      ),
    );
    geometries.push(geometry);
    const line = new Line(geometry, material);
    line.computeLineDistances();
    line.renderOrder = 10;
    const holder = new Group();
    holder.add(line);
    group.add(holder);
    entries.push({ parent: motion.part.parent, holder });
  }

  return {
    group,
    sync() {
      if (!group.visible) return;
      for (const { parent, holder } of entries) {
        parent.updateWorldMatrix(true, false);
        parent.matrixWorld.decompose(holder.position, holder.quaternion, holder.scale);
      }
    },
    dispose() {
      for (const geometry of geometries) geometry.dispose();
      material.dispose();
    },
  };
}

function buildAxisGizmo(onAxis: (axis: Axis) => void) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("width", String(GIZMO_SIZE));
  svg.setAttribute("height", String(GIZMO_SIZE));
  svg.setAttribute("role", "group");
  svg.setAttribute("aria-label", "Axes");
  svg.classList.add("eval-viewer__gizmo");

  const nodes = new Map<
    Axis,
    { g: SVGGElement; line: SVGLineElement; rect: SVGRectElement; text: SVGTextElement }
  >();

  for (const axis of AXES) {
    const g = document.createElementNS(ns, "g");
    g.setAttribute("role", "button");
    g.setAttribute("tabindex", "0");
    g.setAttribute("aria-label", `Look along ${axis.toUpperCase()}`);
    g.classList.add("eval-viewer__gizmo-axis");
    g.addEventListener("click", () => onAxis(axis));
    g.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        onAxis(axis);
      }
    });

    const line = document.createElementNS(ns, "line");
    line.setAttribute("x1", String(GIZMO_CENTER));
    line.setAttribute("y1", String(GIZMO_CENTER));
    line.setAttribute("x2", String(GIZMO_CENTER));
    line.setAttribute("y2", String(GIZMO_CENTER));
    line.setAttribute("stroke", "var(--line-control)");
    line.setAttribute("stroke-width", "1.5");

    const rect = document.createElementNS(ns, "rect");
    rect.setAttribute("width", "14");
    rect.setAttribute("height", "14");
    rect.setAttribute("fill", "var(--panel)");
    rect.setAttribute("stroke", "var(--line-control)");

    const text = document.createElementNS(ns, "text");
    text.setAttribute("text-anchor", "middle");
    text.setAttribute("fill", "var(--ink)");
    text.classList.add("eval-viewer__gizmo-label");
    text.textContent = axis.toUpperCase();

    g.append(line, rect, text);
    svg.appendChild(g);
    nodes.set(axis, { g, line, rect, text });
  }

  const origin = document.createElementNS(ns, "rect");
  origin.setAttribute("x", String(GIZMO_CENTER - 2));
  origin.setAttribute("y", String(GIZMO_CENTER - 2));
  origin.setAttribute("width", "4");
  origin.setAttribute("height", "4");
  origin.setAttribute("fill", "var(--ink-muted)");
  svg.appendChild(origin);

  const inverse = new Quaternion();
  const facing = new Vector3();

  return {
    element: svg,
    update(camera: PerspectiveCamera) {
      inverse.copy(camera.quaternion).invert();
      for (const axis of AXES) {
        const parts = nodes.get(axis)!;
        facing.copy(AXIS_DIRS[axis]).applyQuaternion(inverse);
        const x = GIZMO_CENTER + facing.x * GIZMO_REACH;
        const y = GIZMO_CENTER - facing.y * GIZMO_REACH;
        parts.line.setAttribute("x2", String(x));
        parts.line.setAttribute("y2", String(y));
        parts.rect.setAttribute("x", String(x - 7));
        parts.rect.setAttribute("y", String(y - 7));
        parts.text.setAttribute("x", String(x));
        parts.text.setAttribute("y", String(y + 3.5));
        parts.g.style.opacity = facing.z < -0.2 ? "0.45" : "1";
      }
    },
  };
}

function buildRigDrawer(
  asset: LoadedModelAsset,
  getPose: () => Pose,
  setPose: (next: Pose) => void,
) {
  const aside = document.createElement("aside");
  aside.className = "eval-rig-panel";
  aside.setAttribute("aria-label", "Rig controls");
  aside.hidden = true;

  const header = document.createElement("div");
  header.className = "eval-rig-panel__head";
  const titleWrap = document.createElement("div");
  titleWrap.className = "eval-rig-panel__title";
  titleWrap.append(makeIconSvg(ICONS.rig, 14));
  const titleText = document.createElement("span");
  titleText.textContent = "Rig";
  const countText = document.createElement("span");
  countText.className = "mono-annotation eval-rig-panel__count";
  const n = asset.rig.motions.length;
  countText.textContent = `${n} ${n === 1 ? "motion" : "motions"}`;
  titleWrap.append(titleText, countText);

  const resetBtn = document.createElement("button");
  resetBtn.type = "button";
  resetBtn.className = "eval-rig-panel__reset";
  resetBtn.textContent = "At rest";
  resetBtn.hidden = true;
  header.append(titleWrap, resetBtn);

  const list = document.createElement("ol");
  list.className = "eval-rig-panel__list";

  const refreshers: Array<() => void> = [];

  const groups = new Map<string, Object3D[]>();
  for (const motion of asset.rig.motions) {
    if (motion.kind === "swap") {
      groups.set(motion.group, [...(groups.get(motion.group) ?? []), motion.part]);
    }
  }

  for (const motion of asset.rig.motions) {
    if ("axis" in motion) {
      const li = document.createElement("li");
      li.className = "eval-rig-panel__row";
      const [low, high] = motion.range;

      const meta = document.createElement("div");
      meta.className = "eval-rig-panel__row-meta";
      const nameEl = document.createElement("span");
      nameEl.className = "mono-value eval-rig-panel__name";
      nameEl.textContent = motion.part.name;
      nameEl.title = motion.part.name;
      const kindEl = document.createElement("span");
      kindEl.className = "mono-annotation eval-rig-panel__kind";
      kindEl.textContent = motion.kind;
      const valueEl = document.createElement("span");
      valueEl.className = "mono-annotation eval-rig-panel__val";
      meta.append(nameEl, kindEl, valueEl);

      const input = document.createElement("input");
      input.type = "range";
      input.className = "eval-rig-panel__slider";
      input.min = String(low);
      input.max = String(high);
      input.step = String((high - low) / SLIDER_STEPS || 1);
      input.setAttribute(
        "aria-label",
        `${motion.part.name}, ${motion.kind} from ${formatMotionValue(low, motion)} to ${formatMotionValue(high, motion)}`,
      );

      const syncRow = () => {
        const set = getPose()[motion.part.uuid];
        const value =
          typeof set === "number" ? set : Math.min(Math.max(0, low), high);
        input.value = String(value);
        valueEl.textContent =
          typeof set === "number" ? formatMotionValue(set, motion) : "at rest";
      };
      syncRow();
      refreshers.push(syncRow);

      input.addEventListener("input", () => {
        setPose({ ...getPose(), [motion.part.uuid]: Number(input.value) });
        syncRow();
      });

      li.append(meta, input);
      list.appendChild(li);
    } else if (motion.kind === "hide") {
      const li = document.createElement("li");
      li.className = "eval-rig-panel__row eval-rig-panel__row--inline";
      const nameEl = document.createElement("span");
      nameEl.className = "mono-value eval-rig-panel__name";
      nameEl.textContent = motion.part.name;
      const toggle = document.createElement("input");
      toggle.type = "checkbox";
      toggle.className = "eval-rig-panel__check";
      toggle.setAttribute("aria-label", `Show ${motion.part.name}`);

      const syncRow = () => {
        toggle.checked = getPose()[motion.part.uuid] !== true;
      };
      syncRow();
      refreshers.push(syncRow);

      toggle.addEventListener("change", () => {
        const next = { ...getPose() };
        if (toggle.checked) {
          delete next[motion.part.uuid];
        } else {
          next[motion.part.uuid] = true;
        }
        setPose(next);
      });

      li.append(nameEl, toggle);
      list.appendChild(li);
    }
  }

  for (const [group, parts] of groups.entries()) {
    const li = document.createElement("li");
    li.className = "eval-rig-panel__row";
    const label = document.createElement("span");
    label.className = "mono-annotation eval-rig-panel__kind";
    label.textContent = `Swap ${group}`;
    const select = document.createElement("select");
    select.className = "eval-rig-panel__select";
    select.setAttribute("aria-label", `Swap group ${group}`);

    const allOpt = document.createElement("option");
    allOpt.value = AS_BUILT;
    allOpt.textContent = "All, as built";
    select.appendChild(allOpt);
    for (const part of parts) {
      const opt = document.createElement("option");
      opt.value = part.uuid;
      opt.textContent = part.name;
      select.appendChild(opt);
    }

    const key = swapKey(group);
    const syncRow = () => {
      const shown = getPose()[key];
      select.value = typeof shown === "string" ? shown : AS_BUILT;
    };
    syncRow();
    refreshers.push(syncRow);

    select.addEventListener("change", () => {
      const next = { ...getPose() };
      if (select.value === AS_BUILT) {
        delete next[key];
      } else {
        next[key] = select.value;
      }
      setPose(next);
    });

    li.append(label, select);
    list.appendChild(li);
  }

  const syncAll = () => {
    resetBtn.hidden = Object.keys(getPose()).length === 0;
    for (const fn of refreshers) fn();
  };

  resetBtn.addEventListener("click", () => {
    setPose({});
    syncAll();
  });

  aside.append(header, list);
  return { element: aside, syncAll };
}

/**
 * Mounts an interactive simplified 3D model viewer inside `container`, loading
 * the model GLB and optional detail texture on demand with on-demand rendering.
 */
export function mountEvalViewer(
  container: HTMLElement,
  glbUrl: string,
  detailUrl: string | null,
): EvalViewerHandle {
  const controller = new AbortController();
  let disposed = false;
  let cleanupScene: (() => void) | null = null;
  let resizeFn: (() => void) | null = null;

  container.innerHTML = "";
  container.style.background = `linear-gradient(${BACKDROP.top}, ${BACKDROP.bottom})`;

  const status = document.createElement("div");
  status.className = "eval-viewer__status";
  status.innerHTML = `<span class="eval-viewer__spinner" aria-hidden="true"></span><span class="mono-annotation">Loading 3D model…</span>`;
  container.appendChild(status);

  loadModelAsset(glbUrl, detailUrl, controller.signal)
    .then((asset) => {
      if (disposed) {
        disposeLoadedAsset(asset);
        return;
      }
      status.remove();

      const canvas = document.createElement("canvas");
      canvas.className = "eval-viewer__canvas";
      container.appendChild(canvas);

      const gl = createConfiguredRenderer(canvas);
      const scene = new Scene();
      const camera = new PerspectiveCamera(45, 4 / 3, 0.01, 1000);

      const lighting = createAutoLighting(gl, scene);
      const surface = new SurfaceController(asset);
      const floorShadow = createFloorShadow(asset);
      const floorGrid = createFloorGrid(asset);
      const rigOverlay = createRigOverlayGroup(asset);

      scene.add(asset.scene);
      scene.add(floorShadow.mesh);
      scene.add(floorGrid.mesh);
      scene.add(rigOverlay.group);

      const controls = new OrbitControls(camera, canvas);
      controls.enableDamping = true;
      controls.dampingFactor = 0.09;
      controls.mouseButtons = {
        LEFT: MOUSE.ROTATE,
        MIDDLE: MOUSE.ROTATE,
        RIGHT: MOUSE.ROTATE,
      };

      const occlusion = createOcclusionPass(gl, scene, camera, asset.reach);

      let colorOn = asset.hasColor;
      let detailOn = asset.detail !== null;
      let rigOpen = false;
      let currentPose: Pose = {};
      surface.apply(colorOn, detailOn);

      let rafId: number | null = null;
      let movedAt: number | null = null;
      let slowFrames = 0;
      let struggling = false;
      let lastWidth = 1;
      let lastHeight = 1;

      const gizmo = buildAxisGizmo((axis) => {
        const target = controls.target.clone();
        const distance = camera.position.distanceTo(target);
        const toward = AXIS_DIRS[axis].clone();
        const now = camera.position.clone().sub(target).normalize();
        if (now.dot(toward) > 0.99) toward.negate();
        if (axis === "y") toward.add(Y_LEAN).normalize();
        camera.position.copy(target).addScaledVector(toward, distance);
        camera.lookAt(target);
        controls.update();
        scheduleRender();
      });

      const frameCamera = () => {
        const { center, radius } = asset.sphere;
        const safeRadius = Math.max(radius, 0.05);
        const vertical = (camera.fov * Math.PI) / 180;
        const horizontal = 2 * Math.atan(Math.tan(vertical / 2) * camera.aspect);
        const distance =
          (safeRadius * FRAME_MARGIN) /
          Math.sin(Math.min(vertical, horizontal) / 2);
        camera.position.copy(center).addScaledVector(VIEW_DIRECTION, distance);
        camera.near = Math.max(distance / 200, 0.002);
        camera.far = Math.max(distance * 60, 200);
        camera.updateProjectionMatrix();
        controls.target.copy(center);
        controls.update();
        scheduleRender();
      };

      const drawFrame = (now: number) => {
        rafId = null;
        if (disposed) return;
        const moving = controls.update();
        if (moving && movedAt !== null) {
          slowFrames = now - movedAt > SLOW_FRAME_MS ? slowFrames + 1 : 0;
          struggling ||= slowFrames >= SLOW_FRAMES;
        }
        movedAt = moving ? now : null;
        // The last frame of a movement is not moving, so the view always comes to rest at full quality.
        const simplified = struggling && moving;
        const pixelRatio = simplified
          ? 1
          : Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO);
        if (gl.getPixelRatio() !== pixelRatio) gl.setPixelRatio(pixelRatio);
        lighting.syncCamera(camera);
        rigOverlay.sync();
        floorShadow.update(gl, scene);
        gl.render(scene, camera);
        if (!simplified) occlusion.render(lastWidth, lastHeight);
        gizmo.update(camera);
        if (moving) {
          scheduleRender();
        }
      };

      const scheduleRender = () => {
        if (disposed || rafId !== null) return;
        rafId = window.requestAnimationFrame(drawFrame);
      };

      controls.addEventListener("change", scheduleRender);

      const toolbar = document.createElement("div");
      toolbar.className = "eval-viewer__tools";
      toolbar.setAttribute("role", "toolbar");
      toolbar.setAttribute("aria-label", "3D view controls");

      const fitBtn = document.createElement("button");
      fitBtn.type = "button";
      fitBtn.className = "eval-viewer__tool eval-viewer__tool--icon";
      fitBtn.setAttribute("aria-label", "Fit model");
      fitBtn.title = "Fit model";
      fitBtn.append(makeIconSvg(ICONS.fit, 15));
      fitBtn.addEventListener("click", frameCamera);
      toolbar.appendChild(fitBtn);

      const makeToggle = (
        label: string,
        iconPaths: readonly string[],
        initial: boolean,
        onToggle: (next: boolean) => void,
      ) => {
        let active = initial;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "eval-viewer__tool";
        btn.setAttribute("aria-pressed", String(active));
        btn.classList.toggle("is-active", active);
        btn.append(makeIconSvg(iconPaths, 14));
        const span = document.createElement("span");
        span.textContent = label;
        btn.append(span);
        btn.addEventListener("click", () => {
          active = !active;
          btn.setAttribute("aria-pressed", String(active));
          btn.classList.toggle("is-active", active);
          onToggle(active);
        });
        return btn;
      };

      const divider = document.createElement("span");
      divider.className = "eval-viewer__divider";
      divider.setAttribute("aria-hidden", "true");
      toolbar.appendChild(divider);

      if (asset.hasColor) {
        toolbar.appendChild(
          makeToggle("Color", ICONS.color, colorOn, (next) => {
            colorOn = next;
            surface.apply(colorOn, detailOn);
            scheduleRender();
          }),
        );
      }

      if (asset.detail) {
        toolbar.appendChild(
          makeToggle("Detail", ICONS.surface, detailOn, (next) => {
            detailOn = next;
            surface.apply(colorOn, detailOn);
            scheduleRender();
          }),
        );
      }

      let rigDrawer: ReturnType<typeof buildRigDrawer> | null = null;
      if (asset.rig.motions.length > 0) {
        rigDrawer = buildRigDrawer(
          asset,
          () => currentPose,
          (next) => {
            currentPose = next;
            applyPose(asset.rig, rigOpen ? currentPose : {});
            floorShadow.markDirty();
            occlusion.markDirty();
            rigDrawer?.syncAll();
            scheduleRender();
          },
        );
        toolbar.appendChild(
          makeToggle("Rig", ICONS.rig, false, (next) => {
            rigOpen = next;
            if (rigDrawer) rigDrawer.element.hidden = !next;
            rigOverlay.group.visible = next;
            applyPose(asset.rig, next ? currentPose : {});
            floorShadow.markDirty();
            occlusion.markDirty();
            scheduleRender();
          }),
        );
      }

      toolbar.appendChild(
        makeToggle("Grid", ICONS.grid, true, (next) => {
          floorGrid.mesh.visible = next;
          scheduleRender();
        }),
      );

      container.append(toolbar, gizmo.element);
      if (rigDrawer) container.append(rigDrawer.element);

      const syncSize = () => {
        if (disposed) return;
        const rect = container.getBoundingClientRect();
        const width = Math.max(1, Math.floor(rect.width));
        const height = Math.max(1, Math.floor(rect.height));
        if (width === lastWidth && height === lastHeight) return;
        lastWidth = width;
        lastHeight = height;
        gl.setSize(width, height, false);
        camera.aspect = width / height;
        camera.updateProjectionMatrix();
        occlusion.markDirty();
        scheduleRender();
      };

      const observer = new ResizeObserver(syncSize);
      observer.observe(container);
      resizeFn = syncSize;

      syncSize();
      frameCamera();

      cleanupScene = () => {
        if (rafId !== null) window.cancelAnimationFrame(rafId);
        observer.disconnect();
        controls.dispose();
        rigOverlay.dispose();
        occlusion.dispose();
        floorGrid.dispose();
        floorShadow.dispose();
        lighting.dispose();
        surface.dispose();
        disposeLoadedAsset(asset);
        gl.dispose();
        gl.forceContextLoss();
      };
    })
    .catch((error: unknown) => {
      if (disposed || (error instanceof DOMException && error.name === "AbortError")) {
        return;
      }
      status.innerHTML = `<span class="mono-annotation eval-viewer__error">Could not load 3D model.</span>`;
    });

  return {
    resize() {
      resizeFn?.();
    },
    dispose() {
      disposed = true;
      controller.abort();
      cleanupScene?.();
      cleanupScene = null;
      container.innerHTML = "";
    },
  };
}
