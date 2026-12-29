import fs from "node:fs";
import path from "node:path";
import { parse as parseToml } from "smol-toml";
import { withBase } from "./site";
import { findWebsiteDir, SHOWN_RUNS, slugifyAsset } from "./evals-assets.mjs";
import { STUDIO_ANGLES } from "./studio-angles";

export { STUDIO_ANGLES };

export type EvalMode = "shape" | "rig" | "color" | "detail";

export interface EvalPromptBlock {
  type: "paragraph" | "list";
  text?: string;
  items?: string[];
}

export interface EvalTaskStep {
  index: number;
  mode: EvalMode;
  label: string;
  capability: string;
  prompt: string;
  blocks: EvalPromptBlock[];
  references: string[];
}

export interface EvalTaskMedia {
  kind: "reference" | "seed";
  label: string;
  imageUrl: string | null;
}

export interface EvalBudgets {
  maxTriangles: number | null;
  maxDrawCalls: number | null;
  screenSize: [number, number] | null;
}

export interface EvalRenderFrame {
  slug: string;
  label: string;
  src: string;
  thumb: string;
}

export interface EvalRun {
  slug: string;
  taskId: string;
  model: string;
  label: string;
  reasoningEffort: string;
  agentProvider: string;
  toolVersion: string;
  finished: string;
  budgets: EvalBudgets;
  triangles: number;
  drawCalls: number | null;
  totalSeconds: number;
  inputTokens: number | null;
  outputTokens: number | null;
  callCount: number;
  glbUrl: string;
  detailUrl: string | null;
  renders: EvalRenderFrame[] | null;
}

export interface EvalTask {
  id: string;
  number: string;
  title: string;
  name: string;
  budgets: EvalBudgets;
  media: EvalTaskMedia[];
  steps: EvalTaskStep[];
  runs: EvalRun[];
}

const CAPABILITIES: Record<EvalMode, string> = {
  shape: "create-3d-model",
  rig: "rig-3d-model",
  color: "color-3d-model",
  detail: "detail-3d-model",
};

const MODE_LABELS: Record<EvalMode, string> = {
  shape: "Shape",
  rig: "Rig",
  color: "Color",
  detail: "Detail",
};

const EFFORT_RANK: Record<string, number> = {
  xhigh: 4,
  high: 3,
  medium: 2,
  low: 1,
};

const WEBSITE_DIR = findWebsiteDir();
const EVALS_DIR = path.resolve(WEBSITE_DIR, "../evaluations");
const PRERENDERS_DIR = path.join(WEBSITE_DIR, "public", "evals-renders");

function parseNullableNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function parseScreenSize(value: unknown): [number, number] | null {
  if (
    Array.isArray(value) &&
    value.length === 2 &&
    typeof value[0] === "number" &&
    typeof value[1] === "number"
  ) {
    return [value[0], value[1]];
  }
  return null;
}

function parseBudgets(raw: Record<string, unknown> | undefined): EvalBudgets {
  return {
    maxTriangles: parseNullableNumber(raw?.max_triangles),
    maxDrawCalls: parseNullableNumber(raw?.max_draw_calls),
    screenSize: parseScreenSize(raw?.screen_size),
  };
}

function loadPrerenders(taskId: string, runSlug: string): EvalRenderFrame[] | null {
  const dir = path.join(PRERENDERS_DIR, taskId, runSlug);
  if (!fs.existsSync(dir)) return null;
  const frames: EvalRenderFrame[] = [];
  for (const angle of STUDIO_ANGLES) {
    const fullPath = path.join(dir, `${angle.slug}.webp`);
    if (!fs.existsSync(fullPath)) return null;
    const src = withBase(`evals-renders/${taskId}/${runSlug}/${angle.slug}.webp`);
    const thumb = withBase(`evals-data/thumbs/${taskId}/${runSlug}/${angle.slug}.webp`);
    frames.push({ slug: angle.slug, label: angle.label, src, thumb });
  }
  return frames;
}

