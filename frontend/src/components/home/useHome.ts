/** Home's data on the page: one read of GET /api/home (the newest 300
 * entries) kept current by WS /api/home/live, in the shared query cache under
 * ["home"]. Every reader (the session list's Home row, the pane, the phone)
 * gets the same copy; the socket is open while at least one of them is on
 * screen, and reconnects quietly every 3 s.
 *
 * Small on purpose: this file is in app.js for the row; the pane's drawing is
 * in the lazy chunk (lazyPages.ts). */

import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../../api/client";
import { queryClient } from "../../state/queries";
import { applyLive, HOME_LIMIT, mergeEntries, stampEntry, type HomeLive, type HomePage } from "./homeApi";

export const HOME_KEY = ["home"] as const;

/** Read the newest entries. A server without Home (an older one, or a guest
 * link: 404 / 403) answers null, and nothing of Home is drawn. */
export async function fetchHome(): Promise<HomePage | null> {
  try {
    const page = await api<HomePage>("/api/home?limit=" + HOME_LIMIT);
    const now = Date.now();
    return { ...page, entries: page.entries.map((e) => stampEntry(e, now)) };
  } catch (err) {
    if (err instanceof ApiError && (err.status === 404 || err.status === 403)) return null;
    throw err;
  }
}

/** The entries before `before`: the "Earlier" press pages back. */
export async function fetchEarlier(before: string): Promise<void> {
  const page = await api<HomePage>("/api/home?limit=100&before=" + encodeURIComponent(before));
  queryClient.setQueryData<HomePage | null>(HOME_KEY, (cur) =>
    cur ? { ...cur, entries: mergeEntries(page.entries, cur.entries), more: page.more } : cur
  );
}

/** Put a changed entry (an answer from say / leg / confirm) in the cache at
 * once, before the socket repeats it. */
export function putEntry(entry: HomePage["entries"][number]): void {
  queryClient.setQueryData<HomePage | null>(HOME_KEY, (cur) => (cur ? applyLive(cur, { type: "entry", entry: stampEntry(entry) }) : cur));
}

let readers = 0;
let sock: WebSocket | null = null;
let retry: ReturnType<typeof setTimeout> | undefined;
/** The socket dropped while someone read: on the way back the server only
 * repeats the last 10 minutes, so the page is read again whole. */
let dropped = false;

function connect(): void {
  if (sock || typeof WebSocket === "undefined") return;
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const s = new WebSocket(proto + "://" + location.host + "/api/home/live");
  sock = s;
  s.onopen = () => {
    if (dropped) void queryClient.invalidateQueries({ queryKey: HOME_KEY });
    dropped = false;
  };
  s.onmessage = (ev) => {
    let msg: HomeLive;
    try {
      msg = JSON.parse(String(ev.data)) as HomeLive;
    } catch {
      return;
    }
    if (msg.type === "entry") msg = { type: "entry", entry: stampEntry(msg.entry) };
    queryClient.setQueryData<HomePage | null>(HOME_KEY, (cur) => (cur ? applyLive(cur, msg) : cur));
  };
  s.onclose = () => {
    if (sock === s) sock = null;
    if (readers > 0) dropped = true;
    if (readers > 0) retry = setTimeout(connect, 3000);
  };
}

function open(): () => void {
  readers++;
  if (readers === 1) {
    clearTimeout(retry);
    connect();
  }
  return () => {
    readers--;
    if (readers === 0) {
      clearTimeout(retry);
      const s = sock;
      sock = null;
      s?.close();
    }
  };
}

/** Home's page: null while there is no Home on this server. `live` opens the
 * socket while the caller is on screen. */
export function useHome(live = true) {
  const q = useQuery({
    queryKey: HOME_KEY,
    queryFn: fetchHome,
    staleTime: Infinity,
    retry: 1,
  });
  const has = !!q.data;
  useEffect(() => (live && has ? open() : undefined), [live, has]);
  return q;
}
