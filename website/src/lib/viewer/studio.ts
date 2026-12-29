import { Box3, PerspectiveCamera, Scene, Vector3, type Object3D } from "three";
import { STUDIO_ANGLES } from "../studio-angles";
import {
  BACKDROP,
  createAutoLighting,
  createConfiguredRenderer,
  createFloorShadow,
  createOcclusionPass,
  disposeLoadedAsset,
  loadModelAsset,
  SurfaceController,
} from "./scene-core";

export interface StudioShot {
  slug: string;
  label: string;
  dataUrl: string;
}

const MARGIN = 1.12;

function aimAtModel(
  camera: PerspectiveCamera,
  model: Object3D,
  direction: Vector3,
): void {
  const box = new Box3().setFromObject(model);
  const center = box.getCenter(new Vector3());
  camera.position.copy(center).add(direction);
  camera.lookAt(center);
  const across = new Vector3(1, 0, 0).applyQuaternion(camera.quaternion);
  const up = new Vector3(0, 1, 0).applyQuaternion(camera.quaternion);
  const tall = Math.tan((camera.fov * Math.PI) / 360) / MARGIN;
  const wide = tall * camera.aspect;
  let distance = 0;
  for (const x of [box.min.x, box.max.x]) {
    for (const y of [box.min.y, box.max.y]) {
      for (const z of [box.min.z, box.max.z]) {
        const corner = new Vector3(x, y, z).sub(center);
        distance = Math.max(
          distance,
          corner.dot(direction) +
            Math.max(
              Math.abs(corner.dot(across)) / wide,
              Math.abs(corner.dot(up)) / tall,
            ),
        );
      }
    }
  }
  camera.position.copy(center).addScaledVector(direction, distance);
  camera.near = Math.max(distance / 100, 0.001);
  camera.far = distance * 100;
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}

/**
 * Renders the 8 standardized studio views of a model off-screen with Auto lighting,
 * soft contact shadow, ambient occlusion, and detail shading.
 */
export async function renderStudioAngles(
  glbUrl: string,
  detailUrl: string | null,
  options?: { width?: number; height?: number; mimeType?: string; quality?: number },
): Promise<StudioShot[]> {
  const width = options?.width ?? 960;
  const height = options?.height ?? 720;
  const mimeType = options?.mimeType ?? "image/webp";
  const quality = options?.quality ?? 0.88;

  const asset = await loadModelAsset(glbUrl, detailUrl);
  const surface = new SurfaceController(asset);
  surface.apply(true, true);

  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const gl = createConfiguredRenderer(canvas);
  gl.setPixelRatio(1);
  gl.setSize(width, height, false);

  const scene = new Scene();
  const camera = new PerspectiveCamera(30, width / height, 0.01, 1000);
  const lighting = createAutoLighting(gl, scene);
  const floorShadow = createFloorShadow(asset);
  scene.add(asset.scene);
  scene.add(floorShadow.mesh);

  const occlusion = createOcclusionPass(gl, scene, camera, asset.reach);

  const composite = document.createElement("canvas");
  composite.width = width;
  composite.height = height;
  const ctx = composite.getContext("2d")!;

  const shots: StudioShot[] = [];
  try {
    floorShadow.update(gl, scene);
    for (const angle of STUDIO_ANGLES) {
      const dir = new Vector3(...angle.from).normalize();
      aimAtModel(camera, asset.scene, dir);
      lighting.syncCamera(camera);
      occlusion.markDirty();
      gl.render(scene, camera);
      occlusion.render(width, height);

      const gradient = ctx.createLinearGradient(0, 0, 0, height);
      gradient.addColorStop(0, BACKDROP.top);
      gradient.addColorStop(1, BACKDROP.bottom);
      ctx.fillStyle = gradient;
      ctx.fillRect(0, 0, width, height);
      ctx.drawImage(canvas, 0, 0);

      shots.push({
        slug: angle.slug,
        label: angle.label,
        dataUrl: composite.toDataURL(mimeType, quality),
      });
    }
  } finally {
    occlusion.dispose();
    floorShadow.dispose();
    lighting.dispose();
    surface.dispose();
    disposeLoadedAsset(asset);
    gl.dispose();
    gl.forceContextLoss();
  }

  return shots;
}
