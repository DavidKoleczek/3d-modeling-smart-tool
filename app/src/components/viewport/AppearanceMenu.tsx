import { createContext, useContext } from "react";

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
import { PresetGrid } from "@/components/viewport/PresetGrid";
import { customized, PRESETS, type Appearance } from "@/lib/scene/appearance";
import {
  adjustAppearance,
  appearanceFor,
  useSettings,
} from "@/lib/stores/settings";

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
      <PresetGrid view={view} surfaceOn={settings.surface} onSelect={adjust} />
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
