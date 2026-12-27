import { useRef } from "react";
import { usePanelRef } from "react-resizable-panels";

import type { Pane } from "@/components/layout/TopBar";
import { paneLayout, type Breakpoint } from "@/lib/layout";
import { updateSettings, useSettings } from "@/lib/stores/settings";

/** Pane refs, saved layout persistence, and expand/collapse toggling for the workspace's side panes. */
export function usePaneControls(breakpoint: Breakpoint) {
  const { settings, layouts } = useSettings();
  const panes = { models: usePanelRef(), activity: usePanelRef() };
  // A pane opened or closed from the top bar, which the next layout change saves like a drag.
  const toggled = useRef(false);
  const layoutKey = breakpoint === "wide" ? "wide" : "medium";
  const layout = settings[layoutKey];

  const saveLayout = (
    widths: Record<"models" | "activity", number>,
    user: boolean,
  ) => {
    if (!user && !toggled.current) {
      return;
    }
    toggled.current = false;
    updateSettings((current) => ({
      ...current,
      [layoutKey]: {
        models:
          breakpoint === "wide"
            ? paneLayout(widths.models, current[layoutKey].models)
            : current[layoutKey].models,
        activity: paneLayout(widths.activity, current[layoutKey].activity),
      },
    }));
  };

  const togglePane = (pane: Pane) => {
    const panel = panes[pane].current;
    if (!panel) {
      return;
    }
    toggled.current = true;
    if (panel.isCollapsed()) {
      panel.expand();
    } else {
      panel.collapse();
    }
  };

  const expandActivity = () => {
    const activity = panes.activity.current;
    if (activity?.isCollapsed()) {
      toggled.current = true;
      activity.expand();
    }
  };

  return {
    panes,
    layoutKey,
    layout,
    layouts,
    saveLayout,
    togglePane,
    expandActivity,
  };
}
