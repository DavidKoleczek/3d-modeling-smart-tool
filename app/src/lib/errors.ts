/** `FailureReason` in schemas.py. */
export type FailureReason =
  | "no-such-workspace"
  | "no-workspace"
  | "workspace-changed"
  | "invalid-name"
  | "name-in-use"
  | "no-such-model"
  | "no-such-folder"
  | "no-such-session"
  | "session-unavailable"
  | "missing-reference"
  | "no-reference-model"
  | "already-running"
  | "not-running"
  | "model-busy"
  | "provider-mismatch"
  | "agent-unavailable"
  | "start-failed"
  | "bad-cursor"
  | "no-such-tool-call"
  | "bad-upload"
  | "no-such-intelligence-model"
  | "bad-reasoning-effort"
  | "bad-budget"
  | "bad-settings"
  | "bad-pins"
  | "no-such-check"
  | "not-built"
  | "bad-glb"
  | "no-windows-app";

/** What a call fails with when the server does not answer. */
export const UNREACHABLE = "unreachable";

type Reason = FailureReason | typeof UNREACHABLE;

/** A failure from the server, with which one it was when the library named it. */
export class AppError extends Error {
  readonly reason: Reason | null;
  readonly model: string | null;

  constructor(
    message: string,
    reason: Reason | null = null,
    model: string | null = null,
  ) {
    super(message);
    this.reason = reason;
    this.model = model;
  }
}

/**
 * The library's message names commands and arguments for an agent, so each failure it names is worded here for the
 * person, in the app's terms. One without a wording here shows the library's message.
 */
function worded(error: AppError): string | null {
  const model = error.model ?? "That model";
  switch (error.reason) {
    case "no-such-workspace":
      return "That folder isn't there anymore, or isn't a folder. Pick another workspace.";
    case "no-workspace":
      return "Pick a workspace first: your project's top-level folder.";
    case "workspace-changed":
      return "The app had switched to another workspace, so that wasn't done. Try it again here.";
    case "invalid-name":
      return "A name can use letters, digits, dots, dashes, and underscores, and starts with a letter or digit. A folder can't go inside itself.";
    case "name-in-use":
      return `${model} is already taken. Choose another name.`;
    case "no-such-model":
      return `${model} isn't in this workspace anymore.`;
    case "no-such-folder":
      return "That folder isn't there anymore.";
    case "no-such-session":
      return `${model} has no agent session like that. Switch Continue session off to change it in a fresh one.`;
    case "session-unavailable":
      return `${model}'s last agent session isn't on this machine. Switch off Continue session to change it in a fresh one.`;
    case "missing-reference":
      return "A file to work from couldn't be found. Remove it and add it again.";
    case "no-reference-model":
      return `${model} can't be worked from: it hasn't been built yet, or it's gone.`;
    case "already-running":
      return `${model} is already being worked on. Steer it, or stop it before asking for something new.`;
    case "not-running":
      return `${model} isn't being worked on anymore, so that wasn't sent. Send it again to ask for it as a change.`;
    case "model-busy":
      return `${model} is being worked on or checked right now. Wait for it to finish, or stop it, then try again.`;
    case "provider-mismatch":
      return `${model}'s last session ran on another agent. Switch off Continue session to change it in a fresh one.`;
    case "agent-unavailable":
      return `The agent couldn't start on this machine. ${error.message}`;
    case "start-failed":
      return "The run couldn't start. Try again; if it keeps failing, run the same request from a terminal to see why.";
    case "no-such-tool-call":
      return `That step isn't in ${model}'s activity anymore.`;
    case "bad-upload":
      return "A file didn't arrive whole. Remove it and add it again.";
    case "no-such-intelligence-model":
      return "That AI model can't be picked here anymore. Pick another.";
    case "bad-reasoning-effort":
      return "That reasoning effort isn't one the agent knows. Pick another.";
    case "bad-budget":
      return "Budgets are whole numbers of 1 or more, or none, with the smallest size on screen first.";
    case "bad-settings":
      return "Those settings couldn't be saved. Reset the layout, or reload the app and try again.";
    case "bad-pins":
      return "That pin couldn't be saved. Reload the app and try again.";
    case "not-built":
      return `${model} isn't built yet, so there's nothing to rig or check. Describe it in Shape first.`;
    case "bad-glb":
      return `${model}'s model.glb couldn't be read. Ask the agent to rebuild it.`;
    case UNREACHABLE:
      return "3D Modeling is not running. Start it again, then try again.";
    default:
      return null;
  }
}

/** What went wrong, for the person. */
export function describe(cause: unknown): string {
  if (cause instanceof AppError) {
    return worded(cause) ?? cause.message;
  }
  return cause instanceof Error ? cause.message : String(cause);
}
