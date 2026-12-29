export const SITE_NAME = "3D Modeling";
export const SITE_TAGLINE =
  "Describe a 3D model. Watch it get built. Point at what to change.";

export const SEO_TITLE =
  "3D Modeling - Create and edit 3D models with coding agents";
export const SEO_DESCRIPTION =
  "Describe a 3D model, watch it build in Blender via reproducible Python scripts, and point at what to change. Works with Codex, Claude Code, CLI, Python, MCP Apps, and Windows.";
export const EVALS_SEO_TITLE = "Evaluations - 3D Modeling";
export const EVALS_SEO_DESCRIPTION =
  "3D Modeling evaluations comparing studio renders, triangle counts, wall times, token usage, and interactive 3D models across coding agents.";
export const OG_IMAGE_ALT =
  "3D Modeling preview showing the interactive 3D modeling app alongside generated 3D models of a claymation alligator and a low-poly gas station.";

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

export function absoluteUrl(path: string, site: URL | undefined): string {
  const origin = site ?? new URL("https://davidkoleczek.github.io");
  return new URL(withBase(path), origin).toString();
}
