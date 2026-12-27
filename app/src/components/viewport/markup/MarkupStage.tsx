import {
  useState,
  type CSSProperties,
  type PointerEvent,
  type RefObject,
  type SyntheticEvent,
} from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import {
  CORNERS,
  type Box,
  type Corner,
  type Mark,
  type Snapshot,
} from "@/lib/markup";
import { cn, submitsOnEnter } from "@/lib/utils";

const NOTE_WIDTH = 256;
// About what a note takes with two lines written, to decide which side of its box it fits.
const NOTE_HEIGHT = 112;
const GAP = 8;
// What the bar along the bottom covers once it holds the message, which a note below its box stays clear of.
const BAR = 96;
const LABEL = 24;

const HANDLES: Record<Corner, string> = {
  "top-left": "-top-1.5 -left-1.5 cursor-nwse-resize",
  "top-right": "-top-1.5 -right-1.5 cursor-nesw-resize",
  "bottom-left": "-bottom-1.5 -left-1.5 cursor-nesw-resize",
  "bottom-right": "-right-1.5 -bottom-1.5 cursor-nwse-resize",
};

/** Where a mark's note goes: below its box, else above, beside, or over its bottom, inside the still. */
function notePlace(box: Box, width: number, height: number): CSSProperties {
  const left = Math.max(GAP, Math.min(box.x * width, width - NOTE_WIDTH - GAP));
  const top = box.y * height;
  const bottom = (box.y + box.height) * height;
  if (height - bottom - GAP - BAR >= NOTE_HEIGHT) {
    return { left, top: bottom + GAP };
  }
  if (top - GAP >= NOTE_HEIGHT) {
    return { left, bottom: height - top + GAP };
  }
  const y = Math.max(GAP, Math.min(top, height - NOTE_HEIGHT - BAR));
  const right = (box.x + box.width) * width;
  if (width - right - GAP >= NOTE_WIDTH) {
    return { left: right + GAP, top: y };
  }
  if (box.x * width - GAP >= NOTE_WIDTH) {
    return { left: box.x * width - GAP - NOTE_WIDTH, top: y };
  }
  return { left, bottom: Math.max(GAP, height - bottom + GAP) };
}

function placed(box: Box): CSSProperties {
  return {
    left: `${box.x * 100}%`,
    top: `${box.y * 100}%`,
    width: `${box.width * 100}%`,
    height: `${box.height * 100}%`,
  };
}

/** Keeps a press on the note to the note, so it neither starts a box nor moves focus off the still's marks. */
function keep(event: SyntheticEvent) {
  event.stopPropagation();
}

/** The open mark's note, where the person writes what to change inside its box. */
function Note({
  mark,
  place,
  onChange,
  onDone,
  onDelete,
}: {
  mark: Mark;
  place: CSSProperties;
  onChange: (note: string) => void;
  onDone: () => void;
  onDelete: () => void;
}) {
  // A mark opened with nothing written is still being made, and goes on its own when closed empty, so it offers no Del.
  const [made] = useState(() => mark.note.trim() !== "");
  return (
    <div
      style={{ ...place, width: NOTE_WIDTH }}
      onPointerDown={keep}
      onMouseDown={keep}
      className="absolute z-20 cursor-auto rounded-lg bg-raised p-1.5 shadow-popover"
    >
      <textarea
        autoFocus
        value={mark.note}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.preventDefault();
            onDone();
          } else {
            submitsOnEnter(onDone)(event);
          }
        }}
        rows={2}
        placeholder="What should change here?"
        aria-label="What to change here"
        className="block field-sizing-content max-h-32 min-h-10 w-full resize-none rounded-sm bg-transparent py-1 pr-7 pl-1.5 text-ink outline-none placeholder:text-ink-muted focus-visible:outline-none"
      />
      {/* Closes like Esc or a click elsewhere: what is written stays, and a mark with nothing written goes. */}
      <Button
        size="sm"
        icon
        aria-label="Close"
        title="Close"
        onClick={onDone}
        className="absolute top-1.5 right-1.5"
      >
        <Icon name="close" />
      </Button>
      <div className="mt-1 flex items-center gap-1.5">
        {made && (
          <Button size="sm" title="Delete this mark" onClick={onDelete}>
            Del
          </Button>
        )}
        {/* Saving an empty note would drop its mark, which Del is for. */}
        <Button
          className="ml-auto"
          variant="primary"
          size="sm"
          disabled={!mark.note.trim()}
          onClick={onDone}
        >
          Save
        </Button>
      </div>
    </div>
  );
}

