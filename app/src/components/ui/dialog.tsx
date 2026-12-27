import { Dialog as DialogPrimitive } from "@base-ui/react/dialog";
import {
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent,
  type ReactNode,
  type RefObject,
} from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import type { DialogSize } from "@/lib/api";
import { resizeDialog, useSettings } from "@/lib/stores/settings";
import { cn } from "@/lib/utils";

export const Dialog = DialogPrimitive.Root;

/** The dialogs whose edges and corners can be dragged, each by the name its size is kept under. */
export type ResizableDialog = "new-model" | "references" | "image" | "skill";

const OWN_SIZE: DialogSize = { width: null, height: null };
const MIN_WIDTH = 440;
const MIN_HEIGHT = 320;

type Direction = -1 | 0 | 1;

// Which way each edge and corner resizes the dialog, and where it is.
const HANDLES: { x: Direction; y: Direction; className: string }[] = [
  { x: 0, y: -1, className: "inset-x-3 -top-1 h-2 cursor-ns-resize" },
  { x: 0, y: 1, className: "inset-x-3 -bottom-1 h-2 cursor-ns-resize" },
  { x: -1, y: 0, className: "inset-y-3 -left-1 w-2 cursor-ew-resize" },
  { x: 1, y: 0, className: "inset-y-3 -right-1 w-2 cursor-ew-resize" },
  { x: -1, y: -1, className: "-top-1 -left-1 size-3.5 cursor-nwse-resize" },
  { x: 1, y: -1, className: "-top-1 -right-1 size-3.5 cursor-nesw-resize" },
  { x: -1, y: 1, className: "-bottom-1 -left-1 size-3.5 cursor-nesw-resize" },
  { x: 1, y: 1, className: "-right-1 -bottom-1 size-3.5 cursor-nwse-resize" },
];

function clamp(value: number, low: number, high: number): number {
  return Math.round(Math.max(Math.min(low, high), Math.min(high, value)));
}

/** The size of the dialog `name` as the person left it, and what each of its handles does to change it. */
function useResize(name: ResizableDialog | undefined) {
  const { settings } = useSettings();
  const popup = useRef<HTMLDivElement>(null);
  // While an edge is dragged, ahead of what is kept.
  const [dragged, setDragged] = useState<DialogSize | null>(null);
  const kept = name === undefined ? undefined : settings.dialogs[name];

  const start = (
    event: PointerEvent<HTMLElement>,
    x: Direction,
    y: Direction,
  ) => {
    const element = popup.current;
    const around = element?.parentElement;
    if (name === undefined || event.button !== 0 || !element || !around) {
      return;
    }
    event.preventDefault();
    const handle = event.currentTarget;
    const from = { x: event.clientX, y: event.clientY };
    const { width, height } = element.getBoundingClientRect();
    const space = getComputedStyle(around);
    const room = {
      width:
        around.clientWidth -
        parseFloat(space.paddingLeft) -
        parseFloat(space.paddingRight),
      height:
        around.clientHeight -
        parseFloat(space.paddingTop) -
        parseFloat(space.paddingBottom),
    };
    let size = kept ?? OWN_SIZE;

    const move = (moved: globalThis.PointerEvent) => {
      // It stays centered, so it grows twice as far as the pointer goes for the edge to stay under it.
      size = {
        width:
          x === 0
            ? size.width
            : clamp(
                width + 2 * x * (moved.clientX - from.x),
                MIN_WIDTH,
                room.width,
              ),
        height:
          y === 0
            ? size.height
            : clamp(
                height + 2 * y * (moved.clientY - from.y),
                MIN_HEIGHT,
                room.height,
              ),
      };
      setDragged(size);
    };
    const end = () => {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", end);
      handle.removeEventListener("pointercancel", end);
      setDragged(null);
      if (size.width !== null || size.height !== null) {
        resizeDialog(name, size);
      }
    };
    // So the drag goes on when the pointer leaves the dialog, or the frame the app is in.
    handle.setPointerCapture(event.pointerId);
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", end);
    handle.addEventListener("pointercancel", end);
  };

  return {
    popup,
    size: dragged ?? kept ?? OWN_SIZE,
    start,
    reset: () => name !== undefined && resizeDialog(name, null),
  };
}

