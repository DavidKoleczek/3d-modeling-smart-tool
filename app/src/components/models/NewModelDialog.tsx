import { useEffect, useRef, useState, type FormEvent } from "react";

import { ModelFields } from "@/components/activity/ModelPicker";
import {
  PinnedPrompts,
  PromptPicker,
} from "@/components/activity/PromptPicker";
import { BudgetFields } from "@/components/models/BudgetFields";
import { ReferenceLibrary } from "@/components/references/ReferenceLibrary";
import { ReferenceTray } from "@/components/references/References";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { ErrorBoundary } from "@/components/ui/error-boundary";
import { Help, Input, Label, Textarea } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { createModel, type ModelSummary } from "@/lib/api";
import { describe } from "@/lib/errors";
import {
  checkBudgets,
  EMPTY_BUDGET_FIELDS,
  NEW_MODEL_BUDGETS,
} from "@/lib/models/budgets";
import { modelNameProblem, suggestName } from "@/lib/models/naming";
import type { NewModelStart } from "@/lib/models/requests";
import { folderOf, shortDirectory } from "@/lib/paths";
import { lastPrompt } from "@/lib/references/prompts";
import { takesReferences, useReferences } from "@/lib/references/references";
import { effortLabel, useIntelligence } from "@/lib/stores/intelligence";
import { refreshLibrary, useLibrary } from "@/lib/stores/library";
import { submitsOnEnter } from "@/lib/utils";

/** Asks the dialog to open, on a new model that starts from what it names. */
export type NewModelRequest = NewModelStart & { id: number };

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
  const [typedBudgets, setTypedBudgets] = useState(EMPTY_BUDGET_FIELDS);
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
  const defaults = taken?.last_run ?? NEW_MODEL_BUDGETS;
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
      setTypedBudgets(EMPTY_BUDGET_FIELDS);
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
                <BudgetFields
                  open={advanced}
                  onToggle={() => setAdvanced(!advanced)}
                  typed={typedBudgets}
                  onChange={setTypedBudgets}
                  defaults={defaults}
                  checked={budgets}
                />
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
