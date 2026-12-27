export function itemOf(list: HTMLElement, path: string): HTMLElement | null {
  return list.querySelector(
    `[role="treeitem"][data-path="${CSS.escape(path)}"]`,
  );
}

/** Whether the focus is on the entry, wherever in the list it is named. */
export function focusedOn(path: string): boolean {
  const focused = document.activeElement;
  return focused instanceof HTMLElement && focused.dataset.path === path;
}

/**
 * The entry above or below another as they are laid out, for the grid, where the next one in order is beside it.
 * It is the nearest line that way, and in that line whatever is closest across.
 */
export function beside(
  list: HTMLElement,
  path: string,
  down: boolean,
): string | null {
  const from = (
    focusedOn(path) ? document.activeElement : itemOf(list, path)
  )?.getBoundingClientRect();
  if (!from) {
    return null;
  }
  let best: { path: string; away: number; across: number } | null = null;
  for (const each of list.querySelectorAll<HTMLElement>('[role="treeitem"]')) {
    const rect = each.getBoundingClientRect();
    if (down ? rect.top < from.bottom - 1 : rect.bottom > from.top + 1) {
      continue;
    }
    // By their tops, which a line's entries share, since a tall preview reaches further down than the ones beside it.
    const away = Math.abs(rect.top - from.top);
    const middle = from.left + from.width / 2;
    const across =
      middle < rect.left
        ? rect.left - middle
        : middle > rect.right
          ? middle - rect.right
          : 0;
    if (
      best === null ||
      away < best.away - 1 ||
      (Math.abs(away - best.away) <= 1 && across < best.across)
    ) {
      best = { path: each.dataset.path ?? "", away, across };
    }
  }
  return best?.path ?? null;
}
