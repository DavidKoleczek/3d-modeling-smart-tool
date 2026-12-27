import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import type { ModelSummary } from "@/lib/api";
import { describe } from "@/lib/errors";
import type { Entry } from "@/lib/explorer/tree";
import { baseName, within } from "@/lib/paths";

const SHOWN = 8;

/** Asks before deleting models and folders, saying what goes with them, and shows what refused it. */
export function ConfirmDelete({
  asked,
  open,
  models,
  onConfirm,
  onClose,
}: {
  /** The models and folders to delete, none of them inside another. */
  asked: Entry[];
  open: boolean;
  models: ModelSummary[];
  /** Resolves once they are gone, and rejects with what refused it. */
  onConfirm: (asked: Entry[]) => Promise<void>;
  onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  if (asked.length === 0) {
    return null;
  }
  const going = models.filter((model) =>
    asked.some((entry) => within(model.name, entry.path)),
  );
  // Deleting stops the runs working on the models first.
  const working = going.filter((model) => model.status === "running");
  const [first] = asked;
  const alone = asked.length === 1;
  const counted = going.length === 1 ? "1 model" : `${going.length} models`;

  const confirm = async () => {
    setBusy(true);
    setFailure(null);
    try {
      await onConfirm(asked);
    } catch (cause) {
      setFailure(describe(cause));
    } finally {
      setBusy(false);
    }
  };
  const close = () => {
    setFailure(null);
    onClose();
  };

  const action = working.length > 0 ? "Stop and delete" : "Delete";
  const doing = working.length > 0 ? "Stopping and deleting..." : "Deleting...";

  return (
    <Dialog
      open={open}
      onOpenChange={(opened) => {
        // A delete under way finishes either way, so the dialog stays to say how it went.
        if (!opened && !busy) {
          close();
        }
      }}
    >
      <DialogContent
        title={
          alone
            ? `Delete ${baseName(first.path)}?`
            : `Delete ${asked.length} items?`
        }
        initialFocus={cancel}
        className="sm:max-w-110"
      >
        <div className="flex min-h-0 flex-col gap-3 overflow-y-auto px-5 py-4 text-body">
          {alone && !first.folder ? (
            <p>
              This deletes its folder and everything in it: its model.py,
              model.glb, renders, references, checks, and agent sessions. It
              can't be undone.
            </p>
          ) : going.length === 0 ? (
            <p>
              {alone ? "There are no models in it." : "No models are in them."}
            </p>
          ) : (
            <>
              <p>
                This deletes {counted}, with everything kept for{" "}
                {going.length === 1 ? "it" : "each"}: model.py, model.glb,
                renders, references, checks, and agent sessions. It can't be
                undone.
              </p>
              <ul className="flex flex-col gap-0.5 mono-annotation text-ink-muted">
                {going.slice(0, SHOWN).map((model) => (
                  <li key={model.id} className="truncate">
                    {model.name}
                  </li>
                ))}
                {going.length > SHOWN && (
                  <li>and {going.length - SHOWN} more</li>
                )}
              </ul>
            </>
          )}
          {working.length > 0 && (
            <Notice tone="neutral" icon="stop">
              {working.length === 1
                ? `An agent is working on ${alone && !first.folder ? "it" : baseName(working[0].name)}. Deleting stops it first.`
                : `Agents are working on ${working.length} of them. Deleting stops them first.`}
            </Notice>
          )}
          {failure && <Notice>{failure}</Notice>}
        </div>
        <DialogFooter>
          <span className="flex-1" />
          <Button
            ref={cancel}
            variant="secondary"
            size="lg"
            disabled={busy}
            onClick={close}
          >
            Cancel
          </Button>
          <Button
            variant="danger"
            size="lg"
            disabled={busy}
            onClick={() => void confirm()}
          >
            {busy && <LoadingMark />}
            {busy ? doing : action}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
