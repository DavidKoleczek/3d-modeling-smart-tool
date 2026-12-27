import { clamp } from "@/lib/utils";

/** How far the pointer moves with the button down before a click becomes a drag or selection box. */
export const DRAG_SLACK = 4;

// How near the top or bottom edge the pointer scrolls the list, and how far each frame at most.
const EDGE = 24;
const SCROLL = 14;

/** Scroll `element` when the pointer is near its top or bottom edge; returns whether `scrollTop` changed. */
export function edgeScroll(
  element: HTMLElement,
  pointerY: number,
  pointerX?: number,
): boolean {
  const bounds = element.getBoundingClientRect();
  if (
    pointerX !== undefined &&
    (pointerX < bounds.left || pointerX > bounds.right)
  ) {
    return false;
  }
  const past =
    pointerY < bounds.top + EDGE
      ? pointerY - bounds.top - EDGE
      : pointerY > bounds.bottom - EDGE
        ? pointerY - bounds.bottom + EDGE
        : 0;
  const before = element.scrollTop;
  element.scrollTop += clamp(past, -SCROLL, SCROLL);
  return element.scrollTop !== before;
}
