/** Every card the server lists is a card in the stack (SPEC §6.4, OD-84).
 *
 * `GET /api/decisions` is THE list: its count is the number on the lower
 * bar, the bell, the list head and the phone. The web builds most cards
 * itself from the session rows (lib/decisions `decisionCards`), richer than
 * the served copy (the prompt read live, the diff, the route). A server card
 * the web draws no card of its own for — MindFlock's own questions ("Can
 * mac-mini take sessions when this computer runs short?", "Let it move?",
 * "Continue on Work?"), a follow-up that came back, and any kind added
 * later — is drawn here from its served copy, the way the phone draws every
 * card: its headline, its look-at line, its Yes and its No with the server's
 * words, answered through `POST /api/decisions/{id}/{op}`.
 *
 *   reconcileDeck(web, served, dismissed, fresh)
 *        the web's cards, less the ones the server has another card for,
 *        plus a copy of each server card the web does not draw. The stack
 *        then holds the server's cards: one card for each, answerable.
 *
 * Which server kinds the web draws itself is lib/outwardKeys `SERVER_KINDS`
 * (a web kind → the server kinds it can be). A server kind named nowhere
 * there is drawn from its copy, so a new kind is never counted but not drawn
 * (src/__tests__/servedCards.test.ts walks every kind the server makes).
 * Pure. */

import { normAnswer } from "../../../lib/answerBlock";
import type { DecisionCard, DecisionKind } from "../../../lib/decisions";
import { refsOf, type ServerCard, type ServerTrust } from "../../../lib/oneList";
import { SERVER_KINDS } from "../../../lib/outwardKeys";
import type { ExtraOp } from "./extra";
import { parseLiveCheck, parseProduction, PRODUCTION_WORDS, productionQuestion, type LiveCheckFacts, type ProductionFacts, type ProductionKind } from "../../../lib/workOpen";

/** The server kinds of wave 1.28 drawn from their copy with a body of
 * their own (DecisionCard LiveCheckBlock, ProductionForm). */
export const LIVE_CHECK_KIND = "live_check";
export const PRODUCTION_KIND = "project_production";

/** A choice as the server serves it (several answers instead of a Yes and a No). */
export interface ServedChoice {
  options: Array<{ key: string; label: string; op: string }>;
  more?: boolean;
}

/** The facts of the served card a copy is drawn from: its look and its
 * key rule are the server's, never guessed from the words. */
export interface Served {
  id: string;
  kind: string;
  glyph: string;
  band: string;
  /** What it is about when no session is ("mac-mini"): the head's name. */
  subject: string;
  outward: boolean;
  careful: boolean;
  /** Its No asks why first (`no.note_required`). */
  noteRequired: boolean;
  /** Its Yes may carry a note, never needs one (`yes.note_optional`: a
   * failed live check's Send it back). */
  noteOptional?: boolean;
  /** A choice's answers (then there is no Yes or No). */
  rows: Array<{ key: string; label: string; op: string }>;
  /** A `live_check` card: what was checked and what the agent saw. */
  liveCheck?: LiveCheckFacts | null;
  /** A project's proposed finish line, to agree to (the finish_line card). */
  finishLine?: FinishLine | null;
  /** A `project_production` card: the project it asks about. */
  production?: ProductionFacts | null;
  /** Code MindFlock held back: every answer names the hash of its text, and
   * no key answers it until it was read (lib/approvalRead). */
  trust?: ServerTrust | null;
  /** The server's folds, drawn as they are ("What would run"). */
  folds?: Array<{ id: string; title: string; body: string; exact?: boolean }>;
}

/** The server kinds the web draws a card of its own for. */
export const WEB_DRAWN: ReadonlySet<string> = new Set(Object.values(SERVER_KINDS).flat());

/** The server kinds drawn here from the served copy by a builder of their
 * own (components/decisions/kinds/extra `overlapCards`). */
export const OWN_COPY: ReadonlySet<string> = new Set(["overlap"]);

/** Does the web draw this server kind itself? */
export function webDraws(kind: string): boolean {
  return WEB_DRAWN.has(kind) || OWN_COPY.has(kind);
}

const cardOp = (id: string, answer: string, hash = ""): ExtraOp => (hash ? { op: "extra", act: "card", id, answer, hash } : { op: "extra", act: "card", id, answer });

/** The served card's Yes. A `sign_in` card's Yes is the sidebar's own "Sign
 * in" (the session, or the sign-in window), done here: the server can only
 * name the session to open. */
