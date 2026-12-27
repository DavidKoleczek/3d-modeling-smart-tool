import type { FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Kbd } from "@/components/ui/kbd";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Tooltip } from "@/components/ui/tooltip";
import { counted } from "@/lib/format";
import { described, type Snapshot } from "@/lib/markup";
import { cn, submitsOnEnter } from "@/lib/utils";

/** The marked views down the side, in the order they go to the agent, each opening to mark it further. */
export function MarkedViews({
  snapshots,
  viewing,
  onShow,
  onRemove,
}: {
  snapshots: Snapshot[];
  viewing: number | null;
  onShow: (id: number) => void;
  onRemove: (id: number) => void;
}) {
  return (
    <ol
      aria-label="Marked views"
      className="absolute top-14 left-3 z-20 flex max-h-[calc(100%-9.5rem)] flex-col gap-1.5 overflow-y-auto rounded-md border border-line bg-panel p-1"
    >
      {snapshots.map((snapshot, index) => {
        const current = snapshot.id === viewing;
        const marks = described(snapshot.marks).length;
        const label = `View ${index + 1}, ${counted(marks, "mark", "marks")}`;
        return (
          <li key={snapshot.id} className="group relative shrink-0">
            <Tooltip content={label} side="right">
              <button
                type="button"
                onClick={() => onShow(snapshot.id)}
                aria-label={label}
                aria-current={current || undefined}
                className={cn(
                  "relative block h-12 w-16 overflow-hidden rounded-sm border bg-canvas",
                  current
                    ? "border-accent ring-1 ring-accent"
                    : "border-line hover:border-line-control",
                )}
              >
                <img
                  src={snapshot.still.url}
                  alt=""
                  draggable={false}
                  className="size-full object-cover"
                />
                {marks > 0 && (
                  <span className="absolute bottom-0.5 left-0.5 grid h-4 min-w-4 place-items-center rounded-sm bg-accent-ink px-0.5 mono-annotation text-panel">
                    {marks}
                  </span>
                )}
              </button>
            </Tooltip>
            <button
              type="button"
              onClick={() => onRemove(snapshot.id)}
              aria-label={`Delete view ${index + 1}`}
              title="Delete this view and its marks"
              className={cn(
                "absolute -top-1 -right-1 size-5 place-items-center rounded-sm border border-line bg-panel text-ink-muted shadow-popover hover:text-ink",
                current
                  ? "grid"
                  : "hidden group-focus-within:grid group-hover:grid",
              )}
            >
              <Icon name="close" />
            </button>
          </li>
        );
      })}
    </ol>
  );
}

/**
 * Mark up, in its own group beside the viewport's tools, which switches a drag between drawing boxes and turning the
 * model.
 */
export function MarkToggle({
  marking,
  compact,
  onToggle,
}: {
  marking: boolean;
  compact: boolean;
  onToggle: () => void;
}) {
  return (
    <div className="flex items-center rounded-md border border-line bg-panel p-0.75">
      <Tooltip
        content={
          marking
            ? "Back to turning the model"
            : "Drag over the model to mark what to change"
        }
      >
        <Button
          size={compact ? "sm" : "md"}
          aria-label="Mark up"
          aria-pressed={marking}
          onClick={onToggle}
          className="pr-1"
        >
          <Icon name="mark" size={compact ? 16 : 20} />
          {!compact && "Mark up"}
          <Kbd>M</Kbd>
        </Button>
      </Tooltip>
    </div>
  );
}

/**
 * Along the bottom: how to mark while Mark up is on; once something is marked, a message to go with the marks, and
 * Add to message, which puts them in the composer beside Activity. The message goes after the views, so it can speak
 * to all of them.
 */
export function MarkupBar({
  marking,
  marks,
  views,
  viewed,
  running,
  composing,
  model,
  message,
  onMessage,
  onDiscard,
  onCompose,
}: {
  marking: boolean;
  marks: number;
  views: number;
  /** Whether a snapshot is in view, which more boxes go on, rather than the live view. */
  viewed: boolean;
  running: boolean;
  composing: boolean;
  model: string;
  message: string;
  onMessage: (message: string) => void;
  onDiscard: () => void;
  onCompose: () => void;
}) {
  if (marks === 0) {
    return (
      marking && (
        <p className="flex h-7 max-w-full items-center gap-2 rounded-md border border-line bg-panel px-2.5 text-label shadow-popover">
          <Icon name="mark" className="shrink-0 text-accent-ink" />
          <span className="truncate">
            {viewed ? "Drag to mark more here" : "Drag to mark what to change"}
          </span>
        </p>
      )
    );
  }
  return (
    <form
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        onCompose();
      }}
      aria-label="Add the marks to the message"
      className="pointer-events-auto w-full max-w-120 rounded-lg border border-line bg-panel p-1.5 shadow-popover"
    >
      <textarea
        value={message}
        onChange={(event) => onMessage(event.target.value)}
        onKeyDown={submitsOnEnter(onCompose)}
        rows={1}
        placeholder="Anything else to tell the agent?"
        aria-label="Anything else to tell the agent"
        className="block field-sizing-content max-h-24 min-h-8 w-full resize-none rounded-md border border-line-control bg-field px-2 py-1.5 text-ink transition-colors outline-none placeholder:text-ink-muted focus-visible:border-ink focus-visible:bg-panel focus-visible:outline-none"
      />
      <div className="mt-1.5 flex items-center gap-1.5 pl-1">
        <Icon name="mark" className="shrink-0 text-accent-ink" />
        <span className="min-w-0 flex-1 truncate mono-annotation text-ink">
          {counted(marks, "mark", "marks")}
          {views > 1 && ` on ${views} views`}
        </span>
        <Button
          variant="secondary"
          size="sm"
          onClick={onDiscard}
          title="Clear every view, mark, and the message"
        >
          Discard
        </Button>
        <Button
          type="submit"
          variant="primary"
          size="sm"
          disabled={composing}
          title={
            running
              ? `Put the marked views in the message to the agent working on ${model}, to steer it from there`
              : `Put the marked views in the message asking for a change to ${model}, to pick the AI model and send from there`
          }
        >
          {composing ? <LoadingMark /> : <Icon name="sidebar-right" />}
          Add to message
        </Button>
      </div>
    </form>
  );
}
