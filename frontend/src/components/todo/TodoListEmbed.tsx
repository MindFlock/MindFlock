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
import { extEmbedView, extensionEnabled, hostVersion, mountExtEmbed, retryExtSurface, subscribeHost } from "../../extensions/host";
import { ExtSurfaceError } from "../../extensions/ExtPaneBody";
import { TODO_EXT_ID, TODO_LABEL } from "../../lib/todoExt";

/** What the dialog hands the surface (`host.ctx`). */
export function embedCtx(tab: "todo" | "history"): { embedded: true; tab?: "history" } {
  return tab === "history" ? { embedded: true, tab: "history" } : { embedded: true };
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

export function TodoListEmbed({ tab, onClose }: { tab: "todo" | "history"; onClose(): void }) {
  useSyncExternalStore(subscribeHost, hostVersion, hostVersion);
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [key, setKey] = useState("");
  const on = extensionEnabled(TODO_EXT_ID);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    const el = mountRef.current;
    if (!el || !on) return;
    const m = mountExtEmbed(TODO_EXT_ID, "list", el, embedCtx(tab), () => closeRef.current());
    setKey(m.key);
    return () => {
      m.dispose();
      setKey("");
    };
  }, [tab, on]);

  if (!on) return <TodoExtOff />;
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