function servedYes(c: ServerCard): ExtraOp {
  const x = c as ServerCard & { agent?: string; sessions?: string[]; exited?: boolean };
  if (c.kind === "sign_in" && c.session?.title)
    return { op: "extra", act: "sign_in", title: c.session.title, agent: String(x.agent || c.session.agent || ""), sessions: (x.sessions || [c.session.title]).map(String), exited: !!x.exited };
  return cardOp(c.id, String(c.yes?.op || ""), c.trust?.hash || "");
}

/** Does the card carry its own "Not now" (the production question's: it
 * writes the answer down)? Then the stack's own Not now is not shown on it,
 * so there are never two at once. J still moves on. */
export function hasOwnLater(card: Pick<DecisionCard, "served"> | null | undefined): boolean {
  return !!card?.served?.production;
}

/** Can the card be answered from its served copy: a Yes, a No, or a choice? */
export function answerable(c: ServerCard & { choice?: ServedChoice | null; production?: unknown }): boolean {
  // The production question is answered here, through PUT
  // /api/projects/production, whatever buttons the server served; without
  // a project named, by the buttons it served, like any card.
  if (c.kind === PRODUCTION_KIND && parseProduction((c as { project?: unknown }).project ?? c.production, c.subject)) return true;
  return !!(c.yes?.op || c.no?.op || c.choice?.options?.length);
}

const productionOp = (id: string, slug: string, kind: ProductionKind): ExtraOp => ({ op: "extra", act: "production", id, slug, kind });

/** The served card drawn as a card of the web's own: kind "ask", keyed
 * "card:<id>" (lib/oneList `refsOf` gives the server's ref back, so the list
 * column, the deck and the counts are one). */
/** A finish_line card's points: what "done" means for a project. */
export interface FinishLine {
  projectId: string;
  name: string;
  hash: string;
  statements: { id: string; n: number; text: string; proof: string[] }[];
}

/** The server's `finish_line` field, or null when it is not whole. */
export function parseFinishLine(raw: unknown): FinishLine | null {
  const f = raw as { project_id?: unknown; name?: unknown; hash?: unknown; statements?: unknown } | null;
  if (!f || typeof f !== "object" || !f.project_id || !Array.isArray(f.statements)) return null;
  const statements = (f.statements as { id?: unknown; n?: unknown; text?: unknown; proof_kinds?: unknown }[])
    .filter((s) => s && String(s.text || "").trim())
    .map((s, i) => ({ id: String(s.id || i), n: Number(s.n) || i + 1, text: String(s.text).trim(), proof: Array.isArray(s.proof_kinds) ? s.proof_kinds.map(String) : [] }));
  if (!statements.length) return null;
  const hash = String(f.hash || "");
  return { projectId: String(f.project_id), name: String(f.name || ""), hash: hash.startsWith("#projects/") ? hash : "#projects/" + encodeURIComponent(String(f.project_id)) + "/finish-line", statements };
}

/** What proves a point, in words ("merged, checked live"). */
const PROOF_WORDS: Record<string, string> = {
  merged: "merged",
  deployed: "deployed",
  checked_live: "checked live",
  you_said: "you say it works",
  tests: "tests with evidence",
};
export function proofWords(kinds: string[]): string {
  return kinds.map((k) => PROOF_WORDS[k] || k.replace(/_/g, " ")).join(", ");
}

