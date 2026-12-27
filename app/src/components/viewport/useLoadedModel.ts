import { useEffect, useMemo, useState } from "react";
import type { Object3D } from "three";

import { GLB, readModelFile, type ModelSummary } from "@/lib/api";
import { describe } from "@/lib/errors";
import {
  detailSourceOf,
  loadDetail,
  releaseDetail,
  type Detail,
} from "@/lib/scene/detail";
import { paletteOf } from "@/lib/scene/palette";
import { rigOf } from "@/lib/scene/rig";
import {
  dispose,
  parseGlb,
  sceneStats,
  type SceneStats,
} from "@/lib/scene/scene";

/** The model's scene as loaded, from the build at `built`; `rebuilt` once it replaced an earlier build in view. */
export type LoadedScene = {
  id: string;
  name: string;
  scene: Object3D;
  built: string;
  rebuilt: boolean;
};

/**
 * Loads `model`'s GLB whenever its id, name, or build time changes, reads any companion detail texture, extracts its
 * rig and palette, and reports scene stats. Disposes the scene on change or unmount once callers restore materials.
 */
export function useLoadedModel(
  model: ModelSummary | null,
  onStats: (stats: SceneStats | null) => void,
) {
  const [shown, setShown] = useState<LoadedScene | null>(null);
  const [error, setError] = useState<{ id: string; text: string } | null>(null);
  const [loadedDetail, setLoadedDetail] = useState<{
    scene: Object3D;
    detail: Detail;
  } | null>(null);

  const id = model?.id;
  const name = model?.name;
  const built = model?.built;

  useEffect(() => {
    if (!id || !name || !built) {
      return;
    }
    let current = true;
    readModelFile(name, GLB)
      .then((file) => parseGlb(file.base64))
      .then(
        (scene) => {
          if (current) {
            setShown((before) => ({
              id,
              name,
              scene,
              built,
              rebuilt: before?.id === id,
            }));
            setError(null);
          } else {
            dispose(scene);
          }
        },
        (cause) => {
          if (current) {
            setError({ id, text: describe(cause) });
          }
        },
      );
    return () => {
      current = false;
    };
  }, [id, name, built]);

  const scene = shown?.scene;
  const showing = shown !== null && shown.id === id;
  const failure = error !== null && error.id === id ? error.text : null;

  useEffect(
    () => onStats(showing && scene ? sceneStats(scene) : null),
    [showing, scene, onStats],
  );

  // The detail texture the scene in view declares, read from beside its model.glb.
  const shownName = shown?.name;
  useEffect(() => {
    const source = scene ? detailSourceOf(scene) : null;
    if (!scene || !shownName || !source) {
      return;
    }
    let current = true;
    loadDetail(shownName, source).then(
      (found) => {
        if (current) {
          setLoadedDetail({ scene, detail: found });
        } else {
          releaseDetail(found);
        }
      },
      // A texture the app can't read leaves the model without its detail, and the check says why.
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [scene, shownName]);

  const rig = useMemo(() => (scene ? rigOf(scene) : null), [scene]);
  // Read the palette before any preview replaces the original materials.
  const palette = useMemo(() => (scene ? paletteOf(scene) : null), [scene]);
  const detail =
    loadedDetail !== null && loadedDetail.scene === scene
      ? loadedDetail.detail
      : null;

  return { shown, scene, showing, failure, rig, palette, detail };
}
