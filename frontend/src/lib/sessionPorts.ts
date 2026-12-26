/** Detected listening ports per session (backend core.session_ports).
 *
 * The server scans a session's pane tree for listening TCP sockets only while
 * some client says it is showing that session: each mounted port chip
 * registers its title here (watchSessionPorts), and one batched
 * POST /api/session-ports/visible goes out when the set changes and every
 * HEARTBEAT_MS while it is not empty — and only while the window is seen: a
 * hidden window shows no row, so it says nothing, and the server stops
 * scanning once its 30 s window passes; coming back posts at once. The ports
 * themselves ride the instance rows (`Instance.listening`).
 *
 * The link: the page's own host name, so a dev server bound to every
 * interface opens from the phone or another machine too — except a port bound
 * to loopback only, which only answers on the machine itself: that one opens
 * on `localhost` and its title says so. */

import { api } from "../api/client";
import type { Instance, ListeningPort } from "../api/types";

/** Under the server's 30 s "still showing it" window. */
export const HEARTBEAT_MS = 10_000;
/** Coalesce a burst of row mounts into one request. */
export const BATCH_MS = 300;
/** At most this many port links on a row; the rest go in the "+N" title. */
export const SHOWN = 2;

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "::1", "[::1]"]);

/** The URL a port chip opens, from the host name the page was loaded from. */
export function portHref(p: ListeningPort, pageHost: string): string {
  const local = LOCAL_HOSTS.has(pageHost);
  const host = !pageHost || (p.loopback && !local) ? "localhost" : pageHost;
  const h = host.includes(":") && !host.startsWith("[") ? "[" + host + "]" : host;
  return "http://" + h + ":" + p.port + "/";
}

/** The chip's hover line for one port. */
export function portTitle(p: ListeningPort, pageHost: string): string {
  const what = (p.proc ? p.proc + " is" : "Something in this session is") + " listening on port " + p.port;
  const where =
    p.loopback && pageHost && !LOCAL_HOSTS.has(pageHost)
      ? " — on this machine only (127.0.0.1), so the link works only on the computer running MindFlock"
      : "";
  return what + where + "\nClick to open " + portHref(p, pageHost);
}

/** The ports a row shows: its own (not another device's mirrored row), in
 * port order. */
export function rowPorts(inst: Pick<Instance, "listening" | "device">): ListeningPort[] {
  if (inst.device) return [];
  const list = Array.isArray(inst.listening) ? inst.listening : [];
  return list.filter((p) => p && Number.isInteger(p.port) && p.port > 0).sort((a, b) => a.port - b.port);
}

// --- which sessions are on screen -------------------------------------------

const watched = new Map<string, number>();
let batchTimer: ReturnType<typeof setTimeout> | null = null;
let beatTimer: ReturnType<typeof setInterval> | null = null;
let unsupported = false;

/** The titles currently reported (tests read it). */
export function watchedTitles(): string[] {
  return [...watched.keys()].sort();
}

const hidden = (): boolean => typeof document !== "undefined" && document.hidden === true;

function post(): void {
  batchTimer = null;
  const titles = watchedTitles();
  if (!titles.length || unsupported || hidden()) return;
  api<{ supported?: boolean }>("/api/session-ports/visible", { json: { titles } })
    .then((r) => {
      // Not on this system (macOS, Windows): stop asking until a reload.
      if (r && r.supported === false) {
        unsupported = true;
        stopBeat();
      }
    })
    .catch(() => {});
}

function schedule(): void {
  if (batchTimer === null) batchTimer = setTimeout(post, BATCH_MS);
}

/** Back in view: say what is on screen now, without waiting for the beat. */
function onVisibility(): void {
  if (!hidden() && watched.size) schedule();
}

function startBeat(): void {
  if (beatTimer !== null) return;
  beatTimer = setInterval(schedule, HEARTBEAT_MS);
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", onVisibility);
}

function stopBeat(): void {
  if (beatTimer !== null) clearInterval(beatTimer);
  beatTimer = null;
  if (typeof document !== "undefined") document.removeEventListener("visibilitychange", onVisibility);
}

/** A row showing `title` is on screen until the returned function runs. */
export function watchSessionPorts(title: string): () => void {
  if (!title || unsupported) return () => {};
  const n = watched.get(title) || 0;
  watched.set(title, n + 1);
  if (n === 0) schedule();
  startBeat();
  let done = false;
  return () => {
    if (done) return;
    done = true;
    const left = (watched.get(title) || 1) - 1;
    if (left > 0) watched.set(title, left);
    else watched.delete(title);
    if (!watched.size) stopBeat();
  };
}

/** Back to a clean slate (tests). */
export function resetSessionPortsForTests(): void {
  watched.clear();
  if (batchTimer !== null) clearTimeout(batchTimer);
  batchTimer = null;
  stopBeat();
  unsupported = false;
}
