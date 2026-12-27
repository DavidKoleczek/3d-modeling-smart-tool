import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Elapsed } from "@/components/ui/status-mark";
import { GLB, type ModelListing, type ModelSummary } from "@/lib/api";
import { pastelFor } from "@/lib/models/naming";
import { baseName } from "@/lib/paths";
import { useDelayed } from "@/lib/time";

/** Empty, loading, unbuilt, and load-failure states shown in the viewport when no 3D scene is ready. */
export function ViewportEmptyState({
  listing,
  model,
  showing,
  failure,
  onNew,
}: {
  listing: ModelListing | null;
  model: ModelSummary | null;
  showing: boolean;
  failure: string | null;
  onNew: () => void;
}) {
  const loading = useDelayed(Boolean(model?.built) && !showing && !failure);
  const looking = useDelayed(listing === null);

  if (listing === null) {
    return (
      looking && (
        <div className="m-auto flex items-center gap-2 mono-annotation text-ink-muted">
          <LoadingMark size={12} />
          Looking for models
        </div>
      )
    );
  }
  if (listing.models.length === 0) {
    return (
      <EmptyState
        className="flex-1"
        measure="0 models"
        tile={<Icon name="model" size={24} />}
        tileClassName="bg-pastel-blue"
        title="Start with a description"
        action={
          <>
            <Button
              variant="primary"
              size="lg"
              onClick={onNew}
              className="mt-2"
            >
              <Icon name="add" size={20} />
              New model
            </Button>
            <p className="text-caption text-ink-muted">
              Or ask your agent to make one.
            </p>
          </>
        }
      >
        Describe a model, add reference images if you have them, and watch it
        being built here.
      </EmptyState>
    );
  }
  if (model === null) {
    return (
      <EmptyState
        className="flex-1"
        tile={<Icon name="model" size={24} />}
        tileClassName="bg-pastel-stone"
        title="Pick a model"
      >
        Choose one of your models to see it here.
      </EmptyState>
    );
  }
  if (!model.built) {
    return model.status === "running" ? (
      <EmptyState
        className="flex-1"
        measure={
          <>
            Working ·{" "}
            <Elapsed
              since={model.last_run?.started ?? model.updated}
              className="text-inherit"
            />
          </>
        }
        tile={<Icon name="model" size={24} />}
        tileClassName={pastelFor(model.name)}
        title={`Building ${baseName(model.name)}`}
      >
        It shows here as soon as the first version is built. Follow along in
        Activity.
      </EmptyState>
    ) : (
      <EmptyState
        className="flex-1"
        tile={<Icon name="model" size={24} />}
        tileClassName={pastelFor(model.name)}
        title={`${baseName(model.name)} isn't built yet`}
      >
        {model.status === null
          ? "Describe it in Activity, and it shows here once the first version is built."
          : `Its last run ended before it made a ${GLB}. Ask for a change in Activity to try again.`}
      </EmptyState>
    );
  }
  if (!showing) {
    return failure ? (
      <EmptyState
        className="flex-1"
        tile={<Icon name="warning" size={24} />}
        tileClassName="bg-danger-soft text-danger"
        title={`Couldn't show ${baseName(model.name)}`}
      >
        {failure}
      </EmptyState>
    ) : (
      loading && (
        <div className="m-auto flex items-center gap-2 mono-annotation text-ink-muted">
          <LoadingMark size={12} />
          Loading {baseName(model.name)}
        </div>
      )
    );
  }
  return null;
}
