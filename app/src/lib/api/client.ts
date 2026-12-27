import type { CallToolResult } from "@modelcontextprotocol/client";

import { AppError, type FailureReason } from "@/lib/errors";
import { app } from "@/lib/host/host";
import { answered, onceAnswered } from "@/lib/host/online";

export const MODEL_FILE_PREFIX = "modeling-3d://models/";
export const REFERENCE_FILE_PREFIX = "modeling-3d://references/";

// Starting a run waits for its agent to start, which can take a while on a cold machine.
export const CREATE_TIMEOUT_MS = 120_000;
// Longer than the server waits on a check before it says the check is still going.
export const CHECK_TIMEOUT_MS = 60_000;
// Longer than deleting a model waits for a run it stopped to end, `STOP_WAIT_SECONDS` in models.py.
export const DELETE_TIMEOUT_MS = 60_000;
// A folder's models are deleted one after another, each of which may have a run to stop.
export const DELETE_FOLDER_TIMEOUT_MS = 10 * 60_000;
// The file dialog waits on the person, who may take a while to choose.
export const CHOOSE_TIMEOUT_MS = 30 * 60_000;
// Longer than the Windows app gives the skills CLI to get ready, which can mean downloading Node.js first.
export const SKILL_TIMEOUT_MS = 6 * 60_000;

// What a call fails with when the app no longer shows the workspace the view does.
const WORKSPACE_LOST: ReadonlySet<FailureReason | null> = new Set([
  "workspace-changed",
  "no-workspace",
  "no-such-workspace",
]);

// The workspace the view shows, which every call names, so the server refuses one sent as the app switched rather
// than make it in the other workspace; null before one is picked.
let shown: string | null = null;
let lost: () => void = () => {};

/** Name `workspace` in every call from now on. */
export function showWorkspace(workspace: string | null) {
  shown = workspace;
}

/** Call `listener` whenever a call finds the app shows another workspace, none, or one whose folder is gone. */
export function onWorkspaceLost(listener: () => void) {
  lost = listener;
}

function textOf(result: CallToolResult): string {
  return result.content
    .flatMap((block) => (block.type === "text" ? [block.text] : []))
    .join(" ");
}

export async function call(
  name: string,
  args: Record<string, unknown>,
  timeout?: number,
): Promise<CallToolResult> {
  const result = await answered(
    app.callServerTool(
      {
        name,
        arguments: shown === null ? args : { ...args, workspace: shown },
      },
      timeout ? { timeout } : undefined,
    ),
  );
  if (result.isError) {
    const failure = result.structuredContent as
      { reason?: FailureReason | null; model?: string | null } | undefined;
    if (WORKSPACE_LOST.has(failure?.reason ?? null)) {
      lost();
    }
    throw new AppError(
      textOf(result) || `\`${name}\` failed.`,
      failure?.reason ?? null,
      failure?.model ?? null,
    );
  }
  return result;
}

export async function structuredFrom(
  name: string,
  args: Record<string, unknown>,
  timeout?: number,
): Promise<Record<string, unknown>> {
  const result = await call(name, args, timeout);
  if (!result.structuredContent) {
    throw new AppError(
      `\`${name}\` returned nothing. Check that the server is 3D Modeling.`,
    );
  }
  return result.structuredContent as Record<string, unknown>;
}

/** As `structuredFrom`, for a read, which waits while the server does not answer. */
export function structuredOnceAnswered(
  name: string,
  args: Record<string, unknown>,
): Promise<Record<string, unknown>> {
  return onceAnswered(() => structuredFrom(name, args));
}

/** The resource at `uri`, read through the host, which waits while the server does not answer. */
export function readResource(uri: string) {
  return onceAnswered(() => answered(app.readServerResource({ uri })));
}
