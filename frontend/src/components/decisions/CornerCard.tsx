/** The corner card — an ask from a session you can't see, that never takes
 * your typing (SPEC §6.6.1, OD-83, T-179).
 *
 * When a session that is not on screen waits on you (its card is in the
 * server's Waiting on you group, its pane is not in the grid, and Needs you
 * is not the open view), one card shows at the bottom right, above the
 * bottom bar: the agent's logo, the session, "asks you · 2 min ago", the
 * question (whole, or "Read it"), Answer and Later.
 *
 *  - It NEVER takes focus when it appears: Y, N, Enter and Space go where
 *    they went before. A click on the card or Alt+A goes to it: an accent
 *    ring, its buttons show their keys, and Esc returns focus to where it
 *    was. A click on a button answers at once (a click is deliberate), but
 *    never inside the guard right after the card appeared or changed
 *    (lib/askGuard).
 *  - Its Yes follows the server's key rule (lib/outwardKeys): an outward Yes
 *    is never plain Y — Shift+Y on a clean card, no key on a careful one.
 *  - One at a time: a second ask waits its turn. ✕ is Later: the
 *    card stays in Needs you and comes back here only when the question
 *    changes (a new card id).
 *  - Never over Needs you, a dialog or a menu you opened, or a narrow
 *    window; and never over the pane that has the keyboard: then it sits
 *    at the top right.
 *  - Never over a control of the page (a button, a link, a field: the
 *    terminal's own text is not one), at either corner: with both corners
 *    over one it waits until they are clear. A terminal that fills the
 *    screen still gets it. And never an ask the page itself shows (Routes ›
 *    Running by itself lists its Needs you rows; newcomer judge 4,
 *    finding 7).
 *  - Off with Settings › Notifications "Show a card when asked"
 *    (`notifications.ask_popup`, lib/ask `useAskPopup`): asks then show only
 *    in panes, the count and the bell.
 *
 * It answers through `POST /api/decisions/{id}/{op}`, the endpoint every
 * surface uses (it writes the answer to Your answers). A No that needs a
 * note opens the card in Needs you, where the note form is. */

import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { ApiError, api } from "../../api/client";
import { cornerCard, useAskPopup } from "../../lib/ask";
import { ANSWER_GUARD_MS, isGoToAsk, notYet } from "../../lib/askGuard";
import { agoWords, lookLine } from "../../lib/cardFace";
import { aimedAt, nextShowing, NOTHING_SHOWN, pressedAt, pressVerdict, signChange, type AskFace, type Showing } from "../../lib/deckHold";
import { useFromPaint, usePaintedKey } from "../../lib/fromPaint";
import { errMsg } from "../../lib/format";
import { overlayOpen } from "../../lib/keymap";
import { notePrefWrite } from "../../lib/prefs";
import { firstPrefsPull, prefsPulled } from "../../lib/prefsSync";
import { noteAnswered, refreshAnswers, unnoteAnswered, useOneCount, useOneList, type ProjectLine, type ServerCard } from "../../lib/oneList";
import { CAREFUL_LINE, keysOf, NO_KEY, OUTWARD_LINE, SHIFT_Y } from "../../lib/outwardKeys";
import { toast } from "../../lib/toast";
import { useUi } from "../../state/store";
import { Icon } from "../../icons";
import { AgentLogo } from "../ui/AgentLogo";
import { btnClass } from "../ui/Button";
import { Kbd } from "../ui/Kbd";
import { AnswerBlock } from "./AnswerBlock";
import { inlineQuestionKey } from "./QuestionBlock";
import { normAnswer, type AnswerModel } from "../../lib/answerBlock";
import { answerFresh, fetchDialog } from "../../lib/flockActions";

/** A No sent at the prompt found it gone or changed: said on the card. */
class PromptMoved extends Error {}
import "./CornerCard.css";

// --- Words -------------------------------------------------------------------------

export const CORNER_FOOT = "What you were typing is kept. Click this card, or press Alt+A, to answer from the keyboard.";
export const CORNER_FOOT_ARMED = "Y and N answer now. Esc goes back to your work.";
export const CORNER_FOOT_ARMED_SHIFT = "Shift+Y and N answer now. Esc goes back to your work.";
export const CORNER_FOOT_ARMED_CLICK = "N answers now; click Yes, it has no key. Esc goes back to your work.";
export const CORNER_LATER = "Later. It stays in Needs you and does not come back here unless the question changes";
/** The way to the whole card when the card shows the prompt's own answers. */
export const CORNER_OPEN = "Answer in Needs you";

/** "3 need you" at the foot of the card: THE count, this card among them
 * (shown from two up). Pure. */
export function needWordsCorner(n: number): string {
  return n + (n === 1 ? " needs you" : " need you");
}

/** A served card as the guard compares two of them (lib/deckHold
 * `sameAsk`): the server's id, stable for the life of an ask, is its key. */
/** The corner's project line (w152): the project's name and which point
 * the answer moves ("Invoice export · point 5 of 6"); the point's words,
 * what happens if you don't answer and the offer stay on the whole card in
 * Needs you, so the corner keeps no more text than before. "" for none.
 * Pure. */
export function cornerProject(p: ProjectLine | null | undefined): string {
  const name = String(p?.name || "").trim();
  if (!p || !p.id || !name) return "";
  const st = p.statement;
  if (!st || !st.n || !st.of) return name;
  return name + " \u00b7 " + (p.proposed ? "proposed point " : "point ") + st.n + " of " + st.of;
}

export function cornerFace(card: Pick<ServerCard, "id" | "kind" | "headline" | "session" | "unreadable">): AskFace {
  return { key: card.id, title: card.session?.title || "", kind: card.kind, want: card.headline, loading: !!card.unreadable };
}

/** Whether a refused answer's own sentence belongs on the card: the
 * question moved on (`gone`, `changed`, or a prompt that changed under the
 * press), or the choice could not be recorded just now (`busy`). */
export function cornerSays(body: { code?: unknown; error?: unknown; dialog_changed?: unknown } | null | undefined): boolean {
  if (!body || typeof body.error !== "string" || !body.error) return false;
  return body.code === "busy" || body.code === "gone" || body.code === "changed" || body.dialog_changed === true;
}

// --- Pure --------------------------------------------------------------------------

/** The ask the corner shows, or null: the first card of Waiting on you (the
 * server's order: oldest first) of a session that is not on screen, not put
 * off with Later, not just answered here. */
export function cornerPick(
  cards: readonly ServerCard[],
  ctx: {
    later: ReadonlySet<string>;
    answered: ReadonlySet<string>;
    onScreen: (title: string) => boolean;
    /** The page itself shows this ask (askOnPage). */
    onPage?: (card: ServerCard) => boolean;
  }
): ServerCard | null {
  for (const c of cards) {
    const title = c.session?.title || "";
    if (c.band !== "blocked" || !title) continue;
    if (ctx.later.has(c.id) || ctx.answered.has(c.id) || ctx.answered.has(c.ref)) continue;
    if (ctx.onScreen(title)) continue;
    if (ctx.onPage?.(c)) continue;
    return c;
  }
  return null;
}

/** Where a page shows an ask itself: a Needs you row of Routes › Running
 * by itself (RunningList `li[data-group="needs"]`), a row that carries the
 * card's id or ref (the away strip's `data-card`, Needs you's `data-ref`),
 * or anything marked `data-ask-shown` with the session's title. */
