import { createContext, useContext, useId } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Tooltip } from "@/components/ui/tooltip";
import {
  customized,
  PRESET_NAMES,
  PRESETS,
  type Appearance,
  type Preset,
} from "@/lib/appearance";
import { adjustAppearance, appearanceFor, useSettings } from "@/lib/settings";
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

type Numeric = {
  [K in keyof Appearance]: Appearance[K] extends number ? K : never;
}[keyof Appearance];

const Editing = createContext<{
  view: Appearance;
  adjust: (change: Partial<Appearance>) => void;
} | null>(null);

function Slider({
  field,
  label,
  min = 0,
  max = 100,
  unit = "%",
}: {
  field: Numeric;
  label: string;
  min?: number;
  max?: number;
  unit?: string;
}) {
  const { view, adjust } = useContext(Editing)!;
  const value = view[field];
  return (
    <label className="flex h-6 items-center gap-2 text-label">
      <span className="w-23 shrink-0">{label}</span>
      <input
        aria-label={label}
        type="range"
        min={min}
        max={max}
        value={value}
        onChange={(event) => adjust({ [field]: event.target.valueAsNumber })}
        className="min-w-0 flex-1 accent-(--accent)"
      />
      <span className="w-10 text-right mono-annotation text-ink-muted">
        {value}
        {unit}
      </span>
    </label>
  );
}

function ColorField({
  field,
  label,
}: {
  field: "color" | "clay";
  label: string;
}) {
  const { view, adjust } = useContext(Editing)!;
  const value = view[field];
  return (
    <label className="flex items-center gap-2 text-label">
      {label}
      <span className="ml-auto mono-annotation text-ink-muted">
        {value.toUpperCase()}
      </span>
      <input
        type="color"
        aria-label={label}
        value={value}
        className="h-6 w-9"
        onChange={(event) => adjust({ [field]: event.target.value })}
      />
    </label>
  );
}

function Controls() {
  const { settings } = useSettings();
  const { view, adjust } = useContext(Editing)!;
  const preset = PRESETS[view.preset];
  const changed = customized(view);
  const lit = view.preset !== "Flat";
  return (
    <>
      <div className="flex items-center gap-2">
        <h2>Appearance</h2>
        {changed && (
          <span className="mono-annotation text-ink-muted">Custom</span>
        )}
        <Button
          size="sm"
          className="ml-auto"
          disabled={!changed}
          onClick={() => adjust(preset)}
        >
          Reset
        </Button>
      </div>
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
            onClick={() => adjust(PRESETS[name])}
          >
            {name !== "Classic" && <Sample name={name} />}
            {name}
          </button>
        ))}
      </div>
      <p className="text-caption text-ink-muted">
        {settings.surface && view.material === "clay"
          ? "Turn off Surface to see clay on models with colors or detail."
          : DESCRIPTION[view.preset]}
      </p>
      {lit && (
        <>
          <div>
            <Slider
              field="rotation"
              label="Rotation"
              min={-180}
              max={180}
              unit="°"
            />
            <Slider field="brightness" label="Brightness" max={200} />
            <Slider field="contrast" label="Contrast" />
          </div>
          <details className="border-t border-line pt-2">
            <summary className="cursor-pointer text-label">
              Advanced lighting
            </summary>
            <div className="mt-2 flex flex-col gap-1">
              <Switch
                checked={view.follow}
                onChange={(follow) => adjust({ follow })}
              >
                Follow camera
              </Switch>
              <Slider
                field="elevation"
                label="Elevation"
                min={-90}
                max={90}
                unit="°"
              />
              <Slider field="key" label="Key" max={200} />
              <Slider field="fill" label="Fill" max={200} />
              <Slider field="rim" label="Rim" max={200} />
              <Slider field="environment" label="Environment" max={200} />
              <Slider field="occlusion" label="Occlusion" />
              {view.occlusion > 0 && (
                <Slider field="radius" label="AO radius" min={1} max={20} />
              )}
            </div>
          </details>
        </>
      )}
      <details className="border-t border-line pt-2">
        <summary className="cursor-pointer text-label">Material</summary>
        <div className="mt-2 flex flex-col gap-1">
          <Segmented
            full
            size="sm"
            label="Material"
            value={view.material}
            onChange={(material) => adjust({ material })}
            options={[
              { value: "auto", label: "Auto" },
              { value: "original", label: "Original" },
              { value: "clay", label: "Clay" },
            ]}
          />
          {view.material !== "original" && (
            <>
              <ColorField field="clay" label="Clay color" />
              {lit && <Slider field="roughness" label="Roughness" />}
            </>
          )}
          <Slider field="edges" label="Feature edges" />
        </div>
      </details>
      <details className="border-t border-line pt-2">
        <summary className="cursor-pointer text-label">Background</summary>
        <div className="mt-2 flex flex-col gap-2">
          <Select
            label="Background"
            value={view.background}
            onChange={(background) => adjust({ background })}
            items={[
              { value: "theme", label: "Follow theme" },
              { value: "light", label: "Light" },
              { value: "gray", label: "Neutral gray" },
              { value: "dark", label: "Dark" },
              { value: "custom", label: "Custom" },
            ]}
          />
          {view.background === "custom" && (
            <ColorField field="color" label="Background color" />
          )}
          <Switch
            checked={view.gradient}
            onChange={(gradient) => adjust({ gradient })}
          >
            Gradient
          </Switch>
          <Switch
            checked={view.shadow}
            onChange={(shadow) => adjust({ shadow })}
          >
            Floor shadow
          </Switch>
          {view.shadow && (
            <>
              <Slider field="strength" label="Strength" />
              <Slider field="softness" label="Softness" />
            </>
          )}
          <Slider field="grid" label="Grid opacity" min={1} />
        </div>
      </details>
    </>
  );
}

export function AppearanceMenu({
  modelId,
  compact,
  locked,
}: {
  modelId: string;
  compact: boolean;
  locked: boolean;
}) {
  const { settings } = useSettings();
  const view = appearanceFor(settings, modelId);
  const adjust = (change: Partial<Appearance>) =>
    adjustAppearance(modelId, change);
  return (
    <Popover
      key={locked ? "still" : "live"}
      onOpenChange={(_, details) => {
        // Orbiting can both press outside the menu and move focus to the canvas.
        if (
          details.reason === "outside-press" ||
          details.reason === "focus-out"
        ) {
          details.cancel();
        }
      }}
    >
      <Tooltip content="Appearance">
        <PopoverTrigger
          disabled={locked}
          render={
            <Button size={compact ? "sm" : "md"} icon aria-label="Appearance" />
          }
        >
          <Icon name="sun" size={compact ? 16 : 20} />
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent
        label="Appearance"
        align="end"
        className="flex max-h-(--available-height) w-72 max-w-[calc(100vw-1rem)] flex-col gap-2 overflow-y-auto overscroll-contain p-3"
      >
        <Editing value={{ view, adjust }}>
          <Controls />
        </Editing>
      </PopoverContent>
    </Popover>
  );
}
