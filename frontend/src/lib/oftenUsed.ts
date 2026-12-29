/** Recently closed's "Often used" row: the pure half and its one store.
 *
 * The server (GET /api/often-used, backend/web/core/often_used.py) ranks the
 * person's projects by use, fading with age, and leaves out workers' projects,
 * worktrees, General and MindFlock's own folders and folders not there now.
 * Here: which of them show (hidden ones out, at most OFTEN_MAX, nothing when
 * fewer than two are left: a person with one project sees nothing new), how
 * many sessions are open in each, whether the window's search matches one,
 * which closed rows a project's filter keeps, and the remembered "Don't show"
 * list (this browser's localStorage, with Undo). */

import { api } from "../api/client";
import type { Instance } from "../api/types";
import { useUi } from "../state/store";
import { matchesTokens, searchTokens } from "./rowSearch";

/** One project as the route answers it. */
export interface OftenProject {
  /** The main checkout, absolute. */
  path: string;
  /** Its folder name; "acme/api" when two shown share one. */
  name: string;
  /** The `~` form of `path`, shown grey after the name. */
  short: string;
  score?: number;
  /** Other folders that counted for it (a worktree of it, the same folder
   * through a link): matched like `path`. */
  also?: string[];
}

/** Every spelling of the project's folder. */
export function projectPaths(p: OftenProject): string[] {
  return [p.path, ...(Array.isArray(p.also) ? p.also : [])];
}

/** Most projects the row shows. */
export const OFTEN_MAX = 5;
/** Fewest projects worth a row: one project is no choice. */
export const OFTEN_MIN = 2;
/** The localStorage key of the "Don't show" list. */
export const HIDDEN_KEY = "mf_often_hidden";

/** A path compared as the server writes it: no trailing slash; on Windows
 * any case and either slash. */
export function samePath(a: string, b: string): boolean {
  const n = (p: string) => {
    let s = (p || "").trim().replace(/[\\/]+$/, "");
    if (/^[a-zA-Z]:[\\/]/.test(s)) s = s.replace(/\\/g, "/").toLowerCase();
    return s;
  };
  const x = n(a);
  return !!x && x === n(b);
}

/** The projects the row shows: the hidden ones out, at most OFTEN_MAX, and
 * none at all when fewer than OFTEN_MIN are left. Names are told apart
 * again among what shows (the server did it over its whole list). */
export function shownProjects(all: readonly OftenProject[] | null | undefined, hidden: readonly string[]): OftenProject[] {
  const left = (all || []).filter((p) => p && p.path && !hidden.some((h) => samePath(h, p.path))).slice(0, OFTEN_MAX);
  if (left.length < OFTEN_MIN) return [];
  return withNames(left);
}

function lastPart(p: string): string {
  const parts = p.replace(/[\\/]+$/, "").split(/[\\/]/);
  return parts[parts.length - 1] || p;
}

function upPart(p: string): string {
  const parts = p.replace(/[\\/]+$/, "").split(/[\\/]/);
  return parts.length > 1 ? parts[parts.length - 2] : "";
}

/** Each project's name: its folder's, and "parent/name" for two that share
 * one, so they can be told apart. */
export function withNames(list: readonly OftenProject[]): OftenProject[] {
  const count = new Map<string, number>();
  for (const p of list) count.set(lastPart(p.path), (count.get(lastPart(p.path)) || 0) + 1);
  return list.map((p) => {
    const base = lastPart(p.path);
    const up = upPart(p.path);
    return { ...p, name: (count.get(base) || 0) > 1 && up ? up + "/" + base : base };
  });
}

/** The sessions open in `p` on this computer, newest-touched first is the
 * list's own order. Rows from another computer are theirs, not this folder. */
export function openIn(p: OftenProject, instances: readonly Instance[] | null | undefined): Instance[] {
  const paths = projectPaths(p);
  return (instances || []).filter((i) => !i.device && !i.pending && paths.some((x) => samePath(i.path || "", x)));
}

/** "2 open" ("" for none). */
export function openText(n: number): string {
  return n > 0 ? n + " open" : "";
}

/** The window's search: the name or the folder. */
export function projectMatches(p: OftenProject, query: string): boolean {
  return matchesTokens([p.name, p.short, p.path], searchTokens(query));
}

/** Whether a Recently closed row belongs to the project with these folder
 * spellings (projectPaths): its project folder (a worktree's `repo`) or its
 * own folder is one of them. */
export function rowInProject(row: { path?: string; repo?: string }, paths: readonly string[]): boolean {
  return paths.some((p) => samePath(row.repo || "", p) || samePath(row.path || "", p));
}

/** The screen reader's name of a project's button. */
export function projectAria(p: OftenProject, open: number): string {
  return "New session in " + p.name + ", " + p.short + (open ? ", " + openText(open) : "");
}

// --- the remembered "Don't show" list -----------------------------------------

export function loadHidden(): string[] {
  try {
    const raw = localStorage.getItem(HIDDEN_KEY);
    const v = raw ? JSON.parse(raw) : [];
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function saveHidden(list: readonly string[]): void {
  try {
    localStorage.setItem(HIDDEN_KEY, JSON.stringify(list));
  } catch {
    /* private mode: hidden for this visit only */
  }
}

/** `path` added to the hidden list (once). */
export function hide(list: readonly string[], path: string): string[] {
  return list.some((h) => samePath(h, path)) ? [...list] : [...list, path];
}

/** `path` taken back off it (Undo). */
export function unhide(list: readonly string[], path: string): string[] {
  return list.filter((h) => !samePath(h, path));
}

// --- the route and the click --------------------------------------------------

/** The ranked projects; [] when the route is not there (an older server) or
 * fails — the row just does not show. */
export async function fetchOftenUsed(): Promise<OftenProject[]> {
  try {
    const r = await api<{ projects?: OftenProject[] }>("/api/often-used");
    return Array.isArray(r?.projects) ? r.projects : [];
  } catch {
    return [];
  }
}

/** Start a new session in `p`: the New window opens on its folder. Nothing
 * starts by itself. Through the store's one way to open New on a folder
 * (`openNewWith` with a form), as "Couldn't do"'s Try again does. */
export function openNewIn(p: OftenProject): void {
  useUi.getState().openNewWith("", { batch: false, form: { repo: p.path, program: "", model: "" } });
}
