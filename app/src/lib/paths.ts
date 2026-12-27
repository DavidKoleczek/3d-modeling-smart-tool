/** A path's last part, as a name to show: of a model's or a folder's name, or of a path on this machine. */
export function baseName(path: string): string {
  return path.split(/[\\/]/).filter(Boolean).pop() ?? path;
}

/** The folder a model or a folder is in, by its name; "" for the top. */
export function folderOf(name: string): string {
  return name.slice(0, Math.max(0, name.lastIndexOf("/")));
}

/** Every folder a model or a folder is in, by its name, from the top down. */
export function foldersAbove(name: string): string[] {
  const above = folderOf(name);
  return above === "" ? [] : [...foldersAbove(above), above];
}

/** The name of what is called `last` in `folder`, which is "" for the top. */
export function joined(folder: string, last: string): string {
  return folder ? `${folder}/${last}` : last;
}

/** Whether `name` is `folder` or anything inside it. */
export function within(name: string, folder: string): boolean {
  return name === folder || name.startsWith(`${folder}/`);
}

/** What `name` is once `from` has become `to`: moved with it when it is `from` or inside it, and itself otherwise. */
export function movedPath(name: string, from: string, to: string): string {
  return within(name, from) ? to + name.slice(from.length) : name;
}

/** Where what goes by `name` in `directory` is on this machine, whichever way its slashes lean. */
export function pathIn(directory: string, name: string): string {
  const separator = directory.includes("\\") ? "\\" : "/";
  const top = directory.replace(/[\\/]+$/, "");
  return `${top}${separator}${name.split("/").join(separator)}`;
}

/** A directory as the app shows it, by its last two folders, such as `toys\.modeling-3d`. */
export function shortDirectory(path: string): string {
  const separator = path.includes("\\") ? "\\" : "/";
  return path.split(separator).filter(Boolean).slice(-2).join(separator);
}

/** The parent path of an OS path, preserving its separator, or "" when none. */
export function parentOf(path: string): string {
  const trimmed = path.replace(/[\\/]+$/, "");
  const cut = Math.max(trimmed.lastIndexOf("/"), trimmed.lastIndexOf("\\"));
  return cut <= 0 ? "" : trimmed.slice(0, cut);
}

/** Replace a leading home folder with `~` for compact display. */
export function shortFolder(folder: string, home: string): string {
  const clean = home.replace(/[\\/]+$/, "");
  if (folder === clean) {
    return "~";
  }
  const rest = folder.slice(clean.length);
  return folder.startsWith(clean) &&
    (rest.startsWith("\\") || rest.startsWith("/"))
    ? `~${rest}`
    : folder;
}

/** Names in the order a file manager lists them: whatever their case, and `bear-2` before `bear-10`. */
export function byName(a: string, b: string): number {
  return a.localeCompare(b, undefined, { sensitivity: "base", numeric: true });
}

/** `name`, or when it is taken the first of `name-2`, `name-3`, and so on that is not. */
export function freeName(
  name: string,
  taken: (name: string) => boolean,
): string {
  let free = name;
  for (let number = 2; taken(free); number += 1) {
    free = `${name}-${number}`;
  }
  return free;
}

/** The names that are not inside another of them, so a folder stands for everything in it. */
export function topmost(names: string[]): string[] {
  return names.filter(
    (name) => !names.some((other) => other !== name && within(name, other)),
  );
}
