import type { ComponentProps } from "react";

import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";

const FIELD =
  "w-full min-w-0 rounded-sm border border-line-control bg-field px-2 text-body text-ink transition-[background-color,border-color] outline-none placeholder:text-ink-muted focus-visible:border-ink focus-visible:bg-panel focus-visible:focus-ring disabled:text-ink-faint aria-invalid:border-danger";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(FIELD, "h-7", className)} {...props} />;
}

export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return (
    <textarea className={cn(FIELD, "min-h-16 py-1.5", className)} {...props} />
  );
}

export function Label({ className, ...props }: ComponentProps<"label">) {
  return (
    <label
      className={cn("mb-1.5 block text-label text-ink", className)}
      {...props}
    />
  );
}

/** A search box with a leading icon and an optional clear button when non-empty. */
export function SearchInput({
  value,
  onChange,
  onClear,
  clearLabel = "Clear search",
  className,
  ...props
}: Omit<ComponentProps<"input">, "type" | "value" | "onChange"> & {
  value: string;
  onChange: (value: string) => void;
  onClear?: () => void;
  clearLabel?: string;
}) {
  return (
    <label
      className={cn(
        "flex h-7 items-center gap-1.5 rounded-sm border border-line-control bg-field pr-1 pl-2 text-ink-muted focus-within:border-ink focus-within:bg-panel",
        className,
      )}
    >
      <Icon name="search" />
      <input
        type="search"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="min-w-0 flex-1 bg-transparent text-label font-normal text-ink outline-none placeholder:text-ink-muted [&::-webkit-search-cancel-button]:hidden"
        {...props}
      />
      {onClear && value && (
        <button
          type="button"
          onClick={onClear}
          aria-label={clearLabel}
          className="grid size-5 shrink-0 place-items-center rounded-sm text-ink-muted hover:bg-hover hover:text-ink"
        >
          <Icon name="close" />
        </button>
      )}
    </label>
  );
}

/** A line under a field: help in muted ink, or with `error`, what is wrong in danger. */
export function Help({
  error = false,
  className,
  ...props
}: ComponentProps<"p"> & { error?: boolean }) {
  return (
    <p
      className={cn(
        "mt-1.5 text-caption",
        error ? "text-danger" : "text-ink-muted",
        className,
      )}
      {...props}
    />
  );
}