export function servedCard(raw: ServerCard): DecisionCard {
  const c = raw as ServerCard & { choice?: ServedChoice | null };
  const title = c.session?.title || "";
  const served: Served = {
    id: c.id,
    kind: c.kind,
    glyph: c.glyph || "",
    band: c.band,
    subject: c.subject || "",
    outward: !!c.yes?.outward,
    careful: !!c.yes?.careful,
    noteRequired: !!c.no?.note_required,
    noteOptional: !!c.yes?.note_optional,
    rows: (c.choice?.options || []).filter((o) => o && o.op).map((o) => ({ key: String(o.key || ""), label: String(o.label || ""), op: String(o.op) })),
  };
  if (c.trust) {
    served.trust = c.trust;
    served.folds = (c.folds || []).filter((f) => f && f.id && f.title);
  }
  const hash = c.trust?.hash || "";
  const none = { label: "", op: null, why: "" };
  const extra = c as ServerCard & { live_check?: unknown; production?: unknown; project?: unknown; folds?: unknown; work?: unknown };
  if (c.kind === LIVE_CHECK_KIND) served.liveCheck = parseLiveCheck(extra.live_check, extra);
  const fl = c.kind === "finish_line" ? parseFinishLine((c as { finish_line?: unknown }).finish_line) : null;
  if (fl) {
    served.finishLine = fl;
    served.noteRequired = false;
  }
  // The server names the project `project` {slug, project}.
  const prod = c.kind === PRODUCTION_KIND ? parseProduction(extra.project ?? extra.production, c.subject) : null;
  if (prod) {
    // Three answers, in the card's words: It runs here... (its form in the
    // card), Nothing to deploy, Not now. Each one PUT, whatever the server
    // served as its buttons.
    served.production = prod;
    served.noteRequired = false;
    const laterOp = (c.extras || []).find((x) => x && x.op === "later")?.op || "";
    served.rows = [];
    return {
      key: "card:" + c.id,
      kind: "ask" as DecisionKind,
      title,
      device: "",
      chip: { label: c.short || "Where it runs", tone: "attention" },
      want: c.headline || productionQuestion(prod.project),
      reason: c.look_at?.text || "",
      prep: {},
      approve: { label: PRODUCTION_WORDS.runs.label, op: productionOp(c.id, prod.slug, "runs"), why: PRODUCTION_WORDS.runs.effect },
      // No and Not now are the server's own answers when it serves them
      // (POST /api/decisions/{id}/no|later: the same PUT, and the answer is
      // written down); a PUT from here otherwise.
      reject: { label: PRODUCTION_WORDS.nothing.label, op: c.no?.op ? cardOp(c.id, c.no.op) : productionOp(c.id, prod.slug, "nothing"), why: PRODUCTION_WORDS.nothing.effect },
      extras: [{ label: PRODUCTION_WORDS.later.label, op: laterOp ? cardOp(c.id, laterOp) : productionOp(c.id, prod.slug, "later"), why: PRODUCTION_WORDS.later.effect, key: "L" }],
      steer: { label: "", op: null, placeholder: "" },
      hasDiff: false,
      since: Number(c.since) || 0,
      served: { ...served, subject: c.subject || prod.project },
      ...projectOf(c),
    };
  }
  return {
    key: "card:" + c.id,
    kind: "ask" as DecisionKind,
    title,
    device: c.session?.device || "",
    chip: { label: c.short || "", tone: "attention" },
    want: c.headline || c.short || "",
    reason: c.look_at?.text || "",
    prep: {},
    approve: c.yes?.op ? { label: c.yes.label, op: servedYes(c), why: c.yes.effect } : none,
    // The finish line's No only opens it, to change it: nothing is answered.
    reject: c.no?.op ? { label: c.no.label, op: fl ? { op: "extra", act: "go", hash: fl.hash } : cardOp(c.id, c.no.op, hash), why: c.no.effect } : none,
    extras: (c.extras || []).filter((x) => x && x.op).map((x) => ({ label: x.label, op: servedExtraOp(c.id, x, hash), why: "", key: x.key || "" })),
    steer: { label: "", op: null, placeholder: "" },
    hasDiff: false,
    since: Number(c.since) || 0,
    served,
    story: c.story || "",
    storyFrom: c.story_from || "",
    ...projectOf(c),
    unread: !!c.unreadable,
    answer: normAnswer(c.answer),
  };
}

/** A served extra's op: "copy" copies its words here (the card stays);
 * any other is answered through the server. */
export function servedExtraOp(id: string, x: { op: string; text?: string }, hash = ""): ExtraOp {
  return x.op === "copy" ? { op: "extra", act: "copy", text: String(x.text || "") } : cardOp(id, x.op, x.op === "open" ? "" : hash);
}

/** The kinds one prompt on an agent's screen can be. A session has one
 * prompt at a time, and which of these it is shows only once it is read:
 * the web's card is a permission until then, whatever the server says. */
const PROMPT_KINDS: ReadonlySet<string> = new Set(["permission", "choice", "question", "plan", "plan_prompt"]);

/** Is `web` the server's card `s`, drawn by the web: the same thing (a ref
 * in common) and a kind it can be (lib/outwardKeys `SERVER_KINDS`), or both
 * the session's one prompt (a prompt not read yet was dropped as another
 * kind, so its card was missing and a link to it opened the first card)? */
