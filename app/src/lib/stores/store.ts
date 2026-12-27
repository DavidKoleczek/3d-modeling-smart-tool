// Callbacks registered by workspace-scoped stores and caches, run before a different workspace renders so nothing
// from the previous workspace leaks into the next.
const resets = new Set<() => void>();

/** Register `reset` to run whenever the workspace shown changes. */
export function onWorkspaceReset(reset: () => void): void {
  resets.add(reset);
}

/** Clear every workspace-scoped store and cache. */
export function resetWorkspaceStores(): void {
  for (const reset of resets) {
    reset();
  }
}
