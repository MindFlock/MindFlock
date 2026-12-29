/** "A session is asking you something" — the one reading of who is asking
 * what, for the pop-up (components/dialogs/AskDialog), the bell, the rail and
 * the toasts.
 *
 * A session asks in one of two ways (the row's `asking`, backend ask-signal):
 *  - `dialog`: its CLI shows a permission / choice prompt (activity
 *    "clarify") — the options come from GET /dialog, answered with /answer;
 *  - `question`: its last reply ENDED with a question in plain words and
 *    nobody has typed to it since — answered by typing (POST /send).
 * An older server sends no `asking`: a clarify row still reads as a dialog.
 *
 * Nothing opens by itself over your work (SPEC §6.6.1, OD-83). An ask from
 * a session you can't see is the corner card (components/decisions/
 * CornerCard): it never takes focus, and its keys answer only after a click
 * on it or Alt+A (`cornerCard` says whether one is up, so Alt+A goes to it).
 * The pop-up opens only when you ask for it: the bell's Reply, a toast or a
 * notification (`openAsk`), Choose… in Needs you (`openAskFromStack`), or
 * Alt+A with no corner card up. `askSuppressed` still says what would hold
 * an ask back (the setting, the deck, a pane you are typing in, another
 * dialog); no surface opens the pop-up by itself any more.
 * Several asking at once share ONE pop-up, stepped "1 of N", in the bell's
 * order: every ask is an answer the bell lists first, so by time — the one
 * waiting longest first. Only dialogs count there, and a question you opened
 * with Reply (`cardQueue`).
 *
 * Over Needs you (SPEC §6.5): the pop-up never opens by itself while the
 * stack shows (`askSuppressed` "deck"), with ONE exception — the ask the
 * stack itself opened it for ("Choose…", or Enter on a choice card:
 * `openAskFromStack`). That pop-up shows that ask alone (the stack is the
 * stepper, so no "1 of N"), and once it is answered or put away it closes
 * and hands back to the stack (`stackAsk`): an answer moves the stack to
 * its next card, Later leaves it on the same one. */

import { useQuery } from "@tanstack/react-query";
import { api, instApi } from "../api/client";
import type { Dialog, Instance, OutboxWaiting } from "../api/types";
import { queryClient } from "../state/queries";
import { useUi } from "../state/store";
import { effectiveActivity } from "./sessionState";
import { askArm } from "./askGuard";

export type AskKind = "dialog" | "question";

/** The row's `asking` (and a clarify row's stand-in on an older server). */
export interface Asking {
  kind: AskKind;
  /** The question (prose: ≤300 chars; a dialog: often null — read /dialog). */
  text: string | null;
  /** Epoch seconds the ask began. */
  ts: number;
  dialog_id: string | null;
    /** A dialog of choices to pick from (the question tool), not a permission prompt. */
    select?: boolean;
  parsed: boolean;
  source: string | null;
  /** Which ask this is, counted per session (the same prompt asked again
   * is the next number). Absent from an older server. */
  seq?: number;
  /** The prompt itself as pushed with the row (lib/askPush pushedDialog). */
  dialog?: unknown;
}

/** One session asking, as the pop-up steps through them. */
export interface AskItem {
  title: string;
  kind: AskKind;
  text: string;
  ts: number;
  dialogId: string | null;
  /** This ask's identity: a new ask on the same session has a new key. */
  key: string;
  /** A dialog the server parsed (options to answer here); false for a prose
   * question, an unparsed dialog and an ask only an event announced. */
  parsed: boolean;
}

/** You typed into the focused pane this recently: you are handling it. */
export const TYPED_RECENTLY_MS = 10_000;
/** An ask announced by an event before the rows poll catches up is trusted
 * this long without a row behind it. */
export const EVENT_ASK_GRACE_MS = 8_000;

const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : Number(v) || 0);
const strOrNull = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : null);