export function drawsServed(web: Pick<DecisionCard, "key" | "title" | "kind" | "todo" | "group">, s: Pick<ServerCard, "id" | "ref" | "kind">): boolean {
  if (web.key === "card:" + s.id) return true;
  if (!refsOf(web).includes(s.ref)) return false;
  return (SERVER_KINDS[web.kind] || []).includes(s.kind) || (PROMPT_KINDS.has(web.kind) && PROMPT_KINDS.has(s.kind));
}

/** How long a card the list does not hold yet may wait for it: the list
 * refetches on the server's events, well inside this. */
export const FRESH_MS = 15_000;

/** A web card first seen at `seenAt` with the list last fetched at
 * `listAt`: still waiting for the list to catch up (it appeared after the
 * list came, and not long ago). Pure. */
export function stillFresh(seenAt: number, listAt: number, now: number): boolean {
  return seenAt > listAt && now - seenAt < FRESH_MS;
}

/** A web card of a kind the server never lists (a usage limit: "nothing to
 * decide, it carries on by itself"): never counted, so never in the stack. */
export function neverCounted(card: Pick<DecisionCard, "kind">): boolean {
  return !(card.kind in SERVER_KINDS) && card.kind !== "ask" && !OWN_COPY.has(card.kind);
}

/** The stack's cards with the server's list in hand: the cards in the list
 * beside it and no others (judge 1.0, first time: a card shown that the list
 * did not hold). Every web card the server's list has, none it holds
 * another card for (one card per session: the server's is the one counted),
 * none of a kind it never counts, and a copy of every server card the web
 * draws no card for. A web card the list does not hold stays only while
 * `fresh` says the list has not caught up with it yet (it appeared after
 * the list last came: lib/oneList refetches on the server's events).
 * `dismissed`: card keys taken away here. Pure. */
export function reconcileDeck(
  web: readonly DecisionCard[],
  served: readonly ServerCard[] | null | undefined,
  dismissed?: ReadonlySet<string> | null,
  fresh: (card: DecisionCard) => boolean = () => false
): DecisionCard[] {
  if (!served) return [...web];
  web = web.filter((w) => !neverCounted(w) && (OWN_COPY.has(w.kind) || served.some((s) => drawsServed(w, s)) || fresh(w)));
  const copies: DecisionCard[] = [];
  const replaced = new Set<string>();
  for (const s of served) {
    if (OWN_COPY.has(s.kind)) continue;
    if (web.some((w) => drawsServed(w, s))) continue;
    // A web card about the same thing but of another kind (the server's one
    // card for that session is a different ask): the server's is shown.
    if (!answerable(s)) continue;
    for (const w of web) if (refsOf(w).includes(s.ref)) replaced.add(w.key);
    if (dismissed?.has("card:" + s.id)) continue;
    copies.push(servedCard(s));
  }
  // Each web card the server lists carries the server's paragraph, its
  // project line and what happens if nobody answers: the same on every
  // reader (backend core.decisions_story, w150).
  const told = web
    .filter((w) => !replaced.has(w.key))
    .map((w) => {
      const s = served.find((x) => drawsServed(w, x));
      if (!s) return w;
      const story = s.story && s.story !== w.story ? { story: s.story, storyFrom: s.story_from || "" } : null;
      const p = projectOf(s);
      const same = (w.project?.id || "") === (p.project?.id || "") && sameLine(w.project, p.project) && (w.ifNoAnswer || "") === p.ifNoAnswer && (w.offer?.offer_id || "") === (p.offer?.offer_id || "");
      return story || !same ? { ...w, ...(story || {}), ...p } : w;
    });
  return [...told, ...copies];
}

/** A served card's project line, what happens if nobody answers and its
 * offer, as a web card carries them (each optional: an older computer's
 * card has none). Pure. */
export function projectOf(c: Pick<ServerCard, "project" | "if_no_answer" | "project_offer">): Pick<DecisionCard, "project" | "ifNoAnswer" | "offer"> {
  const p = c.project && typeof c.project === "object" && c.project.id && c.project.name ? c.project : null;
  const o = c.project_offer && typeof c.project_offer === "object" && c.project_offer.offer_id ? c.project_offer : null;
  return { project: p, ifNoAnswer: String(c.if_no_answer?.text || "").trim(), offer: o };
}

const sameLine = (a: DecisionCard["project"], b: DecisionCard["project"]) =>
  (a?.statement?.id || "") === (b?.statement?.id || "") && (a?.statement?.n || 0) === (b?.statement?.n || 0) && (a?.behind || "") === (b?.behind || "") && !!a?.proposed === !!b?.proposed && (a?.name || "") === (b?.name || "");
