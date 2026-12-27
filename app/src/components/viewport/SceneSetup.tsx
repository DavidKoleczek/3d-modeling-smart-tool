import { Grid } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  type RefObject,
} from "react";
import {
  Box3,
  PerspectiveCamera,
  PMREMGenerator,
  ShaderMaterial,
  Sphere,
  Vector3,
  type Camera,
  type Mesh,
  type Object3D,
} from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

import { FloorShadow } from "@/components/viewport/FloorShadow";
import type { Appearance } from "@/lib/scene/appearance";
import type { Pose } from "@/lib/scene/rig";
import type { OrbitControlsLike } from "@/lib/scene/scene";

// Three quarters from the front and above, the way the agent's renders usually look at a model.
const VIEW_DIRECTION = new Vector3(0.8, 0.55, 1).normalize();
const MARGIN = 1.1;

/** Points the camera at the whole model from the three-quarter view, unless the person moved it and `force` is off. */
function frame(
  scene: Object3D,
  camera: Camera,
  controls: OrbitControlsLike | null,
  movedRef: RefObject<boolean>,
  force: boolean,
) {
  const sphere = new Box3()
    .setFromObject(scene)
    .getBoundingSphere(new Sphere());
  const inside =
    camera.position.distanceTo(sphere.center) < sphere.radius * MARGIN;
  if (
    (!force && movedRef.current && !inside) ||
    !(camera instanceof PerspectiveCamera)
  ) {
    return;
  }
  // Whichever field of view is narrower decides, so the model fits a tall viewport as well as a wide one.
  const vertical = (camera.fov * Math.PI) / 180;
  const horizontal = 2 * Math.atan(Math.tan(vertical / 2) * camera.aspect);
  const distance =
    (sphere.radius * MARGIN) / Math.sin(Math.min(vertical, horizontal) / 2);
  camera.position.copy(sphere.center).addScaledVector(VIEW_DIRECTION, distance);
  camera.lookAt(sphere.center);
  controls?.target.copy(sphere.center);
  controls?.update();
  movedRef.current = false;
}

/**
 * Frames the model when it is first shown, and again on each rebuild unless the person has moved the camera since,
 * or the rebuilt model would swallow the camera. Each new `fit` frames it whatever the camera did.
 */
export function Framing({
  scene,
  movedRef,
  fit,
}: {
  scene: Object3D;
  movedRef: RefObject<boolean>;
  fit: number;
}) {
  const camera = useThree((state) => state.camera);
  const controls = useThree(
    (state) => state.controls,
  ) as OrbitControlsLike | null;
  const fitted = useRef(fit);

  useEffect(() => {
    if (!controls) {
      return;
    }
    const onStart = () => {
      movedRef.current = true;
    };
    controls.addEventListener("start", onStart);
    return () => controls.removeEventListener("start", onStart);
  }, [controls, movedRef]);

  useLayoutEffect(() => {
    const force = fitted.current !== fit;
    fitted.current = fit;
    frame(scene, camera, controls, movedRef, force);
  }, [scene, camera, controls, movedRef, fit]);

  return null;
}

/** Image based lighting generated in place, since the view's CSP refuses the HDR files lighting usually loads. */
export function RoomLighting() {
  const gl = useThree((state) => state.gl);
  const environment = useMemo(() => {
    const generator = new PMREMGenerator(gl);
    const room = new RoomEnvironment();
    const texture = generator.fromScene(room, 0.04).texture;
    room.dispose();
    generator.dispose();
    return texture;
  }, [gl]);

  useEffect(() => () => environment.dispose(), [environment]);

  return <primitive object={environment} attach="environment" />;
}

/** The floor under the model: a grid scaled to its size, and a soft contact shadow that grounds it. */
export function Floor({
  scene,
  pose,
  view,
  grid,
  cell,
  section,
  shadow,
  dark,
}: {
  scene: Object3D;
  pose: Pose;
  view: Appearance;
  grid: boolean;
  cell: string;
  section: string;
  shadow: string;
  dark: boolean;
}) {
  const { base, center, reach } = useMemo(() => {
    const box = new Box3().setFromObject(scene);
    const size = box.getSize(new Vector3());
    return {
      base: box.min.y,
      center: box.getCenter(new Vector3()),
      reach: Math.max(size.x, size.y, size.z) || 1,
    };
  }, [scene]);
  // Drei's grid writes its own alpha, ignoring material.opacity.
  const lines = useRef<Mesh>(null);
  useLayoutEffect(() => {
    const material = lines.current?.material;
    if (!(material instanceof ShaderMaterial)) return;
    material.uniforms.gridOpacity = { value: view.grid / 100 };
    material.onBeforeCompile = (shader) => {
      shader.fragmentShader =
        "uniform float gridOpacity;\n" +
        shader.fragmentShader.replace(
          "#include <tonemapping_fragment>",
          "gl_FragColor.a *= gridOpacity;\n#include <tonemapping_fragment>",
        );
    };
    material.needsUpdate = true;
  }, [grid, view.grid]);
  // Sections a power of ten near the model's size, and cells a tenth of that.
  const step = 10 ** Math.floor(Math.log10(reach));
  return (
    <>
      {view.shadow && (
        <FloorShadow
          model={scene}
          pose={pose}
          center={center}
          base={base}
          reach={reach}
          softness={view.softness / 100}
          strength={((dark ? 0.8 : 0.55) * view.strength) / 100}
          color={shadow}
        />
      )}
      {grid && (
        <Grid
          ref={lines}
          position={[0, base, 0]}
          infiniteGrid
          cellSize={step / 10}
          sectionSize={step}
          fadeDistance={reach * (view.preset === "Classic" ? 25 : 12)}
          cellColor={cell}
          sectionColor={section}
        />
      )}
    </>
  );
}
