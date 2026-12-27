import { AlertDialog } from "@base-ui/react/alert-dialog";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { APP_NAME } from "@/lib/host/brand";
import { useReturning } from "@/lib/stores/windowsApp";

/**
 * Over everything once the app's server stops answering, since little works without it. Closing it leaves the app to
 * use as it is, with what needs the server waiting for it.
 */
export function Disconnected({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  // It comes back by itself then, and the page loads again.
  const returning = useReturning();
  return (
    <AlertDialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <AlertDialog.Portal>
        <AlertDialog.Backdrop className="fixed inset-0 z-50 bg-scrim backdrop-grayscale transition-opacity data-ending-style:opacity-0 data-starting-style:opacity-0" />
        <AlertDialog.Viewport className="fixed inset-0 z-50 grid place-items-center p-4">
          <AlertDialog.Popup className="relative flex w-full max-w-90 flex-col items-center gap-3 rounded-xl bg-raised px-8 py-7 text-center text-ink shadow-popover transition-[opacity,scale] outline-none data-ending-style:scale-98 data-ending-style:opacity-0 data-starting-style:scale-98 data-starting-style:opacity-0">
            <AlertDialog.Close
              render={
                <Button
                  size="sm"
                  icon
                  aria-label="Close"
                  className="absolute top-2.5 right-2.5"
                />
              }
            >
              <Icon name="close" />
            </AlertDialog.Close>
            {returning ? (
              <LoadingMark size={48} />
            ) : (
              <span className="grid size-12 place-items-center rounded-xl bg-danger-soft text-danger">
                <Icon name="warning" size={24} />
              </span>
            )}
            <div className="flex flex-col gap-1">
              <AlertDialog.Title className="text-title">
                {returning
                  ? `Updating ${APP_NAME}`
                  : `${APP_NAME} is not running`}
              </AlertDialog.Title>
              <AlertDialog.Description className="text-ink-muted">
                {returning
                  ? "This page loads again once it is back."
                  : "Start it again to reconnect."}
              </AlertDialog.Description>
            </div>
          </AlertDialog.Popup>
        </AlertDialog.Viewport>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
