import type { ComponentProps } from "react";

import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";

/** A pin toggle button: highlighted when pinned, subtle otherwise until hovered or focused. */
export function PinButton({
  pinned,
  className,
  ...props
}: Omit<ComponentProps<"button">, "type"> & { pinned: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={pinned}
      className={cn(
        "grid place-items-center rounded-sm transition-opacity hover:text-ink",
        pinned ? "text-accent-ink" : "text-ink-muted",
        className,
      )}
      {...props}
    >
      <Icon name={pinned ? "pinned" : "pin"} />
    </button>
  );
}
