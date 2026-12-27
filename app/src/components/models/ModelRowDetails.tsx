import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Elapsed } from "@/components/ui/status-mark";
import type { ModelSummary } from "@/lib/api";
import { failed, statusLabel } from "@/lib/models/naming";
import { MODE_LABELS } from "@/lib/models/requests";
import { ago } from "@/lib/time";

// The detail columns, each showing once the pane is wide enough to leave the name room.
const CHANGED_COL = "hidden w-26 shrink-0 text-right @[280px]:block";
const STAGE_COL = "hidden w-12 shrink-0 text-right @[360px]:block";

/** Sticky header row for the model list in details view. */
export function ModelColumnsHeader() {
  return (
    <div
      role="none"
      className="sticky top-0 z-10 mb-0.5 hidden h-6 items-center gap-2 border-b border-line bg-panel pr-2 pl-6.5 mono-annotation text-ink-muted @[280px]:flex"
    >
      <span className="min-w-10 flex-1 truncate">Name</span>
      <span className={STAGE_COL}>Stage</span>
      <span className={CHANGED_COL}>Changed</span>
    </div>
  );
}

/** How a model stands, when its last run did not end as it should. */
export function ModelTrouble({ model }: { model: ModelSummary }) {
  return failed(model.status) ? (
    <Icon
      name="warning"
      label={statusLabel(model.status)}
      className="text-danger"
    />
  ) : null;
}

/** What follows a model's name in its line: how it stands, then its details as the pane widens. */
export function ModelRowDetails({ model }: { model: ModelSummary }) {
  if (model.status === "running" && model.last_run) {
    return (
      <span className="flex shrink-0 items-center gap-1.5">
        <LoadingMark />
        <Elapsed since={model.last_run.started} />
      </span>
    );
  }
  return (
    <>
      <ModelTrouble model={model} />
      <span className="contents mono-annotation text-ink-muted">
        <span className={STAGE_COL}>
          {model.last_run && MODE_LABELS[model.last_run.mode]}
        </span>
        <span className={CHANGED_COL}>{ago(model.updated)}</span>
      </span>
    </>
  );
}