export function askSelectors(card: Pick<ServerCard, "id" | "ref" | "session">): string {
  const q = (v: string) => '"' + v.replace(/["\\]/g, "\\$&") + '"';
  const title = card.session?.title || "";
  const out: string[] = [];
  if (title) out.push("[data-session=" + q(title) + '][data-group="needs"]', "[data-ask-shown=" + q(title) + "]");
  if (card.id) out.push("[data-card=" + q(card.id) + "]");
  if (card.ref) out.push("[data-ref=" + q(card.ref) + "]");
  return out.join(", ");
}

/** Whether the page itself shows this ask, on screen (not the corner). */
export function askOnPage(card: Pick<ServerCard, "id" | "ref" | "session">, given?: Pick<Document, "querySelectorAll">): boolean {
  const doc = given ?? (typeof document === "undefined" ? null : document);
  const sel = askSelectors(card);
  if (!sel || !doc) return false;
  for (const el of Array.from(doc.querySelectorAll<HTMLElement>(sel))) {
    if (el.closest(".corner-card")) continue;
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) return true;
  }
  return false;
}

/** A control of the page the card must not cover. */
export const PAGE_CONTROL =
  'button, a[href], input, select, textarea, summary, [role="button"], [role="link"], [role="tab"], [role="menuitem"], [role="checkbox"], [role="switch"], [role="option"], [contenteditable="true"], [contenteditable=""]';
/** What is not the page's: the card itself, the toasts that share its
 * corner, and the terminal panes (the card is for asks while you type in a
 * terminal: it may sit over one, even one that fills the screen, and only
 * the pane with the keyboard moves it, cornerPlace). Home is drawn as a pane
 * but is no terminal: its buttons are buttons (CI 631: the card sat on its
 * Start and on "One session with all 3 lines"). */
const NOT_A_CONTROL = ".corner-card, .ui-toasts, .pane:not(.home-pane)";

/** What the card keeps clear whether or not it has the keyboard: Home's
 * typing box, its plans and its foot's row of buttons (the typed line alone
 * was not enough: Start grew under the card as lines were typed). Not the
 * field's whole box: under Home open large it fills the screen, and the card
 * may still lie over Home's thread. */
const KEEP_CLEAR = ".home-input, .home-plans, .home-field-foot";

/** The boxes of what the card keeps clear (KEEP_CLEAR), on screen. */
export function keepClearBoxes(doc: Pick<Document, "querySelectorAll"> = document): Box[] {
  const out: Box[] = [];
  for (const el of Array.from(doc.querySelectorAll<HTMLElement>(KEEP_CLEAR))) {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) out.push({ top: r.top, bottom: r.bottom, left: r.left, right: r.right });
  }
  return out;
}

/** Whether the card's box lies over any of these (a control, a field). Pure. */
export function coversAny(card: Box, boxes: readonly Box[]): boolean {
  return boxes.some((b) => overlaps(card, b));
}

/** The boxes of the page's controls under either place the card can take. */
export function controlBoxes(places: readonly Box[], doc: Pick<Document, "querySelectorAll"> = document): Box[] {
  const out: Box[] = [];
  for (const el of Array.from(doc.querySelectorAll<HTMLElement>(PAGE_CONTROL))) {
    if (el.closest(NOT_A_CONTROL)) continue;
    const r = el.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) continue;
    const b = { top: r.top, bottom: r.bottom, left: r.left, right: r.right };
    if (places.some((p) => overlaps(p, b))) out.push(b);
  }
  return out;
}

/** Under this width the corner card is the small one: the head, the
 * headline and the buttons (judge 3, N3). */
export const CORNER_SMALL_PX = 1200;

/** What two lines of the small card hold, in characters (300 px wide; the
 * headline's 13 px semibold, the look-at line's 12 px), kept on the short
 * side: past it the text is cut, and a cut line is not read. */
export const SMALL_HEAD_CHARS = 64;
export const SMALL_LOOK_CHARS = 76;

/** The small card's button in place of a Yes the person can't read there:
 * it opens the card on Needs you. */
export const CORNER_READ = "Read it";