/** Normalize a row's `asking` (never throws; anything malformed is null). */
export function normAsking(v: unknown): Asking | null {
  if (!v || typeof v !== "object") return null;
  const o = v as Record<string, unknown>;
  const kind = o.kind === "dialog" || o.kind === "question" ? o.kind : null;
  if (!kind) return null;
  return {
    kind,
    text: strOrNull(o.text),
    ts: num(o.ts),
    dialog_id: strOrNull(o.dialog_id),
    parsed: o.parsed === true,
    source: strOrNull(o.source),
    ...(typeof o.seq === "number" && Number.isFinite(o.seq) ? { seq: o.seq } : {}),
    ...(o.dialog && typeof o.dialog === "object" ? { dialog: o.dialog } : {}),
  };
}

/** What `inst` is asking right now, or null. A dialog needs the live activity
 * to be clarify (the debounced one every surface reads); a prose question
 * never outlives the agent starting to work again. */
export function askingOf(inst: Partial<Instance>, activity: string = effectiveActivity(inst)): Asking | null {
  if (!inst || inst.workspace_missing || inst.status === "paused" || inst.hidden_by) return null;
  const a = normAsking((inst as { asking?: unknown }).asking);
  if (activity === "clarify") {
    if (a && a.kind === "dialog") return a;
    return {
      kind: "dialog",
      text: null,
      ts: num(inst.activity_since),
      dialog_id: null,
      parsed: false,
      source: null,
    };
  }
  if (a && a.kind === "question" && activity !== "working" && activity !== "offline" && activity !== "limit") return a;
  return null;
}

/** The ask's identity (see AskItem.key). */
export function askKey(kind: AskKind, ts: number, dialogId: string | null): string {
  return kind === "question" ? "q:" + ts : "d:" + (dialogId || "") + "@" + ts;
}

function itemOf(title: string, a: Asking): AskItem {
  return {
    title,
    kind: a.kind,
    text: a.text || "",
    ts: a.ts,
    dialogId: a.dialog_id,
    key: askKey(a.kind, a.ts, a.dialog_id),
    parsed: a.kind === "dialog" && a.parsed,
  };
}

/** An ask an event announced (`session.question`, activity → clarify) that
 * the rows may not show yet. */
export interface EventAsk {
  title: string;
  kind: AskKind;
  text: string;
  ts: number;
  /** When it arrived (ms), for EVENT_ASK_GRACE_MS. */
  at: number;
}

/** Every session asking, the pop-up's order: by when it began (the longest
 * waiting first), title as the tie-break. The rows first; then the outbox's
 * waiting `question` rows and the events for a session whose row doesn't
 * show its ask yet (a poll behind). */
export function askQueue(
  instances: readonly Instance[],
  waiting?: readonly OutboxWaiting[] | null,
  events?: readonly EventAsk[] | null,
  opts: { now?: number; activity?: (inst: Instance) => string } = {}
): AskItem[] {
  const now = opts.now ?? Date.now();
  const act = opts.activity ?? ((i: Instance) => effectiveActivity(i));
  const out = new Map<string, AskItem>();
  const rows = new Map<string, Instance>();
  for (const inst of instances || []) {
    rows.set(inst.title, inst);
    const a = askingOf(inst, act(inst));
    if (a) out.set(inst.title, itemOf(inst.title, a));
  }
  // A row that says "working" (or is gone) overrules anything older: the
  // agent moved on.
  const movedOn = (title: string) => {
    const r = rows.get(title);
    return !r || act(r) === "working" || !!r.workspace_missing || r.status === "paused" || !!r.hidden_by;
  };
  for (const w of waiting || []) {
    if (w.kind !== "question" || !w.title || out.has(w.title) || movedOn(w.title)) continue;
    const ts = num(w.since);
    out.set(w.title, {
      title: w.title,
      kind: "question",
      text: String(w.text || ""),
      ts,
      dialogId: null,
      key: askKey("question", ts, null),
      parsed: false,
    });
  }
  for (const e of events || []) {
    if (out.has(e.title) || now - e.at > EVENT_ASK_GRACE_MS || movedOn(e.title)) continue;
    out.set(e.title, { title: e.title, kind: e.kind, text: e.text, ts: e.ts, dialogId: null, key: askKey(e.kind, e.ts, null), parsed: false });
  }
  return [...out.values()].sort((a, b) => a.ts - b.ts || a.title.localeCompare(b.title));
}

