/** Where each thought will go, as the server decides it (SPEC §6.11, §8.3):
 * one decision, one source. The top box's Enter line and its previews come
 * from `POST /api/dispatch/preview`, the split and places `POST
 * /api/dispatch` makes; Enter sends those pieces back with the places they
 * showed, so what the line says is what is sent: an answer to an open
 * question, a project named in the words, a held "which one?" (judge 10
 * newcomer 1, daily 9: the line said "New session" while Enter answered
 * worker-schema). The phone does the same (static/mobile-dispatch.js). */

import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { choiceField, computerOf, usePlaceChoice } from "./placeChoice";
import { tidyThought, type Piece, type Place } from "./thoughts";
import { scheduleBody, type ScheduleFields } from "../work/quickSchedule";
import type { WorkLead } from "../work/WorkBox";

/** Milliseconds typing must pause before the server is asked. */
export const PREVIEW_DEBOUNCE_MS = 250;
/** How long Enter waits for an answer still on its way before it sends the
 * text alone (the trail then shows where each piece went). */
export const ENTER_WAIT_MS = 1500;
/** What a line says while its place is not known yet. */
export const LOOKING = "Looking for its place…";

type Raw = Record<string, unknown>;
const str = (v: unknown) => (typeof v === "string" ? v : "");
const obj = (v: unknown): Raw => (v && typeof v === "object" && !Array.isArray(v) ? (v as Raw) : {});

/** "/x/repos/acme-web" → "acme-web". */
export function folderName(path: string): string {
  const parts = String(path || "").replace(/[\\/]+$/, "").split(/[\\/]/);
  return parts[parts.length - 1] || "";
}

/** A server place as the top box shows it; null for one it can't (a
 * ticket: the box sends none). The server's own place rides along in
 * `wire`, sent back as it is. */
export function placeOf(raw: unknown, why = ""): Place | null {
  const r = obj(raw);
  const wire = { ...r };
  const kind = str(r.kind);
  if (kind === "session" && str(r.title)) {
    const also = Array.isArray(r.also) ? r.also.filter((t): t is string => typeof t === "string" && !!t) : [];
    return {
      kind: "session",
      title: str(r.title),
      how: "server",
      why,
      confidence: "high",
      ...(also.length ? { also } : {}),
      ...(r.answer === true ? { answer: true } : {}),
      ...(str(r.choice) ? { choice: str(r.choice) } : {}),
      ...(r.deny === true ? { deny: true } : {}),
      ...(str(r.wait) ? { wait: str(r.wait) } : {}),
      ...(computerOf(r) ? { computer: computerOf(r) } : {}),
      ...(r.when_back === true ? { whenBack: true } : {}),
      wire,
    };
  }
  if (kind === "new") {
    const path = str(r.repo_path);
    // New work on another computer: the project as it is HERE names it
    // until the path there is known.
    const here = obj(r.repo_here);
    const name = path ? str(r.repo_name) || folderName(path) : str(here.name);
    return {
      kind: "new",
      why,
      ...(path ? { repoPath: path } : {}),
      ...(name ? { repoName: name } : {}),
      ...(computerOf(r) ? { computer: computerOf(r) } : {}),
      ...(r.when_back === true ? { whenBack: true } : {}),
      wire,
    };
  }
  if (kind === "idea") return { kind: "idea", why, wire };
  if (kind === "remind") return { kind: "remind", when: str(r.when), why, wire };
  if (kind === "schedule") {
    const path = str(r.repo_path);
    // The schedule as the server read it; the fields only for the type.
    const schedule = obj(r.schedule) as unknown as ReturnType<typeof scheduleBody>;
    return {
      kind: "schedule",
      when: str(r.when),
      schedule: schedule || scheduleBody({} as ScheduleFields),
      prompt: str(r.prompt),
      why,
      ...(path ? { repoPath: path, repoName: folderName(path) } : {}),
      wire,
    };
  }
  return null;
}

function commandOf(c: Raw): NonNullable<Piece["command"]> {
  return {
    verb: str(c.verb),
    ...(str(c.title) ? { title: str(c.title) } : {}),
    ...(str(c.to) ? { to: str(c.to) } : {}),
    ...(c.all === true ? { all: true } : {}),
    ...(c.back === true ? { back: true } : {}),
  };
}

