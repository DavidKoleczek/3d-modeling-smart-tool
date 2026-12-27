import { useState } from "react";

import { AgentsSection } from "@/components/settings/AgentsSection";
import { GlobalSettingsRow } from "@/components/settings/GlobalSettingsRow";
import { SkillDialog } from "@/components/settings/SkillDialog";
import {
  ThisComputerSection,
  UpdateSection,
} from "@/components/settings/WindowsAppSection";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Kbd } from "@/components/ui/kbd";
import { Notice } from "@/components/ui/notice";
import {
  Popover,
  PopoverClose,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { Segmented } from "@/components/ui/segmented";
import { Tooltip } from "@/components/ui/tooltip";
import type { AppSettings } from "@/lib/api";
import { APP_NAME, DOCUMENTATION, VERSION } from "@/lib/host/brand";
import { app } from "@/lib/host/host";
import {
  resetLayout,
  updateSettings,
  useSettings,
} from "@/lib/stores/settings";
import { refreshWindowsApp, useWindowsApp } from "@/lib/stores/windowsApp";

// A host that serves no version still gets the app's name there.
const VERSION_LABEL = VERSION ? `${APP_NAME} ${VERSION}` : APP_NAME;
const ROW =
  "flex h-7 w-full cursor-default items-center gap-2 rounded-sm px-2 text-left whitespace-nowrap hover:bg-hover";

/** What is about the app itself: its theme, its agents, its global settings' folder, its keys, its layout, and its docs. */
export function SettingsMenu({ onShortcuts }: { onShortcuts?: () => void }) {
  const { settings, error } = useSettings();
  const documentation = DOCUMENTATION;
  const set = (change: Partial<AppSettings>) =>
    updateSettings((current) => ({ ...current, ...change }));
  // Only when the Windows app is what started the server.
  const windowsApp = useWindowsApp();
  const newer = windowsApp?.update ?? null;
  const title =
    newer === null ? "Settings" : `Settings. Version ${newer} is available.`;
  const [open, setOpen] = useState(false);
  // Outside the menu, which closes as the dialog opens.
  const [choosingSkill, setChoosingSkill] = useState(false);

  return (
    <>
      <Popover
        open={open}
        onOpenChange={(opening) => {
          setOpen(opening);
          // It changes from its own menu too.
          if (opening && windowsApp) {
            void refreshWindowsApp();
          }
        }}
      >
        <Tooltip content={title}>
          <PopoverTrigger
            render={
              <Button size="sm" icon aria-label={title} className="relative" />
            }
          >
            <Icon name="sliders" />
            {newer !== null && (
              <span className="absolute top-0.5 right-0.5 size-1.5 rounded-full bg-accent" />
            )}
          </PopoverTrigger>
        </Tooltip>
        <PopoverContent label="Settings" className="w-75">
          <div className="px-2 pt-2 pb-2.5">
            <p className="mb-1.5 text-label text-ink-muted">Theme</p>
            <Segmented
              label="Theme"
              size="sm"
              full
              value={settings.theme}
              onChange={(theme) => set({ theme })}
              options={[
                { value: "system", label: "System", icon: "monitor" },
                { value: "light", label: "Light", icon: "sun" },
                { value: "dark", label: "Dark", icon: "moon" },
              ]}
            />
          </div>
          <AgentsSection windowsApp={windowsApp} />
          {windowsApp && (
            <ThisComputerSection
              windowsApp={windowsApp}
              onChooseSkill={() => {
                setOpen(false);
                setChoosingSkill(true);
              }}
            />
          )}
          <GlobalSettingsRow />
          {error && <Notice className="mx-1 mb-1">{error}</Notice>}
          <hr className="-mx-1 my-1 border-line" />
          {onShortcuts && (
            <>
              <PopoverClose className={ROW} onClick={onShortcuts}>
                <span className="flex-1">Keyboard shortcuts</span>
                <Kbd>?</Kbd>
              </PopoverClose>
              <button type="button" className={ROW} onClick={resetLayout}>
                Reset layout
              </button>
            </>
          )}
          {documentation && (
            <button
              type="button"
              className={ROW}
              onClick={() => void app.openLink({ url: documentation })}
            >
              <span className="flex-1">Documentation</span>
              <Icon name="link-out" className="text-ink-muted" />
            </button>
          )}
          <hr className="-mx-1 my-1 border-line" />
          {windowsApp ? (
            <UpdateSection
              windowsApp={windowsApp}
              versionLabel={VERSION_LABEL}
            />
          ) : (
            <p className="flex h-6 items-center px-2 mono-annotation text-ink-muted">
              {VERSION_LABEL}
            </p>
          )}
        </PopoverContent>
      </Popover>
      {choosingSkill && windowsApp && (
        <SkillDialog
          installed={windowsApp.skill !== null}
          installedMode={windowsApp.skill?.mode ?? "symlink"}
          onClose={() => setChoosingSkill(false)}
        />
      )}
    </>
  );
}
