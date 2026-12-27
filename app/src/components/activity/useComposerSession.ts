import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type RefObject,
} from "react";

import { openAppFolder, type ModelMode, type ModelSummary } from "@/lib/api";
import { describe } from "@/lib/errors";
import {
  ask,
  NEXT_MODES,
  resumesIn,
  sessionOf,
  stageModelFiles,
  type Handoff,
  type NextRequest,
} from "@/lib/models/requests";
import { defaultPrompt } from "@/lib/references/prompts";
import { useReferences } from "@/lib/references/references";
import type { Intelligence } from "@/lib/stores/intelligence";
import { refreshLibrary, useLibrary } from "@/lib/stores/library";

/** Draft, handoff, reference refilling, mode/session switching, and request submission for Composer. */
export function useComposerSession({
  model,
  models,
  next,
  handoff,
  onTaken,
  startedWith,
  field,
}: {
  model: ModelSummary;
  models: ModelSummary[];
  next: NextRequest;
  handoff: Handoff | null;
  onTaken: (id: number) => void;
  startedWith: string[];
  field: RefObject<HTMLTextAreaElement | null>;
}) {
  const [draft, setDraft] = useState("");
  // Whether the field holds the mode's default prompt as a switch of mode put it in, rather than `draft`.
  const [canned, setCanned] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const references = useReferences(models);
  const { addFiles } = references;
  const { library } = useLibrary();
  // The handoff last put in, which StrictMode's second run of the effect would otherwise put in twice.
  const taken = useRef(0);
  // The references put in for a fresh session, by key, to take out again if the request turns back to continuing.
  const refilled = useRef(new Set<string>());

  useEffect(() => {
    if (
      !handoff ||
      handoff.model !== model.id ||
      handoff.id === taken.current
    ) {
      return;
    }
    taken.current = handoff.id;
    // A default put in holds no draft, so marked views take its place.
    setDraft((current) =>
      [current.trim(), handoff.text].filter(Boolean).join("\n\n"),
    );
    setCanned(false);
    addFiles(handoff.files);
    field.current?.focus();
    onTaken(handoff.id);
  }, [handoff, model.id, addFiles, onTaken, field]);

  const running = model.status === "running";
  const session = sessionOf(model, next);
  // Every mode but shaping has a built model to work out what to do with.
  const unasked = next.mode !== "shape" && !running;
  const preset = unasked
    ? defaultPrompt(
        library,
        next.mode,
        references.items.length > 0 || model.references.length > 0,
      )
    : null;
  const written = canned && preset !== null ? preset : draft;
  const sendable = Boolean(written.trim()) || unasked;
  // Offered only until the person moves on to another mode themselves.
  const offered =
    model.status === "done" && model.built && model.last_run?.mode === next.mode
      ? NEXT_MODES[next.mode]
      : [];

  const write = (text: string) => {
    setDraft(text);
    setCanned(false);
  };

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!sendable || busy) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await ask(model, next, written.trim(), await references.ready());
      void refreshLibrary();
      references.clear();
      refilled.current.clear();
      write("");
    } catch (cause) {
      setError(describe(cause));
    } finally {
      setBusy(false);
    }
  };

  const refill = (continuing: boolean) => {
    const held = [...refilled.current].filter((key) =>
      references.items.some((item) => item.key === key),
    );
    if (continuing) {
      for (const key of held) {
        references.remove(key);
      }
      refilled.current.clear();
      return;
    }
    if (held.length > 0 || startedWith.length === 0) {
      return;
    }
    stageModelFiles(model, startedWith).then(
      (staged) => {
        for (const key of references.addStaged(staged)) {
          refilled.current.add(key);
        }
      },
      (cause: unknown) => setError(describe(cause)),
    );
  };

  const pickMode = (picked: ModelMode) => {
    next.onMode(picked);
    // A switch of mode starts Continue session over.
    const resume = resumesIn(model, picked);
    refill(sessionOf(model, { ...next, mode: picked, resume }).continuing);
    // What the person wrote, or marked views put in, stays.
    if (canned || !draft.trim()) {
      setDraft("");
      setCanned(true);
    }
  };

  const nextPrompt = (mode: ModelMode) =>
    defaultPrompt(library, mode, model.references.length > 0);

  const startNext = async (mode: ModelMode, intelligence: Intelligence) => {
    if (busy) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const setup = { intelligence, mode, resume: resumesIn(model, mode) };
      // A fresh session gets the references the last one started with, as a switch of mode puts in.
      const staged =
        sessionOf(model, setup).continuing || startedWith.length === 0
          ? []
          : await stageModelFiles(model, startedWith);
      await ask(model, setup, nextPrompt(mode) ?? "", {
        uploads: staged.map((file) => file.upload),
      });
      next.onMode(mode);
      void refreshLibrary();
    } catch (cause) {
      setError(describe(cause));
    } finally {
      setBusy(false);
    }
  };

  const editNext = (mode: ModelMode) => {
    pickMode(mode);
    field.current?.focus();
  };

  const pickResume = (resume: boolean) => {
    next.onResume(resume);
    refill(sessionOf(model, { ...next, resume }).continuing);
  };

  const openFolder = () => {
    setError(null);
    openAppFolder("model", model.name).catch((cause: unknown) =>
      setError(describe(cause)),
    );
  };

  return {
    references,
    running,
    session,
    unasked,
    written,
    sendable,
    offered,
    busy,
    problem: error ?? references.error ?? next.intelligence.error,
    write,
    submit,
    pickMode,
    nextPrompt,
    startNext,
    editNext,
    pickResume,
    openFolder,
  };
}