/**
 * A dialog over a scrim, with its title and a close button on top; it fills the view under 640px. Over that, one named
 * in `resizable` can be dragged larger or smaller by its edges and corners, which the app remembers; a double click on
 * one puts it back to its own size.
 */
export function DialogContent({
  title,
  subtitle,
  initialFocus,
  finalFocus,
  keepMounted = false,
  resizable,
  className,
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  initialFocus?: RefObject<HTMLElement | null>;
  /** Where focus goes once it closes, in place of what opened it. */
  finalFocus?: RefObject<HTMLElement | null>;
  /** Keeps what is in it, such as a draft, while it is closed. */
  keepMounted?: boolean;
  resizable?: ResizableDialog;
  className?: string;
  children: ReactNode;
}) {
  const { popup, size, start, reset } = useResize(resizable);
  return (
    <DialogPrimitive.Portal keepMounted={keepMounted}>
      <DialogPrimitive.Backdrop className="fixed inset-0 z-50 bg-scrim transition-opacity data-ending-style:opacity-0 data-starting-style:opacity-0" />
      <DialogPrimitive.Viewport className="fixed inset-0 z-50 flex items-center justify-center sm:p-6">
        <DialogPrimitive.Popup
          ref={popup}
          initialFocus={initialFocus}
          finalFocus={finalFocus}
          style={
            {
              "--dialog-width": `${size.width}px`,
              "--dialog-height": `${size.height}px`,
            } as CSSProperties
          }
          className={cn(
            "relative flex max-h-full w-full flex-col text-ink transition-[opacity,scale] outline-none data-ending-style:scale-98 data-ending-style:opacity-0 data-starting-style:scale-98 data-starting-style:opacity-0 max-sm:h-full",
            className,
            // A window smaller than the size it was given still shows all of it.
            size.width !== null && "sm:w-(--dialog-width) sm:max-w-full",
            size.height !== null && "sm:h-(--dialog-height)",
          )}
        >
          <div className="flex min-h-0 flex-auto flex-col overflow-hidden bg-raised shadow-popover sm:rounded-lg">
            <header className="flex shrink-0 items-start gap-3 border-b border-line py-3.5 pr-3 pl-5">
              <div className="min-w-0 flex-1">
                <DialogPrimitive.Title className="text-title">
                  {title}
                </DialogPrimitive.Title>
                {subtitle && (
                  <DialogPrimitive.Description className="truncate mono-annotation text-ink-muted">
                    {subtitle}
                  </DialogPrimitive.Description>
                )}
              </div>
              <DialogPrimitive.Close
                render={<Button icon aria-label="Close" />}
              >
                <Icon name="close" size={20} />
              </DialogPrimitive.Close>
            </header>
            {children}
          </div>
          {resizable &&
            HANDLES.map(({ x, y, className: place }) => (
              <div
                key={`${x},${y}`}
                aria-hidden
                onPointerDown={(event) => start(event, x, y)}
                onDoubleClick={reset}
                className={cn("absolute touch-none max-sm:hidden", place)}
              />
            ))}
        </DialogPrimitive.Popup>
      </DialogPrimitive.Viewport>
    </DialogPrimitive.Portal>
  );
}

export function DialogFooter({
  className,
  children,
}: {
  className?: string;
  children: ReactNode;
}) {
  return (
    <footer
      className={cn(
        "flex shrink-0 flex-wrap items-center gap-2 border-t border-line py-3 pr-4 pl-5",
        className,
      )}
    >
      {children}
    </footer>
  );
}