// --- What you already did about an ask ------------------------------------------ //

/** After an answer from the pop-up went through, how long that session's row
 * may still say it asks the same thing (the rows poll every 4 s, the CLI
 * takes a moment to redraw, the agent to digest) without the pop-up coming
 * back. Past it, the same ask still up is asked again: it shows. */
export const ANSWERED_QUIET_MS = 12_000;

type AskRef = Pick<AskItem, "title" | "key" | "kind" | "dialogId"> & { parsed?: boolean };

/** Asks dealt with here, by session: answered, put off ("Later"), opened in
 * the pane, or left to the pane you were typing in. Keyed by the ask's key;
 * a dialog put off is also remembered by its dialog id ("until that id
 * changes" — a redraw that re-stamps the ask keeps it snoozed).
 *
 * An answer is remembered for {@link ANSWERED_QUIET_MS} only — the pop-up
 * leaves the moment the server took it, not when the row catches up — and
 * covers, on that session, the ask answered under any key, a dialog id the
 * pop-up showed for it (an earlier step of Claude's question prompt, a poll
 * behind), and a dialog the row cannot read (the screen redrawing). A parsed
 * dialog with an id never shown is a NEW question: it shows at once. */
export class AskMemory {
  private done = new Map<string, Set<string>>();
  private snoozedDialog = new Map<string, string>();
  /** Sessions whose prose question you opened (Reply): it steps with the
   * dialogs until it is dealt with. */
  private asked = new Set<string>();
  /** The dialog ids the pop-up showed, by session (`saw`). */
  private seen = new Map<string, Set<string>>();
  /** The last answer from here, by session. */
  private answered = new Map<string, { at: number; key: string; ids: Set<string> }>();

  /** `how` is informational for the rest; an answer is remembered for a while
   * (see the class), everything else for good. */
  handle(item: AskRef, _how: "answered" | "later" | "pane" | "typing" = "answered", dialogId?: string | null, now: number = Date.now()): void {
    // Dealt with: the session's NEXT prose question waits for its own Reply.
    if (item.kind === "question") this.asked.delete(item.title);
    const id = dialogId || item.dialogId;
    if (_how === "answered") {
      const ids = new Set(this.seen.get(item.title) || []);
      if (item.dialogId) ids.add(item.dialogId);
      if (dialogId) ids.add(dialogId);
      this.answered.set(item.title, { at: now, key: item.key, ids });
      return;
    }
    let s = this.done.get(item.title);
    if (!s) this.done.set(item.title, (s = new Set()));
    s.add(item.key);
    if (_how === "later" && item.kind === "dialog" && id) this.snoozedDialog.set(item.title, id);
  }

  handled(item: AskRef, now: number = Date.now()): boolean {
    if (this.done.get(item.title)?.has(item.key)) return true;
    const a = this.answered.get(item.title);
    if (a && now - a.at < ANSWERED_QUIET_MS && answeredCovers(a, item)) return true;
    const snoozed = this.snoozedDialog.get(item.title);
    return item.kind === "dialog" && !!snoozed && !!item.dialogId && snoozed === item.dialogId;
  }

  /** The pop-up showed `title`'s dialog `dialogId` (each step of Claude's
   * question prompt has its own). */
  saw(title: string, dialogId: string | null | undefined): void {
    if (!title || !dialogId) return;
    let s = this.seen.get(title);
    if (!s) this.seen.set(title, (s = new Set()));
    s.add(dialogId);
  }

  /** You asked for it (the bell's Reply, a toast, a notification): every
   * memory of that session's asks goes, so it shows. */
  forget(title: string): void {
    this.done.delete(title);
    this.snoozedDialog.delete(title);
    this.answered.delete(title);
  }

