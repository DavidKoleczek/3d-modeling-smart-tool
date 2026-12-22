import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";

import { ErrorBoundary } from "@/components/ErrorBoundary";
import { ModelFields } from "@/components/ModelPicker";
import { PinnedPrompts, PromptPicker } from "@/components/PromptPicker";
import { ReferenceLibrary } from "@/components/ReferenceLibrary";
import { ReferenceTray } from "@/components/References";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Help, Input, Label, Textarea } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { createModel, type ModelRequest, type ModelSummary } from "@/lib/api";
import { describe } from "@/lib/errors";
import { effortLabel, useIntelligence } from "@/lib/intelligence";
import { modelNameProblem, shortDirectory, suggestName } from "@/lib/models";
import { folderOf } from "@/lib/paths";
import { refreshLibrary, useLibrary } from "@/lib/library";
import { lastPrompt } from "@/lib/prompts";
import { takesReferences, useReferences } from "@/lib/references";
import type { NewModelStart } from "@/lib/requests";
import { cn, submitsOnEnter } from "@/lib/utils";

/** Asks the dialog to open, on a new model that starts from what it names. */
export type NewModelRequest = NewModelStart & { id: number };

/** The budgets as typed, each empty to keep the value shown. */
type TypedBudgets = {
  triangles: string;
  drawCalls: string;
  smallest: string;
  largest: string;
};

type Budgets = Pick<
  ModelRequest,
  "max_triangles" | "max_draw_calls" | "screen_size"
>;

const NEW_MODEL_BUDGETS: Required<Budgets> = {
  max_triangles: null,
  max_draw_calls: 1,
  screen_size: null,
};
const EMPTY_FIELDS: TypedBudgets = {
  triangles: "",
  drawCalls: "",
  smallest: "",
  largest: "",
};
const WHOLE = /^[1-9]\d*$/;
const NONE = /^none$/i;

/** One budget as typed: a number, null for none, undefined when empty, or false when it is none of those. */
function budgetOf(typed: string): number | null | undefined | false {
  const field = typed.trim();
  if (field === "") {
    return undefined;
  }
  if (NONE.test(field)) {
    return null;
  }
  return WHOLE.test(field) ? Number(field) : false;
}

/** The budgets typed, as a request takes them, or what is wrong with them. Empty ones are left out of the request. */
function checkBudgets(typed: TypedBudgets): Budgets | string {
  const parsed = [
    typed.triangles,
    typed.drawCalls,
    typed.smallest,
    typed.largest,
  ].map(budgetOf);
  if (parsed.some((budget) => budget === false)) {
    return "Budgets are whole numbers of 1 or more, or none.";
  }
  const [triangles, drawCalls, smallest, largest] = parsed as (
    number | null | undefined
  )[];
  let screen: [number, number] | null | undefined;
  if (smallest === null || largest === null) {
    if (typeof smallest === "number" || typeof largest === "number") {
      return "Give both sizes on screen, or none.";
    }
    screen = null;
  } else if (smallest !== undefined && largest !== undefined) {
    if (smallest > largest) {
      return "Give the smallest size on screen first.";
    }
    screen = [smallest, largest];
  } else if (smallest !== largest) {
    return "Give both sizes on screen, or neither.";
  }
  return {
    ...(triangles !== undefined ? { max_triangles: triangles } : {}),
    ...(drawCalls !== undefined ? { max_draw_calls: drawCalls } : {}),
    ...(screen !== undefined ? { screen_size: screen } : {}),
  };
}

/**
 * Starts a new model over the workspace, so a model being built stays in view behind it: what to build, its name, the
 * AI model, and the files, folders, and models to work from. It starts from the last prompt a model was created from
 * here, selected, so typing replaces it. Closing it keeps the draft until the app reloads, and leaves a model it has
 * asked for to start without taking the view to it.
 */
