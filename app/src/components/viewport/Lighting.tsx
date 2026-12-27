import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import { MathUtils, Vector3, type Group } from "three";

import type { Appearance } from "@/lib/scene/appearance";

function direction(rotation: number, elevation: number) {
  return new Vector3().setFromSphericalCoords(
    1,
    MathUtils.degToRad(90 - elevation),
    MathUtils.degToRad(rotation),
  );
}

/** All three lights aim at the origin. Rotating their group keeps their angles to the viewer as the camera orbits. */
export function Lighting({ view }: { view: Appearance }) {
  const group = useRef<Group>(null);
  const { rotation, elevation, follow, contrast, brightness } = view;
  const lights = useMemo(
    () => ({
      key: direction(rotation, elevation),
      fill: direction(rotation + 110, 5),
      rim: direction(rotation + 185, 25),
    }),
    [rotation, elevation],
  );
  useFrame(({ camera, scene }) => {
    if (!group.current) return;
    if (follow) group.current.quaternion.copy(camera.quaternion);
    else group.current.quaternion.identity();
    scene.environmentIntensity =
      (((view.environment / 100) * brightness) / 100) * (1.5 - contrast / 100);
  });
  const direct = (3 * brightness) / 100;
  return (
    <group ref={group}>
      <directionalLight
        position={lights.key}
        intensity={((direct * view.key) / 100) * (0.5 + contrast / 100)}
      />
      <directionalLight
        position={lights.fill}
        intensity={((direct * view.fill) / 100) * (1.5 - contrast / 100)}
      />
      <directionalLight
        position={lights.rim}
        intensity={(direct * view.rim) / 100}
      />
    </group>
  );
}
