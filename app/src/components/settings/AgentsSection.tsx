import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Notice } from "@/components/ui/notice";
import {
  listAgentProviders,
  type AgentProviderStatus,
  type WindowsApp,
} from "@/lib/api";
import { describe } from "@/lib/errors";
import { APP_NAME, DOCUMENTATION } from "@/lib/host/brand";
import { app } from "@/lib/host/host";
import { providerLabel } from "@/lib/stores/intelligence";
import { addAgentProvider } from "@/lib/stores/windowsApp";

/** How an agent provider stands, for the person. */
function standing(provider: AgentProviderStatus): string {
  if (provider.signed_in) {
    return `Signed in with ${provider.signed_in_with}`;
  }
  return provider.installed ? "Not signed in" : "Not installed";
}

/**
 * The agents the app's runs can use and how each is signed in, with the docs on signing in for one that is not, read
 * each time Settings opens.
 */
export function AgentsSection({
  windowsApp,
}: {
  windowsApp: WindowsApp | null;
}) {
  const [providers, setProviders] = useState<AgentProviderStatus[] | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);
  // The agent provider the Windows app is installing, which ends this server and starts it again once done.
  const [installing, setInstalling] = useState<string | null>(null);
  const documentation = DOCUMENTATION;

  const install = (agentProvider: string) => {
    setError(null);
    setInstalling(agentProvider);
    addAgentProvider(agentProvider).catch((cause: unknown) => {
      setInstalling(null);
      setError(describe(cause));
    });
  };

  useEffect(() => {
    let current = true;
    listAgentProviders().then(
      (listed) => current && setProviders(listed),
      (cause: unknown) =>
        current && setError(`Could not check the agents. ${describe(cause)}`),
    );
    return () => {
      current = false;
    };
  }, []);

  return (
    <div className="px-2 pt-2 pb-2.5">
      <p className="mb-1.5 text-label text-ink-muted">Agents</p>
      {providers === null && !error && (
        <p className="text-caption text-ink-muted">Checking...</p>
      )}
      <div className="flex flex-col gap-1.5">
        {providers?.map((provider) => (
          <div
            key={provider.agent_provider}
            className="flex min-h-8 items-center gap-2"
          >
            <span className="min-w-0 flex-1">
              <span className="block">
                {providerLabel(provider.agent_provider)}
              </span>
              <span
                className="block truncate text-caption text-ink-muted"
                title={provider.problem ?? undefined}
              >
                {standing(provider)}
              </span>
            </span>
            {provider.installed && !provider.signed_in && documentation && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => void app.openLink({ url: documentation })}
              >
                How to sign in
                <Icon name="link-out" className="text-ink-muted" />
              </Button>
            )}
            {!provider.installed && windowsApp && (
              <Button
                size="sm"
                variant="secondary"
                disabled={installing !== null}
                title={`Install the tool again with ${providerLabel(provider.agent_provider)}`}
                onClick={() => install(provider.agent_provider)}
              >
                Install
              </Button>
            )}
          </div>
        ))}
      </div>
      {installing && (
        <p role="status" className="mt-1 text-caption text-ink-muted">
          Installing {providerLabel(installing)}. {APP_NAME} closes, and this
          page loads again once it is back.
        </p>
      )}
      {error && <Notice className="mt-1">{error}</Notice>}
    </div>
  );
}
