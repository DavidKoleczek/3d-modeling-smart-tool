import { useEffect, useState } from "react";

import { readModelFile, readReferenceFile } from "@/lib/api";
import { BoundedCache } from "@/lib/cache";
import { describe } from "@/lib/errors";
import { onWorkspaceReset } from "@/lib/stores/store";

const IMAGE_PATH = /\.(png|jpe?g|gif|webp)$/i;
const IMAGE_MIME = /^image\/(png|jpeg|gif|webp)$/;

// Enough for every render of a few models, so going back and forth between them reads each once.
const CACHED = 48;
// Twice the largest a thumbnail shows, for screens of twice the pixel density.
const THUMBNAIL = 256;
// More than a list shows at once. Each is a few kilobytes.
const THUMBNAILS_CACHED = 500;

const cache = new BoundedCache<string, string>(CACHED);
// By the model's id, which it keeps when it moves, so nothing is read again as models are organized.
const thumbnails = new Map<
  string,
  { url: string | null; reading: Promise<string> }
>();
// Of what the library of the workspace shown offers, which another's may not.
const referenceThumbnails = new Map<string, Promise<string | null>>();

/** Whether the file at `path` is an image the app shows. */
export function isImagePath(path: string): boolean {
  return IMAGE_PATH.test(path);
}

/** Whether the MIME type is an image the app previews inline. */
export function isImageMime(mime: string): boolean {
  return IMAGE_MIME.test(mime);
}

/** Forget the images read, for a workspace shown next. */
export function forgetImages() {
  cache.clear();
  thumbnails.clear();
  referenceThumbnails.clear();
}

onWorkspaceReset(forgetImages);

/**
 * The image at the data URL `url` at most `THUMBNAIL` pixels on its shorter side, for a thumbnail: a grid of full size
 * images scales each of them again on every frame it scrolls, and keeps all of them decoded.
 */
export async function shrinkImage(url: string): Promise<string> {
  const image = new Image();
  image.src = url;
  await image.decode();
  const scale = THUMBNAIL / Math.min(image.naturalWidth, image.naturalHeight);
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d");
  if (scale >= 1 || !context) {
    return url;
  }
  canvas.width = Math.round(image.naturalWidth * scale);
  canvas.height = Math.round(image.naturalHeight * scale);
  context.imageSmoothingQuality = "high";
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/webp");
}

function thumbnailKey(id: string, path: string, built: string | null) {
  return JSON.stringify([id, path, built]);
}

/** The thumbnail of the render at `path` of the model `id` as built at `built`, once it was read. */
export function thumbnailRead(
  id: string,
  path: string,
  built: string | null,
): string | null {
  return thumbnails.get(thumbnailKey(id, path, built))?.url ?? null;
}

/** Read that thumbnail, once, from the model by the name it has now. */
export function readThumbnail(
  id: string,
  name: string,
  path: string,
  built: string | null,
): Promise<string> {
  const key = thumbnailKey(id, path, built);
  const known = thumbnails.get(key);
  if (known) {
    return known.reading;
  }
  const reading = readModelFile(name, path).then((file) =>
    shrinkImage(`data:${file.mimeType};base64,${file.base64}`),
  );
  const kept: { url: string | null; reading: Promise<string> } = {
    url: null,
    reading,
  };
  thumbnails.set(key, kept);
  reading.then(
    (url) => {
      kept.url = url;
    },
    // Tried again next time, as after the model moved while it was read.
    () => thumbnails.get(key) === kept && thumbnails.delete(key),
  );
  for (const old of thumbnails.keys()) {
    if (thumbnails.size <= THUMBNAILS_CACHED) {
      break;
    }
    thumbnails.delete(old);
  }
  return reading;
}

/** A model's image as a data URL, read once for each `version` of it, such as the build it came from. */
function readImage(
  model: string,
  path: string,
  version: string,
): Promise<string> {
  const key = JSON.stringify([model, path, version]);
  return cache.get(key, () =>
    readModelFile(model, path).then(
      (file) => `data:${file.mimeType};base64,${file.base64}`,
    ),
  );
}

/** The image at `path` in model `model`, read through the host: its data URL once read, or why it could not be. */
export function useModelImage(
  model: string,
  path: string | null,
  version: string | null = null,
): { url: string | null; error: string | null } {
  const [loaded, setLoaded] = useState<{
    key: string;
    url: string | null;
    error: string | null;
  } | null>(null);
  const key = JSON.stringify([model, path, version]);

  useEffect(() => {
    if (path === null) {
      return;
    }
    let current = true;
    readImage(model, path, version ?? "").then(
      (url) => current && setLoaded({ key, url, error: null }),
      (cause: unknown) =>
        current && setLoaded({ key, url: null, error: describe(cause) }),
    );
    return () => {
      current = false;
    };
  }, [model, path, version, key]);

  return loaded?.key === key
    ? { url: loaded.url, error: loaded.error }
    : { url: null, error: null };
}

/**
 * A small picture of an image in the library by its path, once read; null for anything else, or one too large to show.
 */
export function useThumbnail(path: string | null): string | null {
  const [loaded, setLoaded] = useState<{
    path: string;
    url: string | null;
  } | null>(null);
  useEffect(() => {
    if (path === null || !isImagePath(path)) {
      return;
    }
    let thumbnail = referenceThumbnails.get(path);
    if (!thumbnail) {
      thumbnail = readReferenceFile(path)
        .then(shrinkImage)
        .catch(() => null);
      referenceThumbnails.set(path, thumbnail);
    }
    let showing = true;
    void thumbnail.then((url) => {
      if (showing) {
        setLoaded({ path, url });
      }
    });
    return () => {
      showing = false;
    };
  }, [path]);
  return loaded?.path === path ? loaded.url : null;
}
