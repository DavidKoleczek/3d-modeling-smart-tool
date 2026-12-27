import { useEffect } from "react";
import {
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  type Material,
  type Object3D,
} from "three";

import type { Appearance } from "@/lib/scene/appearance";
import { shadeWith, type Detail } from "@/lib/scene/detail";
import { unassigned } from "@/lib/scene/scene";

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
