import { useFrame, useThree } from "@react-three/fiber";
import { useCallback, useEffect, useMemo } from "react";
import {
  Box3,
  Matrix4,
  Vector3,
  type Object3D,
  type WebGLRenderer,
} from "three";
import { GTAOPass } from "three/examples/jsm/postprocessing/GTAOPass.js";
import { FullScreenQuad } from "three/examples/jsm/postprocessing/Pass.js";

import type { Pose } from "@/lib/rig";
import { MODEL_LAYER } from "@/lib/scene";

/** Composite occlusion over the live frame so it keeps the canvas's antialiasing and color management. */
export function useDraw(
  model: Object3D,
  pose: Pose,
  strength: number,
  radius: number,
) {
  const gl = useThree((state) => state.gl);
  const scene = useThree((state) => state.scene);
  const camera = useThree((state) => state.camera);
  const size = useThree((state) => state.size);
  const enabled = strength > 0 && gl.extensions.has("EXT_color_buffer_float");
  const effect = useMemo<Occlusion | null>(() => {
    if (!enabled) return null;
    const pass = new GTAOPass(scene, camera);
    pass.output = GTAOPass.OUTPUT.Off;
    pass.updateGtaoMaterial({ samples: 12 });
    pass.updatePdMaterial({ samples: 8, radius: 5 });
    pass.blendMaterial.uniforms.tDiffuse.value = pass.gtaoMap;
    const quad = new FullScreenQuad(pass.blendMaterial);
    return {
      pass,
      quad,
      matrix: new Matrix4(),
      lastPose: null,
      radius: 0,
      model: null,
    };
  }, [camera, scene, enabled]);
  useEffect(
    () => () => {
      if (effect) {
        effect.pass.dispose();
        effect.pass.gtaoMaterial.dispose();
        effect.pass.blendMaterial.dispose();
        effect.quad.dispose();
      }
    },
    [effect],
  );

  const reach = useMemo(() => {
    const extent = new Box3().setFromObject(model).getSize(new Vector3());
    return Math.max(extent.x, extent.y, extent.z) || 1;
  }, [model]);
  const draw = useCallback(() => {
    gl.render(scene, camera);
    if (!effect) return;
    const scale = Math.min(1, 1024 / Math.max(size.width, size.height));
    const width = Math.max(1, Math.round(size.width * scale));
    const height = Math.max(1, Math.round(size.height * scale));
    composite(
      gl,
      effect,
      model,
      pose,
      width,
      height,
      (reach * radius) / 100,
      strength,
    );
  }, [effect, model, pose, reach, strength, radius, camera, gl, scene, size]);
  useFrame(draw, 1);
  return draw;
}

type Occlusion = {
  pass: GTAOPass;
  quad: FullScreenQuad;
  matrix: Matrix4;
  lastPose: Pose | null;
  model: Object3D | null;
  radius: number;
};

function composite(
  gl: WebGLRenderer,
  effect: Occlusion,
  model: Object3D,
  pose: Pose,
  width: number,
  height: number,
  radius: number,
  strength: number,
) {
  const { pass, quad, matrix } = effect;
  const { camera } = pass;
  // A change in light or palette leaves the geometry, and thus the occlusion, untouched.
  if (
    effect.model !== model ||
    effect.lastPose !== pose ||
    effect.radius !== radius ||
    !matrix.equals(camera.matrixWorld) ||
    pass.width !== width ||
    pass.height !== height
  ) {
    pass.setSize(width, height);
    pass.updateGtaoMaterial({ radius, thickness: radius * 2 });
    const layers = camera.layers.mask;
    camera.layers.set(MODEL_LAYER);
    try {
      // Off leaves the result on gtaoMap without copying either composer buffer.
      pass.render(gl, pass.pdRenderTarget, pass.gtaoRenderTarget, 0, false);
    } finally {
      gl.setRenderTarget(null);
      camera.layers.mask = layers;
    }
    matrix.copy(camera.matrixWorld);
    effect.model = model;
    effect.lastPose = pose;
    effect.radius = radius;
  }
  pass.blendMaterial.uniforms.intensity.value = strength / 100;
  const clear = gl.autoClear;
  gl.autoClear = false;
  try {
    quad.render(gl);
  } finally {
    gl.autoClear = clear;
  }
}