/** The words a server command says the top box's own way ("restart
 * db-migration", "move flaky-ci to mac-mini"), so its command rows lead;
 * "" when it names no session. */
export function serverCommandText(c: Piece["command"] | undefined): string {
  if (!c?.title) return "";
  // A session that moved away: "bring back ledger-sync", which the top box
  // reads as Bring back (its name, without the computer it is on).
  if (c.back) return `bring back ${c.title.split("::").pop()}`;
  const verb = c.verb === "resume" ? "wake" : c.verb;
  if (c.verb === "move" || c.verb === "rename") return c.to ? `${c.verb} ${c.title} to ${c.to}` : "";
  return `${verb} ${c.title}`;
}

/** One server piece as a line: where it goes, or held with its places. */
export function pieceOf(raw: unknown): Piece {
  const r = obj(raw);
  const quote = tidyThought(str(r.quote) || str(r.text));
  const why = str(r.why);
  const to = placeOf(r.to, why);
  const choices = (Array.isArray(r.choices) ? r.choices : []).map((c) => placeOf(c, "You picked it")).filter((c): c is Place => !!c);
  const ask = str(r.ask);
  const w = obj(r.where);
  const where = str(w.key) ? { where: { key: str(w.key), label: str(w.label) || str(w.key), here: w.here === true } } : {};
  // "ship X": the box never ships; it opens X, where you read it and ship.
  const ship = !to && ask === "command" && str(obj(r.command).verb) === "ship" ? str(obj(r.command).title) : "";
  if (ship) return { quote, text: str(r.text) || quote, to: null, why, choices: [], ask: "status", look: ship, lookTab: "ship" };
  return {
    quote,
    text: str(r.text) || quote,
    to,
    why: to ? "" : why || "Not sure where this goes",
    choices: to ? [] : choices,
    ...(!to && (ask === "command" || ask === "help" || ask === "status" || ask === "needs_you") ? { ask } : {}),
    ...(!to && str(r.look) ? { look: str(r.look) } : {}),
    ...(!to && str(r.look) && (r.look_tab === "diff" || r.look_tab === "question") ? { lookTab: r.look_tab } : {}),
    ...(!to && ask === "command" && obj(r.command).verb ? { command: commandOf(obj(r.command)) } : {}),
    ...(!to && ask === "command" && str(r.at) ? { timed: true } : {}),
    ...(!to && r.offer_help === true ? { offerHelp: true } : {}),
    ...(!to && r.enter_first === true && choices[0]?.kind === "new" ? { enterFirst: true } : {}),
    ...where,
  };
}

/** The answer of POST /api/dispatch/preview as lines. */
export function piecesOf(body: unknown): Piece[] {
  const list = obj(body).pieces;
  return Array.isArray(list) ? list.map(pieceOf) : [];
}

/** The key one answer is kept under: the words and the session in front
 * (it changes where new work runs). */
export function previewKey(text: string, here: string | null | undefined): string {
  return (here || "") + "\n" + (usePlaceChoice.getState().computer || "") + "\n" + text.trim();
}

export async function fetchPreview(text: string, here: string | null | undefined, signal?: AbortSignal): Promise<Piece[]> {
  return piecesOf(await api("/api/dispatch/preview", { method: "POST", json: { text: text.trim(), ...(here ? { here } : {}), ...choiceField() }, signal }));
}

/** One line the person saw, as POST /api/dispatch `pieces` takes it. */
export type SeenPiece = { quote: string; to?: Record<string, unknown>; picked?: boolean; held?: boolean };

/** A place sent back: the server's own (`wire`) when it came from it, else
 * what a pick by hand says. */
export function wireOf(p: Place): Record<string, unknown> {
  if (p.wire) return p.wire;
  if (p.kind === "session") return { kind: "session", title: p.title, ...(p.also?.length ? { also: p.also } : {}) };
  if (p.kind === "new") return { kind: "new", ...(p.repoPath ? { repo_path: p.repoPath } : {}) };
  if (p.kind === "schedule") return { kind: "schedule", ...(p.repoPath ? { repo_path: p.repoPath } : {}) };
  return { kind: p.kind };
}

