import { structuredOnceAnswered } from "@/lib/api/client";
import type { ModelSummary } from "@/lib/api/models";
import { AppError } from "@/lib/errors";

const ACTIVITY_TOOL = "read_3d_model_activity";
const TOOL_CALL_TOOL = "read_3d_model_tool_call";

/** `ActivityKind` in schemas.py. */
export type ActivityKind =
  | "request"
  | "said"
  | "reasoning"
  | "thought"
  | "composing"
  | "tool"
  | "tool-result"
  | "usage"
  | "steered"
  | "checked"
  | "ended";

/** `ActivityEntry` in schemas.py. */
export type ActivityEntry = {
  time: string;
  run_id: string;
  kind: ActivityKind;
  text: string;
  origin: string | null;
  data: Record<string, unknown>;
};

/** `ModelActivity` in schemas.py. */
export type ModelActivity = {
  model: ModelSummary;
  entries: ActivityEntry[];
  cursor: string;
};

/** `ToolCall` in schemas.py. */
export type ToolCall = {
  name: string;
  input: Record<string, unknown>;
  output: string | null;
  failed: boolean;
};

export async function readActivity(
  name: string,
  after?: string,
): Promise<ModelActivity> {
  const structured = await structuredOnceAnswered(
    ACTIVITY_TOOL,
    after ? { name, after } : { name },
  );
  if (!Array.isArray(structured.entries)) {
    throw new AppError(
      `\`${ACTIVITY_TOOL}\` returned no entries. Check that the server is this version of 3D Modeling.`,
    );
  }
  return structured as ModelActivity;
}

export async function readToolCall(
  name: string,
  runId: string,
  callId: string,
): Promise<ToolCall> {
  return (await structuredOnceAnswered(TOOL_CALL_TOOL, {
    name,
    run_id: runId,
    call_id: callId,
  })) as ToolCall;
}
