export const SITE_NAME = "3D Modeling";
export const SITE_TAGLINE =
  "Describe a 3D model. Watch it get built. Point at what to change.";

export const REPO_URL = "https://github.com/DavidKoleczek/3d-modeling-smart-tool";
export const DOCS_URL = `${REPO_URL}/blob/main/docs/01-index.md`;
export const RELEASES_URL = `${REPO_URL}/releases/latest`;
export const AMPLIFIER_SMART_TOOLS_URL =
  "https://microsoft.github.io/amplifier-smart-tools/";
export const DEMO_VIDEO_URL =
  "https://github.com/user-attachments/assets/f14b810a-2bac-4d3e-ab58-33be142ec987";

export const INSTALL_PROMPT = `Go to ${REPO_URL} and install it.`;

export function withBase(path: string): string {
  const base = import.meta.env.BASE_URL.endsWith("/")
    ? import.meta.env.BASE_URL
    : `${import.meta.env.BASE_URL}/`;
  const clean = path.replace(/^\/+/, "");
  return `${base}${clean}`;
}
