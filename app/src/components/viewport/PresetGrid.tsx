import { useId } from "react";

import {
  PRESET_NAMES,
  PRESETS,
  type Appearance,
  type Preset,
} from "@/lib/scene/appearance";
import { cn } from "@/lib/utils";

const DESCRIPTION: Record<Preset, string> = {
  Auto: "Clay on bare geometry, original materials elsewhere.",
  Clay: "Inspect the shape without color or painted details.",
  Studio: "Soft reflections and even light on original materials.",
  Dramatic: "Strong side lighting and a bright rim on dark gray.",
  Flat: "View the surface without lighting or reflections.",
  Technical: "See the creases and boundaries of the geometry.",
  Classic: "The original room lighting and fixed overhead light.",
};

const SWATCHES: Record<Preset, string[]> = {
  Auto: ["#f2ede5", "#a29c94", "#575453"],
  Clay: ["#fff9ed", "#d1baa3", "#6c5649"],
  Studio: ["#f1fcff", "#7ab4d8", "#325374"],
  Dramatic: ["#cceeff", "#3e6d9f", "#111c31"],
  Flat: ["#76a9cc", "#76a9cc", "#76a9cc"],
  Technical: ["#edf6ff", "#b4c9da", "#587089"],
  Classic: ["#effaff", "#96bdd7", "#66809c"],
};

function Sample({ name }: { name: Preset }) {
  const id = useId();
  const [light, mid, dark] = SWATCHES[name];
  return (
    <svg width="48" height="36" viewBox="0 0 48 36" aria-hidden>
      <defs>
        <radialGradient
          id={id}
          cx={name === "Dramatic" ? "12%" : "30%"}
          cy="22%"
          r={name === "Dramatic" ? "96%" : "77%"}
        >
          <stop stopColor={light} />
          <stop offset={name === "Dramatic" ? "34%" : "57%"} stopColor={mid} />
          <stop offset="94%" stopColor={dark} />
          <stop offset="100%" stopColor={name === "Dramatic" ? light : mid} />
        </radialGradient>
      </defs>
      {PRESETS[name].shadow && (
        <ellipse
          cx="25"
          cy="32"
          rx="15"
          ry="2"
          fill="currentColor"
          opacity=".12"
        />
      )}
      <circle cx="24" cy="17" r="15" fill={`url(#${id})`} />
      {name === "Studio" && (
        <path
          d="M15 12Q17 7 24 6"
          stroke="white"
          strokeWidth="2.5"
          fill="none"
        />
      )}
      {name === "Technical" && (
        <g fill="none" stroke="#304158" strokeWidth=".85">
          <circle cx="24" cy="17" r="15" />
          <ellipse cx="24" cy="17" rx="15" ry="5" />
          <ellipse cx="24" cy="17" rx="7" ry="15" />
        </g>
      )}
    </svg>
  );
}

/** Grid of appearance preset thumbnails and the selected preset's description. */
export function PresetGrid({
  view,
  surfaceOn,
  onSelect,
}: {
  view: Appearance;
  surfaceOn: boolean;
  onSelect: (preset: Appearance) => void;
}) {
  return (
    <>
      <div className="grid grid-cols-3 gap-1.5">
        {PRESET_NAMES.map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={view.preset === name}
            className={cn(
              "flex items-center justify-center rounded-md border border-line bg-field text-label hover:border-line-control aria-pressed:border-accent-ink aria-pressed:bg-accent-soft aria-pressed:text-accent-ink",
              name === "Classic" ? "col-span-3 h-6 gap-1" : "flex-col py-1",
            )}
            title={DESCRIPTION[name]}
            onClick={() => onSelect(PRESETS[name])}
          >
            {name !== "Classic" && <Sample name={name} />}
            {name}
          </button>
        ))}
      </div>
      <p className="text-caption text-ink-muted">
        {surfaceOn && view.material === "clay"
          ? "Turn off Surface to see clay on models with colors or detail."
          : DESCRIPTION[view.preset]}
      </p>
    </>
  );
}
