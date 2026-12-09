/** Tells the server whether this window is being looked at, so the phone
 * push stays quiet while you are here (backend addons/notify.py "Quiet when
 * you are looking"): visible, focused, which session, and how long since your
 * last input. Re-sent a moment after every change and every
 * PRESENCE_EVERY_MS; the server forgets a report after 45 s, so a window that
 * stops reporting (closed, asleep, offline) reads as not looking — and the
 * push goes out. Erring toward notifying is the point. */

import { apiRaw } from "../api/client";
import { useUi } from "../state/store";

/** Under the server's PRESENCE_FRESH_S (45 s), with room for one miss. */
export const PRESENCE_EVERY_MS = 20_000;
/** A change is reported once things settle (focus flips come in pairs). */
const SETTLE_MS = 1_500;

export interface PresenceReport {
  client: string;
  kind: "desktop" | "browser";
  visible: boolean;
  focused: boolean;
  session: string | null;
  idle_s: number;
}

/** The report for one window's state. Pure (tests). */
export function presenceReport(s: {
  client: string;
  desktop: boolean;
  hidden: boolean;
  hasFocus: boolean;
  session: string | null;
  lastInputMs: number;
  nowMs: number;
}): PresenceReport {
  return {
    client: s.client,
    kind: s.desktop ? "desktop" : "browser",
    visible: !s.hidden,
    focused: s.hasFocus,
    session: s.session || null,
    idle_s: Math.max(0, Math.round((s.nowMs - s.lastInputMs) / 1000)),
  };
}

/** Whether two reports differ in a way worth sending now (idle time aside:
 * the periodic report carries it). */
export function presenceChanged(a: PresenceReport | null, b: PresenceReport): boolean {
  return !a || a.visible !== b.visible || a.focused !== b.focused || a.session !== b.session;
}

function clientId(): string {
  try {
    const k = "mf-presence-client";
    let id = sessionStorage.getItem(k);
    if (!id) {
      id = Math.random().toString(36).slice(2, 12) + Date.now().toString(36);
      sessionStorage.setItem(k, id);
    }
    return id;
  } catch {
    return "w" + Math.random().toString(36).slice(2, 12);
  }
}

/** Start reporting; returns the stop function. One per window. */
export function installPresenceReporter(): () => void {
  if (typeof window === "undefined" || typeof document === "undefined") return () => {};
  const client = clientId();
  const desktop = !!(window as unknown as { mfnotify?: unknown }).mfnotify;
  let lastInput = Date.now();
  let sent: PresenceReport | null = null;
  let settle: ReturnType<typeof setTimeout> | null = null;

  const current = () =>
    presenceReport({
      client,
      desktop,
      hidden: document.hidden,
      hasFocus: typeof document.hasFocus === "function" ? document.hasFocus() : !document.hidden,
      session: useUi.getState().focused,
      lastInputMs: lastInput,
      nowMs: Date.now(),
    });
  const send = (body: PresenceReport | { client: string; gone: true }) => {
    void apiRaw("/api/notify/presence", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      keepalive: true,
    }).catch(() => undefined);
  };
  const report = (force: boolean) => {
    const now = current();
    if (force || presenceChanged(sent, now)) {
      sent = now;
      send(now);
    }
  };
  const soon = () => {
    if (settle) clearTimeout(settle);
    settle = setTimeout(() => report(false), SETTLE_MS);
  };
  const onInput = () => {
    const wasIdle = Date.now() - lastInput > 60_000;
    lastInput = Date.now();
    if (wasIdle) soon(); // back from idle: say so before the next beat
  };
  const onGone = () => send({ client, gone: true });

  const inputs = ["keydown", "pointerdown", "wheel", "touchstart"] as const;
  for (const e of inputs) window.addEventListener(e, onInput, { passive: true, capture: true });
  window.addEventListener("focus", soon);
  window.addEventListener("blur", soon);
  document.addEventListener("visibilitychange", soon);
  window.addEventListener("pagehide", onGone);
  const unsub = useUi.subscribe((s, prev) => {
    if (s.focused !== prev.focused) soon();
  });
  const beat = setInterval(() => report(true), PRESENCE_EVERY_MS);
  report(true);
  return () => {
    for (const e of inputs) window.removeEventListener(e, onInput, { capture: true });
    window.removeEventListener("focus", soon);
    window.removeEventListener("blur", soon);
    document.removeEventListener("visibilitychange", soon);
    window.removeEventListener("pagehide", onGone);
    unsub();
    clearInterval(beat);
    if (settle) clearTimeout(settle);
  };
}
