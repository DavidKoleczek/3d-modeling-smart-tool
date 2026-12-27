import { useSyncExternalStore } from "react";

import { AppError, UNREACHABLE } from "@/lib/errors";
import { app } from "@/lib/host/host";

// How often the server is asked whether it answers again, while it does not.
const RECONNECT_EVERY_MS = 2000;
// What it is asked, which it answers whatever workspace is shown, and which changes nothing.
const QUESTION = { name: "read_app_workspaces", arguments: {} };

const listeners = new Set<() => void>();
let online = true;
// The question on its way, which every call that fails meanwhile goes by.
let asking: Promise<boolean> | null = null;
let timer: ReturnType<typeof setTimeout> | undefined;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Find whether the server answers, and while it does not, go on asking until it does. */
function ask(): Promise<boolean> {
  clearTimeout(timer);
  asking ??= app
    .callServerTool(QUESTION)
    .then(
      () => true,
      () => false,
    )
    .then((answers) => {
      asking = null;
      if (!answers) {
        timer = setTimeout(() => void ask(), RECONNECT_EVERY_MS);
      }
      if (answers !== online) {
        online = answers;
        for (const listener of listeners) {
          listener();
        }
      }
      return answers;
    });
  return asking;
}

/** What `call` answers. When it fails because the server does not answer any more, it fails with `UNREACHABLE`. */
export async function answered<Answer>(call: Promise<Answer>): Promise<Answer> {
  try {
    return await call;
  } catch (cause) {
    if (await ask()) {
      throw cause;
    }
    throw new AppError("3D Modeling's server gave no answer.", UNREACHABLE);
  }
}

/** Resolves once the server is known to answer, or not to. */
export function until(answers: boolean): Promise<void> {
  return new Promise((resolve) => {
    if (online === answers) {
      resolve();
      return;
    }
    const stop = subscribe(() => {
      stop();
      resolve();
    });
  });
}

/**
 * What `call` answers, for a read, or a save of what the person picked, which do as well late or twice: while the
 * server does not answer it waits, and is made again once the server does.
 */
export async function onceAnswered<Answer>(
  call: () => Promise<Answer>,
): Promise<Answer> {
  for (;;) {
    try {
      return await call();
    } catch (cause) {
      if (!(cause instanceof AppError && cause.reason === UNREACHABLE)) {
        throw cause;
      }
      await until(true);
    }
  }
}

export function isOnline(): boolean {
  return online;
}

/** Whether the server answers. */
export function useOnline(): boolean {
  return useSyncExternalStore(subscribe, isOnline);
}
