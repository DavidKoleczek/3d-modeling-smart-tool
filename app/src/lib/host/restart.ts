/**
 * What the view tells the browser host page when the server is about to end and come back as another install, so that
 * page loads again once it has. Another host makes nothing of it.
 */
export const RELOAD_ONCE_RESTARTED = "modeling-3d/reload-once-restarted";

export function reloadOnceRestarted() {
  window.parent.postMessage({ type: RELOAD_ONCE_RESTARTED }, "*");
}
