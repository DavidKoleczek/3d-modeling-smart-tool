import type { Object3D, Vector3 } from "three";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { counted } from "@/lib/format";
import {
  swapKey,
  unitOf,
  type Motion,
  type Pose,
  type Rig,
} from "@/lib/scene/rig";

// The steps a slider moves a motion through across its range.
const SLIDER_STEPS = 200;
// A swap group's pick that shows every part of it, as the model was built.
const AS_BUILT = "as-built";

function formatted(value: number, motion: Motion): string {
  return motion.kind === "slide"
    ? `${Number(value.toFixed(3))} ${unitOf(motion)}`
    : `${Math.round(value)} ${unitOf(motion)}`;
}

/** A slide, hinge, or spin, with a slider across its range. */
function RangeRow({
  motion,
  pose,
  onPose,
}: {
  motion: Extract<Motion, { axis: Vector3 }>;
  pose: Pose;
  onPose: (pose: Pose) => void;
}) {
  const [low, high] = motion.range;
  const set = pose[motion.part.uuid];
  // At rest is 0 along a motion, which a range may leave out.
  const value =
    typeof set === "number" ? set : Math.min(Math.max(0, low), high);
  return (
    <li className="flex flex-col gap-1 border-t border-line px-2.5 py-2 first:border-t-0">
      <div className="flex min-w-0 items-baseline gap-2">
        <span className="truncate mono-value">{motion.part.name}</span>
        <span className="mono-annotation text-ink-muted">{motion.kind}</span>
        <span className="ml-auto shrink-0 mono-annotation text-ink-muted">
          {typeof set === "number" ? formatted(set, motion) : "at rest"}
        </span>
      </div>
      <input
        type="range"
        min={low}
        max={high}
        step={(high - low) / SLIDER_STEPS || 1}
        value={value}
        onChange={(event) =>
          onPose({ ...pose, [motion.part.uuid]: Number(event.target.value) })
        }
        aria-label={`${motion.part.name}, ${motion.kind} from ${formatted(low, motion)} to ${formatted(high, motion)}`}
        className="w-full accent-(--accent)"
      />
    </li>
  );
}

/**
 * Beside the 3D view: a slider for each slide, hinge, and spin over its range, a switch for each part that can be
 * hidden, and a pick of the part each swap group shows, which pose the model in view. At rest puts it back.
 */
export function RigPanel({
  rig,
  pose,
  onPose,
}: {
  rig: Rig;
  pose: Pose;
  onPose: (pose: Pose) => void;
}) {
  const groups = new Map<string, Object3D[]>();
  for (const motion of rig.motions) {
    if (motion.kind === "swap") {
      groups.set(motion.group, [
        ...(groups.get(motion.group) ?? []),
        motion.part,
      ]);
    }
  }
  const empty = rig.motions.length === 0 && rig.markers.length === 0;
  return (
    <aside
      aria-label="Rig"
      className="flex min-h-0 flex-col overflow-hidden rounded-md border border-line bg-panel"
    >
      <header className="shrink-0 border-b border-line px-2.5 py-1.5">
        <div className="flex h-6 items-center gap-1.5 text-label">
          <Icon name="rig" />
          Rig
          <span className="flex-1" />
          {Object.keys(pose).length > 0 && (
            <Button size="sm" onClick={() => onPose({})}>
              At rest
            </Button>
          )}
        </div>
        <p className="mono-annotation text-ink-muted">
          {counted(rig.motions.length, "motion", "motions")} ·{" "}
          {counted(rig.markers.length, "marker", "markers")}
        </p>
      </header>
      <div className="min-h-0 overflow-y-auto">
        <ol>
          {rig.motions.map((motion) =>
            "axis" in motion ? (
              <RangeRow
                key={motion.part.uuid}
                motion={motion}
                pose={pose}
                onPose={onPose}
              />
            ) : (
              motion.kind === "hide" && (
                <li
                  key={motion.part.uuid}
                  className="flex min-w-0 items-center gap-2 border-t border-line px-2.5 py-2 first:border-t-0"
                >
                  <span className="truncate mono-value">
                    {motion.part.name}
                  </span>
                  <span className="flex-1" />
                  <Switch
                    checked={pose[motion.part.uuid] !== true}
                    onChange={(shown) =>
                      onPose({ ...pose, [motion.part.uuid]: !shown })
                    }
                  >
                    Shown
                  </Switch>
                </li>
              )
            ),
          )}
          {[...groups].map(([group, parts]) => {
            const shown = pose[swapKey(group)];
            return (
              <li
                key={group}
                className="flex flex-col gap-1 border-t border-line px-2.5 py-2 first:border-t-0"
              >
                <span className="mono-annotation text-ink-muted">
                  Swap group {group}
                </span>
                <Select
                  label={`Part swap group ${group} shows`}
                  value={typeof shown === "string" ? shown : AS_BUILT}
                  onChange={(picked) => {
                    const next = { ...pose, [swapKey(group)]: picked };
                    if (picked === AS_BUILT) {
                      delete next[swapKey(group)];
                    }
                    onPose(next);
                  }}
                  items={[
                    { value: AS_BUILT, label: "All, as built" },
                    ...parts.map((part) => ({
                      value: part.uuid,
                      label: part.name,
                    })),
                  ]}
                />
              </li>
            );
          })}
        </ol>
        {empty && (
          <p className="px-2.5 py-2 text-ink-muted">
            Nothing declares a motion, and there are no markers. Rig the model
            to give its moving parts their motions.
          </p>
        )}
        {rig.malformed.length > 0 && (
          <p className="border-t border-line px-2.5 py-2 text-caption text-ink-muted">
            {rig.malformed.map((part) => part.name).join(", ")}{" "}
            {rig.malformed.length === 1 ? "declares" : "declare"} a motion that
            isn't well formed. Checks says why.
          </p>
        )}
      </div>
    </aside>
  );
}
