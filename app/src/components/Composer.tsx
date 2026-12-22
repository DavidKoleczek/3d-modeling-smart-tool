import {
  useEffect,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
} from "react";

import { ModelMenu } from "@/components/ModelPicker";
import { NextStage } from "@/components/NextStage";
import { PromptPicker } from "@/components/PromptPicker";
import { ReferenceLibrary } from "@/components/ReferenceLibrary";
import { ReferenceChips } from "@/components/References";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { CropMarks } from "@/components/ui/empty-state";
import { Help } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Segmented } from "@/components/ui/segmented";
import { Switch } from "@/components/ui/switch";
import { openAppFolder, type ModelMode, type ModelSummary } from "@/lib/api";
import { describe } from "@/lib/errors";
import type { Intelligence } from "@/lib/intelligence";
import { refreshLibrary, useLibrary } from "@/lib/library";
import { shortDirectory } from "@/lib/models";
import { baseName } from "@/lib/paths";
import { defaultPrompt } from "@/lib/prompts";
import { takesReferences, useReferences } from "@/lib/references";
import {
  ask,
  MODE_LABELS,
  NEXT_MODES,
  resumesIn,
  sessionOf,
  stageModelFiles,
  type Handoff,
  type NextRequest,
} from "@/lib/requests";
import { submitsOnEnter } from "@/lib/utils";

const DOLLARS = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

const TOKENS = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});

function dollars(amount: number): string {
  return amount > 0 && amount < 0.01 ? "<$0.01" : DOLLARS.format(amount);
}

function carriesFiles(event: DragEvent) {
  return event.dataTransfer.types.includes("Files");
}

/**
 * Where the person talks to a model's agent. While a run works, what they write steers it; otherwise it starts a new
 * run on the model in the mode picked, Shape, Rig, Color, or Detail, continuing its last session unless they switch
 * that off. A rig, coloring, or detailing can be sent with nothing written, for the agent to work it out. The AI model
 * they pick runs that next run, so a pick made while one works waits for it. A switch of mode or of Continue session to
 * a fresh session puts in the references the last fresh session started with, since the new one has not seen them, and
 * a switch back to continuing takes them out again. A switch to a mode other than Shape puts in its default prompt too,
 * in place of an empty field or another default, which follows the references until the person edits it. Once a run is
 * done, the next stage is offered above the field, to start at once or to switch to.
 */
