import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Tooltip } from "@/components/ui/tooltip";

/** Opens or closes every folder at once, in a list or a grid of them. */
export function FolderButtons({
  shown,
  searching,
  onToggleAll,
}: {
  /** Whether each folder that shows is open. */
  shown: boolean[];
  /** A search has every folder open until it ends, so none can be closed. */
  searching: boolean;
  onToggleAll: (open: boolean) => void;
}) {
  return (
    <>
      <Tooltip content="Expand all">
        <Button
          size="sm"
          icon
          aria-label="Expand all"
          disabled={searching || shown.every((open) => open)}
          onClick={() => onToggleAll(true)}
        >
          <Icon name="expand-all" />
        </Button>
      </Tooltip>
      <Tooltip content="Collapse all">
        <Button
          size="sm"
          icon
          aria-label="Collapse all"
          disabled={searching || !shown.some((open) => open)}
          onClick={() => onToggleAll(false)}
        >
          <Icon name="collapse-all" />
        </Button>
      </Tooltip>
    </>
  );
}