/** The lines as Enter sends them: each with the place it showed, a held
 * one marked held (it stays held, whatever changed since). */
export function seenPieces(pieces: readonly Piece[]): SeenPiece[] {
  return pieces.map((p): SeenPiece => (p.to ? { quote: p.quote, to: wireOf(p.to) } : { quote: p.quote, held: true }));
}

export type ServerPlaces = {
  /** The answer for these very words, or null while it is on its way. */
  pieces: Piece[] | null;
  /** The answer could not be had (offline): Enter sends the text alone. */
  failed: boolean;
  /** The key `pieces` answers (previewKey). */
  key: string;
};

/** The server's answer for `text`, asked after typing pauses; answers are
 * kept by their key so going back to earlier words never asks again. */
export function useServerPlaces(text: string, enabled: boolean, here: string | null | undefined): ServerPlaces {
  // The place picker changes where new work goes: asked again.
  usePlaceChoice((s) => s.computer);
  const key = previewKey(text, here);
  const cache = useRef(new Map<string, Piece[]>());
  const [, setTick] = useState(0);
  const [failedKey, setFailedKey] = useState("");
  useEffect(() => {
    if (!enabled || !text.trim() || cache.current.has(key)) return;
    const ctl = new AbortController();
    const timer = setTimeout(() => {
      fetchPreview(text, here, ctl.signal).then(
        (pieces) => {
          const c = cache.current;
          c.set(key, pieces);
          if (c.size > 64) c.delete(c.keys().next().value as string);
          setTick((n) => n + 1);
        },
        () => {
          if (!ctl.signal.aborted) setFailedKey(key);
        }
      );
    }, PREVIEW_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      ctl.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled]);
  return { pieces: enabled ? cache.current.get(key) ?? null : null, failed: failedKey === key, key };
}

/** Enter's lines: the answer shown for these words, else one asked now and
 * awaited a moment (ENTER_WAIT_MS); null when none came (the text goes
 * alone, and the trail says where each piece went). */
export async function piecesForEnter(text: string, here: string | null | undefined, shown: Piece[] | null, waitMs: number = ENTER_WAIT_MS): Promise<Piece[] | null> {
  if (shown) return shown;
  const ctl = new AbortController();
  const late = new Promise<null>((res) => setTimeout(() => res(null), waitMs));
  try {
    return await Promise.race([fetchPreview(text, here, ctl.signal).catch(() => null), late]);
  } finally {
    ctl.abort();
  }
}

/** What the work box's four rows must agree with: where Enter sends the
 * one thought (`piece`, the server's), undefined while it is not known. A
 * session: its name. Held between sessions: their names. Held for "which
 * project?": repo null. A new session or a schedule: its project. */
export function leadOf(piece: Piece | null): WorkLead | undefined {
  if (!piece || piece.why === LOOKING) return undefined;
  const to = piece.to;
  if (to?.kind === "session") {
    const asked = to.answer || to.deny || !!to.choice;
    return { session: to.title, why: asked ? "It asked; this sends your words as a message" : "Where Enter sends it" };
  }
  if (to?.kind === "new" || to?.kind === "schedule") return to.repoPath ? { repo: { path: to.repoPath, name: to.repoName || folderName(to.repoPath) } } : undefined;
  if (to) return undefined;
  const sessions = piece.choices.filter((c) => c.kind === "session").map((c) => (c as { title: string }).title);
  if (piece.enterFirst && sessions.length) {
    // Enter starts the new session (the first place); Send names the
    // session second, for the person who meant it.
    const first = piece.choices[0];
    const repo = first?.kind === "new" && first.repoPath ? { repo: { path: first.repoPath, name: first.repoName || folderName(first.repoPath) } } : {};
    return { session: sessions[0], why: "It just started; this sends your words there", ...repo };
  }
  const projects = piece.choices.filter((c) => c.kind === "new" && c.repoPath);
  // Held with no session to pick ("docs-search is on mac-mini"): Enter
  // sends to none, so Send names none either (choices: []).
  if (!sessions.length) return projects.length >= 2 ? { repo: null, choices: [] } : { choices: [] };
  return sessions.length >= 2 ? { choices: sessions } : undefined;
}
