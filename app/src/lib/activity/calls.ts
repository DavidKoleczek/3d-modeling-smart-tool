import { useEffect, useState } from "react";

import { readToolCall, type ToolCall } from "@/lib/api";
import { BoundedCache } from "@/lib/cache";
import { describe } from "@/lib/errors";
import { onWorkspaceReset } from "@/lib/stores/store";

// Enough for the steps someone opens while reading back through a model's activity.
const CACHED = 64;

// Of the workspace shown, by model name, which another's model by the same name shares.
const cache = new BoundedCache<string, ToolCall>(CACHED);

/** Forget the tool calls read, for a workspace shown next. */
export function forgetToolCalls() {
  cache.clear();
}

onWorkspaceReset(forgetToolCalls);

/** A tool call in full, read once for each `version` of it, such as before and after it finished. */
function readCall(
  model: string,
  runId: string,
  callId: string,
  version: string,
): Promise<ToolCall> {
  const key = JSON.stringify([model, runId, callId, version]);
  return cache.get(key, () => readToolCall(model, runId, callId));
}

/** The tool call `callId` of run `runId` on model `model` in full, once read, or why it could not be. */
export function useToolCall(
  model: string,
  runId: string,
  callId: string,
  version: string,
): { call: ToolCall | null; error: string | null } {
  const [loaded, setLoaded] = useState<{
    key: string;
    call: ToolCall | null;
    error: string | null;
  } | null>(null);
  const key = JSON.stringify([model, runId, callId, version]);

  useEffect(() => {
    let current = true;
    readCall(model, runId, callId, version).then(
      (call) => current && setLoaded({ key, call, error: null }),
      (cause: unknown) =>
        current && setLoaded({ key, call: null, error: describe(cause) }),
    );
    return () => {
      current = false;
    };
  }, [model, runId, callId, version, key]);

  return loaded?.key === key
    ? { call: loaded.call, error: loaded.error }
    : { call: null, error: null };
}
