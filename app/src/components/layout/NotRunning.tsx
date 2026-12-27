import { Icon } from "@/components/ui/icon";
import { APP_NAME } from "@/lib/host/brand";
import { useOnline } from "@/lib/host/online";

/** That the app's server does not answer, for as long as it does not; its icon alone when narrow. */
export function NotRunning({ compact }: { compact: boolean }) {
  return (
    !useOnline() && (
      <p
        title={`${APP_NAME} is not running. Start it again to reconnect.`}
        className="flex shrink-0 items-center gap-1 px-1 text-caption text-danger"
      >
        <Icon name="warning" label={compact ? "Not running" : undefined} />
        {!compact && "Not running"}
      </p>
    )
  );
}
