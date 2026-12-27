import {
  Box3,
  Mesh,
  SkinnedMesh,
  Texture,
  Vector3,
  type BufferGeometry,
  type Material,
  type Object3D,
} from "three";
import {
  GLTFLoader,
  type GLTFParser,
} from "three/examples/jsm/loaders/GLTFLoader.js";

import { base64ToBytes } from "@/lib/utils";

/** Minimal interface of drei's OrbitControls used by camera framing and the axis gizmo. */
export type OrbitControlsLike = {
  target: Vector3;
  update: () => void;
  addEventListener: (type: "start", listener: () => void) => void;
  removeEventListener: (type: "start", listener: () => void) => void;
};

/** What a loaded model is made of, and how big it is, for display only. */
export type SceneStats = {
  triangles: number;
  meshes: number;
  materials: number;
  /** In meters, as glTF's units are. */
  size: Vector3;
};

/**
 * Decode images embedded in the GLB straight from their bytes. GLTFLoader would fetch them from `blob:` URLs, which
 * the view's CSP refuses, leaving the model untextured.
 */
function embeddedImages(parser: GLTFParser) {
  const loadImageSource = parser.loadImageSource;
  parser.loadImageSource = async (sourceIndex, imageLoader) => {
    const source = parser.json.images[sourceIndex];
    if (source.bufferView === undefined) {
      return loadImageSource.call(parser, sourceIndex, imageLoader);
    }
    const view: ArrayBuffer = await parser.getDependency(
      "bufferView",
      source.bufferView,
    );
    const bitmap = await createImageBitmap(
      new Blob([view], { type: source.mimeType }),
      { premultiplyAlpha: "none" },
    );
    const texture = new Texture(bitmap);
    texture.needsUpdate = true;
    texture.userData.mimeType = source.mimeType;
    return texture;
  };
  return { name: "modeling-3d-embedded-images" };
}

const loader = new GLTFLoader().register(embeddedImages);

function materialsOf(mesh: Mesh): Material[] {
  return Array.isArray(mesh.material) ? mesh.material : [mesh.material];
}

/**
 * Show each material's own colors. GLTFLoader multiplies them by `COLOR_0`, as glTF specifies, but projects often keep
 * data there, such as a tag per part, that their renders don't show. The attribute stays on the geometry.
 */
function prepareMeshes(scene: Object3D, parser: GLTFParser): void {
  scene.traverse((object) => {
    if (!(object instanceof Mesh)) {
      return;
    }
    object.layers.enable(MODEL_LAYER);
    for (const material of materialsOf(object)) {
      if (parser.associations.get(material)?.materials === undefined) {
        unassigned.add(material);
      }
      material.vertexColors = false;
      material.needsUpdate = true;
    }
  });
}

// Only model meshes contribute to occlusion, never the floor or the viewer's tools.
export const MODEL_LAYER = 1;
// A white material can be intentional. Only the loader's fallback has no glTF material index.
export const unassigned = new WeakSet<Material>();

/** The scene in a GLB, from its bytes: the view's CSP refuses fetches, even of `blob:` URLs, so nothing is loaded. */
export async function parseGlb(base64: string): Promise<Object3D> {
  const bytes = base64ToBytes(base64);
  const { scene, parser } = await loader.parseAsync(
    bytes.buffer as ArrayBuffer,
    "",
  );
  prepareMeshes(scene, parser);
  return scene;
}

/** Free what `scene` holds on the GPU, since each rebuild of a model replaces the whole scene. */
export function dispose(scene: Object3D): void {
  scene.traverse((object) => {
    if (!(object instanceof Mesh)) {
      return;
    }
    object.geometry.dispose();
    // A skeleton keeps its bones' matrices in a texture on the GPU. Skins that share one free it once.
    if (object instanceof SkinnedMesh) {
      object.skeleton.dispose();
    }
    for (const material of materialsOf(object)) {
      for (const value of Object.values(material)) {
        if (value && (value as Texture).isTexture) {
          (value as Texture).dispose();
        }
      }
      material.dispose();
    }
  });
}

export function geometryTriangles(geometry: BufferGeometry): number {
  const count = geometry.index?.count ?? geometry.attributes.position?.count;
  return Math.floor((count ?? 0) / 3);
}

export function sceneStats(scene: Object3D): SceneStats {
  let triangles = 0;
  let meshes = 0;
  const materials = new Set<Material>();
  scene.traverse((object) => {
    if (!(object instanceof Mesh)) {
      return;
    }
    meshes += 1;
    triangles += geometryTriangles(object.geometry);
    for (const material of materialsOf(object)) {
      materials.add(material);
    }
  });
  const size = new Box3().setFromObject(scene).getSize(new Vector3());
  return { triangles, meshes, materials: materials.size, size };
}

/** The longest bounding-box dimension of `scene` in meters, defaulting to 1 for empty scenes. */
export function sceneReach(scene: Object3D): number {
  const size = new Box3().setFromObject(scene).getSize(new Vector3());
  return Math.max(size.x, size.y, size.z) || 1;
}

/** Whether `object` and every ancestor in its scene graph is visible. */
export function isVisibleInTree(object: Object3D): boolean {
  let shown = true;
  object.traverseAncestors((ancestor) => {
    if (!ancestor.visible) {
      shown = false;
    }
  });
  return shown && object.visible;
}

/** Parse a glTF extras entry from `userData`, accepting either an object or a JSON string of one. */
export function readUserDataObject(
  value: unknown,
): Record<string, unknown> | null {
  let parsed = value;
  if (typeof parsed === "string") {
    try {
      parsed = JSON.parse(parsed);
    } catch {
      return null;
    }
  }
  return typeof parsed === "object" && parsed !== null
    ? (parsed as Record<string, unknown>)
    : null;
}