  /** You opened `title`'s ask yourself: its prose question joins the pop-up. */
  invite(title: string): void {
    this.asked.add(title);
  }

  invited(title: string): boolean {
    return this.asked.has(title);
  }

  /** Drop what is remembered for sessions no longer asking (keeps it small;
   * a later ask has a new key anyway). */
  prune(asking: ReadonlySet<string>, now: number = Date.now()): void {
    for (const t of [...this.done.keys()]) if (!asking.has(t)) this.done.delete(t);
    for (const t of [...this.seen.keys()]) if (!asking.has(t)) this.seen.delete(t);
    // An answer's quiet outlives a poll that says "not asking" for a moment.
    for (const [t, a] of [...this.answered]) if (now - a.at >= ANSWERED_QUIET_MS) this.answered.delete(t);
    for (const t of [...this.snoozedDialog.keys()]) if (!asking.has(t)) this.snoozedDialog.delete(t);
    for (const t of [...this.asked]) if (!asking.has(t)) this.asked.delete(t);
  }
}

/** Whether a recent answer on the session covers `item` (see AskMemory). */
function answeredCovers(a: { key: string; ids: Set<string> }, item: AskRef): boolean {
  if (item.key === a.key) return true;
  if (item.kind !== "dialog") return false;
  // The row reading the screen mid-redraw, or a step the pop-up showed.
  return item.parsed === false || !item.dialogId || a.ids.has(item.dialogId);
}

/** What the pop-up steps through: the asks not dealt with — every dialog,
 * and a prose question only once you opened it (Reply, a toast, a
 * notification). */
export function cardQueue(queue: readonly AskItem[], memory: Pick<AskMemory, "handled" | "invited">, now?: number): AskItem[] {
  return queue.filter((i) => !memory.handled(i, now) && (i.kind === "dialog" || memory.invited(i.title)));
}

/** The page's one memory (the pop-up, the bell's Reply and the toasts share it). */
export const askMemory = new AskMemory();

/** Why the pop-up must NOT open by itself for `item` now ("" = it may).
 * `"wait"`-type reasons (another dialog) leave it for later; the others are
 * final for that ask. */
export function askSuppressed(
  item: AskItem,
  ctx: {
    popupOn: boolean;
    memory: Pick<AskMemory, "handled">;
    focused: string | null;
    /** When the person last typed into `item.title`'s terminal (ms; 0 never). */
    typedAt: number;
    /** A dialog other than the pop-up is open. */
    otherDialog: boolean;
    /** The Decisions view shows (components/decisions): its deck answers
     * the prompts, card by card — a pop-up would cover it. */
    deck?: boolean;
    /** The session whose ask the stack opened the pop-up for
     * (`openAskFromStack`): "deck" does not hold that one back. */
    stackAsk?: string | null;
    now?: number;
  }
): "" | "off" | "prose" | "unparsed" | "handled" | "typing" | "other-dialog" | "deck" {
  if (!ctx.popupOn) return "off";
  if (ctx.deck && !(ctx.stackAsk && ctx.stackAsk === item.title)) return "deck";
  // A question in plain words waits in the bell, the rail and the toasts.
  if (item.kind === "question") return "prose";
  // So does a dialog with nothing to answer here: the pop-up could only say
  // "open the pane", and a misread frame is the usual reason there is one.
  if (!item.parsed) return "unparsed";
  if (ctx.memory.handled(item, ctx.now)) return "handled";
  const now = ctx.now ?? Date.now();
  if (ctx.focused === item.title && ctx.typedAt && now - ctx.typedAt < TYPED_RECENTLY_MS) return "typing";
  if (ctx.otherDialog) return "other-dialog";
  return "";
}

/** Step `delta` through the queue from `current` (wrapping); the first when
 * `current` isn't in it; null when the queue is empty. */
