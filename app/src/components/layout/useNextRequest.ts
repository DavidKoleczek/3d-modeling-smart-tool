import { useState } from "react";

import type { ModelMode, ModelSummary } from "@/lib/api";
import type { NextRequest } from "@/lib/models/requests";
import { useIntelligence } from "@/lib/stores/intelligence";

/**
 * Per-model mode, Continue-session toggle, and AI model choice for the next request. A Continue-session switch holds
 * only until the next run starts, so a fresh session asked for once is continued by the request after.
 */
export function useNextRequest(model: ModelSummary | null): NextRequest {
  const [modes, setModes] = useState<Record<string, ModelMode>>({});
  const [resumes, setResumes] = useState<
    Record<string, { resume: boolean; after: string | null }>
  >({});
  const switched = model && resumes[model.id];
  const mode = (model && modes[model.id]) || model?.last_run?.mode || "shape";
  const intelligence = useIntelligence(model, mode);

  return {
    intelligence,
    mode,
    onMode: (picked) => {
      if (!model) {
        return;
      }
      setModes((current) => ({ ...current, [model.id]: picked }));
      // Back to what the mode starts with, until the person switches it themselves.
      setResumes((current) => {
        const kept = { ...current };
        delete kept[model.id];
        return kept;
      });
    },
    // On only in the mode of the session it would continue, so switching mode starts a fresh session by default.
    resume:
      switched && switched.after === (model?.last_run?.id ?? null)
        ? switched.resume
        : mode === (model?.last_session?.mode ?? mode),
    onResume: (resume) => {
      if (model) {
        setResumes((current) => ({
          ...current,
          [model.id]: { resume, after: model.last_run?.id ?? null },
        }));
      }
    },
  };
}