export function NewModelDialog({
  open,
  onOpenChange,
  request,
  models,
  folders,
  directory,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  request: NewModelRequest;
  models: ModelSummary[];
  /** The folders the models are in, by name. */
  folders: string[];
  directory: string | null;
  /** Called once the model asked for starts, while this is still open. */
  onCreated: (name: string) => void;
}) {
  // Null until the person writes or picks one, while the box holds the last prompt.
  const [typedPrompt, setPrompt] = useState<string | null>(null);
  const [typedName, setTypedName] = useState<string | null>(null);
  const [typedBudgets, setTypedBudgets] = useState(EMPTY_FIELDS);
  const [advanced, setAdvanced] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [missing, setMissing] = useState(false);
  const [handled, setHandled] = useState(request.id);
  const references = useReferences(models);
  const intelligence = useIntelligence(null, "shape");
  const described = useRef<HTMLTextAreaElement>(null);
  // Read once a model it asked for starts, which can be seconds after the person closed it and moved on.
  const shown = useRef(open);
  const { library } = useLibrary();
  const prompt = typedPrompt ?? lastPrompt(library, models);

  useEffect(() => {
    shown.current = open;
  }, [open]);

  useEffect(() => {
    if (open && typedPrompt === null) {
      requestAnimationFrame(() => described.current?.select());
    }
  }, [open, typedPrompt]);

  // A request to start from models adds them once, when it arrives.
  if (request.id !== handled) {
    setHandled(request.id);
    for (const model of request.models ?? []) {
      references.addModel(model);
    }
    // A name the person typed keeps the folder they gave it, unless they now ask for a model in another.
    if (typedName !== null && folderOf(typedName) !== (request.folder ?? "")) {
      setTypedName(null);
    }
  }

  const name =
    typedName ??
    (prompt.trim()
      ? suggestName(prompt, request.folder ?? "", models, folders)
      : "");
  const nameProblem =
    name === "" ? null : modelNameProblem(name, models, folders);
  const badName = nameProblem !== null;
  const folder = folderOf(name);
  const newFolder =
    folder !== "" &&
    !folders.some((each) => each.toLowerCase() === folder.toLowerCase());
  // Ignoring case, as the directory does on Windows and macOS.
  const taken = models.find(
    (model) => model.name.toLowerCase() === name.toLowerCase(),
  );
  const budgets = checkBudgets(typedBudgets);
  const badBudgets = typeof budgets === "string";
  // Kept open while a budget is wrong, so what is wrong stays in view.
  const showAdvanced = advanced || badBudgets;
  const defaults = taken?.last_run ?? NEW_MODEL_BUDGETS;
  const typeBudget =
    (field: keyof TypedBudgets) => (event: ChangeEvent<HTMLInputElement>) =>
      setTypedBudgets({ ...typedBudgets, [field]: event.target.value });
  const count = references.items.length;

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (busy) {
      return;
    }
    if (!prompt.trim()) {
      setMissing(true);
      described.current?.focus();
      return;
    }
    if (badName || typeof budgets === "string") {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await createModel({
        prompt: prompt.trim(),
        name,
        ...(taken?.last_run ? {} : NEW_MODEL_BUDGETS),
        ...budgets,
        ...(await references.ready()),
        ...intelligence.choice,
      });
      if (shown.current) {
        onCreated(taken?.name ?? name);
      }
      void refreshLibrary();
      setPrompt(null);
      setTypedName(null);
      setTypedBudgets(EMPTY_FIELDS);
      references.clear();
    } catch (cause) {
      setError(describe(cause));
    } finally {
      setBusy(false);
    }
  };

  const problem = error ?? references.error ?? intelligence.error;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title="New model"
        subtitle={directory ? `In ${shortDirectory(directory)}` : undefined}
        initialFocus={described}
        keepMounted
        resizable="new-model"
        className="sm:max-w-400"
      >
        <ErrorBoundary what="New model" className="p-5">
          <form
            onSubmit={submit}
            {...takesReferences(references)}
            className="flex min-h-0 flex-1 flex-col"
          >
            <div className="grid min-h-0 flex-1 overflow-y-auto sm:basis-240 sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] sm:overflow-hidden">
              <section
                aria-label="Library"
                className="order-last flex min-h-96 flex-col border-line bg-canvas max-sm:border-t sm:order-0 sm:min-h-0 sm:border-r"
              >
                <ReferenceLibrary
                  open={open}
                  references={references}
                  models={models}
                />
              </section>
              <div className="flex flex-col gap-4 p-5 sm:overflow-y-auto">
                <div>
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <label htmlFor="new-model-prompt" className="text-label">
                      Describe it
                    </label>
                    <PromptPicker
                      mode="shape"
                      field={described}
                      written={prompt}
                      models={models}
                      onPick={(value) => {
                        setPrompt(value);
                        setMissing(false);
                      }}
                      trigger={<Button size="sm" className="-my-1" />}
                    >
                      <Icon name="list" className="text-ink-muted" />
                      Prompts
                      <Icon name="chevron" className="text-ink-muted" />
                    </PromptPicker>
                  </div>
                  <Textarea
                    ref={described}
                    id="new-model-prompt"
                    value={prompt}
                    onChange={(event) => {
                      setPrompt(event.target.value);
                      setMissing(false);
                    }}
                    onKeyDown={(event) =>
                      submitsOnEnter(() => void submit())(event)
                    }
                    rows={5}
                    placeholder="A low poly brown bear, standing on all fours"
                    aria-invalid={missing}
                    className="min-h-27 resize-y"
                  />
                  {missing && (
                    <Help error>Describe the model you want built.</Help>
                  )}
                  <PinnedPrompts
                    mode="shape"
                    field={described}
                    written={prompt}
                    onPick={(value) => {
                      setPrompt(value);
                      setMissing(false);
                    }}
                  />
                </div>
                <div>
                  <div className="mb-1.5 flex h-5 items-center gap-2">
                    <span className="text-label">References</span>
                    {count > 0 && (
                      <>
                        <span className="mono-annotation text-ink-muted">
                          {count}
                        </span>
                        <Button
                          size="sm"
                          onClick={() => references.clear()}
                          className="-my-1 ml-auto text-ink-muted"
                        >
                          Clear
                        </Button>
                      </>
                    )}
                  </div>
                  <ReferenceTray references={references} models={models} />
                </div>
                <div>
                  <Label htmlFor="new-model-name">Name</Label>
                  <Input
                    id="new-model-name"
                    value={name}
                    onChange={(event) => setTypedName(event.target.value)}
                    placeholder="bear"
                    aria-invalid={badName}
                    className="mono-value"
                  />
                  {badName ? (
                    <Help error>{nameProblem}</Help>
                  ) : taken ? (
                    <Help>
                      {taken.name} already exists, so this changes it, in a
                      fresh agent session.
                    </Help>
                  ) : newFolder ? (
                    <Help>It goes in a new folder, {folder}.</Help>
                  ) : (
                    <Help>
                      Put a folder before it to file it there, like props/bear.
                    </Help>
                  )}
                </div>
                <div>
                  <span className="mb-1.5 block text-label">AI model</span>
                  <ModelFields intelligence={intelligence} />
                </div>
                <div>
                  <button
                    type="button"
                    aria-expanded={showAdvanced}
                    aria-controls="new-model-advanced"
                    onClick={() => setAdvanced(!showAdvanced)}
                    className="flex h-7 items-center gap-1.5 text-label text-ink"
                  >
                    <Icon
                      name="chevron"
                      className={cn(
                        "text-ink-muted transition-transform",
                        !showAdvanced && "-rotate-90",
                      )}
                    />
                    Advanced
                  </button>
                  {showAdvanced && (
                    <fieldset id="new-model-advanced" className="mt-2">
                      <legend className="mb-1.5 block text-label">
                        Budgets
                      </legend>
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
                            value={typedBudgets.triangles}
                            onChange={typeBudget("triangles")}
                            inputMode="numeric"
                            placeholder={String(
                              defaults.max_triangles ?? "none",
                            )}
                            aria-invalid={badBudgets}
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
                            value={typedBudgets.drawCalls}
                            onChange={typeBudget("drawCalls")}
                            inputMode="numeric"
                            placeholder={String(
                              defaults.max_draw_calls ?? "none",
                            )}
                            aria-invalid={badBudgets}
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
                              value={typedBudgets.smallest}
                              onChange={typeBudget("smallest")}
                              inputMode="numeric"
                              placeholder={String(
                                defaults.screen_size?.[0] ?? "none",
                              )}
                              aria-label="Smallest on screen"
                              aria-invalid={badBudgets}
                              className="mono-value"
                            />
                            <span className="text-caption text-ink-muted">
                              to
                            </span>
                            <Input
                              value={typedBudgets.largest}
                              onChange={typeBudget("largest")}
                              inputMode="numeric"
                              placeholder={String(
                                defaults.screen_size?.[1] ?? "none",
                              )}
                              aria-label="Largest on screen"
                              aria-invalid={badBudgets}
                              className="mono-value"
                            />
                          </div>
                        </div>
                      </div>
                      {typeof budgets === "string" ? (
                        <Help error>{budgets}</Help>
                      ) : (
                        <Help>
                          Leave a field empty to keep the value shown. Type none
                          for no budget.
                        </Help>
                      )}
                    </fieldset>
                  )}
                </div>
                {problem && <Help error>{problem}</Help>}
              </div>
            </div>
            <DialogFooter>
              <span className="mono-annotation text-ink-muted max-sm:hidden">
                {count} {count === 1 ? "reference" : "references"}
                {intelligence.choice &&
                  ` · ${intelligence.label(intelligence.choice.model)} · ${effortLabel(intelligence.choice.reasoning_effort).toLowerCase()}`}
              </span>
              <span className="flex-1" />
              <Button
                variant="secondary"
                size="lg"
                onClick={() => onOpenChange(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="primary"
                size="lg"
                disabled={busy || badName || badBudgets}
              >
                {busy && <LoadingMark />}
                {busy
                  ? references.uploading
                    ? "Uploading..."
                    : "Starting..."
                  : taken
                    ? `Change ${taken.name}`
                    : "Create model"}
              </Button>
            </DialogFooter>
          </form>
        </ErrorBoundary>
      </DialogContent>
    </Dialog>
  );
}
