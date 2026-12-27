import {
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";

import { Notice } from "@/components/ui/notice";
import type { CaptureApi } from "@/components/viewport/markup/CaptureDriver";
import {
  MarkedViews,
  MarkToggle,
  MarkupBar,
} from "@/components/viewport/markup/MarkupChrome";
import {
  DrawingBox,
  MarkupStage,
} from "@/components/viewport/markup/MarkupStage";
import { useMarkupGestures } from "@/components/viewport/markup/useMarkupGestures";
import type { ModelSummary } from "@/lib/api";
import { describe } from "@/lib/errors";
import {
  marked,
  markupFiles,
  markupPrompt,
  markupRequest,
  type Markup as MarkupDraft,
} from "@/lib/markup";
import { useShortcuts } from "@/lib/shortcuts";
import { cn } from "@/lib/utils";

/**
 * The 3D view, `children`, to mark up as well as look at. With Mark up on, dragging over the live view draws a box and
 * holds that view still as a snapshot down the side, where more boxes can go on it; turning it off goes back to the
 * live view to turn the model, and on again marks it from there. Each box takes a note on what to change in it, moves
 * by dragging, and resizes by its corners while open. Add to message puts the views in the composer in order, with
 * their notes, then the message.
 */
export function Markup({
  model,
  onCompose,
  active,
  tools,
  compact,
  markup,
  onChange,
  capture,
  children,
}: {
  /** The model in view, whose agent the marks are for. */
  model: ModelSummary;
  /** Put the marked views and their notes in the message to the model's agent, to send from there. */
  onCompose: (text: string, files: File[]) => void;
  /** Whether the 3D view is in front, rather than the renders. */
  active: boolean;
  /** The viewport's own tools, which Mark up goes beside. */
  tools: ReactNode;
  compact: boolean;
  markup: MarkupDraft;
  onChange: (change: (markup: MarkupDraft) => MarkupDraft) => void;
  capture: RefObject<CaptureApi | null>;
  children: ReactNode;
}) {
  const surface = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState({ width: 0, height: 0 });
  const [composing, setComposing] = useState(false);

  const { snapshots, marking } = markup;
  const viewed =
    snapshots.find((snapshot) => snapshot.id === markup.viewing) ?? null;
  const ready = marked(snapshots);
  const count = ready.reduce((sum, snapshot) => sum + snapshot.marks.length, 0);

  const gestures = useMarkupGestures({
    markup,
    viewed,
    surface,
    stage,
    capture,
    onChange,
  });

  useEffect(() => {
    const element = surface.current;
    if (!element) {
      return;
    }
    const observer = new ResizeObserver(() =>
      setRoom({ width: element.clientWidth, height: element.clientHeight }),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  // The still as large as the viewport allows, at its own shape, so the marks stay on what they cover as panes move.
  const ratio = viewed ? viewed.still.width / viewed.still.height : 1;
  const width = Math.min(room.width, room.height * ratio);
  const height = width / ratio;

  const compose = async () => {
    if (count === 0 || composing) {
      return;
    }
    gestures.close();
    gestures.setError(null);
    setComposing(true);
    try {
      const request = await markupRequest(markup);
      onCompose(markupPrompt(request), markupFiles(request));
      gestures.discard();
    } catch (cause) {
      gestures.setError(`Couldn't draw the marks. ${describe(cause)}`);
    } finally {
      setComposing(false);
    }
  };

  useShortcuts({
    m: () => {
      if (active) {
        gestures.toggle();
      }
    },
    escape: () => {
      if (!active) {
        return;
      }
      if (gestures.open !== null) {
        gestures.close();
      } else if (marking) {
        gestures.toggle();
      }
    },
  });

  return (
    <div className="absolute inset-0 isolate">
      <div
        ref={surface}
        onPointerDown={active && marking ? gestures.onPress : undefined}
        onPointerMove={gestures.onDrag}
        onPointerUp={gestures.onRelease}
        onPointerCancel={gestures.onRelease}
        onContextMenu={(event) => event.preventDefault()}
        className={cn(
          "absolute inset-0",
          active && marking && "cursor-crosshair",
        )}
      >
        {children}
        {gestures.drawing && !viewed && <DrawingBox box={gestures.drawing} />}
        {viewed && width > 0 && (
          <MarkupStage
            stageRef={stage}
            modelName={model.name}
            snapshot={viewed}
            width={width}
            height={height}
            roomWidth={room.width}
            roomHeight={room.height}
            openId={gestures.open}
            drawing={gestures.drawing}
            onMarkPress={gestures.onMarkPress}
            onResizePress={gestures.onResizePress}
            onNoteChange={(markId, note) =>
              gestures.changeMarks(viewed.id, (marks) =>
                marks.map((mark) =>
                  mark.id === markId ? { ...mark, note } : mark,
                ),
              )
            }
            onDone={gestures.close}
            onDelete={(markId) => {
              gestures.setOpen(null);
              gestures.changeMarks(viewed.id, (marks) =>
                marks.filter((mark) => mark.id !== markId),
              );
            }}
          />
        )}
      </div>
      {active && (
        <>
          {/* Framed in the accent while marking, so a drag reads as drawing rather than turning the model. */}
          {marking && (
            <div className="pointer-events-none absolute inset-0 ring-1 ring-accent-ink ring-inset" />
          )}
          <div className="absolute top-3 left-3 z-20 flex items-center gap-1.5">
            {tools}
            <MarkToggle
              marking={marking}
              compact={compact}
              onToggle={gestures.toggle}
            />
          </div>
          {snapshots.length > 0 && (
            <MarkedViews
              snapshots={snapshots}
              viewing={markup.viewing}
              onShow={gestures.show}
              onRemove={gestures.remove}
            />
          )}
          {/* Clear of the axis gizmo in the corner, which the live view shows. */}
          <div
            className={cn(
              "pointer-events-none absolute bottom-3 left-3 z-20 flex flex-col items-center gap-2",
              viewed ? "right-3" : "right-24",
            )}
          >
            {gestures.error && (
              <Notice className="pointer-events-auto max-w-120">
                {gestures.error}
              </Notice>
            )}
            <MarkupBar
              marking={marking}
              marks={count}
              views={ready.length}
              viewed={viewed !== null}
              running={model.status === "running"}
              composing={composing}
              model={model.name}
              message={markup.message}
              onMessage={(message) =>
                onChange((current) => ({ ...current, message }))
              }
              onDiscard={gestures.discard}
              onCompose={() => void compose()}
            />
          </div>
        </>
      )}
    </div>
  );
}
