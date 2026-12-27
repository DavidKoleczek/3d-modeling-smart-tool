import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import {
  Color,
  DoubleSide,
  LinearMipMapLinearFilter,
  MeshDepthMaterial,
  OrthographicCamera,
  WebGLRenderTarget,
  type Object3D,
  type Vector3,
} from "three";

import type { Pose } from "@/lib/scene/rig";
import { MODEL_LAYER } from "@/lib/scene/scene";

// The nearest surface as seen from below is brightest. Mip levels blur its footprint as softness increases.
const FRAGMENT = `
uniform sampler2D footprint;
uniform float softness;
uniform float strength;
uniform vec3 ink;
varying vec2 coords;
void main() {
  float level = softness * 5.0;
  vec2 stepSize = vec2(exp2(level) / 512.0);
  float shade = 0.0;
  for (int x = -1; x <= 1; x++) {
    for (int y = -1; y <= 1; y++) {
      vec2 offset = vec2(float(x), float(y));
      shade += textureLod(footprint, coords + offset * stepSize, level).r
        * (2.0 - abs(offset.x)) * (2.0 - abs(offset.y));
    }
  }
  gl_FragColor = vec4(ink, strength * pow(shade / 16.0, 1.6));
  #include <colorspace_fragment>
}
`;

export function FloorShadow({
  model,
  pose,
  center,
  base,
  reach,
  color,
  strength,
  softness,
}: {
  model: Object3D;
  pose: Pose;
  center: Vector3;
  base: number;
  reach: number;
  color: string;
  strength: number;
  softness: number;
}) {
  const target = useMemo(
    () =>
      new WebGLRenderTarget(512, 512, {
        generateMipmaps: true,
        minFilter: LinearMipMapLinearFilter,
      }),
    [],
  );
  const depth = useMemo(() => new MeshDepthMaterial({ side: DoubleSide }), []);
  useEffect(
    () => () => {
      target.dispose();
      depth.dispose();
    },
    [target, depth],
  );

  const camera = useMemo(() => {
    const half = reach * 0.85;
    const eye = new OrthographicCamera(
      -half,
      half,
      half,
      -half,
      0,
      reach * 0.4,
    );
    eye.layers.set(MODEL_LAYER);
    eye.position.set(center.x, base - reach * 0.001, center.z);
    eye.rotation.x = Math.PI / 2;
    return eye;
  }, [base, reach, center]);
  const last = useRef<{ model: Object3D; pose: Pose } | null>(null);
  useFrame(({ gl, scene }) => {
    if (last.current?.model === model && last.current.pose === pose) return;
    const previous = scene.overrideMaterial;
    const clear = gl.getClearColor(new Color());
    const alpha = gl.getClearAlpha();
    try {
      scene.overrideMaterial = depth;
      gl.setClearColor(0, 0);
      gl.setRenderTarget(target);
      gl.render(scene, camera);
      last.current = { model, pose };
    } finally {
      gl.setRenderTarget(null);
      gl.setClearColor(clear, alpha);
      scene.overrideMaterial = previous;
    }
  });
  return (
    <mesh
      position={[center.x, base + reach * 0.0001, center.z]}
      rotation-x={-Math.PI / 2}
    >
      <planeGeometry args={[reach * 1.7, reach * 1.7]} />
      <shaderMaterial
        transparent
        depthWrite={false}
        uniforms={{
          ink: { value: new Color(color) },
          strength: { value: strength },
          softness: { value: softness },
          footprint: { value: target.texture },
        }}
        vertexShader={`
      varying vec2 coords;
      void main() {
        coords = vec2(uv.x, 1.0 - uv.y);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `}
        fragmentShader={FRAGMENT}
      />
    </mesh>
  );
}
