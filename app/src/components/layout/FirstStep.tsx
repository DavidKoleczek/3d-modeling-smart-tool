import { NotRunning } from "@/components/layout/NotRunning";
import { AppMark, Wordmark } from "@/components/layout/Wordmark";
import { WorkspacePicker } from "@/components/layout/WorkspacePicker";
import { SettingsMenu } from "@/components/settings/SettingsMenu";
import { useBreakpoint } from "@/lib/layout";
import { cn } from "@/lib/utils";

/** Picking a workspace, in place of everything else, until the app shows one. */
export function FirstStep({ fullscreen }: { fullscreen: boolean }) {
  const [root, breakpoint] = useBreakpoint();
  return (
    <div
      ref={root}
      className={cn(
        "flex flex-col overflow-hidden bg-canvas text-ink",
        fullscreen ? "h-dvh" : "h-[560px]",
      )}
    >
      <header className="flex h-11 shrink-0 items-center gap-2 border-b border-line bg-panel pr-2 pl-3">
        {breakpoint === "narrow" ? (
          <AppMark />
        ) : (
          <h1 className="flex shrink-0 items-center">
            <Wordmark />
          </h1>
        )}
        <span className="flex-1" />
        <NotRunning compact={breakpoint === "narrow"} />
        <SettingsMenu />
      </header>
      <main className="flex min-h-0 flex-1 justify-center overflow-y-auto px-4 py-8">
        <section
          aria-labelledby="choose-workspace"
          className="w-full max-w-110"
        >
          <h2 id="choose-workspace" className="text-title">
            Choose a workspace
          </h2>
          <p className="mt-1 mb-4 text-ink-muted">
            Your project's top-level folder. The app keeps its models in the
            folder's .modeling-3d.
          </p>
          <WorkspacePicker />
        </section>
      </main>
    </div>
  );
}
