/** Session search + hand-off, the web side (docs/web-ui.md "Search past
 * sessions"). The server owns the index (backend/web/core/session_search.py,
 * opt-in, off by default) and the hand-off prompt (session_handoff.py); this
 * file holds the API calls, the palette rows built from a search (pure, so
 * vitest covers them), and the tiny store that says which past session the
 * "Past session" dialog shows. The store lives here, not in state/store.ts,
 * so both the palette and a Recently closed row can open the dialog without
 * a new dialog id. */

import { useSyncExternalStore } from "react";
import { api } from "../api/client";
import { humanBytes } from "./cleanup";

export interface SearchStatus {
  available: boolean;
  enabled: boolean;
  indexing: boolean;
  sessions: number;
  messages: number;
  bytes: number;
  last_pass: string | null;
  full: boolean;
  error: string;
  path?: string;
}

export type OpenHint =
  | { kind: "select"; title: string }
  | { kind: "reopen"; closed_id: string; title: string; exists?: boolean }
  | { kind: "resume"; folder?: string; command?: string };

export interface SearchHit {
  key: number;
  title: string;
  repo: string;
  branch: string;
  provider: string;
  conversation_id: string;
  started_at: string | null;
  updated_at: string | null;
  role: string;
  snippet: string;
  marks: [number, number][];
  hits: number;
  first_prompt: string;
  state: "live" | "closed" | "gone";
  open: OpenHint;
  repo_path?: string;
  folder?: string;
  transcript?: string;
}

export interface SearchResponse {
  query: string;
  results: SearchHit[];
  status: SearchStatus;
}

export interface HandoffSource {
  title: string;
  repo: string;
  folder: string;
  branch: string;
  provider: string;
  program: string;
  conversation_id: string;
  transcript: string;
  folder_exists: boolean;
}

export interface Handoff {
  prompt: string;
  form: HandoffForm;
  chars: number;
  source: HandoffSource;
}

export type HandoffForm = "focused" | "full";

/** Which conversation a hand-off is for: a live session, a Recently closed
 * entry, or a search result. */
export type HandoffTarget = { title: string } | { closed_id: string } | { key: number };

/** Typed fewer characters than this: no search (one or two letters match
 * half of every conversation, and each keystroke would query). */
export const MIN_QUERY = 3;

export function searchSessions(q: string, limit = 8): Promise<SearchResponse> {
  return api<SearchResponse>("/api/session-search?" + new URLSearchParams({ q, limit: String(limit) }));
}

export function searchStatus(): Promise<SearchStatus> {
  return api<SearchStatus>("/api/session-search/settings");
}

export function setSearchEnabled(enabled: boolean): Promise<SearchStatus> {
  return api<SearchStatus>("/api/session-search/settings", { method: "PUT", json: { enabled } });
}

export function handoffQuery(target: HandoffTarget, form: HandoffForm): string {
  const p = new URLSearchParams({ form });
  if ("title" in target) p.set("title", target.title);
  else if ("closed_id" in target) p.set("closed_id", target.closed_id);
  else p.set("key", String(target.key));
  return "/api/session-handoff?" + p.toString();
}

export function fetchHandoff(target: HandoffTarget, form: HandoffForm): Promise<Handoff> {
  return api<Handoff>(handoffQuery(target, form));
}

/** The body of `POST /api/instances` that starts a NEW session on a
 * hand-off: in place in the old session's folder while it exists (its files
 * and branch are the work to continue), else a fresh worktree from its repo.
 * Title left empty: the server names it. */
export function handoffCreateBody(source: HandoffSource, program: string, prompt: string): Record<string, unknown> {
  if (source.folder && source.folder_exists) return { title: "", repo_path: source.folder, program, prompt };
  return { title: "", repo_path: source.repo, program, prompt, provisioned: true };
}

