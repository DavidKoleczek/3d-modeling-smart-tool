import { Fragment } from "react";

import { CheckedEntry } from "@/components/activity/CheckedEntry";
import { Message } from "@/components/activity/Message";
import { RunDivider } from "@/components/activity/RunDivider";
import { RunResult } from "@/components/activity/RunResult";
import { StepBlock } from "@/components/activity/StepBlock";
import { Icon } from "@/components/ui/icon";
import { Markdown } from "@/components/ui/markdown";
import type { Run } from "@/lib/activity/runs";
import type { ModelSummary } from "@/lib/api";
import type { Intelligence } from "@/lib/stores/intelligence";
import { timeOfDay } from "@/lib/time";

/** Renders every run's divider and ordered activity blocks for the model in view. */
export function RunBlocks({
  runs,
  model,
  intelligence,
  toggled,
  onToggle,
}: {
  runs: Run[];
  model: ModelSummary;
  intelligence: Intelligence;
  toggled: Record<string, boolean>;
  onToggle: (key: string, open: boolean) => void;
}) {
  return (
    <>
      {runs.map((run) => (
        <Fragment key={run.id}>
          <RunDivider run={run} intelligence={intelligence} />
          {run.blocks.map((block, index) => {
            switch (block.kind) {
              case "message":
                return (
                  <Message key={index} entry={block.entry} model={model.name} />
                );
              case "said":
                return (
                  <li key={index} className="shrink-0">
                    <Markdown>{block.entry.text}</Markdown>
                  </li>
                );
              case "steps": {
                const open = toggled[block.key] ?? block.latest;
                return (
                  <StepBlock
                    key={block.key}
                    model={model}
                    calls={block.calls}
                    started={block.started}
                    finished={block.finished}
                    state={block.state}
                    open={open}
                    onToggle={() => onToggle(block.key, !open)}
                  />
                );
              }
              case "rebuilt":
                return (
                  <li
                    key={`rebuilt-${index}`}
                    className="flex shrink-0 items-center gap-1.5 mono-annotation text-ink-muted"
                  >
                    <Icon name="check" />
                    Rebuilt {timeOfDay(block.time, true)}
                  </li>
                );
              case "checked":
                return <CheckedEntry key={index} entry={block.entry} />;
              case "ended":
                return (
                  <RunResult
                    key={index}
                    status={block.status}
                    started={run.started}
                    ended={block.entry.time}
                    error={
                      typeof block.entry.data.error === "string"
                        ? block.entry.data.error
                        : null
                    }
                    files={
                      (block.entry.data.files as string[] | undefined) ?? []
                    }
                  />
                );
            }
          })}
        </Fragment>
      ))}
    </>
  );
}
