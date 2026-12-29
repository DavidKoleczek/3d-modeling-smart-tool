import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";
import sharp from "sharp";
import { parse as parseToml } from "smol-toml";

export function findWebsiteDir() {
  const candidates = [
    process.cwd(),
    path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../.."),
  ];
  for (const start of candidates) {
    let dir = path.resolve(start);
    for (let depth = 0; depth < 6; depth += 1) {
      if (fs.existsSync(path.join(dir, "astro.config.mjs"))) {
        return dir;
      }
      const parent = path.dirname(dir);
      if (parent === dir) break;
      dir = parent;
    }
  }
  return process.cwd();
}

const WEBSITE_DIR = findWebsiteDir();
const EVALS_DIR = path.resolve(WEBSITE_DIR, "../evaluations");
const PRERENDERS_DIR = path.join(WEBSITE_DIR, "public", "evals-renders");
const CACHE_DIR = path.join(WEBSITE_DIR, ".astro", "evals-cache");

/** The runs the site shows, by their folders in `evaluations/results/<task>/`. */
export const SHOWN_RUNS = ["astra-6.3-xhigh", "opus-5.6-high"];

/**
 * Resolve all evaluation binary assets that should be served under `evals-data/`.
 * Keeps GLB and detail textures sourced directly from `evaluations/` without
 * duplicating large binaries inside `website/public/`.
 */
export function collectEvalAssetMap() {
  /** @type {Map<string, { kind: "gzip" | "detail-webp" | "image-webp" | "thumb-webp"; source: string }>} */
  const assets = new Map();

  const tasksDir = path.join(EVALS_DIR, "tasks");
  if (fs.existsSync(tasksDir)) {
    for (const entry of fs.readdirSync(tasksDir).sort()) {
      if (!entry.endsWith(".toml")) continue;
      const raw = fs.readFileSync(path.join(tasksDir, entry), "utf-8");
      const parsed = /** @type {Record<string, any>} */ (parseToml(raw));
      const refs = new Set();
      for (const call of parsed.calls ?? []) {
        for (const ref of call.references ?? []) {
          refs.add(ref);
        }
      }
      for (const ref of refs) {
        const src = path.join(tasksDir, ref);
        if (fs.existsSync(src) && /\.(png|jpe?g|webp)$/i.test(src)) {
          assets.set(`tasks/ref-${slugifyAsset(ref)}.webp`, {
            kind: "image-webp",
            source: src,
          });
        }
      }
      for (const seed of parsed.seeds ?? []) {
        const seedDir = path.join(tasksDir, seed);
        const rendersDir = path.join(seedDir, "renders");
        if (fs.existsSync(rendersDir)) {
          const first = fs
            .readdirSync(rendersDir)
            .sort()
            .find((name) => /\.(png|jpe?g|webp)$/i.test(name));
          if (first) {
            assets.set(`tasks/seed-${slugifyAsset(seed)}.webp`, {
              kind: "image-webp",
              source: path.join(rendersDir, first),
            });
          }
        }
      }
    }
  }

  const resultsDir = path.join(EVALS_DIR, "results");
  if (fs.existsSync(resultsDir)) {
    for (const taskId of fs.readdirSync(resultsDir).sort()) {
      const taskDir = path.join(resultsDir, taskId);
      if (!fs.statSync(taskDir).isDirectory()) continue;
      for (const runSlug of SHOWN_RUNS) {
        const runDir = path.join(taskDir, runSlug);
        const resultFile = path.join(runDir, "result.json");
        if (!fs.existsSync(resultFile)) continue;

        const glbPath = path.join(runDir, "model.glb");
        if (fs.existsSync(glbPath)) {
          assets.set(`${taskId}/${runSlug}/model.glb.gz`, {
            kind: "gzip",
            source: glbPath,
          });
        }

        const detailPath = path.join(runDir, "model-detail.png");
        if (fs.existsSync(detailPath)) {
          assets.set(`${taskId}/${runSlug}/model-detail.webp`, {
            kind: "detail-webp",
            source: detailPath,
          });
        }

        const renderDir = path.join(PRERENDERS_DIR, taskId, runSlug);
        if (fs.existsSync(renderDir)) {
          for (const filename of fs.readdirSync(renderDir).sort()) {
            if (!filename.endsWith(".webp")) continue;
            assets.set(`thumbs/${taskId}/${runSlug}/${filename}`, {
              kind: "thumb-webp",
              source: path.join(renderDir, filename),
            });
          }
        }
      }
    }
  }

  return assets;
}