/** The status line under Settings → General → Search past sessions. */
export function searchStatusText(st: SearchStatus | null): string {
  if (!st) return "";
  if (!st.available) return st.error || "Not available: this computer's SQLite has no full-text search (FTS5).";
  if (!st.enabled) return "Off. Nothing is copied.";
  const parts: string[] = [];
  if (st.sessions === 0 && st.messages === 0) {
    parts.push(st.indexing || !st.last_pass ? "Indexing your sessions…" : "On. No conversations to index yet.");
  } else {
    parts.push(
      st.sessions + (st.sessions === 1 ? " conversation" : " conversations") + " indexed (" + humanBytes(st.bytes) + ")"
    );
    if (st.indexing) parts.push("indexing…");
  }
  if (st.full) parts.push("the index is full, so newer conversations aren't added");
  if (st.error) parts.push("last pass failed: " + st.error);
  return parts.join(" · ");
}

/** "3 days ago"-style age for a result row; "" for no date. */
export function ageText(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "";
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "";
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return m + " min ago";
  const h = Math.round(m / 60);
  if (h < 24) return h + " h ago";
  const d = Math.round(h / 24);
  if (d < 45) return d + (d === 1 ? " day ago" : " days ago");
  return new Date(t).toISOString().slice(0, 10);
}

const STATE_WORD: Record<SearchHit["state"], string> = { live: "open", closed: "closed", gone: "gone" };

/** The hint column of a result row: "repo · 3 days ago · closed". */
export function hitHint(h: SearchHit, now = Date.now()): string {
  return [h.repo, ageText(h.updated_at, now), STATE_WORD[h.state] || ""].filter(Boolean).join(" · ");
}

/** The snippet as one line (the index keeps newlines). */
export function oneLine(s: string): string {
  return String(s || "").replace(/\s+/g, " ").trim();
}

export interface SearchRow {
  label: string;
  sub?: string;
  hint?: string;
  keepOpen?: boolean;
  kind: "hit" | "enable" | "status";
  hit?: SearchHit;
}

/** The palette rows for one search state — pure. Nothing for a short query
 * or a server without the feature; one "Turn on" row when it is off; the
 * results (or one quiet status row) when it is on. */
export function searchRows(q: string, res: SearchResponse | null, busy: boolean): SearchRow[] {
  const query = q.trim();
  if (query.length < MIN_QUERY || !res) return [];
  const st = res.status;
  if (!st || !st.available) return [];
  if (!st.enabled)
    return [
      {
        kind: "enable",
        label: "Search past sessions for “" + query + "”",
        sub: "Off. Turn on to index the conversations of your sessions on this computer (it keeps a copy of their text in a local file).",
        hint: "turn on here",
        keepOpen: true,
      },
    ];
  if (!res.results.length) {
    if (busy || st.indexing)
      return [{ kind: "status", label: "Searching past sessions…", hint: st.indexing ? "indexing" : "", keepOpen: true }];
    return [];
  }
  return res.results.map((h) => ({
    kind: "hit" as const,
    label: "Past session: " + (h.title || "(untitled)"),
    sub: oneLine(h.snippet || h.first_prompt),
    hint: hitHint(h),
    hit: h,
  }));
}

// --- The "Past session" dialog's store --------------------------------------

export interface PastSessionView {
  target: HandoffTarget;
  /** The search result it came from, when it did (title, snippet, how to open). */
  hit?: SearchHit;
  /** A heading when there is no hit (a Recently closed row's name). */
  title?: string;
}

let current: PastSessionView | null = null;
const listeners = new Set<() => void>();

function emit() {
  for (const l of listeners) l();
}

/** What a closed session's way forward is called (Recently closed's row and
 * the Past session dialog's heading; it was "Hand off…", which did not say
 * what happens): a NEW session starts with a prompt that carries the old
 * one's work over. */
export const CONTINUE_LABEL = "Continue in a new session";
export const CONTINUE_TITLE =
  "Start a new session that picks this one up: it begins with a prompt holding the task, what was done, what is still open and the files it changed (you can edit it first)";

export function openPastSession(view: PastSessionView) {
  current = view;
  emit();
}

export function closePastSession() {
  current = null;
  emit();
}

export function pastSessionNow(): PastSessionView | null {
  return current;
}

export function usePastSession(): PastSessionView | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => current,
    () => null
  );
}