export function Composer({
  model,
  models,
  next,
  handoff,
  onTaken,
  startedWith,
  cost,
  tokens,
}: {
  model: ModelSummary;
  models: ModelSummary[];
  next: NextRequest;
  /** What to put in the message from elsewhere in the app, such as marked views, once it is for this model. */
  handoff: Handoff | null;
  onTaken: (id: number) => void;
  /** The references the model's last fresh session started with, as paths in its folder. */
  startedWith: string[];
  /** What the agents' sessions on the model have cost, in US dollars, once any reported it. */
  cost: number | null;
  /** What the sessions of agent providers that report no cost have used in tokens, once any reported it. */
  tokens: number | null;
}) {
  const [draft, setDraft] = useState("");
  // Whether the field holds the mode's default prompt as a switch of mode put it in, rather than `draft`.
  const [canned, setCanned] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [picking, setPicking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const references = useReferences(models);
  const { addFiles } = references;
  const { library } = useLibrary();
  const field = useRef<HTMLTextAreaElement>(null);
  // The handoff last put in, which StrictMode's second run of the effect would otherwise put in twice.
  const taken = useRef(0);
  // The references put in for a fresh session, by key, to take out again if the request turns back to continuing.
  const refilled = useRef(new Set<string>());

  useEffect(() => {
    if (
      !handoff ||
      handoff.model !== model.id ||
      handoff.id === taken.current
    ) {
      return;
    }
    taken.current = handoff.id;
    // A default put in holds no draft, so marked views take its place.
    setDraft((current) =>
      [current.trim(), handoff.text].filter(Boolean).join("\n\n"),
    );
    setCanned(false);
    addFiles(handoff.files);
    field.current?.focus();
    onTaken(handoff.id);
  }, [handoff, model.id, addFiles, onTaken]);
  const running = model.status === "running";
  const called = baseName(model.name);
  const { intelligence } = next;
  const session = sessionOf(model, next);
  // Every mode but shaping has a built model to work out what to do with.
  const unasked = next.mode !== "shape" && !running;
  const preset = unasked
    ? defaultPrompt(
        library,
        next.mode,
        references.items.length > 0 || model.references.length > 0,
      )
    : null;
  const written = canned && preset !== null ? preset : draft;
  const sendable = Boolean(written.trim()) || unasked;
  // Offered only until the person moves on to another mode themselves.
  const offered =
    model.status === "done" && model.built && model.last_run?.mode === next.mode
      ? NEXT_MODES[next.mode]
      : [];

  const write = (text: string) => {
    setDraft(text);
    setCanned(false);
  };

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!sendable || busy) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await ask(model, next, written.trim(), await references.ready());
      void refreshLibrary();
      references.clear();
      refilled.current.clear();
      write("");
    } catch (cause) {
      setError(describe(cause));
    } finally {
      setBusy(false);
    }
  };

  const refill = (continuing: boolean) => {
    const held = [...refilled.current].filter((key) =>
      references.items.some((item) => item.key === key),
    );
    if (continuing) {
      for (const key of held) {
        references.remove(key);
      }
      refilled.current.clear();
      return;
    }
    if (held.length > 0 || startedWith.length === 0) {
      return;
    }
    stageModelFiles(model, startedWith).then(
      (staged) => {
        for (const key of references.addStaged(staged)) {
          refilled.current.add(key);
        }
      },
      (cause: unknown) => setError(describe(cause)),
    );
  };

  const pickMode = (picked: ModelMode) => {
    next.onMode(picked);
    // A switch of mode starts Continue session over.
    const resume = resumesIn(model, picked);
    refill(sessionOf(model, { ...next, mode: picked, resume }).continuing);
    // What the person wrote, or marked views put in, stays.
    if (canned || !draft.trim()) {
      setDraft("");
      setCanned(true);
    }
  };

  const nextPrompt = (mode: ModelMode) =>
    defaultPrompt(library, mode, model.references.length > 0);

  const startNext = async (mode: ModelMode, intelligence: Intelligence) => {
    if (busy) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const setup = { intelligence, mode, resume: resumesIn(model, mode) };
      // A fresh session gets the references the last one started with, as a switch of mode puts in.
      const staged =
        sessionOf(model, setup).continuing || startedWith.length === 0
          ? []
          : await stageModelFiles(model, startedWith);
      await ask(model, setup, nextPrompt(mode) ?? "", {
        uploads: staged.map((file) => file.upload),
      });
      next.onMode(mode);
      void refreshLibrary();
    } catch (cause) {
      setError(describe(cause));
    } finally {
      setBusy(false);
    }
  };

  const editNext = (mode: ModelMode) => {
    pickMode(mode);
    field.current?.focus();
  };

  const pickResume = (resume: boolean) => {
    next.onResume(resume);
    refill(sessionOf(model, { ...next, resume }).continuing);
  };

  const openFolder = () => {
    setError(null);
    openAppFolder("model", model.name).catch((cause: unknown) =>
      setError(describe(cause)),
    );
  };

  const files = takesReferences(references);
  const problem = error ?? references.error ?? intelligence.error;
  return (
    <form
      onSubmit={submit}
      {...(running
        ? {}
        : {
            ...files,
            onDragEnter: (event: DragEvent) => setDragging(carriesFiles(event)),
            onDragLeave: (event: DragEvent) => {
              if (!event.currentTarget.contains(event.relatedTarget as Node)) {
                setDragging(false);
              }
            },
            onDrop: (event: DragEvent) => {
              setDragging(false);
              files.onDrop(event);
            },
          })}
      className="relative shrink-0 border-t border-line bg-panel px-3 pt-2 pb-2.5"
    >
      {offered.length > 0 && (
        <NextStage
          model={model}
          offered={offered}
          busy={busy}
          promptOf={nextPrompt}
          onStart={(mode, intelligence) => void startNext(mode, intelligence)}
          onEdit={editNext}
        />
      )}
      <div className="rounded-md border border-line-control bg-field py-1.5 pr-1.5 pl-2.5 transition-colors focus-within:border-ink focus-within:bg-panel">
        <div className="mb-1.5 empty:hidden">
          <ReferenceChips references={references} />
        </div>
        <textarea
          ref={field}
          value={written}
          onChange={(event) => write(event.target.value)}
          onKeyDown={(event) => submitsOnEnter(() => void submit())(event)}
          rows={2}
          placeholder={
            running
              ? "Steer the agent, like make the legs longer"
              : unasked && next.mode === "rig"
                ? `Describe what moves on ${called} and how, or send to let the agent work it out`
                : unasked && next.mode === "color"
                  ? `Describe the colors ${called} should take, or send to let the agent work them out`
                  : unasked
                    ? `Describe the detail to paint on ${called}, or send to let the agent work it out`
                    : model.status === null
                      ? `Describe what ${called} should be`
                      : `Describe a change to ${called}`
          }
          aria-label={running ? "Message to the agent" : "What to change"}
          className="block field-sizing-content max-h-40 min-h-10 w-full resize-none bg-transparent text-ink outline-none placeholder:text-ink-muted focus-visible:outline-none"
        />
        <div className="mt-1.5 flex flex-wrap items-center justify-end gap-1">
          {!running && (
            <div className="mr-auto flex min-w-0 flex-wrap items-center gap-1">
              <Button
                size="sm"
                icon
                aria-label="References"
                title="Pick references to work from: pinned, models here, and folders; you can also drop or paste them"
                onClick={() => setPicking(true)}
              >
                <Icon name="attach" />
              </Button>
              <Dialog open={picking} onOpenChange={setPicking}>
                <DialogContent
                  title="References"
                  subtitle={`For ${called}`}
                  resizable="references"
                  className="sm:max-w-240"
                >
                  <div className="flex min-h-0 flex-1 sm:basis-200">
                    <ReferenceLibrary
                      open={picking}
                      references={references}
                      models={models}
                      exclude={model.name}
                    />
                  </div>
                </DialogContent>
              </Dialog>
              <PromptPicker
                mode={next.mode}
                field={field}
                written={written}
                models={models}
                onPick={write}
                trigger={
                  <Button
                    size="sm"
                    icon
                    aria-label="Prompts"
                    title={`Start from a pinned or recent ${MODE_LABELS[next.mode]} prompt`}
                  />
                }
              >
                <Icon name="list" />
              </PromptPicker>
              <span aria-hidden className="mx-1 h-4 w-px bg-line" />
              <Segmented
                label="Mode"
                size="sm"
                value={next.mode}
                onChange={pickMode}
                options={[
                  { value: "shape", label: MODE_LABELS.shape },
                  {
                    value: "rig",
                    label: MODE_LABELS.rig,
                    disabled: model.built
                      ? undefined
                      : `${called} can be rigged once it's built`,
                  },
                  {
                    value: "color",
                    label: MODE_LABELS.color,
                    disabled: model.built
                      ? undefined
                      : `${called} can be colored once it's built`,
                  },
                  {
                    value: "detail",
                    label: MODE_LABELS.detail,
                    disabled: model.built
                      ? undefined
                      : `${called} can be detailed once it's built`,
                  },
                ]}
              />
              <Switch
                checked={session.continuing}
                onChange={pickResume}
                disabled={!session.continuable}
                title={session.hint}
              >
                Continue session
              </Switch>
            </div>
          )}
          <div className="flex min-w-0 items-center gap-1">
            <ModelMenu
              intelligence={intelligence}
              hint={
                running
                  ? "Runs the next request; the run working now keeps its own"
                  : "Runs this request"
              }
            />
            <Button
              type="submit"
              variant="primary"
              size="sm"
              icon={!running}
              disabled={busy || !sendable}
              aria-label={running ? "Steer" : "Send"}
            >
              {busy ? <LoadingMark /> : <Icon name="send" />}
              {running && "Steer"}
            </Button>
          </div>
        </div>
      </div>
      <div className="mt-1.5 flex min-w-0 items-center">
        <button
          type="button"
          onClick={openFolder}
          title={`Open ${model.directory}, where the agent works on ${model.name}`}
          className="-ml-1 flex h-5 min-w-0 items-center gap-1.5 rounded-sm px-1 mono-annotation text-ink-muted hover:bg-hover hover:text-ink"
        >
          <Icon name="folder" className="shrink-0" />
          <span className="truncate">{shortDirectory(model.directory)}</span>
          <Icon name="link-out" className="shrink-0" />
        </button>
        {(cost !== null || tokens !== null) && (
          <span
            title={`What the agents' sessions on ${model.name} have used in all, as reported at the end of each turn${running ? ". The turn under way counts once it ends." : "."}`}
            className="ml-auto shrink-0 pl-3 mono-annotation text-ink-muted"
          >
            {[
              cost !== null && dollars(cost),
              tokens !== null && `${TOKENS.format(tokens)} tokens`,
            ]
              .filter(Boolean)
              .join(" + ")}
            {running && " so far"}
          </span>
        )}
      </div>
      {problem && <Help error>{problem}</Help>}
      {dragging && (
        <div className="pointer-events-none absolute inset-1 grid place-items-center rounded-md bg-canvas/95 text-label text-ink">
          <CropMarks />
          Drop images, models, or folders to work from
        </div>
      )}
    </form>
  );
}