export function stepAsk(queue: readonly AskItem[], current: string | null, delta: number): string | null {
  if (!queue.length) return null;
  const at = current ? queue.findIndex((q) => q.title === current) : -1;
  if (at < 0) return queue[0].title;
  return queue[(at + (delta < 0 ? -1 : 1) + queue.length) % queue.length].title;
}

/** After answering (or putting off) `current`: the next one still asking,
 * else null (close). `queue` is the queue without what was just dealt with. */
export function nextAfter(queue: readonly AskItem[], current: string, before: readonly string[]): string | null {
  if (!queue.length) return null;
  // The one that followed it in the order shown, if it still asks.
  const at = before.indexOf(current);
  for (let i = 1; at >= 0 && i < before.length; i++) {
    const t = before[(at + i) % before.length];
    if (t !== current && queue.some((q) => q.title === t)) return t;
  }
  const other = queue.find((q) => q.title !== current);
  return other ? other.title : null;
}

// --- The kind, in words ------------------------------------------------------------ //

/** The pop-up's kind label, from the dialog's own heading when the server
 * sends one, else from what it asks: Plan approval · Permission · Question. */
export function askKindLabel(
  kind: AskKind,
  d?: (Pick<Dialog, "question" | "command" | "options"> & { heading?: string | null; kind?: Dialog["kind"] }) | null
): string {
  if (kind === "question") return "Question";
  if (!d) return "Permission";
  // Claude's question prompt: its heading is the question's tab label.
  if (d.kind === "select") return "Question";
  const heading = String(d.heading || "");
  const words = [heading, d.question, ...d.options.map((o) => o.label)].join(" ");
  if (/\bplan\b/i.test(words)) return "Plan approval";
  if (/permission/i.test(heading)) return "Permission";
  if (d.command || d.options.some((o) => o.kind === "yes" || o.kind === "always")) return "Permission";
  return "Question";
}

// --- The setting ------------------------------------------------------------------- //

/** The notification settings view (GET /api/notify/ntfy) — only the field
 * the pop-up reads. Shared with Settings → Notifications' switch. */
export interface AskSettingsView {
  ask_popup?: boolean;
  /** Whether a reply ending with a question in plain words counts as the
   * session asking at all (`notifications.prose_questions`, default off). */
  prose_questions?: boolean;
}

export const NOTIFY_VIEW_KEY = ["notify-view"] as const;

export function useAskPopup(): boolean {
  const q = useQuery({
    queryKey: NOTIFY_VIEW_KEY,
    queryFn: () => api<AskSettingsView>("/api/notify/ntfy"),
    staleTime: 60_000,
    refetchInterval: 300_000,
    retry: false,
  });
  return q.data?.ask_popup !== false;
}

/** The setting as last read (default on: an older server doesn't send it). */
export function askPopupOn(): boolean {
  return queryClient.getQueryData<AskSettingsView>(NOTIFY_VIEW_KEY)?.ask_popup !== false;
}

/** Save the setting the way the ntfy fields are written (POST the patch to
 * the same view); the echo goes into the shared cache. */
export async function saveAskPopup(on: boolean): Promise<boolean> {
  const v = await api<AskSettingsView>("/api/notify/ntfy", { json: { ask_popup: on } });
  queryClient.setQueryData(NOTIFY_VIEW_KEY, v);
  return v?.ask_popup !== false;
}

/** Whether a question in plain words counts (`notifications.prose_questions`;
 * off by default and on an older server). */
export function useProseQuestions(): boolean {
  const q = useQuery({
    queryKey: NOTIFY_VIEW_KEY,
    queryFn: () => api<AskSettingsView>("/api/notify/ntfy"),
    staleTime: 60_000,
    refetchInterval: 300_000,
    retry: false,
  });
  return q.data?.prose_questions === true;
}

export async function saveProseQuestions(on: boolean): Promise<boolean> {
  const v = await api<AskSettingsView>("/api/notify/ntfy", { json: { prose_questions: on } });
  queryClient.setQueryData(NOTIFY_VIEW_KEY, v);
  return v?.prose_questions === true;
}

