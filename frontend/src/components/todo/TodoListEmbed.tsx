/** "Your list" and "Watching" inside the To-do dialog: the To-do
 * extension's own `list` surface, mounted in place (extensions/host.ts
 * `mountExtEmbed`) with `ctx.embedded = true` — the extension draws the
 * person's to-dos (each with "Have an agent check") and the follow-ups as it
 * does in its pane, minus the window chrome the dialog already has. Remounted
 * when `tab` changes, so History opens on its own tab.
 *
 * With the extension off this says where to turn it on — Blocking and Ready
 * to check work without it. */

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { openSettings } from "../../lib/openSettings";
import { extEmbedView, extensionEnabled, extensionsSynced, hostVersion, mountExtEmbed, retryExtSurface, subscribeHost } from "../../extensions/host";
import { ExtSurfaceError } from "../../extensions/ExtPaneBody";
import { TODO_EXT_ID, TODO_LABEL } from "../../lib/todoExt";

/** What the surface hands back (`ctx.onControls`): its tab, and with a
 * detail host the picked row — an id, "first" (the list's first row once it
 * has one) or null. */
export type TodoListControls = {
  showTab(tab: string): void;
  tab(): string;
  pick?(id: string | null): void;
};

/** The dialog's right pane for the list (`ctx.detailHost`, `ctx.onPick`,
 * `ctx.onControls`). */
export type TodoListPane = {
  host: HTMLElement | null;
  onPick(id: string | null): void;
  onControls(c: TodoListControls | null): void;
};

/** What the dialog hands the surface (`host.ctx`). */
export function embedCtx(
  tab: "todo" | "history",
  pane?: TodoListPane | null,
  calm = false
): {
  embedded: true;
  calm?: true;
  tab?: "history";
  detailHost?: HTMLElement;
  onPick?: (id: string | null) => void;
  onControls?: (c: TodoListControls) => void;
} {
  const base: ReturnType<typeof embedCtx> = tab === "history" ? { embedded: true, tab: "history" } : { embedded: true };
  // The dialog's calm layout: the list drops its own To do / History tabs
  // (the dialog has a History tab) and calls its asks "For you".
  if (calm) base.calm = true;
  if (!pane) return base;
  if (pane.host) base.detailHost = pane.host;
  base.onPick = pane.onPick;
  base.onControls = pane.onControls;
  return base;
}

/** The extension is off: the line the dialog draws instead of the list. */
export function TodoExtOff() {
  return (
    <p className="todo-ext-off muted" id="todo-ext-off">
      Your own to-dos and follow-ups come from the {TODO_LABEL} extension, which is turned off.{" "}
      <button type="button" className="linklike" onClick={() => openSettings("extensions")}>
        Turn it on in Settings → Extensions
      </button>
    </p>
  );
}

export function TodoListEmbed({
  tab,
  onClose,
  pane,
  calm = false,
}: {
  tab: "todo" | "history";
  onClose(): void;
  pane?: TodoListPane;
  calm?: boolean;
}) {
  useSyncExternalStore(subscribeHost, hostVersion, hostVersion);
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [key, setKey] = useState("");
  const on = extensionEnabled(TODO_EXT_ID);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const paneRef = useRef(pane);
  paneRef.current = pane;
  // With a pane, the list mounts once the pane's element exists (it is
  // attached in the same commit), so it is handed over at mount.
  const paneHost = pane ? pane.host : undefined;

  useEffect(() => {
    const el = mountRef.current;
    if (!el || !on || paneHost === null) return;
    // Callbacks go through the ref: the dialog's handlers change identity
    // each render, the mount must not.
    const p = paneRef.current;
    const ctx = embedCtx(
      tab,
      p
        ? {
            host: p.host,
            onPick: (id) => paneRef.current?.onPick(id),
            onControls: (c) => paneRef.current?.onControls(c),
          }
        : null,
      calm
    );
    const m = mountExtEmbed(TODO_EXT_ID, "list", el, ctx, () => closeRef.current());
    setKey(m.key);
    return () => {
      m.dispose();
      paneRef.current?.onControls(null);
      setKey("");
    };
  }, [tab, on, paneHost, calm]);

  // Before the manifest arrives the list is loading, not turned off.
  if (!on) return extensionsSynced() ? <TodoExtOff /> : <p className="muted">Loading…</p>;
  const view = key ? extEmbedView(key) : null;
  return (
    <div className="todo-ext-embed">
      {view?.status === "loading" && <p className="ext-surface-status muted">Loading {view.label}…</p>}
      {view?.status === "error" && (
        <ExtSurfaceError label={view.label} error={view.error} onRetry={() => retryExtSurface(key, "embed")} />
      )}
      {/* Adoption target: React renders nothing inside it — the extension's
          DOM is appended imperatively (mountExtEmbed). */}
      <div className="ext-surface-mount" ref={mountRef} />
    </div>
  );
}
