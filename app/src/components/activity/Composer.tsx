import { useRef, useState, type DragEvent } from "react";

import { ModelMenu } from "@/components/activity/ModelPicker";
import { NextStage } from "@/components/activity/NextStage";
import { PromptPicker } from "@/components/activity/PromptPicker";
import { useComposerSession } from "@/components/activity/useComposerSession";
import { ReferenceLibrary } from "@/components/references/ReferenceLibrary";
import { ReferenceChips } from "@/components/references/References";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Divider } from "@/components/ui/divider";
import { CropMarks } from "@/components/ui/empty-state";
import { Help } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Segmented } from "@/components/ui/segmented";
import { Switch } from "@/components/ui/switch";
import type { ModelSummary } from "@/lib/api";
import { dollars, formatTokens } from "@/lib/format";
import {
  MODE_LABELS,
  type Handoff,
  type NextRequest,
} from "@/lib/models/requests";
import { baseName, shortDirectory } from "@/lib/paths";
import { takesReferences } from "@/lib/references/references";
import { submitsOnEnter } from "@/lib/utils";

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
  const [dragging, setDragging] = useState(false);
  const [picking, setPicking] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const composer = useComposerSession({
    model,
    models,
    next,
    handoff,
    onTaken,
    startedWith,
    field,
  });
  const called = baseName(model.name);
  const files = takesReferences(composer.references);

  return (
    <form
      onSubmit={composer.submit}
      {...(composer.running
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
      {composer.offered.length > 0 && (
        <NextStage
          model={model}
          offered={composer.offered}
          busy={composer.busy}
          promptOf={composer.nextPrompt}
          onStart={(mode, intelligence) =>
            void composer.startNext(mode, intelligence)
          }
          onEdit={composer.editNext}
        />
      )}
      <div className="rounded-md border border-line-control bg-field py-1.5 pr-1.5 pl-2.5 transition-colors focus-within:border-ink focus-within:bg-panel">
        <div className="mb-1.5 empty:hidden">
          <ReferenceChips references={composer.references} />
        </div>
        <textarea
          ref={field}
          value={composer.written}
          onChange={(event) => composer.write(event.target.value)}
          onKeyDown={(event) =>
            submitsOnEnter(() => void composer.submit())(event)
          }
          rows={2}
          placeholder={
            composer.running
              ? "Steer the agent, like make the legs longer"
              : composer.unasked && next.mode === "rig"
                ? `Describe what moves on ${called} and how, or send to let the agent work it out`
                : composer.unasked && next.mode === "color"
                  ? `Describe the colors ${called} should take, or send to let the agent work them out`
                  : composer.unasked
                    ? `Describe the detail to paint on ${called}, or send to let the agent work it out`
                    : model.status === null
                      ? `Describe what ${called} should be`
                      : `Describe a change to ${called}`
          }
          aria-label={
            composer.running ? "Message to the agent" : "What to change"
          }
          className="block field-sizing-content max-h-40 min-h-10 w-full resize-none bg-transparent text-ink outline-none placeholder:text-ink-muted focus-visible:outline-none"
        />
        <div className="mt-1.5 flex flex-wrap items-center justify-end gap-1">
          {!composer.running && (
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
                      references={composer.references}
                      models={models}
                      exclude={model.name}
                    />
                  </div>
                </DialogContent>
              </Dialog>
              <PromptPicker
                mode={next.mode}
                field={field}
                written={composer.written}
                models={models}
                onPick={composer.write}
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
              <Divider className="mx-1" />
              <Segmented
                label="Mode"
                size="sm"
                value={next.mode}
                onChange={composer.pickMode}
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
                checked={composer.session.continuing}
                onChange={composer.pickResume}
                disabled={!composer.session.continuable}
                title={composer.session.hint}
              >
                Continue session
              </Switch>
            </div>
          )}
          <div className="flex min-w-0 items-center gap-1">
            <ModelMenu
              intelligence={next.intelligence}
              hint={
                composer.running
                  ? "Runs the next request; the run working now keeps its own"
                  : "Runs this request"
              }
            />
            <Button
              type="submit"
              variant="primary"
              size="sm"
              icon={!composer.running}
              disabled={composer.busy || !composer.sendable}
              aria-label={composer.running ? "Steer" : "Send"}
            >
              {composer.busy ? <LoadingMark /> : <Icon name="send" />}
              {composer.running && "Steer"}
            </Button>
          </div>
        </div>
      </div>
      <div className="mt-1.5 flex min-w-0 items-center">
        <button
          type="button"
          onClick={composer.openFolder}
          title={`Open ${model.directory}, where the agent works on ${model.name}`}
          className="-ml-1 flex h-5 min-w-0 items-center gap-1.5 rounded-sm px-1 mono-annotation text-ink-muted hover:bg-hover hover:text-ink"
        >
          <Icon name="folder" className="shrink-0" />
          <span className="truncate">{shortDirectory(model.directory)}</span>
          <Icon name="link-out" className="shrink-0" />
        </button>
        {(cost !== null || tokens !== null) && (
          <span
            title={`What the agents' sessions on ${model.name} have used in all, as reported at the end of each turn${composer.running ? ". The turn under way counts once it ends." : "."}`}
            className="ml-auto shrink-0 pl-3 mono-annotation text-ink-muted"
          >
            {[
              cost !== null && dollars(cost),
              tokens !== null && `${formatTokens(tokens)} tokens`,
            ]
              .filter(Boolean)
              .join(" + ")}
            {composer.running && " so far"}
          </span>
        )}
      </div>
      {composer.problem && <Help error>{composer.problem}</Help>}
      {dragging && (
        <div className="pointer-events-none absolute inset-1 grid place-items-center rounded-md bg-canvas/95 text-label text-ink">
          <CropMarks />
          Drop images, models, or folders to work from
        </div>
      )}
    </form>
  );
}
