import {
  AppBridge,
  RESOURCE_MIME_TYPE,
  buildAllowAttribute,
  type McpUiResourcePermissions,
  type McpUiSandboxProxyReadyNotification,
  type McpUiTheme,
} from "@modelcontextprotocol/ext-apps/app-bridge";
import { EXTENSION_ID } from "@modelcontextprotocol/ext-apps/server";
import {
  Client,
  SdkHttpError,
  StreamableHTTPClientTransport,
} from "@modelcontextprotocol/client";

import { RELOAD_ONCE_RESTARTED } from "../src/lib/host/restart";
import { QuietPostMessageTransport } from "../src/lib/host/transport";

const HOST = { name: "3D Modeling browser host", version: "1.0.0" };
const VIEW_URI = "ui://modeling-3d/app";
const SANDBOX_ATTRIBUTE = "allow-scripts allow-same-origin allow-forms";
const PROXY_READY: McpUiSandboxProxyReadyNotification["method"] =
  "ui/notifications/sandbox-proxy-ready";
// The view times each of its calls and cancels one that takes too long, so a day is only to keep the SDK from ending
// one after its own minute.
const CALL_TIMEOUT_MS = 86_400_000;

const darkScheme = window.matchMedia("(prefers-color-scheme: dark)");
const theme = (): McpUiTheme => (darkScheme.matches ? "dark" : "light");
const containerDimensions = () => ({
  width: window.innerWidth,
  height: window.innerHeight,
});

function sandboxUrl(): URL {
  // Each run of the server picks the sandbox's port anew, and fills it in.
  const port = document
    .querySelector<HTMLMetaElement>('meta[name="modeling-3d-sandbox-port"]')
    ?.content.trim();
  if (!port || !/^\d+$/.test(port)) {
    throw new Error(
      "This page was not served by `modeling-3d app`, so it has no sandbox to load the view in.",
    );
  }
  // Same hostname as this page, other port: a different origin, as the MCP Apps spec requires of a web host.
  return new URL(
    `${location.protocol}//${location.hostname}:${port}/sandbox.html`,
  );
}

async function connect(): Promise<Client> {
  const client = new Client(HOST, {
    capabilities: {
      extensions: { [EXTENSION_ID]: { mimeTypes: [RESOURCE_MIME_TYPE] } },
    },
  });
  await client.connect(
    new StreamableHTTPClientTransport(new URL("/mcp", location.href)),
  );
  return client;
}

// Whether the view said that the server is about to end and come back as another install.
let reloadsOnceRestarted = false;

/**
 * Sends requests over `first`, until the server was stopped and started again. It then refuses the session it does not
 * know, having done nothing, so the request is sent again in a new one. A server of another version has another view,
 * and one the view said would be another install has other agent providers, so the page loads again then.
 */
function requester(first: Client) {
  const version = first.getServerVersion()?.version;
  let current = Promise.resolve(first);
  return async function send<Answer>(
    request: (client: Client) => Promise<Answer>,
  ): Promise<Answer> {
    const sent = current;
    try {
      return await request(await sent);
    } catch (cause) {
      if (!(cause instanceof SdkHttpError && cause.status === 404)) {
        throw cause;
      }
      // Every request on its way is refused, and the first makes the session for them all.
      if (current === sent) {
        const next = connect();
        current = next;
        next.then(
          (client) => {
            if (
              reloadsOnceRestarted ||
              client.getServerVersion()?.version !== version
            ) {
              location.reload();
            }
          },
          () => {
            current = sent;
          },
        );
      }
      return request(await current);
    }
  };
}

async function readView(
  client: Client,
): Promise<{ html: string; permissions?: McpUiResourcePermissions }> {
  const { contents } = await client.readResource({ uri: VIEW_URI });
  const [content] = contents;
  if (contents.length !== 1 || content.mimeType !== RESOURCE_MIME_TYPE) {
    throw new Error(
      `${VIEW_URI} is not a single ${RESOURCE_MIME_TYPE} resource.`,
    );
  }
  const html = "blob" in content ? atob(content.blob) : content.text;
  const permissions = (
    content._meta?.ui as { permissions?: McpUiResourcePermissions } | undefined
  )?.permissions;
  return { html, permissions };
}

