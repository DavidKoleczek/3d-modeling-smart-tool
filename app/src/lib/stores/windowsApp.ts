import { useSyncExternalStore } from "react";

import {
  changeWindowsApp,
  checkForUpdate,
  installAgentProvider,
  installSkill,
  installUpdate,
  readWindowsApp,
  removeSkill,
  type SkillMode,
  type WindowsApp,
} from "@/lib/api";
import { AppError, UNREACHABLE } from "@/lib/errors";
import { reloadOnceRestarted } from "@/lib/host/restart";

const WHILE_UPDATING_MS = 2000;

// Null when the server was started any other way than by the Windows app, as by an agent session.
let windowsApp: WindowsApp | null = null;
// Whether an agent provider is being installed, which ends this server and starts it again.
let installing = false;
let timer: ReturnType<typeof setTimeout> | undefined;
const listeners = new Set<() => void>();

function show(next: WindowsApp | null) {
  windowsApp = next;
  for (const listener of listeners) {
    listener();
  }
  // An update that fails leaves this server running, which is only learned by asking again.
  clearTimeout(timer);
  if (next?.updating) {
    timer = setTimeout(() => void refreshWindowsApp(), WHILE_UPDATING_MS);
  }
}

// It looks for a newer version once a day, which a page left open hears of when it is come back to.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && windowsApp) {
    void refreshWindowsApp();
  }
});

/** Reads it again, as it changes from its own menu too. What can't be read leaves it as it was. */
export async function refreshWindowsApp() {
  try {
    show(await readWindowsApp());
  } catch {
    show(windowsApp);
  }
}

export async function setStartAtSignIn(on: boolean) {
  show(await changeWindowsApp({ start_at_sign_in: on }));
}

export async function lookForUpdate() {
  show(await checkForUpdate());
}

/**
 * Waits on a call that has the server end and come back, and the page around the view load again then. It fails only
 * with what the Windows app said it couldn't do: no answer at all is the server having ended.
 */
async function ending(asked: Promise<WindowsApp>) {
  reloadOnceRestarted();
  try {
    show(await asked);
  } catch (cause) {
    if (cause instanceof AppError && cause.reason !== UNREACHABLE) {
      throw cause;
    }
  }
}

/** The newer version ends this server and starts its own. */
export async function update() {
  await ending(installUpdate());
}

/** The tool is installed again with it, which ends this server and starts it again, as an update does. */
export async function addAgentProvider(agentProvider: string) {
  installing = true;
  show(windowsApp);
  try {
    await ending(installAgentProvider(agentProvider));
  } catch (cause) {
    installing = false;
    show(windowsApp);
    throw cause;
  }
}

export async function setSkill(agents: string[], mode: SkillMode) {
  show(await installSkill(agents, mode));
}

export async function dropSkill() {
  show(await removeSkill());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Whether the server, once it ends, comes back by itself, as it does from an update or an install. */
export function useReturning(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => installing || (windowsApp?.updating ?? false),
  );
}

/** The Windows app, when it is what started the server, rerendering when it changes. */
export function useWindowsApp(): WindowsApp | null {
  return useSyncExternalStore(subscribe, () => windowsApp);
}