function sortRuns(runs: EvalRun[], taskBudgets: EvalBudgets): EvalRun[] {
  const matchesBudget = (run: EvalRun) =>
    run.budgets.maxTriangles === taskBudgets.maxTriangles &&
    run.budgets.maxDrawCalls === taskBudgets.maxDrawCalls;

  const byStrength = (a: EvalRun, b: EvalRun) => {
    const budgetDelta = Number(matchesBudget(b)) - Number(matchesBudget(a));
    if (budgetDelta !== 0) return budgetDelta;
    const effortDelta =
      (EFFORT_RANK[b.reasoningEffort] ?? 0) - (EFFORT_RANK[a.reasoningEffort] ?? 0);
    if (effortDelta !== 0) return effortDelta;
    return b.finished.localeCompare(a.finished);
  };

  // Pick one primary run per model label first so different models appear side by side in row 1.
  const primary = new Map<string, EvalRun>();
  for (const run of [...runs].sort(byStrength)) {
    if (!primary.has(run.label)) {
      primary.set(run.label, run);
    }
  }
  const primaryList = [...primary.values()].sort((a, b) =>
    a.label.localeCompare(b.label),
  );
  const primarySlugs = new Set(primaryList.map((run) => run.slug));
  const extraList = runs
    .filter((run) => !primarySlugs.has(run.slug))
    .sort((a, b) => {
      const labelDelta = a.label.localeCompare(b.label);
      if (labelDelta !== 0) return labelDelta;
      return byStrength(a, b);
    });
  return [...primaryList, ...extraList];
}

function loadRunsForTask(taskId: string, taskBudgets: EvalBudgets): EvalRun[] {
  const dir = path.join(EVALS_DIR, "results", taskId);
  if (!fs.existsSync(dir)) return [];

  const runs: EvalRun[] = [];
  for (const slug of SHOWN_RUNS) {
    const runDir = path.join(dir, slug);
    const resultPath = path.join(runDir, "result.json");
    const glbPath = path.join(runDir, "model.glb");
    if (!fs.existsSync(resultPath) || !fs.existsSync(glbPath)) continue;

    const data = JSON.parse(fs.readFileSync(resultPath, "utf-8")) as {
      model: string;
      label: string;
      reasoning_effort: string;
      agent_provider: string;
      tool_version: string;
      finished: string;
      budgets: Record<string, unknown>;
      calls: Array<{
        seconds: number;
        input_tokens: number | null;
        output_tokens: number | null;
        triangles: number;
        draw_calls: number | null;
      }>;
    };
    const calls = data.calls ?? [];
    if (calls.length === 0) continue;
    const last = calls[calls.length - 1];
    const totalSeconds = calls.reduce((sum, call) => sum + (call.seconds ?? 0), 0);
    const hasInput = calls.some((call) => typeof call.input_tokens === "number");
    const hasOutput = calls.some((call) => typeof call.output_tokens === "number");
    const inputTokens = hasInput
      ? calls.reduce((sum, call) => sum + (call.input_tokens ?? 0), 0)
      : null;
    const outputTokens = hasOutput
      ? calls.reduce((sum, call) => sum + (call.output_tokens ?? 0), 0)
      : null;

    const detailExists = fs.existsSync(path.join(runDir, "model-detail.png"));
    runs.push({
      slug,
      taskId,
      model: data.model,
      label: data.label,
      reasoningEffort: data.reasoning_effort,
      agentProvider: data.agent_provider,
      toolVersion: data.tool_version,
      finished: data.finished,
      budgets: parseBudgets(data.budgets),
      triangles: last.triangles,
      drawCalls: last.draw_calls,
      totalSeconds,
      inputTokens,
      outputTokens,
      callCount: calls.length,
      glbUrl: withBase(`evals-data/${taskId}/${slug}/model.glb.gz`),
      detailUrl: detailExists
        ? withBase(`evals-data/${taskId}/${slug}/model-detail.webp`)
        : null,
      renders: loadPrerenders(taskId, slug),
    });
  }

  return sortRuns(runs, taskBudgets);
}

