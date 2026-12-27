import type { ReactNode } from "react";
import { createPortal } from "react-dom";

import { Icon } from "@/components/ui/icon";
import type { Row } from "@/lib/explorer/tree";
import { baseName } from "@/lib/paths";

/** Floating badge showing what entries are being dragged, portaled over the entire window. */
export function DragGhost({
  count,
  single,
  icon,
  ghostRef,
}: {
  count: number;
  single: Row | undefined;
  icon: (path: string) => ReactNode;
  ghostRef: (element: HTMLElement | null) => void;
}) {
  if (count === 0) {
    return null;
  }
  return createPortal(
    <div
      ref={ghostRef}
      aria-hidden
      className="pointer-events-none fixed top-0 left-0 z-50 flex h-7 max-w-56 items-center gap-2 rounded-sm border border-line bg-raised px-2 text-body whitespace-nowrap text-ink shadow-popover"
    >
      {single ? (
        <>
          {single.folder ? (
            <Icon name="folder" className="text-ink-muted" />
          ) : (
            icon(single.path)
          )}
          <span className="min-w-0 truncate">{baseName(single.path)}</span>
        </>
      ) : (
        `${count} items`
      )}
    </div>,
    document.body,
  );
}