/** @param {string} relPath */
export function slugifyAsset(relPath) {
  return relPath
    .replace(/^assets\//, "")
    .replace(/\.[^.]+$/, "")
    .replace(/[^a-zA-Z0-9_-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .toLowerCase();
}

/**
 * Produce bytes for an evaluation asset, caching sharp WebP transcodes inside `.astro/evals-cache/`.
 * @param {string} key
 * @param {{ kind: "gzip" | "detail-webp" | "image-webp" | "thumb-webp"; source: string }} entry
 */
async function buildAssetBuffer(key, entry) {
  if (entry.kind === "gzip") {
    // Unpacked by the viewer, since a static host may not compress a GLB itself.
    return gzipSync(fs.readFileSync(entry.source), { level: 9 });
  }
  const stat = fs.statSync(entry.source);
  const cacheName = `${key.replace(/[^a-zA-Z0-9._-]+/g, "__")}__${Math.round(stat.mtimeMs)}_${stat.size}.webp`;
  const cacheFile = path.join(CACHE_DIR, cacheName);
  if (fs.existsSync(cacheFile)) {
    return fs.readFileSync(cacheFile);
  }
  fs.mkdirSync(CACHE_DIR, { recursive: true });
  let buffer;
  if (entry.kind === "detail-webp") {
    buffer = await sharp(entry.source)
      .greyscale()
      .webp({ quality: 88, effort: 4 })
      .toBuffer();
  } else if (entry.kind === "thumb-webp") {
    buffer = await sharp(entry.source)
      .resize({ width: 240, height: 180, fit: "inside", withoutEnlargement: true })
      .webp({ quality: 82, effort: 4 })
      .toBuffer();
  } else {
    buffer = await sharp(entry.source)
      .resize({ width: 1280, withoutEnlargement: true })
      .webp({ quality: 86, effort: 4 })
      .toBuffer();
  }
  fs.writeFileSync(cacheFile, buffer);
  return buffer;
}

/** @returns {import("astro").AstroIntegration} */
export function evalsAssetsIntegration() {
  return {
    name: "evals-assets",
    hooks: {
      "astro:server:setup": ({ server }) => {
        // Without the site's base, which Astro takes off a request before this sees it.
        const prefix = "/evals-data/";
        server.middlewares.use(async (req, res, next) => {
          const rawUrl = (req.url ?? "").split("?")[0];
          if (!rawUrl.startsWith(prefix)) {
            next();
            return;
          }
          const key = decodeURIComponent(rawUrl.slice(prefix.length));
          const map = collectEvalAssetMap();
          const entry = map.get(key);
          if (!entry) {
            next();
            return;
          }
          try {
            const buffer = await buildAssetBuffer(key, entry);
            res.statusCode = 200;
            res.setHeader(
              "Content-Type",
              entry.kind === "gzip" ? "application/gzip" : "image/webp",
            );
            res.setHeader("Cache-Control", "public, max-age=3600");
            res.end(buffer);
          } catch (error) {
            next(error);
          }
        });
      },
      "astro:build:done": async ({ dir }) => {
        const outRoot = path.join(fileURLToPath(dir), "evals-data");
        const map = collectEvalAssetMap();
        for (const [key, entry] of map.entries()) {
          const target = path.join(outRoot, key);
          fs.mkdirSync(path.dirname(target), { recursive: true });
          fs.writeFileSync(target, await buildAssetBuffer(key, entry));
        }
      },
    },
  };
}
