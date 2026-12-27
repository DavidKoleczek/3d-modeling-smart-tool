import { useEffect, useState } from "react";

import {
  checkModel,
  readCheck,
  type ModelCheck,
  type ModelSummary,
} from "@/lib/api";
import { describe } from "@/lib/errors";

/** The model's latest check, read again whenever a new one is written, and a way to run the checks again. */
export function useCheck(model: ModelSummary): {
  report: ModelCheck | null;
  error: string | null;
  checking: boolean;
  run: () => void;
} {
  const { name, checked } = model;
  const key = JSON.stringify([name, checked]);
  const [read, setRead] = useState<{
    key: string;
    report: ModelCheck | null;
    error: string | null;
  } | null>(null);
  // The model a check started here is running on, and why the last one it ran failed.
  const [checking, setChecking] = useState<string | null>(null);
  const [failed, setFailed] = useState<{ name: string; text: string } | null>(
    null,
  );

  useEffect(() => {
    if (checked === null) {
      return;
    }
    let current = true;
    readCheck(name).then(
      (report) => current && setRead({ key, report, error: null }),
      (cause: unknown) =>
        current && setRead({ key, report: null, error: describe(cause) }),
    );
    return () => {
      current = false;
    };
  }, [name, checked, key]);

  const run = () => {
    setChecking(name);
    setFailed(null);
    // The new report shows once the model's summary says it was written.
    checkModel(name)
      .catch((cause: unknown) => setFailed({ name, text: describe(cause) }))
      .finally(() =>
        setChecking((current) => (current === name ? null : current)),
      );
  };

  const shown = read?.key === key ? read : null;
  return {
    report: shown?.report ?? null,
    error: failed?.name === name ? failed.text : (shown?.error ?? null),
    checking: checking === name,
    run,
  };
}
