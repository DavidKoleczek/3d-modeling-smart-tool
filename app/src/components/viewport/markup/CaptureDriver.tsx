import { useThree } from "@react-three/fiber";
import { useEffect, type RefObject } from "react";
import type { Object3D } from "three";

import type { Still } from "@/lib/markup";
import type { backdrop } from "@/lib/scene/appearance";
import { useDraw } from "@/lib/scene/render";
import type { Pose } from "@/lib/scene/rig";

export type CaptureApi = { capture: () => Still | null };

/**
 * Inside the canvas: gives `capture`, which renders the view once more and keeps it as a still, leaving out what has
 * `userData.inStills` false, like the dimension lines.
 */
export function CaptureDriver({
  apiRef,
  model,
  pose,
  background,
  occlusion,
  radius,
}: {
  apiRef: RefObject<CaptureApi | null>;
  model: Object3D;
  pose: Pose;
  background: ReturnType<typeof backdrop>;
  occlusion: number;
  radius: number;
}) {
  const gl = useThree((state) => state.gl);
  const scene = useThree((state) => state.scene);
  const draw = useDraw(model, pose, occlusion, radius);

  useEffect(() => {
    apiRef.current = {
      capture: () => {
        const source = gl.domElement;
        const still = document.createElement("canvas");
        still.width = source.width;
        still.height = source.height;
        const context = still.getContext("2d");
        if (!context) {
          return null;
        }
        // The scene renders onto a transparent canvas, which the agent would otherwise see as black or checkered.
        const gradient = context.createLinearGradient(0, 0, 0, still.height);
        gradient.addColorStop(0, background.top);
        gradient.addColorStop(1, background.bottom);
        context.fillStyle = gradient;
        context.fillRect(0, 0, still.width, still.height);
        const hidden: Object3D[] = [];
        scene.traverse((object) => {
          if (object.visible && object.userData.inStills === false) {
            object.visible = false;
            hidden.push(object);
          }
        });
        // Rendered again here, since the canvas keeps no frame once it is on screen.
        draw();
        context.drawImage(source, 0, 0);
        for (const object of hidden) {
          object.visible = true;
        }
        return {
          url: still.toDataURL("image/png"),
          width: still.width,
          height: still.height,
          scale: gl.getPixelRatio(),
        };
      },
    };
  }, [apiRef, gl, scene, draw, background]);

  return null;
}