/** One box over the still, with its note above it, or handles to resize it while open. */
function MarkBox({
  mark,
  open,
  width,
  height,
  onPress,
  onResize,
}: {
  mark: Mark;
  open: boolean;
  width: number;
  height: number;
  onPress: (event: PointerEvent<HTMLDivElement>) => void;
  onResize: (event: PointerEvent<HTMLSpanElement>, corner: Corner) => void;
}) {
  const roomAbove = mark.y * height >= LABEL;
  // Toward the right edge, the label runs back over the box instead of off the still.
  const fromRight = mark.x * width > width - 220;
  return (
    <div
      onPointerDown={onPress}
      style={placed(mark)}
      className={cn(
        "absolute border-2 border-accent-ink",
        open
          ? "z-10 cursor-move bg-accent-ink/15"
          : "cursor-pointer bg-accent-ink/8 hover:bg-accent-ink/15",
      )}
    >
      {!open && mark.note.trim() && (
        <span
          className={cn(
            "absolute max-w-56 truncate rounded-sm bg-panel px-1.5 py-0.5 text-caption text-ink shadow-popover",
            roomAbove ? "bottom-full mb-1" : "top-1",
            fromRight
              ? roomAbove
                ? "-right-0.5"
                : "right-1"
              : roomAbove
                ? "-left-0.5"
                : "left-1",
          )}
        >
          {mark.note.trim()}
        </span>
      )}
      {open &&
        CORNERS.map((corner) => (
          <span
            key={corner}
            onPointerDown={(event) => onResize(event, corner)}
            className={cn(
              "absolute size-2.5 border-[1.5px] border-accent-ink bg-panel",
              HANDLES[corner],
            )}
          />
        ))}
    </div>
  );
}

/** The box being dragged out. */
export function DrawingBox({ box }: { box: Box }) {
  return (
    <div
      style={placed(box)}
      className="pointer-events-none absolute z-10 border-2 border-dashed border-accent-ink bg-accent-ink/8"
    />
  );
}

/** The still snapshot held over the 3D canvas, with its drawn marks and open note editor. */
export function MarkupStage({
  stageRef,
  modelName,
  snapshot,
  width,
  height,
  roomWidth,
  roomHeight,
  openId,
  drawing,
  onMarkPress,
  onResizePress,
  onNoteChange,
  onDone,
  onDelete,
}: {
  stageRef: RefObject<HTMLDivElement | null>;
  modelName: string;
  snapshot: Snapshot;
  width: number;
  height: number;
  roomWidth: number;
  roomHeight: number;
  openId: number | null;
  drawing: Box | null;
  onMarkPress: (event: PointerEvent, mark: Mark) => void;
  onResizePress: (event: PointerEvent, mark: Mark, corner: Corner) => void;
  onNoteChange: (markId: number, note: string) => void;
  onDone: () => void;
  onDelete: (markId: number) => void;
}) {
  const opened = snapshot.marks.find((mark) => mark.id === openId);
  return (
    <div
      ref={stageRef}
      // Keeps the open note's focus through a press on its box or a handle, which only drags.
      onMouseDown={(event) => event.preventDefault()}
      style={{
        width,
        height,
        left: (roomWidth - width) / 2,
        top: (roomHeight - height) / 2,
      }}
      // Over the labels the scene puts on the canvas as HTML, like the dimensions, which sit up to z-index 5.
      className="absolute z-10 touch-none bg-canvas select-none"
    >
      <img
        src={snapshot.still.url}
        alt={`View of ${modelName} held still to mark up`}
        draggable={false}
        className="pointer-events-none size-full"
      />
      {snapshot.marks.map((mark) => (
        <MarkBox
          key={mark.id}
          mark={mark}
          open={mark.id === openId}
          width={width}
          height={height}
          onPress={(event) => onMarkPress(event, mark)}
          onResize={(event, corner) => onResizePress(event, mark, corner)}
        />
      ))}
      {drawing && <DrawingBox box={drawing} />}
      {opened && (
        <Note
          key={opened.id}
          mark={opened}
          place={notePlace(opened, width, height)}
          onChange={(note) => onNoteChange(opened.id, note)}
          onDone={onDone}
          onDelete={() => onDelete(opened.id)}
        />
      )}
    </div>
  );
}
