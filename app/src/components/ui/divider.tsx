import { cn } from "@/lib/utils";

/** A hairline vertical rule separating groups of controls in a bar. */
export function Divider({ className }: { className?: string }) {
  return (
    <span aria-hidden className={cn("h-4 w-px shrink-0 bg-line", className)} />
  );
}