// --- The server calls ------------------------------------------------------------- //

/** "Later" on a prose question: the server stops reporting it. */
export function dismissQuestion(title: string) {
  return instApi(title, "/asking/dismiss", { json: {} });
}

/** Answer a prose question by typing it: POST /send {text, dialog_safe: true}
 * types the text AND submits it (`enter` is only for a draft already typed —
 * the server refuses it with text),
 * dialog-safe on the server (409 `in_dialog` when a dialog came up). */
export function sendAnswer(title: string, text: string, say = false) {
  return instApi<{ queued?: boolean }>(title, "/send", {
    json: say ? { text, dialog_safe: true, say: true } : { text, dialog_safe: true },
    keepalive: true,
  });
}

// --- The corner card (SPEC §6.6.1) ------------------------------------------------- //

let cornerUp = false;

/** Whether the corner card shows an ask now: Alt+A goes to it then, not to
 * the pop-up (components/decisions/CornerCard sets it). */
export const cornerCard = {
  up: (): boolean => cornerUp,
  set(v: boolean): void {
    cornerUp = v;
  },
};

// --- The pop-up's door -------------------------------------------------------------- //

/** Open the pop-up on `title` (the bell's Reply, a toast or a notification):
 * what you put off on that session shows again, a prose question too. */
export function openAsk(title: string): void {
  if (!title) return;
  askMemory.forget(title);
  askMemory.invite(title);
  // Opened on purpose: its keys answer (lib/askGuard).
  askArm.set(true);
  useUi.getState().openDialogFor("ask", title);
}

// --- The pop-up over Needs you (SPEC §6.5) ------------------------------------------ //

/** The ask the Needs you stack opened the pop-up for: its session and the
 * key of the card it came from. */
export interface StackAsk {
  title: string;
  card: string;
}

/** How the stack's pop-up ended: answered (the stack moves on), put off with
 * Later, closed with Esc or the × (nothing is put off), or taken to the
 * session's pane (the card stays in each but the first). */
export type StackAskEnd = "answered" | "later" | "closed" | "pane";

let stackAskNow: StackAsk | null = null;
const stackAskSubs = new Set<() => void>();
const stackAskEnds = new Set<(a: StackAsk, how: StackAskEnd) => void>();

function setStackAsk(a: StackAsk | null): void {
  stackAskNow = a;
  stackAskSubs.forEach((f) => f());
}

/** The one pop-up the stack opened (null: none), and the hand-back. */
export const stackAsk = {
  get: (): StackAsk | null => stackAskNow,
  /** For useSyncExternalStore. */
  subscribe(fn: () => void): () => void {
    stackAskSubs.add(fn);
    return () => void stackAskSubs.delete(fn);
  },
  /** The stack hears how its pop-up ended (returns the unsubscribe). */
  onEnd(fn: (a: StackAsk, how: StackAskEnd) => void): () => void {
    stackAskEnds.add(fn);
    return () => void stackAskEnds.delete(fn);
  },
  /** The pop-up on `title` ended `how`: the stack hears it once. Nothing
   * when the stack did not open a pop-up on `title`. */
  end(title: string, how: StackAskEnd): void {
    const a = stackAskNow;
    if (!a || a.title !== title) return;
    setStackAsk(null);
    stackAskEnds.forEach((f) => f(a, how));
  },
};

/** A question answered in the card itself (components/decisions
 * QuestionBlock): the stack hears it as it hears its pop-up's answer, and
 * shows the next card. */
export function answeredInStack(title: string, card: string): void {
  if (!title) return;
  setStackAsk({ title, card });
  stackAsk.end(title, "answered");
}

/** The stack's "Choose…" (Enter on a choice card): the pop-up on that card's
 * session, over Needs you, armed (it was opened on purpose). After its
 * answer it closes and the stack shows the next card. */
export function openAskFromStack(title: string, card: string): void {
  if (!title) return;
  setStackAsk({ title, card });
  openAsk(title);
}
