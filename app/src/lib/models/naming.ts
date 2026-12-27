import type { ModelStatus, ModelSummary } from "@/lib/api";
import { baseName, freeName, joined } from "@/lib/paths";

const STATUS_LABELS: Record<ModelStatus, string> = {
  running: "Working",
  crashed: "Crashed",
  done: "Done",
  failed: "Failed",
  cancelled: "Stopped",
  "timed-out": "Timed out",
};

/** A status's name, with `null` as a model never built. */
export function statusLabel(status: ModelStatus | null): string {
  return status === null ? "Not built" : STATUS_LABELS[status];
}

export function failed(status: ModelStatus | null): boolean {
  return status === "failed" || status === "crashed" || status === "timed-out";
}

const PASTELS = [
  "bg-pastel-blue",
  "bg-pastel-lilac",
  "bg-pastel-rose",
  "bg-pastel-peach",
  "bg-pastel-butter",
  "bg-pastel-mint",
  "bg-pastel-sage",
  "bg-pastel-stone",
];

/** The same pastel for a name every time, in any folder, so a model without a render keeps its color. */
export function pastelFor(name: string): string {
  let hash = 0;
  for (const character of baseName(name)) {
    hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
  }
  return PASTELS[hash % PASTELS.length];
}

// `NAME_PATTERN` in record.py, which each part of a name in folders keeps to.
const NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const FILLER = new Set(
  "a an and the of with like in on for to from make me create build model 3d please this that it".split(
    " ",
  ),
);

/** A name for what `prompt` describes, from its first words, that nothing in `folder` has yet, "" for the top. */
export function suggestName(
  prompt: string,
  folder: string,
  models: ModelSummary[],
  folders: string[],
): string {
  const words = prompt.toLowerCase().match(/[a-z0-9]+/g) ?? [];
  const telling = words.filter((word) => !FILLER.has(word));
  const base =
    (telling.length > 0 ? telling : words).slice(0, 3).join("-").slice(0, 40) ||
    "model";
  // Ignoring case, as the directory does on Windows and macOS.
  const taken = new Set(
    [...models.map((model) => model.name), ...folders].map((name) =>
      name.toLowerCase(),
    ),
  );
  return freeName(joined(folder, base), (name) =>
    taken.has(name.toLowerCase()),
  );
}

/** Why a model or a folder cannot be named `name`, which has no folders in it; null when it can. */
export function namingProblem(name: string): string | null {
  return NAME.test(name)
    ? null
    : "Use letters, digits, dots, dashes, and underscores, starting with a letter or digit.";
}

/** Why a model cannot be asked for by `name`, which may put it in folders; null when it can. */
export function modelNameProblem(
  name: string,
  models: ModelSummary[],
  folders: string[],
): string | null {
  const among = (names: string[], wanted: string) =>
    names.find((each) => each.toLowerCase() === wanted.toLowerCase());
  const modelNames = models.map((model) => model.name);
  const parts = name.split("/");
  let folder = "";
  for (const part of parts.slice(0, -1)) {
    folder = joined(folder, part);
    if (among(modelNames, folder)) {
      return `${folder} is a model, so nothing can go in it.`;
    }
    // One that is there may have been named by hand, however it likes.
    if (!among(folders, folder) && namingProblem(part)) {
      return namingProblem(part);
    }
  }
  return among(folders, name)
    ? `${name} is a folder. Choose another name.`
    : namingProblem(parts[parts.length - 1]);
}
