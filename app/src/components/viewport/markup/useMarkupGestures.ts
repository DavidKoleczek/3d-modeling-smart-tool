import { useRef, useState, type PointerEvent, type RefObject } from "react";

import type { CaptureApi } from "@/components/viewport/markup/CaptureDriver";
import {
  NO_MARKUP,
  boxBetween,
  described,
  moveBox,
  nextId,
  oppositeCorner,
  pointIn,
  type Box,
  type Corner,
  type Mark,
  type Markup as MarkupDraft,
  type Point,
  type Snapshot,
} from "@/lib/markup";

/** What a drag is doing, from where it started. */
type Gesture =
  | { kind: "draw"; from: Point }
  | { kind: "move"; id: number; from: Point; box: Box }
  | { kind: "resize"; id: number; anchor: Point };

// A drag shorter than this either way, in CSS pixels, is a click rather than a box.
const SMALLEST = 8;

/** Pointer state machine for drawing, moving, and resizing markup boxes, and managing snapshots and open notes. */
export function useMarkupGestures({
  markup,
  viewed,
  surface,
  stage,
  capture,
  onChange,
}: {
  markup: MarkupDraft;
  viewed: Snapshot | null;
  surface: RefObject<HTMLDivElement | null>;
  stage: RefObject<HTMLDivElement | null>;
  capture: RefObject<CaptureApi | null>;
  onChange: (change: (markup: MarkupDraft) => MarkupDraft) => void;
}) {
  const gesture = useRef<Gesture | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [drawing, setDrawing] = useState<Box | null>(null);
  const [error, setError] = useState<string | null>(null);

  const changeMarks = (id: number, change: (marks: Mark[]) => Mark[]) =>
    onChange((current) => ({
      ...current,
      snapshots: current.snapshots.map((snapshot) =>
        snapshot.id === id
          ? { ...snapshot, marks: change(snapshot.marks) }
          : snapshot,
      ),
    }));

  // Closes the open note, dropping its mark if nothing was written in it.
  const close = () => {
    setOpen(null);
    onChange((current) => ({
      ...current,
      snapshots: current.snapshots.map((snapshot) => ({
        ...snapshot,
        marks: described(snapshot.marks),
      })),
    }));
  };

  // Shows snapshot `id` to mark, or the live view for null, letting go of any other snapshot left with no marks.
  const show = (id: number | null, on = true) => {
    setOpen(null);
    onChange((current) => ({
      ...current,
      marking: on,
      viewing: id,
      snapshots: current.snapshots
        .map((snapshot) => ({ ...snapshot, marks: described(snapshot.marks) }))
        .filter((snapshot) => snapshot.id === id || snapshot.marks.length > 0),
    }));
  };

  const toggle = () => show(null, !markup.marking);

  const remove = (id: number) => {
    setOpen(null);
    onChange((current) => ({
      ...current,
      viewing: current.viewing === id ? null : current.viewing,
      snapshots: current.snapshots.filter((snapshot) => snapshot.id !== id),
    }));
  };

  const discard = () => {
    setOpen(null);
    onChange(() => NO_MARKUP);
  };

  // Where a drag is measured: the snapshot in view, or the live view.
  const target = () => (viewed ? stage.current : surface.current);

  const begin = (event: PointerEvent, next: Gesture) => {
    event.preventDefault();
    surface.current?.setPointerCapture(event.pointerId);
    gesture.current = next;
  };

  const onPress = (event: PointerEvent<HTMLDivElement>) => {
    const element = target();
    if (event.button !== 0 || !element) {
      return;
    }
    if (open !== null) {
      close();
    }
    const from = pointIn(element, event);
    begin(event, { kind: "draw", from });
    setDrawing(boxBetween(from, from));
  };

  const onMarkPress = (event: PointerEvent, mark: Mark) => {
    event.stopPropagation();
    if (event.button !== 0 || !stage.current) {
      return;
    }
    if (open !== mark.id) {
      close();
      setOpen(mark.id);
    }
    begin(event, {
      kind: "move",
      id: mark.id,
      from: pointIn(stage.current, event),
      box: mark,
    });
  };

  const onResizePress = (event: PointerEvent, mark: Mark, corner: Corner) => {
    event.stopPropagation();
    if (event.button !== 0) {
      return;
    }
    begin(event, {
      kind: "resize",
      id: mark.id,
      anchor: oppositeCorner(mark, corner),
    });
  };

  const onDrag = (event: PointerEvent<HTMLDivElement>) => {
    const now = gesture.current;
    const element = target();
    if (!now || !element) {
      return;
    }
    const point = pointIn(element, event);
    if (now.kind === "draw") {
      setDrawing(boxBetween(now.from, point));
      return;
    }
    const box =
      now.kind === "move"
        ? moveBox(now.box, { x: point.x - now.from.x, y: point.y - now.from.y })
        : boxBetween(now.anchor, point);
    if (viewed) {
      changeMarks(viewed.id, (marks) =>
        marks.map((mark) => (mark.id === now.id ? { ...mark, ...box } : mark)),
      );
    }
  };

  const onRelease = (event: PointerEvent<HTMLDivElement>) => {
    const was = gesture.current;
    gesture.current = null;
    const element = target();
    if (was?.kind !== "draw" || !element) {
      return;
    }
    setDrawing(null);
    const box = boxBetween(was.from, pointIn(element, event));
    const rect = element.getBoundingClientRect();
    if (
      event.type === "pointercancel" ||
      box.width * rect.width < SMALLEST ||
      box.height * rect.height < SMALLEST
    ) {
      return;
    }
    const id = nextId(markup);
    if (viewed) {
      changeMarks(viewed.id, (marks) => [...marks, { id, note: "", ...box }]);
      setOpen(id);
      return;
    }
    const still = capture.current?.capture();
    if (!still) {
      setError(
        "Couldn't hold the view still to mark it. Reload the app and try again.",
      );
      return;
    }
    setError(null);
    onChange((current) => ({
      ...current,
      viewing: id,
      snapshots: [
        ...current.snapshots,
        { id, still, marks: [{ id: id + 1, note: "", ...box }] },
      ],
    }));
    setOpen(id + 1);
  };

  return {
    open,
    setOpen,
    drawing,
    error,
    setError,
    changeMarks,
    close,
    show,
    toggle,
    remove,
    discard,
    onPress,
    onMarkPress,
    onResizePress,
    onDrag,
    onRelease,
  };
}
