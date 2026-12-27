import { uploadReference } from "@/lib/api";

// What is sent of a file at a time: a third more in base64, well under the 4 MB the server takes in one request.
const PIECE_BYTES = 2 * 1024 * 1024;
// Beside hidden folders, what a folder leaves out, as `SKIPPED_FOLDERS` in shared/files.py does for one named by path.
const SKIPPED_FOLDERS = new Set(["node_modules", "__pycache__"]);

/** A file of a reference, at its path in the folder, or its name alone. */
export type UploadEntry = { path: string; file: File };

export function readBase64(blob: Blob, name: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () =>
      reject(reader.error ?? new Error(`Could not read ${name}.`));
    reader.readAsDataURL(blob);
  });
}

/** Send `file` to the server as `path` in the upload `upload`, a piece at a time, while `going` says to. */
export async function sendFile(
  upload: string,
  path: string,
  file: Blob,
  going: () => boolean,
  sent: (bytes: number) => void,
): Promise<void> {
  let offset = 0;
  // An empty file is still sent once, so it arrives.
  do {
    if (!going()) {
      return;
    }
    const piece = file.slice(offset, offset + PIECE_BYTES);
    await uploadReference(upload, path, offset, await readBase64(piece, path));
    offset += piece.size;
    sent(piece.size);
  } while (offset < file.size);
}

export function uploadId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(8)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

function skippedFolder(name: string): boolean {
  return name.startsWith(".") || SKIPPED_FOLDERS.has(name);
}

function entriesOf(
  directory: FileSystemDirectoryEntry,
): Promise<FileSystemEntry[]> {
  const reader = directory.createReader();
  const all: FileSystemEntry[] = [];
  return new Promise((resolve, reject) => {
    // Each read gives the next batch, and an empty one at the end.
    const next = () =>
      reader.readEntries((batch) => {
        if (batch.length === 0) {
          resolve(all);
        } else {
          all.push(...batch);
          next();
        }
      }, reject);
    next();
  });
}

/** The files in a dropped folder, at their paths in it, leaving out the folders a folder leaves out. */
export async function droppedFolder(
  directory: FileSystemDirectoryEntry,
): Promise<{ entries: UploadEntry[]; skipped: Set<string> }> {
  const entries: UploadEntry[] = [];
  const skipped = new Set<string>();
  const walk = async (folder: FileSystemDirectoryEntry, prefix: string) => {
    for (const entry of await entriesOf(folder)) {
      const path = `${prefix}/${entry.name}`;
      if (entry.isDirectory) {
        if (skippedFolder(entry.name)) {
          skipped.add(entry.name);
        } else {
          await walk(entry as FileSystemDirectoryEntry, path);
        }
      } else {
        const file = await new Promise<File>((resolve, reject) =>
          (entry as FileSystemFileEntry).file(resolve, reject),
        );
        entries.push({ path, file });
      }
    }
  };
  await walk(directory, directory.name);
  return { entries, skipped };
}