function parsePromptBlocks(prompt: string): EvalPromptBlock[] {
  const blocks: EvalPromptBlock[] = [];
  const paragraphs = prompt
    .replace(/\r\n/g, "\n")
    .trim()
    .split(/\n{2,}/);

  for (const chunk of paragraphs) {
    const lines = chunk
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    if (lines.length === 0) continue;

    let currentList: string[] = [];
    let currentLines: string[] = [];

    const flushText = () => {
      if (currentLines.length > 0) {
        blocks.push({ type: "paragraph", text: currentLines.join(" ") });
        currentLines = [];
      }
    };
    const flushList = () => {
      if (currentList.length > 0) {
        blocks.push({ type: "list", items: currentList });
        currentList = [];
      }
    };

    for (const line of lines) {
      if (line.startsWith("- ")) {
        flushText();
        currentList.push(line.slice(2).trim());
      } else {
        flushList();
        currentLines.push(line);
      }
    }
    flushText();
    flushList();
  }

  return blocks;
}

export function loadEvalTasks(): EvalTask[] {
  const tasksDir = path.join(EVALS_DIR, "tasks");
  if (!fs.existsSync(tasksDir)) return [];

  const tasks: EvalTask[] = [];
  for (const filename of fs.readdirSync(tasksDir).sort()) {
    if (!filename.endsWith(".toml")) continue;
    const id = filename.replace(/\.toml$/, "");
    const numberMatch = id.match(/^(\d+)-/);
    const number = numberMatch ? numberMatch[1] : String(tasks.length + 1).padStart(2, "0");

    const parsed = parseToml(
      fs.readFileSync(path.join(tasksDir, filename), "utf-8"),
    ) as Record<string, unknown>;

    const budgets = parseBudgets(parsed.budgets as Record<string, unknown> | undefined);
    const rawCalls = (parsed.calls as Array<Record<string, unknown>>) ?? [];
    const seenModes = new Set<EvalMode>();
    const steps: EvalTaskStep[] = rawCalls.map((call, index) => {
      const mode = String(call.mode ?? "shape") as EvalMode;
      const repeated = seenModes.has(mode);
      seenModes.add(mode);
      const prompt = String(call.prompt ?? "").trim();
      return {
        index: index + 1,
        mode,
        label: repeated ? "Refine" : MODE_LABELS[mode],
        capability: CAPABILITIES[mode],
        prompt,
        blocks: parsePromptBlocks(prompt),
        references: Array.isArray(call.references)
          ? call.references.map((item) => String(item))
          : [],
      };
    });

    const media: EvalTaskMedia[] = [];
    const refPaths = new Set<string>();
    for (const step of steps) {
      for (const ref of step.references) {
        refPaths.add(ref);
      }
    }
    for (const ref of refPaths) {
      const src = path.join(tasksDir, ref);
      const isImage = fs.existsSync(src) && /\.(png|jpe?g|webp)$/i.test(src);
      media.push({
        kind: "reference",
        label: path.basename(ref),
        imageUrl: isImage ? withBase(`evals-data/tasks/ref-${slugifyAsset(ref)}.webp`) : null,
      });
    }

    const seeds = Array.isArray(parsed.seeds) ? parsed.seeds.map(String) : [];
    for (const seed of seeds) {
      const rendersDir = path.join(tasksDir, seed, "renders");
      const hasSeedRender =
        fs.existsSync(rendersDir) &&
        fs.readdirSync(rendersDir).some((name) => /\.(png|jpe?g|webp)$/i.test(name));
      media.push({
        kind: "seed",
        label: path.basename(seed),
        imageUrl: hasSeedRender ? withBase(`evals-data/tasks/seed-${slugifyAsset(seed)}.webp`) : null,
      });
    }

    tasks.push({
      id,
      number,
      title: String(parsed.title ?? id),
      name: String(parsed.name ?? id),
      budgets,
      media,
      steps,
      runs: loadRunsForTask(id, budgets),
    });
  }

  return tasks;
}

const numberFmt = new Intl.NumberFormat("en-US");
const compactFmt = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});

export function formatCount(value: number): string {
  return numberFmt.format(value);
}

export function formatTokens(value: number): string {
  return compactFmt.format(value);
}

export function formatDuration(seconds: number): string {
  const rounded = Math.round(seconds);
  const hours = Math.floor(rounded / 3600);
  const minutes = Math.floor((rounded % 3600) / 60);
  const secs = rounded % 60;
  if (hours > 0) {
    return minutes > 0 ? `${hours}h ${minutes}m` : `${hours}h`;
  }
  if (minutes > 0) {
    return secs > 0 ? `${minutes}m ${secs}s` : `${minutes}m`;
  }
  return `${secs}s`;
}
