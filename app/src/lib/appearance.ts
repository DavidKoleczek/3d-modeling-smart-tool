import { useEffect } from "react";
import {
  Color,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  type Material,
  type Object3D,
} from "three";

import { shadeWith, type Detail } from "@/lib/detail";
import { unassigned } from "@/lib/scene";

export const PRESET_NAMES = [
  "Auto",
  "Clay",
  "Studio",
  "Dramatic",
  "Flat",
  "Technical",
  "Classic",
] as const;
export type Preset = (typeof PRESET_NAMES)[number];

export type Appearance = {
  preset: Preset;
  material: "auto" | "clay" | "original";
  background: "theme" | "light" | "gray" | "dark" | "custom";
  clay: string;
  color: string;
  follow: boolean;
  gradient: boolean;
  shadow: boolean;
  roughness: number;
  edges: number;
  rotation: number;
  elevation: number;
  brightness: number;
  contrast: number;
  key: number;
  fill: number;
  rim: number;
  environment: number;
  occlusion: number;
  radius: number;
  strength: number;
  softness: number;
  grid: number;
};

const auto: Appearance = {
  preset: "Auto",
  material: "auto",
  clay: "#a29c94",
  roughness: 78,
  edges: 0,
  rotation: -48,
  elevation: 35,
  follow: true,
  brightness: 100,
  contrast: 50,
  key: 100,
  fill: 30,
  rim: 60,
  environment: 45,
  occlusion: 65,
  radius: 5,
  background: "theme",
  color: "#526275",
  gradient: true,
  shadow: true,
  strength: 80,
  softness: 50,
  grid: 55,
};

export const PRESETS: Record<Preset, Appearance> = {
  Auto: auto,
  Clay: {
    ...auto,
    preset: "Clay",
    material: "clay",
    clay: "#beac99",
    occlusion: 85,
    contrast: 62,
    roughness: 90,
  },
  Studio: {
    ...auto,
    preset: "Studio",
    material: "original",
    environment: 88,
    key: 72,
    fill: 42,
    rim: 45,
    occlusion: 35,
    softness: 75,
    grid: 12,
  },
  Dramatic: {
    ...auto,
    preset: "Dramatic",
    rotation: -70,
    elevation: 22,
    key: 140,
    fill: 12,
    rim: 120,
    environment: 22,
    contrast: 75,
    background: "dark",
    grid: 12,
  },
  Flat: {
    ...auto,
    preset: "Flat",
    material: "original",
    occlusion: 0,
    shadow: false,
    gradient: false,
    grid: 12,
  },
  Technical: {
    ...auto,
    preset: "Technical",
    material: "clay",
    clay: "#bbcbd7",
    edges: 75,
    occlusion: 40,
    gradient: false,
    shadow: false,
  },
  Classic: {
    ...auto,
    preset: "Classic",
    material: "original",
    follow: false,
    rotation: 37,
    elevation: 50,
    key: 50,
    fill: 0,
    rim: 0,
    environment: 100,
    occlusion: 0,
    strength: 100,
    grid: 100,
    gradient: false,
  },
};

export function customized(view: Appearance): boolean {
  const preset = PRESETS[view.preset];
  return (Object.keys(preset) as (keyof Appearance)[]).some(
    (key) => view[key] !== preset[key],
  );
}

/** The backdrop's top and bottom colors, shared by the view and marked stills. */
export function backdrop(view: Appearance, canvas: string) {
  const top = {
    theme: canvas,
    light: "#edf1f5",
    gray: "#888888",
    dark: "#161b23",
    custom: view.color,
  }[view.background];
  const base = new Color(top);
  const dark = base.getHSL({ h: 0, s: 0, l: 0 }).l < 0.25;
  const bottom = view.gradient
    ? "#" +
      base
        .lerp(new Color(dark ? "#65748b" : "#495769"), dark ? 0.18 : 0.28)
        .getHexString()
    : top;
  return { top, bottom, dark };
}

/** Replace only the displayed materials. Surface takes precedence while inspecting colors and detail. */
export function useMaterials(
  scene: Object3D | undefined,
  view: Appearance,
  detail: Detail | null,
  surface: boolean,
  painted?: Mesh[],
) {
  const { material, clay, roughness, preset } = view;
  const edges = view.edges > 0;
  useEffect(() => {
    const flat = preset === "Flat";
    if (!scene || (!flat && (surface || material === "original"))) return;
    const kept = new Map<Mesh, Material | Material[]>();
    const made = new Map<Material, Material>();
    const detailed = new Set(detail?.meshes);
    const palette = new Set(painted);
    function display(own: Material, mesh: Mesh) {
      const paint =
        !surface &&
        (material === "clay" || (material === "auto" && unassigned.has(own)));
      if (!paint && !flat) return own;
      const cached = made.get(own);
      if (cached) return cached;
      const common = {
        side: own.side,
        opacity: own.opacity,
        transparent: own.transparent,
        alphaTest: own.alphaTest,
        depthWrite: own.depthWrite,
      };
      const source = own as MeshStandardMaterial;
      const shown = flat
        ? new MeshBasicMaterial({
            ...common,
            color: paint ? clay : source.color,
            map: paint ? null : source.map,
            toneMapped: false,
          })
        : new MeshStandardMaterial({
            ...common,
            color: clay,
            roughness: roughness / 100,
            flatShading: source.flatShading,
            polygonOffset: edges,
            polygonOffsetFactor: 1,
            polygonOffsetUnits: 1,
          });
      if (detail && detailed.has(mesh) && (surface || material !== "clay")) {
        shadeWith(shown, detail);
      }
      made.set(own, shown);
      return shown;
    }
    scene.traverse((mesh) => {
      if (!(mesh instanceof Mesh) || palette.has(mesh)) return;
      const own: Material | Material[] = mesh.material;
      kept.set(mesh, own);
      mesh.material = Array.isArray(own)
        ? own.map((part) => display(part, mesh))
        : display(own, mesh);
    });
    return () => {
      for (const [mesh, own] of kept) mesh.material = own;
      for (const shown of made.values()) shown.dispose();
    };
  }, [
    scene,
    material,
    clay,
    roughness,
    preset,
    edges,
    detail,
    surface,
    painted,
  ]);
}