const plainWords = (x: string) =>
  x
    .toLowerCase()
    .replace(/[\u201c\u201d"'\u2018\u2019]/g, "")
    .replace(/\s+/g, " ")
    .replace(/[.!:;,\s]+$/, "")
    .trim();

/** What the small card (under CORNER_SMALL_PX) shows, so it never offers a
 * Yes for something the person can't read on it (judge 3): the look-at line
 * whenever the headline does not already show all of it (a cut headline
 * shows none of it), and only Read it in place of Yes for a plan, a headline
 * cut at two lines, or a look-at line too long for its two. Pure. */
export function smallFace(card: Pick<ServerCard, "kind" | "headline" | "plan" | "look_at">): { look: string; read: boolean } {
  const head = String(card.headline || "");
  const look = lookLine(card.look_at);
  const cut = head.length > SMALL_HEAD_CHARS;
  const shown = !look || (!cut && plainWords(head).includes(plainWords(card.look_at?.text || "")));
  const read = (card.kind === "plan" && !!card.plan) || cut || (!shown && look.length > SMALL_LOOK_CHARS);
  return { look: shown || read ? "" : look, read };
}

/** What three wrapped lines of the pop-up hold, in characters (340 px wide,
 * 13 px semibold), kept on the short side. */
export const CORNER_Q_CHARS = 120;
/** The pop-up's button that opens the card in Needs you. */
export const CORNER_ANSWER = "Answer";
/** When not one whole sentence of the question fits its three lines. */
export const CORNER_LONG = "It asks a longer question.";

/** The question as the pop-up shows it: whole when it fits three lines;
 * else the whole sentences that fit and `fits: false` (its button is then
 * Read it) — never a sentence cut. Pure. */
export function cornerQuestion(headline: string, max: number = CORNER_Q_CHARS): { text: string; fits: boolean } {
  const all = String(headline || "").replace(/\s+/g, " ").trim();
  if (all.length <= max) return { text: all, fits: true };
  const parts = all.split(/(?<=[.!?])\s+/);
  let text = "";
  for (const p of parts) {
    const next = text ? text + " " + p : p;
    if (next.length > max) break;
    text = next;
  }
  return { text: text || CORNER_LONG, fits: false };
}

/** Whether the card carries the prompt's own answers, as Needs you shows
 * them in place of the card's Yes and No (DecisionCard answerShown). Pure. */
export function ownAnswers(card: { answer?: unknown }): boolean {
  const m = normAnswer(card.answer);
  return !!m && m.shape !== "unread";
}

/** Whether the pop-up offers the card's own Yes and No: only a card without
 * the prompt's own answers (those show in their words, as on Needs you: one
 * wording for the same answer in both places, owner's laptop, update 2),
 * and a plain pair that is safe from here — the whole question shown, a Yes that sends
 * nothing out and is not careful (a push, an rm or a deploy opens the card),
 * a No that needs no why, no held-back code, and both labels short enough
 * for one row. A permission's No takes its why only if one is given: here
 * it is answered at the prompt with none (`cornerNoAtPrompt`). An edit (its
 * diff) opens the card. Pure. */
export function cornerPair(card: Pick<ServerCard, "yes" | "no" | "trust" | "kind" | "answer">, fits: boolean): boolean {
  return !ownAnswers(card) && plainPair(card, fits);
}

/** Whether the card's Yes and No are safe to answer from the corner (the
 * rest of cornerPair): shown as their buttons when the card has no answers
 * of its own, else Y and N still answer it beside the prompt's answers.
 * Pure. */
export function plainPair(card: Pick<ServerCard, "yes" | "no" | "trust" | "kind" | "answer">, fits: boolean): boolean {
  const { yes, no } = card;
  if (!fits || !yes?.op || !no?.op || card.trust?.hash) return false;
  if (card.kind === "plan" || card.kind === "choice") return false;
  if (yes.outward || yes.careful) return false;
  if (no.note_required && !cornerNoAtPrompt(card)) return false;
  return (yes.label || "").length + (no.label || "").length <= CORNER_PAIR_CHARS;
}

/** The pair's two labels together, at most, for one row beside Answer
 * (Later sits on the head's line): "Sure, just this once" and "No thanks…"
 * fit. */
export const CORNER_PAIR_CHARS = 36;

/** The prompt's own No row, when the pop-up answers a permission's No at
 * the prompt with no why (the why is optional; the card's op takes one).
 * null for anything else, an edit included. Pure. */
export function cornerNoAtPrompt(card: Pick<ServerCard, "kind" | "answer">): AnswerModel["answers"][number] | null {
  if (card.kind !== "permission") return null;
  const m = normAnswer(card.answer);
  if (!m || m.shape !== "permission") return null;
  return m.answers.find((a) => a.kind === "no") || null;
}

/** The longest command, and all the answers' words together, the pop-up
 * answers in place (w138): longer opens Needs you on the card. */
export const CORNER_BLOCK_CMD = 120;
export const CORNER_BLOCK_WORDS = 200;

/** The answer block the pop-up answers in place, or null (its Answer opens
 * Needs you on the card): a short prompt only — a permission, a folder to
 * trust, a one-step question or a question in words, whose command, answers
 * or question fit. An edit (its
 * diff), a plan, steps or boxes go to Needs you. Pure. */
export function cornerBlock(card: { answer?: unknown }): AnswerModel | null {
  const m = normAnswer(card.answer);
  if (!m) return null;
  // A question in words: its box, when the question fits the pop-up whole.
  if (m.shape === "text") return cornerQuestion(m.title).fits ? m : null;
  if (!m.answers.length) return null;
  if (!(m.shape === "permission" || m.shape === "trust" || m.shape === "question")) return null;
  if (m.shape === "question" && (m.multi || (m.steps && m.steps.of > 1))) return null;
  if ((m.what.command || "").length > CORNER_BLOCK_CMD) return null;
  const words = m.answers.reduce((n, a) => n + a.label.length, 0);
  return words > CORNER_BLOCK_WORDS ? null : m;
}

/** The tours_seen entry (synced per person, lib/prefs) once the foot's hint
 * has been shown: it shows on one card, then never again (judge 3, N3). */
export const CORNER_HINT_SEEN = "corner-hint";

/** How long the hint's card has to stay on screen before the hint counts as
 * seen: a card that shows for a moment and gives way to another (the panes
 * changing) has not been read, and the next card carries the hint. */
export const CORNER_HINT_MS = 2000;

/** Whether this card shows the hint line: the person has never seen it, or
 * this is the card it first showed on (it stays for that card). Pure. */
export function cornerHint(seen: readonly string[], hintCard: string, id: string): boolean {
  return hintCard ? hintCard === id : !seen.includes(CORNER_HINT_SEEN);
}

/** Where the card goes: the bottom right, else the top right, clear of
 * every panel being edited (`avoid`) and of the pane that has the keyboard
 * (`pane`). A pane only moves it: over a pane that fills the screen it goes
 * to the top right, away from the line being typed (the corner card is for
 * asks while you type in a terminal, SPEC §6.6.1). Only a panel being edited
 * keeps it off the screen. Pure. */
export function cornerPlace(bottom: Box, top: Box, avoid: readonly Box[], pane?: Box | null): "bottom" | "top" | "off" {
  const clear = (c: Box) => !avoid.some((b) => overlaps(c, b));
  const free = (c: Box) => clear(c) && !(pane && overlaps(c, pane));
  if (free(bottom)) return "bottom";
  if (free(top)) return "top";
  if (pane && clear(top)) return "top";
  if (pane && clear(bottom)) return "bottom";
  return "off";
}

/** Where the card is and whether it is folded to one line. */
export type CornerSpot = {
  place: "bottom" | "top" | "off";
  fold: boolean;
  narrow?: boolean;
  /** The top place lowered to here (px from the window's top): under the
   * header of the pane with the keyboard, on its terminal's top lines. */
  at?: number;
};

/** Where the card's top goes to sit under a pane's header and tabs: just
 * inside its terminal's lines (`screen`). Pure. */
export function underHeader(screen: Box): number {
  return Math.round(screen.top + 4);
}

/** The card's place with what it must not cover: the whole card at a free
 * corner; with no free corner, folded to one line (the head, the session,
 * "asks you", the headline cut) where that line covers nothing, else where it
 * is clear of what is being edited; off only when even the line would sit on
 * that (judge 9, finding 8: it sat over a pane's answer choices and over
 * Routes' "What it does"). `cover` is the page's controls and the text being
 * read (`readBoxes`), `edit` the panels being edited. Pure. */
export function cornerSpot(
  whole: { bottom: Box; top: Box },
  line: { bottom: Box; top: Box },
  edit: readonly Box[],
  cover: readonly Box[],
  pane?: Box | null,
  /** The line drawn CORNER_SLIM_LINE_PX wide, at the right edge: where the
   * full line would clip the end of a line of text (a 200 % window). */
  slim?: { bottom: Box; top: Box }
): CornerSpot {
  const all = [...edit, ...cover];
  const full = cornerPlace(whole.bottom, whole.top, all, pane);
  if (full !== "off") return { place: full, fold: false };
  const thin = cornerPlace(line.bottom, line.top, all, pane);
  if (thin !== "off") return { place: thin, fold: true };
  const thinner = slim ? cornerPlace(slim.bottom, slim.top, all, pane) : "off";
  if (thinner !== "off") return { place: thinner, fold: true, narrow: true };
  // Even its one line would cover a control or the line being typed: not
  // shown (the count and the bell still say it).
  return { place: "off", fold: false };
}

/** How far apart the points are that look under either corner for text. */
export const READ_STEP_X = 40;
export const READ_STEP_Y = 16;

/** What is under the corners that the person reads or presses: the box of
 * each text or control found at a grid of points over `places` (`probe`
 * answers for one point). A terminal's lines count where they hold text,
 * not where they are blank. Pure but for `probe`. */
export function readBoxes(places: readonly Box[], probe: (x: number, y: number) => Box | null): Box[] {
  const out: Box[] = [];
  const seen = new Set<string>();
  for (const p of places) {
    for (let y = p.top + READ_STEP_Y / 2; y < p.bottom; y += READ_STEP_Y) {
      for (let x = p.left + READ_STEP_X / 2; x < p.right; x += READ_STEP_X) {
        if (out.some((b) => x >= b.left && x <= b.right && y >= b.top && y <= b.bottom)) continue;
        const b = probe(x, y);
        if (!b) continue;
        const k = [b.top, b.bottom, b.left, b.right].map(Math.round).join(",");
        if (seen.has(k)) continue;
        seen.add(k);
        out.push(b);
      }
    }
  }
  return out;
}

/** Not the page's: the card itself and the panels that share its corner. */
const NOT_THE_PAGE = ".corner-card, .corner-stack, .ui-toasts, .xterm-helpers";

/** The text or control at one point of the page, under the card: the
 * line of text the point is on (a non-blank run), or the control. */
export function textAt(doc: Document = document): (x: number, y: number) => Box | null {
  const box = (r: DOMRect | ClientRect) => ({ top: r.top, bottom: r.bottom, left: r.left, right: r.right });
  return (x, y) => {
    const under = doc.elementsFromPoint(x, y).find((el) => !el.closest(NOT_THE_PAGE)) as HTMLElement | undefined;
    if (!under) return null;
    // A terminal's lines take no pointer: read the line at this height, as
    // far as its last letter.
    const term = under.closest(".xterm");
    if (term) return termTextAt(doc, term, x, y);
    const control = under.closest(PAGE_CONTROL);
    if (control && !control.closest(".xterm")) return box(control.getBoundingClientRect());
    for (const n of Array.from(under.childNodes)) {
      if (n.nodeType !== 3 || !(n.textContent || "").trim()) continue;
      const range = doc.createRange();
      range.selectNodeContents(n);
      for (const r of Array.from(range.getClientRects())) {
        if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) return box(r);
      }
    }
    return null;
  };
}

/** The text of a terminal's line at (x, y), from its start to its last
 * letter (the blanks after it are not text). */
/** A terminal row drawn only of box lines and blocks (the rule a CLI draws
 * over its input box): nothing there is read, the card may lie over it
 * (CI 623: the rule across a 200 % window kept the card off). Pure. */
export function onlyRules(text: string): boolean {
  return /^[\s\u2500-\u259f]*$/.test(text) && /\S/.test(text);
}

function termTextAt(doc: Document, term: Element, x: number, y: number): Box | null {
  for (const row of Array.from(term.querySelectorAll<HTMLElement>(".xterm-rows > div"))) {
    const r = row.getBoundingClientRect();
    if (y < r.top || y > r.bottom) continue;
    if (onlyRules(row.textContent || "")) return null;
    const walker = doc.createTreeWalker(row, 4);
    let last: Text | null = null;
    let at = 0;
    for (let n = walker.nextNode() as Text | null; n; n = walker.nextNode() as Text | null) {
      const i = (n.data || "").search(/\S\s*$/);
      if (i >= 0) {
        last = n;
        at = i;
      }
    }
    if (!last) return null;
    const range = doc.createRange();
    range.setStart(row, 0);
    range.setEnd(last, at + 1);
    const end = range.getBoundingClientRect().right;
    return x <= end ? { top: r.top, bottom: r.bottom, left: r.left, right: end } : null;
  }
  return null;
}

/** The height of the card folded to one line. */
export const CORNER_LINE_PX = 40;

/** The folded line's width when the whole card's width finds no clear
 * corner (CornerCard.css --corner-slim-line): the head, the session cut,
 * Answer and ✕. */
export const CORNER_SLIM_LINE_PX = 240;

/** Whether the corner shows nothing at all now. */
export function cornerHidden(ctx: { on: boolean; view: string; overlay: boolean; narrow: boolean }): boolean {
  return !ctx.on || ctx.view === "decisions" || ctx.overlay || ctx.narrow;
}

/** What a key does on the card once you went to it (null: not its key). */
export type CornerKeyAct = { act: "yes" } | { act: "no" } | { act: "say"; line: string } | { act: "back" } | { act: "read" };
export function cornerKey(
  e: { key: string; shiftKey?: boolean; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean; repeat?: boolean },
  card: Pick<ServerCard, "yes" | "no" | "extras">,
  armed: boolean,
  /** The small card shows Read it in place of Yes: Y does what it does. */
  read = false
): CornerKeyAct | null {
  if (!armed || e.ctrlKey || e.metaKey || e.altKey) return null;
  if (e.key === "Escape") return { act: "back" };
  if (e.repeat) return null;
  const k = e.key.toLowerCase();
  if (k === "n") return card.no ? { act: "no" } : null;
  if (k !== "y" || !card.yes) return null;
  if (read) return { act: "read" };
  const keys = keysOf(card);
  // The server's key rule (lib/outwardKeys): no key on a careful Yes; never
  // plain Y on an outward one, Shift+Y when it is clean.
  if (keys?.careful) return { act: "say", line: CAREFUL_LINE };
  if (keys?.outward && !e.shiftKey) return { act: "say", line: OUTWARD_LINE };
  return { act: "yes" };
}

/** The key the Yes button shows once you went to the card. */
export function yesKey(card: Pick<ServerCard, "yes" | "extras">): string {
  const keys = keysOf(card);
  if (keys?.careful) return NO_KEY;
  return keys?.outward ? SHIFT_Y : "Y";
}


type Box = { top: number; bottom: number; left: number; right: number };
/** Whether two boxes overlap (the card over the pane with the keyboard). */
export function overlaps(a: Box, b: Box): boolean {
  return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
}

/** The session's pane is in the grid, on screen. */
function paneShown(title: string): boolean {
  if (typeof document === "undefined" || useUi.getState().view !== "grid") return false;
  const sel = '.pane[data-title="' + (typeof CSS !== "undefined" && CSS.escape ? CSS.escape(title) : title.replace(/"/g, '\\"')) + '"]';
  const el = document.querySelector(sel) as HTMLElement | null;
  if (!el) return false;
  return paneSeen(el, { elementsFromPoint: (x, y) => document.elementsFromPoint?.(x, y) ?? [], innerWidth: window.innerWidth, innerHeight: window.innerHeight }, !document.elementsFromPoint);
}

/** Over a tile without hiding it: the corner's own panels. */
const NOT_OVER_A_TILE = ".corner-card, .corner-stack, .ui-toasts, .typing-band";

/** Whether the person can see this tile: it has a size, and at one of nine
 * points spread over it the page's top thing is part of it (owner's laptop,
 * update 2: a tile under Home open large still measured 605 x 409 and its
 * session got no corner card). The corner's own panels do not hide it.
 * `sizeOnly`: a page that cannot say what is on top (the size decides). */
export function paneSeen(
  pane: HTMLElement,
  at: { elementsFromPoint: (x: number, y: number) => Element[]; innerWidth: number; innerHeight: number },
  sizeOnly = false
): boolean {
  const r = pane.getBoundingClientRect();
  if (!(r.width > 0 && r.height > 0)) return false;
  if (sizeOnly) return true;
  for (const fx of [1 / 6, 1 / 2, 5 / 6]) {
    for (const fy of [1 / 6, 1 / 2, 5 / 6]) {
      const x = r.left + r.width * fx;
      const y = r.top + r.height * fy;
      if (x < 0 || y < 0 || x >= at.innerWidth || y >= at.innerHeight) continue;
      const top = at.elementsFromPoint(x, y).find((e) => !e.closest(NOT_OVER_A_TILE));
      if (top && pane.contains(top)) return true;
    }
  }
  return false;
}

/** What the card must not cover: a field
 * being typed in (outside a pane: keyboardPane) and the panel it is part of (a route's settings, a form, a
 * side column); and a panel open for editing, focused or not (a route's
 * stop opened in place, `.re-open`; anything marked `data-editing`). */
const EDIT_PANEL = '[role="dialog"], form, fieldset, aside, [data-editing], .re-open, .rs-side, .re-editor';
const OPEN_FOR_EDIT = "[data-editing], .re-open";
export function editedBoxes(doc: Document = document): HTMLElement[] {
  const out: HTMLElement[] = [];
  const a = doc.activeElement as HTMLElement | null;
  // A terminal takes the keys as the keyboard pane (keyboardPane), not as a
  // field; any other field is one, Home's open large included.
  if (a && a !== doc.body && !a.closest(".corner-card") && !a.closest(".xterm")) {
    const typing = a.matches("input, textarea, select, [contenteditable=''], [contenteditable='true']");
    if (typing) out.push((a.closest(EDIT_PANEL) as HTMLElement | null) || a);
  }
  doc.querySelectorAll<HTMLElement>(OPEN_FOR_EDIT).forEach((el) => out.push(el));
  return out;
}

/** The last `rows` lines of the pane with the keyboard, across its width:
 * the line being typed and the few above it. Neither the corner card nor a
 * toast covers them (owner's laptop, one pane at 1500 x 950: the card hid the
 * end of the prompt line for 11 s). Pure. */
export function typingBand(pane: Box, rowPx: number, rows = 4): Box {
  return { left: pane.left, right: pane.right, top: Math.max(pane.top, pane.bottom - rows * rowPx), bottom: pane.bottom };
}

/** The newer half of the terminal with the keyboard: from its middle to its
 * foot, the line being typed and what the agent just wrote above it. The
 * card may lie over the older lines at the pane's top right, never over
 * these (CI 631: the whole card reached the middle of the terminal being
 * clicked into); a whole card that would reach them folds. Pure. */
export function newerHalf(screen: Box): Box {
  return { left: screen.left, right: screen.right, top: Math.round((screen.top + screen.bottom) / 2), bottom: screen.bottom };
}

/** Whether the card, at `next` (its place and form, "" when not shown),
 * arrives somewhere it was not (`was`): where none was, or at another place
 * or form. A card that becomes another question in the same place does not
 * arrive: the hand may be on it, and the guard's "not taken" sign answers a
 * press there. Pure. */
export function arrivesAt(was: string, next: string): boolean {
  return !!next && next !== was;
}

/** The text boxes not inside `pane`: with the keyboard in a pane, its own
 * lines under the top corner do not keep the card off it (the card sits at
 * the pane's top right, the line being typed stays clear). Pure. */
export function outsidePane(boxes: readonly Box[], pane: Box | null): Box[] {
  if (!pane) return boxes.slice();
  return boxes.filter((b) => !(b.left >= pane.left && b.right <= pane.right && b.top >= pane.top && b.bottom <= pane.bottom));
}

/** The boxes that lie outside every one of these tiles (a tile's own
 * lines left out). Pure. */
export function outsidePanes(boxes: readonly Box[], panes: readonly Box[]): Box[] {
  return panes.reduce<Box[]>((left, p) => outsidePane(left, p), boxes.slice());
}

/** The panes open, in order (their titles and kinds), and the tab each
 * shows (a pane's Thread or Diff over its terminal). */
function paneTitles(): string {
  const panes = Array.from(document.querySelectorAll<HTMLElement>("section.pane")).map((el) => el.dataset.title || el.className);
  const tabs = Array.from(document.querySelectorAll<HTMLElement>("section.pane [role=tab][aria-selected=true]")).map((el) => el.dataset.tab || "");
  return panes.join(",") + "/" + tabs.join(",");
}

/** Reading areas the card may lie over when no place is free, as over a
 * tile's lines: Home's thread when Home is open large. */
const READ_AREAS = ".home-over .home-scroll";

/** A pane's terminal lines (its `.xterm-screen`), never its header and its
 * tabs: those stay clear of the card. null: no terminal. */
function termBox(el: HTMLElement | null): Box | null {
  const r = el?.querySelector(".xterm-screen")?.getBoundingClientRect();
  return r && r.width && r.height ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
}

/** The pane's line height, from its terminal's rows (18 px if unknown). */
function rowPxOf(pane: HTMLElement): number {
  const row = pane.querySelector(".xterm-rows > div") as HTMLElement | null;
  const h = row?.getBoundingClientRect().height || 0;
  return h > 4 ? h : 18;
}

/** The band of the pane with the keyboard, its terminal's screen if any. */
function typingBandNow(doc: Document = document): Box | null {
  const p = keyboardPane(doc);
  if (!p) return null;
  const screen = p.querySelector(".xterm-screen") as HTMLElement | null;
  if (!screen) return null;
  const r = screen.getBoundingClientRect();
  return r.width && r.height ? typingBand({ left: r.left, right: r.right, top: r.top, bottom: r.bottom }, rowPxOf(p)) : null;
}

/** The pane that has the keyboard, if any: the card moves off it but is
 * never hidden for it (cornerPlace). */
export function keyboardPane(doc: Document = document): HTMLElement | null {
  const a = doc.activeElement as HTMLElement | null;
  if (!a || a === doc.body || a.closest(".corner-card")) return null;
  return (a.closest(".pane") as HTMLElement | null) || null;
}

// --- Later, by card id: kept, so a card put away doesn't come back ---------------------

/** Card ids put away with Later (✕), newest last. An id is the ask itself
 * (core.decisions `_card_id`: its kind and what it asks), so a question
 * that changes is a new card and does show. */
const LATER_KEY = "mf-corner-later";
const LATER_MAX = 200;
function loadLater(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(LATER_KEY) || "[]");
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}
/** `ids` with `id` added, the oldest dropped past LATER_MAX. Pure. */
export function laterWith(ids: readonly string[], id: string): string[] {
  return [...ids.filter((x) => x !== id), id].slice(-LATER_MAX);
}
const putOff = new Set<string>(loadLater());
function putAwayId(id: string): void {
  const next = laterWith([...putOff], id);
  putOff.clear();
  next.forEach((x) => putOff.add(x));
  try {
    localStorage.setItem(LATER_KEY, JSON.stringify(next));
  } catch {
    /* storage unavailable: for this page only */
  }
}

/** The card the hint first showed on, this page. */
let hintCard = "";
function markHintSeen(): void {
  const seen = useUi.getState().toursSeen;
  if (seen.includes(CORNER_HINT_SEEN)) return;
  const next = [...seen, CORNER_HINT_SEEN];
  try {
    localStorage.setItem("mf_tours_seen", JSON.stringify(next));
    notePrefWrite("mf_tours_seen");
  } catch {
    /* storage unavailable */
  }
  useUi.setState({ toursSeen: next });
}

// --- The card ------------------------------------------------------------------------

/** How often what is on screen is looked at again (a pane opened or closed). */
const LOOK_MS = 1500;
/** After the keyboard moves or the window changes: one more look this soon. */
const SETTLE_LOOK_MS = 250;

export function CornerCard() {
  const on = useAskPopup();
  const list = useOneList();
  // THE count (lib/oneList): the number the Needs you tab, Home, the
  // sidebar and the phone say, at the foot of the card.
  const need = useOneCount()?.count || 0;
  const view = useUi((s) => s.view);
  const dialog = useUi((s) => s.openDialog);
  // Re-read what is on screen when the grid changes, and now and then.
  useUi((s) => s.gridRows);
  useUi((s) => s.hidden);
  useUi((s) => s.focused);
  const [, setTick] = useState(0);
  const [later, setLater] = useState<ReadonlySet<string>>(() => new Set(putOff));
  const [answered, setAnswered] = useState<ReadonlySet<string>>(new Set());
  const [armed, setArmed] = useState(false);
  const [line, setLine] = useState("");
  const [busy, setBusy] = useState(false);
  const [spot, setSpot] = useState<CornerSpot>({ place: "bottom", fold: false });
  const place = spot.place;
  // Where the card's foot was when last drawn at the bottom; its height
  // when last drawn whole (a folded card still places the whole one).
  const bottomAt = useRef(0);
  const wholeH = useRef(0);
  const wholeW = useRef(0);
  const toursSeen = useUi((s) => s.toursSeen);
  const root = useRef<HTMLElement | null>(null);
  const backTo = useRef<HTMLElement | null>(null);
  // When the card shown appeared or became another question (lib/deckHold
  // `nextShowing`): a press right after it is not taken.
  const shown = useRef<Showing>(NOTHING_SHOWN);

  useEffect(() => {
    const t = window.setInterval(() => setTick((n) => n + 1), LOOK_MS);
    // The keyboard moved or the window changed: look now, and once more when
    // the panes have settled, so the line being typed is clear at once.
    let again = 0;
    const onFocus = () => {
      setTick((n) => n + 1);
      clearTimeout(again);
      again = window.setTimeout(() => setTick((n) => n + 1), SETTLE_LOOK_MS);
    };
    // Typing and clicks change the page under the card (Home's field grows a
    // line, a plan, a button): one look soon after, at most one waiting.
    let soonT = 0;
    const soon = () => {
      if (soonT) return;
      soonT = window.setTimeout(() => {
        soonT = 0;
        setTick((n) => n + 1);
      }, SETTLE_LOOK_MS);
    };
    window.addEventListener("focusin", onFocus);
    window.addEventListener("resize", onFocus);
    window.addEventListener("input", soon, true);
    window.addEventListener("click", soon, true);
    return () => {
      clearInterval(t);
      clearTimeout(again);
      clearTimeout(soonT);
      window.removeEventListener("focusin", onFocus);
      window.removeEventListener("resize", onFocus);
      window.removeEventListener("input", soon, true);
      window.removeEventListener("click", soon, true);
    };
  }, []);

  const narrow = typeof window !== "undefined" && window.innerWidth < 600;
  const small = typeof window !== "undefined" && window.innerWidth < CORNER_SMALL_PX;
  const hidden = cornerHidden({ on, view, overlay: !!dialog || overlayOpen(), narrow });
  const card = hidden ? null : cornerPick(list?.cards || [], { later, answered, onScreen: paneShown, onPage: (c) => askOnPage(c) });
  const id = card?.id || "";
  shown.current = nextShowing(shown.current, card ? cornerFace(card) : null, {
    id: card?.id,
    acted: (k) => answered.has(k) || later.has(k),
  });
  useFromPaint(shown);

  // Alt+A goes here while it shows (lib/ask `cornerCard`) — not while it is
  // off (both corners over what is being edited): nothing invisible arms.
  const off = place === "off";
  useEffect(() => {
    cornerCard.set(!!id && !off);
    return () => cornerCard.set(false);
  }, [id, off]);
  // A new card starts unarmed, with nothing said.
  // A card that becomes another one disarms: a key meant for the one before
  // never answers it (a question's steps keep one id: core.decisions).
  useEffect(() => {
    setLine("");
    setArmed(false);
  }, [id]);
  const painted = usePaintedKey(id);

  const arm = () => {
    if (armed || !root.current) return;
    readHint();
    const a = document.activeElement as HTMLElement | null;
    backTo.current = a && !root.current.contains(a) ? a : backTo.current;
    setArmed(true);
    root.current.focus({ preventScroll: true });
  };
  const disarm = (refocus: boolean) => {
    setArmed(false);
    const to = backTo.current;
    backTo.current = null;
    if (refocus && to && to.isConnected) to.focus({ preventScroll: true });
  };

  // Alt+A: window capture, so it works from a terminal too.
  useEffect(() => {
    if (!id) return;
    const onKey = (e: KeyboardEvent) => {
      if (!isGoToAsk(e) || useUi.getState().openDialog || off) return;
      e.preventDefault();
      e.stopPropagation();
      arm();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });

  // Never over the pane that has the keyboard, nor a panel being edited
  // (a route's settings), nor a control of the page (judge 4, finding 7):
  // then at the top right, else not at all until that is clear (judge 3,
  // N3). Placed when it comes, then it stays where and as it came: a page's
  // text arriving under it never moves or folds it (owner's laptop: whole at
  // the bottom right, folded at the top right 2.3 s later, under the hand).
  // Only what the person does places it again: the keyboard going elsewhere,
  // the window's size.
  const pinned = useRef<{ id: string; spot: CornerSpot; why: string } | null>(null);
  useLayoutEffect(() => {
    const el = root.current;
    if (!el) return;
    const kp = keyboardPane();
    // What the person changed on the screen: the keyboard's pane, a field,
    // the window, the view, the panes open, Home open large. Anything else
    // (lines scrolling under it, a toast) never moves it.
    const why = [kp?.dataset.title || "", editedBoxes().length, window.innerWidth, window.innerHeight, location.hash, paneTitles(), !!document.querySelector(".home-over")].join("|");
    // It stays as it came, unless a control or a field has come under it
    // (CI 631: Home's field grew under the card, and a press meant for Start
    // landed on it): then it is placed again.
    const now = el.getBoundingClientRect();
    const under = () => {
      const r = { top: now.top, bottom: now.bottom, left: now.left, right: now.right };
      const kept = [...keepClearBoxes(), ...editedBoxes().map((b) => b.getBoundingClientRect())];
      return [...kept, ...controlBoxes([r])];
    };
    if (pinned.current?.id === id && pinned.current.why === why && !coversAny(now, under())) return;
    const pin = (s: CornerSpot) => {
      // A card in sight keeps its place; one not shown is looked at again on
      // every look (nothing is under the hand there).
      pinned.current = id && s.place !== "off" ? { id, spot: s, why } : null;
      setSpot((was) => (was.place === s.place && was.fold === s.fold && !!was.narrow === !!s.narrow && was.at === s.at ? was : s));
    };
    // Where it would sit at each corner: the bottom one as it was last
    // drawn there (over the bottom bar, the memory strip when it shows),
    // the top one under the two top bars (CornerCard.css).
    const r = el.getBoundingClientRect();
    const folded = el.dataset.fold === "true";
    if (!folded) {
      wholeH.current = r.height;
      wholeW.current = r.width;
    }
    const h = wholeH.current || r.height;
    if (place === "bottom") bottomAt.current = r.bottom;
    const low = bottomAt.current || window.innerHeight - 42;
    const css = getComputedStyle(document.documentElement);
    const bar = (name: string, or: number) => parseFloat(css.getPropertyValue(name)) || or;
    const high = bar("--upper-bar-h", 38) + bar("--lower-bar-h", 34) + 12;
    // A folded card keeps the whole one's width (CornerCard.css), but for a
    // narrow line: the whole width as last drawn whole.
    const { right } = r;
    const left = right - (wholeW.current || r.width);
    const bottomBox = { top: low - h, bottom: low, left, right };
    const topBox = { top: high, bottom: high + h, left, right };
    // The line being typed in the pane with the keyboard is never covered,
    // nor the newer half of its terminal; nor Home's field, typed in or not.
    const band = typingBandNow();
    const screen = termBox(kp);
    const edit = [...editedBoxes().map((b) => b.getBoundingClientRect()), ...keepClearBoxes(), ...(band ? [band] : []), ...(screen ? [newerHalf(screen)] : [])];
    const pane = kp?.getBoundingClientRect() || null;
    const probe = textAt();
    // The bottom right first: free there, the top is not looked under.
    const clearLow = !edit.some((b) => overlaps(b, bottomBox)) && !(pane && overlaps(pane, bottomBox));
    if (clearLow && !controlBoxes([bottomBox]).length && !readBoxes([bottomBox], probe).length) return pin({ place: "bottom", fold: false });
    // The page's controls and the text being read under either corner, the
    // terminals' lines included (judge 9, finding 8) — but for the pane with
    // the keyboard: the card may sit on its top lines, at its top right.
    const controls = controlBoxes([bottomBox, topBox]);
    const read = readBoxes([bottomBox, topBox], probe);
    const cover = [...controls, ...outsidePane(read, termBox(kp))];
    const line = {
      bottom: { top: low - CORNER_LINE_PX, bottom: low, left, right },
      top: { top: high, bottom: high + CORNER_LINE_PX, left, right },
    };
    const slimLeft = right - CORNER_SLIM_LINE_PX;
    const slim = { bottom: { ...line.bottom, left: slimLeft }, top: { ...line.top, left: slimLeft } };
    let spot: CornerSpot = cornerSpot({ bottom: bottomBox, top: topBox }, line, edit, cover, pane, slim);
    // One pane has the keyboard and the corners are taken (its line being
    // typed at the bottom, its own tabs at the top): the pane's top right,
    // under its header, on its terminal's top lines — whole if it fits there,
    // before a fold (owner's laptop, update 2).
    if (screen && (spot.place === "off" || spot.fold)) {
      const at = underHeader(screen);
      if (at > high) {
        const lowTop = { top: at, bottom: at + h, left, right };
        const lowLine = { top: at, bottom: at + CORNER_LINE_PX, left, right };
        const under = cornerSpot({ bottom: bottomBox, top: lowTop }, { bottom: line.bottom, top: lowLine }, edit, cover, pane);
        if (under.place === "top" && (!under.fold || spot.place === "off")) spot = { ...under, at };
      }
    }
    // Every place has other tiles' lines under it (owner's laptop, update 2:
    // in a grid of four the card stayed off while typing): over another
    // tile's lines rather than not at all; never over the line being typed,
    // a control or text outside the tiles.
    if (spot.place === "off") {
      const tiles = Array.from(document.querySelectorAll<HTMLElement>(".pane[data-title]"))
        .map((el) => termBox(el))
        .filter((b): b is Box => !!b);
      // Home open large: its thread is lines to read like a tile's (never
      // its field, which is being typed in, nor its header's buttons).
      document.querySelectorAll<HTMLElement>(READ_AREAS).forEach((el) => {
        const r = el.getBoundingClientRect();
        if (r.width && r.height) tiles.push({ left: r.left, right: r.right, top: r.top, bottom: r.bottom });
      });
      spot = cornerSpot({ bottom: bottomBox, top: topBox }, line, edit, [...controls, ...outsidePanes(read, tiles)], pane, slim);
    }
    pin(spot);
  });
  // The toasts stay above the line being typed (owner's laptop, 700 x 900:
  // a toast lay on the prompt line's end), card or no card: the band is
  // drawn as an empty box the corner stack keeps clear (lib/cornerStack
  // CORNER_KEEP_CLEAR), so the stack sits above it.
  const [band, setBand] = useState<Box | null>(null);
  useLayoutEffect(() => {
    const b = typingBandNow();
    const same = (x: Box | null, y: Box | null) => (!x && !y) || (!!x && !!y && x.left === y.left && x.top === y.top && x.right === y.right && x.bottom === y.bottom);
    setBand((was) => (same(was, b) ? was : b));
  });
  // The hint line shows on one card, once per person: only once this page
  // has the synced list, so a hint seen on another page never shows again.
  const [pulled, setPulled] = useState(prefsPulled);
  useEffect(() => {
    let live = true;
    void firstPrefsPull.then(() => live && setPulled(true));
    return () => {
      live = false;
    };
  }, []);
  const hint = pulled && !!card && !small && cornerHint(toursSeen, hintCard, card.id);
  // A folded card shows no hint: it is not used up there.
  const folded = spot.fold && !armed;
  useEffect(() => {
    if (!hint || !id || off || folded) return;
    const t = setTimeout(() => {
      hintCard = id;
      markHintSeen();
    }, CORNER_HINT_MS);
    return () => clearTimeout(t);
  }, [hint, id, off, folded]);
  // Going to the card, answering it or putting it away reads it too.
  const readHint = () => {
    if (!hint || !id) return;
    hintCard = id;
    markHintSeen();
  };
  // A card arriving where it was not (it appeared, or moved to another place
  // or form) takes no press for its first half second: a press then was aimed
  // at what is under it, and goes there (CornerCard.css data-arriving).
  const [arriving, setArriving] = useState(false);
  const lastSpot = useRef("");
  const spotKey = card && !off ? [place, spot.at ?? "", folded ? "line" : "whole", spot.narrow ? "narrow" : ""].join("|") : "";
  useLayoutEffect(() => {
    const was = lastSpot.current;
    lastSpot.current = spotKey;
    if (!arrivesAt(was, spotKey)) return;
    setArriving(true);
    const t = window.setTimeout(() => setArriving(false), ANSWER_GUARD_MS);
    return () => {
      clearTimeout(t);
      setArriving(false);
    };
  }, [spotKey]);
  // The toasts share the corner: they stack above the card while it is up.
  useLayoutEffect(() => {
    const el = root.current;
    const doc = document.documentElement;
    if (el) doc.style.setProperty("--corner-card-h", Math.ceil(el.getBoundingClientRect().height) + "px");
    return () => void doc.style.removeProperty("--corner-card-h");
  });

  const bandEl = band ? (
    <div
      className="typing-band"
      data-corner-clear=""
      aria-hidden="true"
      style={{ position: "fixed", left: band.left, top: band.top, width: band.right - band.left, height: band.bottom - band.top, pointerEvents: "none" }}
    />
  ) : null;
  if (!card) return bandEl;
  const title = card.session?.title || "";
  const yes = card.yes || null;
  const no = card.no || null;

  const answer = async (op: "yes" | "no") => {
    if (busy) return;
    // It appeared or turned into another question a moment ago: the press
    // was aimed at what was there before. Nothing goes; the card says so.
    if (pressVerdict(shown.current) !== "take") return void signChange(root.current, shown.current);
    const btn = op === "yes" ? yes : no;
    if (!btn) return;
    // A No that hands work back needs its why: the note form is in Needs you.
    // A permission's No answers its prompt with none (the why is optional).
    const atPrompt = op === "no" && no?.note_required ? cornerNoAtPrompt(card) : null;
    if (op === "no" && no?.note_required && !atPrompt) {
      useUi.getState().openDecisions({ target: title });
      return;
    }
    const refs = [card.ref, card.id];
    readHint();
    setBusy(true);
    setAnswered((s) => new Set([...s, card.id]));
    noteAnswered(refs);
    if (armed) disarm(true);
    try {
      if (atPrompt) {
        const at = Date.now();
        const d = await fetchDialog(title);
        const res = d ? await answerFresh(title, atPrompt.key, d, at) : { kind: "already" as const };
        if (res.kind !== "answered") throw new PromptMoved(res.kind === "failed" ? "" : "That prompt changed or was answered somewhere else. Nothing was pressed.");
        toast(atPrompt.label + " — " + title);
        refreshAnswers();
        return;
      }
      // A card about held-back code names the hash of the text it showed.
      const out = await api<{ ok?: boolean; effect?: string; said?: string; open?: string; view?: string }>("/api/decisions/" + encodeURIComponent(card.id) + "/" + encodeURIComponent(btn.op), { json: card.trust?.hash ? { hash: card.trust.hash } : {} });
      // What it did when the server says so ("Skipped Push; the route
      // finished"), else what the button promised.
      const did = out?.said || out?.effect;
      toast(btn.label.replace(/…$/, "") + " — " + title + (did ? ". " + did : ""));
      // Your answers takes the row the server just wrote down.
      refreshAnswers();
    } catch (e) {
      unnoteAnswered(refs);
      setAnswered((s) => {
        const n = new Set(s);
        n.delete(card.id);
        return n;
      });
      // The server's own sentence for a choice it could not record just now
      // (503 `busy`, e.g. an account switch's journal was held) goes on the
      // card, which stays answerable; anything else is "Not sent: …".
      const body = (e instanceof ApiError ? e.body : null) as { code?: unknown; error?: unknown } | null;
      // The server's sentence goes on the card when the answer went nowhere
      // because the question moved on (`gone`: answered or changed; a prompt
      // that changed under it: `changed`), or could not be recorded just now.
      if (e instanceof PromptMoved && e.message) setLine(e.message);
      else if (cornerSays(body)) setLine(String(body?.error));
      else toast("Not sent: " + errMsg(e), { error: true });
    } finally {
      setBusy(false);
    }
  };
  const putAway = () => {
    readHint();
    putAwayId(card.id);
    setLater(new Set(putOff));
    if (armed) disarm(true);
  };
  // The question whole in up to three lines, else Read it; Yes and No only
  // when a plain pair is safe from here (held-back code, a No that needs
  // its why, an outward or careful Yes: Answer opens the card in Needs you).
  const q = cornerQuestion(card.headline);
  const proj = cornerProject(card.project);
  // A plain pair first (Yes, No: the keys Y and N), else the block.
  const pair = cornerPair(card, q.fits);
  const block = pair ? null : cornerBlock(card);
  // The prompt's own answers in place of a plain pair: Y and N still answer
  // it as the pair's buttons did.
  const keysPair = !!block && plainPair(card, q.fits);
  const openCard = () => {
    if (armed) disarm(false);
    useUi.getState().openDecisions({ target: title });
  };
  const onKeyDown = (e: ReactKeyboardEvent<HTMLElement>) => {
    // Only the card that was on the screen when the key went down answers.
    if (armed && e.key !== "Escape" && !aimedAt(painted.current, id, pressedAt(e.nativeEvent))) {
      e.preventDefault();
      e.stopPropagation();
      return void notYet(root.current, () => shown.current.at);
    }
    // The block takes its number keys, Enter and Esc in a box (w138).
    if (block && armed && e.key !== "Escape" && inlineQuestionKey(title, e.nativeEvent)) {
      e.preventDefault();
      e.stopPropagation();
      return;
    }
    if (block && e.key !== "Escape" && !(keysPair && /^[yn]$/i.test(e.key))) return;
    const a = cornerKey(e, pair || keysPair ? card : { ...card, no: null, yes: card.yes || { label: CORNER_ANSWER, effect: "", op: "open" } }, armed, !pair && !keysPair);
    if (!a) return;
    e.preventDefault();
    e.stopPropagation();
    if (a.act === "back") return disarm(true);
    if (a.act === "read") return openCard();
    if (a.act === "say") return setLine(a.line);
    if (pressVerdict(shown.current) !== "take") return void signChange(root.current, shown.current);
    void answer(a.act);
  };

  // Folded to one line while no corner is free (the session, "asks you",
  // Answer: never a cut question), until the person goes to it.
  const fold = folded;
  // THE count (the Needs you list's), from two up: this card is one of them.
  const needBtn =
    need > 1 ? (
      <button type="button" className={btnClass("quiet", "sm") + " corner-need"} title="Opens Needs you: everything that waits on you" onClick={() => useUi.getState().openDecisions({})}>
        {needWordsCorner(need)}
      </button>
    ) : null;
  const answerBtn = (
    <button type="button" className={btnClass(pair ? "secondary" : "primary", "sm") + " corner-answer"} title="Opens this card in Needs you" onClick={openCard}>
      {q.fits ? CORNER_ANSWER : CORNER_READ}
      {armed && !pair && !keysPair && card.yes && <Kbd>Y</Kbd>}
    </button>
  );
  return (
    <>
      {bandEl}
      <aside
      ref={root}
      className="corner-card"
      data-armed={armed ? "true" : "false"}
      data-arriving={arriving ? "true" : undefined}
      data-place={place}
      style={place === "top" && spot.at !== undefined ? { top: spot.at } : undefined}
      data-fold={fold ? "true" : undefined}
      data-narrow={fold && spot.narrow ? "true" : undefined}
      data-size={small ? "small" : undefined}
      aria-hidden={place === "off" || undefined}
      role="group"
      aria-label={title + " asks you"}
      // Never focused by itself: reachable by a click or Alt+A only.
      tabIndex={-1}
      onPointerDown={(e) => {
        if (!(e.target as Element).closest("button")) arm();
      }}
      onKeyDown={onKeyDown}
      onBlur={(e) => {
        if (armed && !e.currentTarget.contains(e.relatedTarget as Node | null)) setArmed(false);
      }}
    >
      <div className="corner-head">
        <AgentLogo agent={card.session?.agent || ""} size={16} decorative />
        <b className="corner-title">{title}</b>
        <span className="corner-when">asks you · {agoWords(card.since)}</span>
        {fold && needBtn}
        {fold && answerBtn}
        {/* Later on the head's line: the buttons' row is the answers'. */}
        {fold ? (
          <button type="button" className={btnClass("quiet", "sm") + " btn-icon corner-later"} title={CORNER_LATER} aria-label="Later" onClick={putAway}>
            <Icon name="x" size={12} />
          </button>
        ) : (
          <button type="button" className={btnClass("ghost", "sm") + " corner-later-text"} title={CORNER_LATER} onClick={putAway}>
            Later
          </button>
        )}
      </div>
      {!fold && proj && (
        <a className="corner-project" href={"#projects/" + encodeURIComponent(card.project!.id)} title={"Open " + card.project!.name}>
          {proj}
        </a>
      )}
      {!fold && (
        <div className="corner-headline" data-fits={q.fits ? "true" : "false"}>
          {q.text}
        </div>
      )}
      {!fold && block && (
        <div className="corner-block">
          <AnswerBlock title={title} model={block} cardKey={card.id} size={block.shape === "permission" || block.shape === "trust" ? "stack" : "slim"} active={armed} headline={card.headline} onSent={() => setAnswered((s) => new Set(s).add(card.id))} />
        </div>
      )}
      {!fold && (
        <div className="corner-buttons">
          {needBtn}
          <span className="corner-sp" />
          {pair && no && (
            <button type="button" className={btnClass("secondary", "sm") + " corner-no"} title={no.effect} disabled={busy} onClick={() => void answer("no")}>
              {no.label}
              {armed && <Kbd>N</Kbd>}
            </button>
          )}
          {pair && yes && (
            <button
              type="button"
              className={btnClass("primary", "sm") + " corner-yes"}
              title={yes.effect}
              disabled={busy}
              data-outward={yes.outward ? "true" : undefined}
              data-careful={yes.careful ? "true" : undefined}
              onClick={() => void answer("yes")}
            >
              {yes.label}
              {armed && (yesKey(card) === NO_KEY ? <span className="corner-nokey">{NO_KEY}</span> : <Kbd>{yesKey(card)}</Kbd>)}
            </button>
          )}
          {!block && answerBtn}
          {/* The answers are in the card; the whole card is in Needs you. */}
          {block && (
            <button type="button" className={btnClass("quiet", "sm") + " corner-open"} title="Opens this card in Needs you" onClick={openCard}>
              {CORNER_OPEN}
            </button>
          )}
        </div>
      )}
      {!fold && line && (
        <p className="corner-line" role="status">
          {line}
        </p>
      )}
    </aside>
    </>
  );
}
