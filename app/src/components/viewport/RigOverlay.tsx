import { Html, Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef, type ReactNode } from "react";
import { Vector3, type Group, type Object3D } from "three";

import type { Motion, Rig } from "@/lib/scene/rig";
import { isVisibleInTree, sceneReach } from "@/lib/scene/scene";

type Point = [number, number, number];

// A marker's axes, and the line through a turning part's pivot along its axis, as a share of the model's size.
const MARKER_SIZE = 0.06;
const AXIS_SIZE = 0.12;
const unscaled = new Vector3();

/**
 * Its children where `target` is in the world each frame, as the parts it hangs from move, and hidden while `target`
 * is. Scaled with it, so points in `target`'s own space land right, or not, so a marker's axes keep their size.
 */
function Following({
  target,
  scaled,
  children,
}: {
  target: Object3D;
  scaled: boolean;
  children: ReactNode;
}) {
  const group = useRef<Group>(null);
  useFrame(() => {
    const following = group.current;
    if (!following) {
      return;
    }
    target.updateWorldMatrix(true, false);
    // A hidden bone is shrunk to nothing, which leaves no position or rotation to follow.
    const shown =
      isVisibleInTree(target) && target.matrixWorld.determinant() !== 0;
    following.visible = shown;
    if (!shown) {
      return;
    }
    target.matrixWorld.decompose(
      following.position,
      following.quaternion,
      scaled ? following.scale : unscaled,
    );
  });
  return <group ref={group}>{children}</group>;
}

function Label({ position, children }: { position: Point; children: string }) {
  return (
    <Html
      position={position}
      zIndexRange={[5, 0]}
      className="pointer-events-none"
    >
      <span className="ml-1.5 bg-canvas px-1 mono-annotation whitespace-nowrap text-accent-ink">
        {children}
      </span>
    </Html>
  );
}

/** Where a slide or turn is: the path a slide travels, or its axis through the pivot, in the parent's space. */
function MotionPath({
  motion,
  rest,
  size,
  color,
}: {
  motion: Extract<Motion, { axis: Vector3 }>;
  rest: Vector3;
  size: number;
  color: string;
}) {
  const [from, to] =
    motion.kind === "slide" ? motion.range : [-size / 2, size / 2];
  const ends = [from, to].map(
    (along): Point =>
      rest.clone().addScaledVector(motion.axis, along).toArray() as Point,
  );
  return (
    <Line
      points={ends}
      color={color}
      lineWidth={1}
      dashed
      dashSize={size / 20}
      gapSize={size / 30}
      depthTest={false}
      renderOrder={10}
    />
  );
}

/**
 * Inside the canvas: each marker as its axes and name, longest along its +Z, which the check reports it facing; and
 * each part that slides or turns as its name at its pivot, with the path it slides or the axis it turns about.
 */
export function RigOverlay({
  rig,
  scene,
  color,
}: {
  rig: Rig;
  scene: Object3D;
  color: string;
}) {
  const reach = useMemo(() => sceneReach(scene), [scene]);
  const marker = reach * MARKER_SIZE;
  const common = { color, depthTest: false, renderOrder: 10 };
  return (
    <group userData={{ inStills: false }}>
      {rig.markers.map((each) => (
        <Following key={each.uuid} target={each} scaled={false}>
          <Line
            points={[
              [0, 0, 0],
              [marker, 0, 0],
            ]}
            lineWidth={1}
            {...common}
          />
          <Line
            points={[
              [0, 0, 0],
              [0, marker, 0],
            ]}
            lineWidth={1}
            {...common}
          />
          <Line
            points={[
              [0, 0, 0],
              [0, 0, marker * 2],
            ]}
            lineWidth={2}
            {...common}
          />
          <Label position={[0, 0, 0]}>{each.name}</Label>
        </Following>
      ))}
      {rig.motions.map((motion) => {
        const rest = rig.rest.get(motion.part);
        if (!rest || !("axis" in motion) || !motion.part.parent) {
          return null;
        }
        return (
          <Following key={motion.part.uuid} target={motion.part.parent} scaled>
            <MotionPath
              motion={motion}
              rest={rest.position}
              size={reach * AXIS_SIZE}
              color={color}
            />
          </Following>
        );
      })}
      {rig.motions.map(
        (motion) =>
          "axis" in motion && (
            <Following
              key={`${motion.part.uuid}-pivot`}
              target={motion.part}
              scaled={false}
            >
              <Label position={[0, 0, 0]}>{motion.part.name}</Label>
            </Following>
          ),
      )}
    </group>
  );
}
