/** Ctrl+P's send (in app.js): the quick form sends to Home like Home's own
 * field, so every send is an entry in Home's thread, on every computer.
 * While Home is not on screen a notice says what is still to come: Undo
 * while a part waits its few seconds (the words come back to the box), and
 * Choose for a part that needs a place (it opens Home on it). */

import { api } from "../../api/client";
import { toast } from "../../lib/toast";
import { giveBack } from "../../lib/topBoxOpen";
import { useDispatch } from "../dispatch/dispatchStore";
import { homeSay, type SayBody } from "./homeSay";
import { choiceField, usePlaceChoice } from "../omnibox/placeChoice";
import { newRequestId, type HomeEntry, type HomeLeg } from "./homeApi";
import { homeOnScreen, openHome } from "./homeOpen";

export async function quickSend(text: string, here: string | null, pieces?: SayBody["pieces"]): Promise<HomeEntry> {
  const entry = await homeSay({ text, mode: "auto", here, via: "quick", request_id: newRequestId(), pieces, ...choiceField() });
  // The picker's computer was for this send only.
  usePlaceChoice.getState().reset();
  // The tiles' "You sent: …" line follows Dispatch's batches (dispatchStore).
  for (const b of new Set(entry.legs.map((l) => l.batch).filter((b): b is string => !!b))) useDispatch.getState().follow(b);
  if (!homeOnScreen()) sayQuickSent(entry);
  return entry;
}

/** One line the work box placed itself (its Send to <session> or Start a
 * new session): POST /api/home/start, so it is an entry in Home's thread
 * like Enter's, with Home's wait and Undo (the desktop walk: a session
 * started from that row was nowhere in Home). */
export type QuickItem = { action: "continue"; to: string } | { action: "new"; repo?: string; route?: string };

export async function quickStart(text: string, item: QuickItem, opts: { start_anyway?: boolean } = {}): Promise<HomeEntry> {
  const res = await api<{ entry: HomeEntry }>("/api/home/start", {
    method: "POST",
    json: {
      text,
      via: "quick",
      request_id: newRequestId(),
      items: [{ line: text, ...item }],
      ...(opts.start_anyway ? { start_anyway: true } : {}),
    },
  });
  const entry = res.entry;
  for (const b of new Set(entry.legs.map((l) => l.batch).filter((b): b is string => !!b))) useDispatch.getState().follow(b);
  if (!homeOnScreen()) sayQuickSent(entry);
  return entry;
}

/** The notice for a send made while Home is not on screen; null when there
 * is nothing still to come. Pure but for the toast. */
export function quickNotice(entry: Pick<HomeEntry, "legs">): { words: string; act: "undo" | "choose" | "open"; ms: number } | null {
  const going = entry.legs.filter((l) => l.state === "waiting" && l.undo?.can);
  const held = entry.legs.filter((l) => l.state === "held").length;
  if (going.length) {
    const left = Math.max(...going.map((l) => l.seconds_left || 0));
    const extra = held ? " · " + held + " not sent yet: Home shows " + (held === 1 ? "it" : "them") : "";
    return { words: (going.length === 1 ? "Sending it" : "Sending " + going.length + " thoughts") + extra, act: "undo", ms: Math.max(1000, Math.ceil(left * 1000)) };
  }
  if (held) return { words: held === 1 ? "Not sent yet: it needs a place" : held + " thoughts not sent yet: they need a place", act: "choose", ms: 0 };
  if (entry.legs.some((l) => l.kind === "home")) return { words: "Home's agent answers it in Home", act: "open", ms: 0 };
  return null;
}

/** A start from Ctrl+P's New: the same notice when Home is away (a start
 * the server held for a place says so, with Choose). */
export function noticeIfAway(entry: HomeEntry): void {
  if (!homeOnScreen()) sayQuickSent(entry);
}

function sayQuickSent(entry: HomeEntry): void {
  const n = quickNotice(entry);
  if (!n) return;
  if (n.act === "undo") {
    const going = entry.legs.filter((l) => l.state === "waiting" && l.undo?.can);
    toast(n.words, { icon: "st-waiting", duration: n.ms, action: { label: "Undo", onClick: () => void undoQuick(entry, going) } });
  } else {
    toast(n.words, { icon: "st-waiting", action: { label: n.act === "choose" ? "Choose" : "Open in Home", onClick: openHome } });
  }
}

/** Undo from the notice: each waiting part is taken back through Home; the
 * words come back to the box only for what the server took back. */
async function undoQuick(entry: HomeEntry, going: HomeLeg[]): Promise<void> {
  const back: string[] = [];
  let refused = "";
  for (const l of going) {
    try {
      const res = await api<{ entry: HomeEntry }>("/api/home/leg", { method: "POST", json: { entry: entry.id, leg: l.id, act: "undo" } });
      const now = res.entry.legs.find((x) => x.id === l.id);
      if (now && (now.state === "undone" || now.state === "undoing" || now.state === "stopping")) back.push(l.text || "");
    } catch (err) {
      refused = refused || (err as Error).message || "it already went";
    }
  }
  const words = back.length === entry.legs.length ? entry.text : back.filter(Boolean).join("\n");
  if (words) giveBack(words);
  if (refused) toast("Couldn't undo it: " + refused, { error: true, action: { label: "Open in Home", onClick: openHome } });
}
