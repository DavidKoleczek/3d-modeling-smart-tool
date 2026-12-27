import { structuredFrom, structuredOnceAnswered } from "@/lib/api/client";
import type { ModelMode } from "@/lib/api/models";
import { AppError } from "@/lib/errors";

const LIST_INTELLIGENCE_TOOL = "list_intelligence_models";
const CHOOSE_INTELLIGENCE_TOOL = "choose_intelligence_model";
const LIST_AGENT_PROVIDERS_TOOL = "list_agent_providers";

/** `ReasoningEffort` in schemas.py. */
export type ReasoningEffort =
  "low" | "medium" | "high" | "xhigh" | "max" | "ultra" | "persistent";

/** `IntelligenceModel` in schemas.py. */
export type IntelligenceModel = {
  agent_provider: string;
  id: string;
  label: string;
  reasoning_efforts: ReasoningEffort[];
};

/** `IntelligenceChoice` in schemas.py. */
export type IntelligenceChoice = {
  agent_provider: string;
  model: string;
  reasoning_effort: ReasoningEffort;
};

/** `AppIntelligence` in schemas.py. */
export type AppIntelligence = {
  models: IntelligenceModel[];
  defaults: Record<ModelMode, IntelligenceChoice>;
  chosen: Partial<Record<ModelMode, IntelligenceChoice>>;
};

/** `AgentProviderStatus` in schemas.py. */
export type AgentProviderStatus = {
  agent_provider: string;
  installed: boolean;
  signed_in: boolean;
  /** How, in the runtime's own words; null when not signed in. */
  signed_in_with: string | null;
  /** What keeps it from running and how to fix that, worded for an agent; null when it can run. */
  problem: string | null;
};

export async function listIntelligenceModels(): Promise<AppIntelligence> {
  return (await structuredOnceAnswered(
    LIST_INTELLIGENCE_TOOL,
    {},
  )) as AppIntelligence;
}

export async function chooseIntelligenceModel(
  mode: ModelMode,
  model: string,
  reasoningEffort: ReasoningEffort,
): Promise<AppIntelligence> {
  return (await structuredFrom(CHOOSE_INTELLIGENCE_TOOL, {
    mode,
    model,
    reasoning_effort: reasoningEffort,
  })) as AppIntelligence;
}

export async function listAgentProviders(): Promise<AgentProviderStatus[]> {
  const structured = await structuredOnceAnswered(
    LIST_AGENT_PROVIDERS_TOOL,
    {},
  );
  if (!Array.isArray(structured.agent_providers)) {
    throw new AppError(
      `\`${LIST_AGENT_PROVIDERS_TOOL}\` returned no agent providers. Check that the server is this version of 3D Modeling.`,
    );
  }
  return structured.agent_providers as AgentProviderStatus[];
}