function loadSandbox(
  url: URL,
  permissions?: McpUiResourcePermissions,
): Promise<HTMLIFrameElement> {
  const iframe = document.createElement("iframe");
  iframe.title = "3D Modeling";
  iframe.setAttribute("sandbox", SANDBOX_ATTRIBUTE);
  const allow = buildAllowAttribute(permissions);
  if (allow) {
    iframe.setAttribute("allow", allow);
  }
  const ready = new Promise<HTMLIFrameElement>((resolve) => {
    const listener = ({ source, data }: MessageEvent) => {
      if (source === iframe.contentWindow && data?.method === PROXY_READY) {
        window.removeEventListener("message", listener);
        resolve(iframe);
      }
    };
    window.addEventListener("message", listener);
  });
  iframe.src = url.href;
  document.body.append(iframe);
  return ready;
}

function createBridge(client: Client): AppBridge {
  const capabilities = client.getServerCapabilities();
  const bridge = new AppBridge(
    // Given a client, it would forward to that one alone.
    null,
    HOST,
    {
      openLinks: {},
      serverTools: capabilities?.tools,
      serverResources: capabilities?.resources,
    },
    {
      // No style variables, so the view keeps its own bundled font and palette.
      hostContext: {
        theme: theme(),
        platform: "web",
        displayMode: "fullscreen",
        availableDisplayModes: ["fullscreen"],
        containerDimensions: containerDimensions(),
      },
    },
  );
  const send = requester(client);
  bridge.oncalltool = (params, { mcpReq }) =>
    send((to) =>
      to.request(
        { method: "tools/call", params },
        { signal: mcpReq.signal, timeout: CALL_TIMEOUT_MS },
      ),
    );
  bridge.onreadresource = (params, { mcpReq }) =>
    send((to) =>
      to.request(
        { method: "resources/read", params },
        { signal: mcpReq.signal, timeout: CALL_TIMEOUT_MS },
      ),
    );
  bridge.onopenlink = async ({ url }) => {
    window.open(url, "_blank", "noopener,noreferrer");
    return {};
  };
  // The view fills the window and scrolls itself, so its reported size changes nothing here.
  bridge.onsizechange = () => {};
  darkScheme.addEventListener("change", () =>
    bridge.sendHostContextChange({ theme: theme() }),
  );
  window.addEventListener("resize", () =>
    bridge.sendHostContextChange({
      containerDimensions: containerDimensions(),
    }),
  );
  return bridge;
}

function showStatus(text: string) {
  const status = document.getElementById("status")!;
  status.textContent = text;
  status.hidden = false;
}

async function main(): Promise<void> {
  const client = await connect();
  const view = await readView(client);
  const iframe = await loadSandbox(sandboxUrl(), view.permissions);

  window.addEventListener("message", ({ source, data }) => {
    if (
      source === iframe.contentWindow &&
      data?.type === RELOAD_ONCE_RESTARTED
    ) {
      reloadsOnceRestarted = true;
    }
  });
  const bridge = createBridge(client);
  const initialized = new Promise<void>((resolve) => {
    bridge.oninitialized = () => resolve();
  });
  await bridge.connect(
    new QuietPostMessageTransport(iframe.contentWindow!, iframe.contentWindow!),
  );
  await bridge.sendSandboxResourceReady(view);
  await initialized;
  // The app fills the page, so its keyboard shortcuts work without a click into it first.
  iframe.focus();
}

main().catch((cause: unknown) => {
  showStatus(
    `Could not open the app. ${cause instanceof Error ? cause.message : String(cause)} Check that what served it, \`modeling-3d app\` or an agent session, is still running, then reload.`,
  );
  document.querySelector("iframe")?.remove();
});
