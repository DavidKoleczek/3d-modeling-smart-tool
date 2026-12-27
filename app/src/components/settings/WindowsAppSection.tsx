import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { Switch } from "@/components/ui/switch";
import type { WindowsApp } from "@/lib/api";
import { describe } from "@/lib/errors";
import {
  lookForUpdate,
  setStartAtSignIn,
  update,
} from "@/lib/stores/windowsApp";

/** Who the Agent Skill is installed for, as the skills CLI names them. */
function skillFor(names: string[]): string {
  if (names.length === 0) {
    return "In the shared folder only";
  }
  return names.length > 2
    ? `For ${names[0]}, ${names[1]}, and ${names.length - 2} more`
    : `For ${names.join(" and ")}`;
}

/** What the Windows app keeps, since it is about how the app starts, and its Agent Skill. */
export function ThisComputerSection({
  windowsApp,
  onChooseSkill,
}: {
  windowsApp: WindowsApp;
  onChooseSkill: () => void;
}) {
  const [problem, setProblem] = useState<string | null>(null);
  const skill = windowsApp.skill;

  const changeStartAtSignIn = (on: boolean) => {
    setProblem(null);
    setStartAtSignIn(on).catch((cause: unknown) => setProblem(describe(cause)));
  };

  return (
    <div className="px-2 pt-2 pb-2.5">
      <p className="mb-1.5 text-label text-ink-muted">This computer</p>
      <Switch
        className="flex h-7"
        checked={windowsApp.start_at_sign_in}
        onChange={changeStartAtSignIn}
      >
        Start when I sign in
      </Switch>
      <div className="mt-1.5 flex items-center gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-label">Agent Skill</p>
          <p className="text-caption text-ink-muted">
            {skill
              ? skillFor(skill.agents)
              : "Teaches your agents to create and edit 3D models."}
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={onChooseSkill}>
          {skill ? "Change" : "Install"}
        </Button>
      </div>
      {problem && <Notice className="mt-1.5">{problem}</Notice>}
    </div>
  );
}

/** This version, with the newer one the Windows app has found, or a look for one. */
export function UpdateSection({
  windowsApp,
  versionLabel,
}: {
  windowsApp: WindowsApp;
  versionLabel: string;
}) {
  const [checking, setChecking] = useState(false);
  const [looked, setLooked] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const check = () => {
    setProblem(null);
    setChecking(true);
    lookForUpdate()
      .then(() => setLooked(true))
      .catch((cause: unknown) => setProblem(describe(cause)))
      .finally(() => setChecking(false));
  };
  const install = () => {
    setProblem(null);
    update().catch((cause: unknown) => setProblem(describe(cause)));
  };

  const version = windowsApp.update;
  return (
    <div className="px-2 pb-1">
      <div className="flex h-6 items-center gap-2">
        <p className="flex-1 mono-annotation text-ink-muted">{versionLabel}</p>
        {version === null && (
          <Button
            variant="secondary"
            size="sm"
            disabled={checking}
            onClick={check}
          >
            {checking ? "Checking..." : "Check for updates"}
          </Button>
        )}
      </div>
      {version === null ? (
        looked &&
        !checking && (
          <p
            role="status"
            className="mt-1 text-right text-caption text-ink-muted"
          >
            This is the newest version.
          </p>
        )
      ) : windowsApp.updating ? (
        <p role="status" className="flex h-6 items-center text-label">
          Updating to {version}...
        </p>
      ) : (
        <div className="mt-1 flex items-center gap-2">
          <span className="size-1.5 shrink-0 rounded-full bg-accent" />
          <p className="flex-1 text-label">Version {version} is available.</p>
          <Button variant="primary" size="sm" onClick={install}>
            Update
          </Button>
        </div>
      )}
      {problem && <Notice className="mt-1.5">{problem}</Notice>}
    </div>
  );
}
