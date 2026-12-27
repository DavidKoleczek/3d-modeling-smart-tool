import type { ChangeEvent } from "react";

import { Help, Input, Label } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import type { Budgets, TypedBudgets } from "@/lib/models/budgets";
import { cn } from "@/lib/utils";

/** Collapsible Advanced / Budgets section for NewModelDialog. */
export function BudgetFields({
  open,
  onToggle,
  typed,
  onChange,
  defaults,
  checked,
}: {
  open: boolean;
  onToggle: () => void;
  typed: TypedBudgets;
  onChange: (next: TypedBudgets) => void;
  defaults: Budgets;
  checked: Budgets | string;
}) {
  const bad = typeof checked === "string";
  const show = open || bad;
  const typeBudget =
    (field: keyof TypedBudgets) => (event: ChangeEvent<HTMLInputElement>) =>
      onChange({ ...typed, [field]: event.target.value });

  return (
    <div>
      <button
        type="button"
        aria-expanded={show}
        aria-controls="new-model-advanced"
        onClick={onToggle}
        className="flex h-7 items-center gap-1.5 text-label text-ink"
      >
        <Icon
          name="chevron"
          className={cn(
            "text-ink-muted transition-transform",
            !show && "-rotate-90",
          )}
        />
        Advanced
      </button>
      {show && (
        <fieldset id="new-model-advanced" className="mt-2">
          <legend className="mb-1.5 block text-label">Budgets</legend>
          <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.6fr)] gap-2">
            <div>
              <Label
                htmlFor="new-model-triangles"
                className="text-caption text-ink-muted"
              >
                Triangles
              </Label>
              <Input
                id="new-model-triangles"
                value={typed.triangles}
                onChange={typeBudget("triangles")}
                inputMode="numeric"
                placeholder={String(defaults.max_triangles ?? "none")}
                aria-invalid={bad}
                className="mono-value"
              />
            </div>
            <div>
              <Label
                htmlFor="new-model-draw-calls"
                className="text-caption text-ink-muted"
              >
                Draw calls
              </Label>
              <Input
                id="new-model-draw-calls"
                value={typed.drawCalls}
                onChange={typeBudget("drawCalls")}
                inputMode="numeric"
                placeholder={String(defaults.max_draw_calls ?? "none")}
                aria-invalid={bad}
                className="mono-value"
              />
            </div>
            <div>
              <Label
                htmlFor="new-model-smallest"
                className="text-caption text-ink-muted"
              >
                On screen, pixels at 1080p
              </Label>
              <div className="flex items-center gap-1.5">
                <Input
                  id="new-model-smallest"
                  value={typed.smallest}
                  onChange={typeBudget("smallest")}
                  inputMode="numeric"
                  placeholder={String(defaults.screen_size?.[0] ?? "none")}
                  aria-label="Smallest on screen"
                  aria-invalid={bad}
                  className="mono-value"
                />
                <span className="text-caption text-ink-muted">to</span>
                <Input
                  value={typed.largest}
                  onChange={typeBudget("largest")}
                  inputMode="numeric"
                  placeholder={String(defaults.screen_size?.[1] ?? "none")}
                  aria-label="Largest on screen"
                  aria-invalid={bad}
                  className="mono-value"
                />
              </div>
            </div>
          </div>
          {typeof checked === "string" ? (
            <Help error>{checked}</Help>
          ) : (
            <Help>
              Leave a field empty to keep the value shown. Type none for no
              budget.
            </Help>
          )}
        </fieldset>
      )}
    </div>
  );
}
