/** What a person does in Home besides typing: Undo, a pick for a held part,
 * Send it again, the answer to a session's question and the press that lets
 * Home's agent close, delete, merge or push. Every act goes to Home's server
 * (HOME-API.md v1: /api/home/leg, /api/home/confirm), which reaches the right
 * computer; the answer goes through the same door the ask cards use. */

import { useMemo, useState, useSyncExternalStore, type MouseEvent, type ReactElement } from "react";
import { api, ApiError } from "../../api/client";
import { Button } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import type { IconName } from "../../icons";
import { queryClient } from "../../state/queries";
import { windowName } from "../../lib/windowName";
import { KEEP_AS_IDEA } from "../dispatch/sentMove";
import { StateChip } from "../ui/StateChip";
import { stateWord } from "../../words";
import { openAsk } from "../../lib/ask";
import { useServerCards } from "../../lib/outwardKeys";
import { normAnswer, type AnswerModel } from "../../lib/answerBlock";
import { AnswerBlock } from "../decisions/AnswerBlock";
import { answerLog, subscribeAnswers } from "../../lib/answerLog";
import { ANSWERED_HOLD_MS } from "../../lib/oneList";
import { topBoxDraft } from "../../lib/topBoxOpen";
import { putEntry } from "./useHome";
import { secondsLeft } from "./homeApi";
import { StartRightBlock, startLate, startOffered, startOpen, type StartPress } from "./StartRight";
import { useUi, windowKey } from "../../state/store";
import { talkTo } from "./homeTalk";
import {
  askingWords,
  confirmButton,
  legRowTitle,
  replyOpen,
  withGivenBack,
  type AnsweredHere,
  type HomeEntry,
  type HomeLeg,
  type HomePlace,
} from "./homeApi";

/** The server's words for a refusal, or a plain line. */
export function refusalWords(err: unknown): string {
  if (err instanceof ApiError) {
    const b = err.body as { error?: unknown } | null;
    if (b && typeof b.error === "string" && b.error) return b.error;
    if (err.status === 0) return "Home's computer can't be reached. Try again in a moment.";
    return err.message || "Home said no (" + err.status + ").";
  }
  return "Home can't be reached. Try again in a moment.";
}

export interface LegAct {
  /** just / full / answer / skip / yes: Start right's presses (StartRight). */
  act: "undo" | "now" | "move" | "pick" | "just" | "full" | "answer" | "skip" | "yes";
  /** The question answered (answer) and the words. */
  q?: string;
  text?: string;
  to?: HomePlace;
  choice?: number;
  /** A start refused for memory, started anyway (the person's press). */
  start_anyway?: boolean;
  /** A move refused because the agent already acted, sent anyway. */
  anyway?: boolean;
}

/** One act on a leg; the changed entry goes in the thread at once. */
export async function legAct(entry: string, leg: string, a: LegAct): Promise<HomeEntry> {
  const res = await api<{ entry: HomeEntry }>("/api/home/leg", { method: "POST", json: { entry, leg, ...a } });
  putEntry(res.entry);
  return res.entry;
}

/** Undo's words back in the field, above any newer words not sent. */
export function giveBackToField(words: string): void {
  topBoxDraft.save(withGivenBack(words, topBoxDraft.read()));
}

/** The sessions whose question was answered here in the last moments: from
 * the answer log, the record every answer surface writes (lib/answerLog),
 * so Home lets go of a question in the same press as the strip, the rail
 * and Needs you. */
function answeredKey(now = Date.now()): string {
  const titles = new Set<string>();
  for (const a of answerLog()) {
    if (now - a.at > ANSWERED_HOLD_MS) break; // newest first
    if (!a.undone && a.title) titles.add(a.title);
  }
  return [...titles].sort().join("\n");
}

export function useAnsweredHere(): AnsweredHere {
  const key = useSyncExternalStore(subscribeAnswers, answeredKey, answeredKey);
  const set = new Set(key ? key.split("\n") : []);
  return (row) => !!row && set.has(row);
}

/** A start refused because the computer is short of memory (409
 * memory_confirm): the person may start it anyway. */
export function memoryRefusal(err: unknown): boolean {
  return err instanceof ApiError && err.status === 409 && !!(err.body as { memory_confirm?: unknown } | null)?.memory_confirm;
}

/** The one press that answers a refusal: Start anyway (short of memory),
 * Send it anyway (the agent already acted on it); null for any other. */
export function againOffer(err: unknown, a: LegAct): { label: string; act: LegAct } | null {
  if (memoryRefusal(err)) return { label: "Start anyway", act: { ...a, act: a.act === "undo" ? "move" : a.act, start_anyway: true } };
  if (err instanceof ApiError && err.status === 409 && (err.body as { acted?: unknown } | null)?.acted && a.act !== "undo") return { label: "Send it anyway", act: { ...a, anyway: true } };
  return null;
}

/** A prompt typed into an agent can't be taken back: it is corrected. */
export function typedPrompt(leg: Pick<HomeLeg, "kind" | "state" | "undo">): boolean {
  return leg.kind === "session" && (leg.state === "sent" || leg.state === "queued") && !leg.undo?.can;
}

/** "Send a correction…": the field starts with the session's name. */
function correctIn(leg: HomeLeg): void {
  const name = leg.this_computer || !leg.computer ? leg.session : leg.session + " on " + leg.computer;
  topBoxDraft.save("@" + name + " ");
  document.querySelector<HTMLTextAreaElement>(".home-input")?.focus();
}

/** Whether a leg can go elsewhere: held, taken back or failed (Elsewhere…),
 * or landed and still movable (Move it…). */
export function canMove(leg: Pick<HomeLeg, "state" | "kind" | "run">): boolean {
  if (leg.kind === "home" || leg.run) return false;
  return ["held", "undone", "failed", "waiting", "sent", "queued"].includes(leg.state);
}

/** The places Move it… offers, the leg's own session left out. Pure. */
export function moveEntries(leg: Pick<HomeLeg, "state" | "session">, sessions: readonly string[]): Array<{ id: string; label: string; to: HomePlace }> {
  const landed = leg.state === "waiting" || leg.state === "sent" || leg.state === "queued";
  return [
    ...sessions.filter((t) => t && t !== leg.session).map((t) => ({ id: "s:" + t, label: windowName(t), to: { kind: "session", title: t } as HomePlace })),
    { id: "new", label: "Start a new session", to: { kind: "new" } as HomePlace },
    { id: "idea", label: landed ? KEEP_AS_IDEA : "Save as an idea", to: { kind: "idea" } as HomePlace },
    { id: "remind", label: "Put it on Your list", to: { kind: "remind" } as HomePlace },
  ];
}

/** A start that may be told Plan it first: a new session or a ticket still
 * in its Undo grace, not already on the fuller way. Pure. */
export function canPlanFirst(leg: Pick<HomeLeg, "state" | "kind" | "run" | "start">): boolean {
  if (leg.run || leg.state !== "waiting" || (leg.kind !== "new" && leg.kind !== "ticket")) return false;
  return !leg.start || (leg.start.step === "offer" && leg.start.way !== "full" && leg.start.size !== "feature");
}

function LegMove({ leg, busy, go, plan }: { leg: HomeLeg; busy: boolean; go: (to: HomePlace) => void; plan?: () => void }) {
  const m = useMenuTrigger();
  // Read when drawn (the menu draws on open), not followed: a thread of 300
  // entries holds no query per leg.
  const instances = m.open ? queryClient.getQueryData<Array<{ title: string }>>(["instances"]) : null;
  const landed = leg.state === "waiting" || leg.state === "sent" || leg.state === "queued";
  const list = moveEntries(leg, (instances || []).map((i) => i.title));
  const icon = (id: string): IconName => (id.startsWith("s:") ? "terminal" : id === "new" ? "plus" : id === "idea" ? "idea" : "check");
  const item = (e: (typeof list)[number]): MenuEntry => ({ id: e.id, label: e.label, icon: icon(e.id), onSelect: () => go(e.to) });
  const sessions = list.filter((e) => e.id.startsWith("s:"));
  const entries: MenuEntry[] = [
    // Start right's force: kept in this menu so a small start shows nothing new.
    ...(plan ? [{ id: "plan", label: "Plan it first (a few questions)", icon: "idea" as IconName, onSelect: plan }, { kind: "group" as const }] : []),
    ...(sessions.length ? [{ kind: "group" as const, label: "Sessions" }, ...sessions.map(item), { kind: "group" as const }] : []),
    ...list.filter((e) => !e.id.startsWith("s:")).map(item),
  ];
  return (
    <>
      <Button size="sm" variant="quiet" disabled={busy} {...m.triggerProps}>
        {landed ? "Move it…" : "Elsewhere…"}
      </Button>
      {m.open ? <Menu {...m.menuProps} label={landed ? "Move it to" : "Send it elsewhere"} side="bottom" align="end" entries={entries} /> : null}
    </>
  );
}

/** A held part goes to one of at most this many places. */
export const HELD_MAX = 4;

/** A held part's places, best first: up to four. Pure. */
export function heldChoices(leg: Pick<HomeLeg, "choices">): NonNullable<HomeLeg["choices"]> {
  return (leg.choices || []).slice(0, HELD_MAX);
}

/** The digit key that picks a held part's place (1 to the number shown),
 * or -1. Pure. */
export function heldKey(e: { key: string; altKey?: boolean; ctrlKey?: boolean; metaKey?: boolean }, shown: number): number {
  if (e.altKey || e.ctrlKey || e.metaKey || !/^[1-9]$/.test(e.key)) return -1;
  const n = Number(e.key);
  return n <= shown ? n - 1 : -1;
}

/** A held part's places: one a line, each with the router's reason beside
 * it, wrapped, never cut. 1 to 4 pick while the list has the keyboard, as in
 * the answer block. */
/** The held choices as they are drawn, each said once (whole-day judge,
 * fault 19): the computer after every label ("A new session · mac-mini")
 * goes when they all name the same one (Home's header says where it lives),
 * and a why that starts by repeating its label says only the rest ("A new
 * session" · "in acme-web", not "A new session in acme-web"). Pure. */
export function heldRows(list: NonNullable<HomeLeg["choices"]>): Array<{ label: string; why: string }> {
  const where = list.map((c) => / · ([^·]+)$/.exec(c.label || "")?.[1] || "");
  const one = list.length > 0 && where.every((w) => w && w === where[0]);
  return list.map((c, i) => {
    const label = one ? c.label.slice(0, c.label.length - where[i].length - 3) : c.label;
    let why = String(c.to?.why || "");
    if (why.toLowerCase().startsWith(label.toLowerCase() + " ")) why = why.slice(label.length + 1);
    return { label, why };
  });
}

function HeldChoices({ leg, busy, pick }: { leg: HomeLeg; busy: boolean; pick: (i: number) => void }) {
  const list = heldChoices(leg);
  const rows = heldRows(list);
  return (
    <ol
      className="home-held"
      aria-label="Where it could go"
      onKeyDown={(e) => {
        const i = heldKey(e, list.length);
        if (i < 0 || busy) return;
        e.preventDefault();
        pick(i);
      }}
    >
      {list.map((c, i) => (
        <li key={i}>
          <button type="button" className="home-held-row" disabled={busy} onClick={() => pick(i)}>
            <kbd className="home-held-n">{i + 1}</kbd>
            <span className="home-held-label">{rows[i].label}</span>
            {rows[i].why ? <span className="home-held-why">{rows[i].why}</span> : null}
          </button>
        </li>
      ))}
    </ol>
  );
}

/** A part waiting out its Undo grace can go at once (Send now). Not a line
 * of a group: it starts when its turn comes. Pure. */
export function sendsNow(leg: Pick<HomeLeg, "state" | "batch" | "run">): boolean {
  return leg.state === "waiting" && !!leg.batch && !leg.run;
}

/** The buttons under one leg. Only what the leg's state allows. */
export function LegActs({ entry, leg }: { entry: HomeEntry; leg: HomeLeg }) {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const [offer, setOffer] = useState<{ label: string; act: LegAct } | null>(null);
  const run = (a: LegAct, after?: () => void) => {
    if (busy) return;
    setBusy(true);
    setSaid("");
    setOffer(null);
    legAct(entry.id, leg.id, a).then(
      () => {
        setBusy(false);
        after?.();
      },
      (err) => {
        setBusy(false);
        setSaid(refusalWords(err));
        setOffer(againOffer(err, a));
      }
    );
  };
  const undo = () => run({ act: "undo" }, () => giveBackToField(leg.text || entry.text));
  const canUndo = !!leg.undo?.can && (leg.state === "waiting" || leg.state === "held" || leg.state === "later" || leg.state === "queued");

  let buttons: ReactElement[] = [];
  const press = (p: StartPress) => run(p as LegAct);
  if ((startOpen(leg) || startLate(leg)) && leg.start) {
    // The interview or the notes: drawn under the leg, Undo beside them
    // (after a start by itself: the questions left, answered to the agent).
    buttons = [<StartRightBlock key="start" start={leg.start} busy={busy} press={press} />];
  } else if (startOffered(leg)) {
    buttons = [
      <Button key="just" size="sm" variant="secondary" disabled={busy} title="Start it now as it is, without the questions" onClick={() => press({ act: "just" })}>
        Just start
      </Button>,
    ];
  } else if (leg.state === "held") {
    buttons = [<HeldChoices key="held" leg={leg} busy={busy} pick={(i) => run({ act: "pick", choice: i })} />];
  } else if (leg.state === "failed" || leg.state === "undone") {
    buttons = [
      <Button key="again" size="sm" variant="secondary" disabled={busy} onClick={() => run({ act: "move" })}>
        Send it again
      </Button>,
    ];
  } else if (typedPrompt(leg)) {
    buttons = [
      <Button key="fix" size="sm" variant="quiet" title={leg.undo?.words || ""} onClick={() => correctIn(leg)}>
        Send a correction…
      </Button>,
    ];
  }
  if (offer) {
    buttons.unshift(
      <Button key="anyway" size="sm" variant="primary" disabled={busy} onClick={() => run(offer.act)}>
        {offer.label}
      </Button>
    );
  }
  if (canUndo) {
    // A held part goes nowhere yet: its Undo puts its words back in the box
    // (giveBackToField), so it says so (u10: "Drop it" read as gone).
    const held = leg.state === "held";
    buttons.push(
      <Button key="undo" size="sm" variant="quiet" disabled={busy} title={leg.undo?.words || (held ? "Take it back into the box: it goes nowhere" : "Take it back")} onClick={undo}>
        {held ? "Take it back" : "Undo"}
      </Button>
    );
  }
  // Nothing left to skip once its wait is out: no Send now beside "sending…".
  if (sendsNow(leg) && !leg.start && secondsLeft(leg) > 0) {
    buttons.push(
      <Button key="now" size="sm" variant="quiet" className="home-leg-now" disabled={busy} title="Send it now, without waiting out the 5 s" onClick={() => run({ act: "now" })}>
        Send now
      </Button>
    );
  }
  if (canMove(leg) && !startOpen(leg))
    buttons.push(
      <LegMove
        key="move"
        leg={leg}
        busy={busy}
        go={(to) => run(leg.state === "held" ? { act: "pick", to } : { act: "move", to })}
        plan={canPlanFirst(leg) ? () => press({ act: "full" }) : undefined}
      />
    );
  if (!buttons.length && !said) return null;
  return (
    <>
      {buttons}
      {said ? (
        <span className="home-leg-said" role="status">
          {said}
        </span>
      ) : null}
    </>
  );
}

/** The answer block's model for a leg's question: the server's ask card
 * for that session in the one list (its `answer`), checked. Null when no
 * card has one yet. Pure. */
export function legAnswerModel(
  cards: readonly { session: { title: string; device?: string } | null; answer?: unknown }[] | null,
  leg: Pick<HomeLeg, "session" | "computer" | "this_computer">
): AnswerModel | null {
  if (!cards || !leg.session) return null;
  const row = legRowTitle(leg);
  const here = leg.this_computer || !leg.computer;
  for (const c of cards) {
    const s = c.session;
    if (!s || !c.answer) continue;
    if (s.title === row || (s.title === leg.session && (here ? !s.device : s.device === leg.computer))) return normAnswer(c.answer);
  }
  return null;
}

/** A session's question, answered in place with the one answer block
 * (components/decisions/AnswerBlock), as Needs you and the tile do. */
export function LegAnswer({ leg }: { leg: HomeLeg }) {
  const cards = useServerCards();
  const model = useMemo(() => legAnswerModel(cards, leg), [cards, leg]);
  const asking = leg.asking;
  if (!asking) return null;
  const row = legRowTitle(leg);
  if (model && row) {
    // Every answer the terminal offers, whole. An answer goes in the answer
    // log, which takes it off Home, the strip, the rail and Needs you together.
    return (
      // A press in its answer is attention: Home talks to that session.
      <div className="home-leg-asks home-leg-block" onClickCapture={() => void talkTo(row)}>
        <AnswerBlock title={row} model={model} active={false} />
      </div>
    );
  }
  // No card yet (it lands with the next update): the question's words, and
  // the ask cards' own door, so it is never a dead end.
  return (
    <div className="home-leg-asks">
      <StateChip label={stateWord("asks")} tone="attention" />
      <span className="home-leg-q">{askingWords(asking)}</span>
      {row ? (
        <Button size="sm" variant="quiet" onClick={() => openAsk(row)}>
          Open the question
        </Button>
      ) : null}
    </div>
  );
}

/** A confirm press, only from a person: a click the browser made for a
 * real pointer or key (a script's click is not one). Pure. */
export function personPressed(ev: Pick<MouseEvent, "isTrusted"> | { isTrusted?: boolean }): boolean {
  return ev.isTrusted === true;
}

/** Home's agent asks before it closes, deletes, merges or pushes: the act
 * happens only after this press, and the server checks it came from a
 * person (an agent's call is refused there). */
export function ConfirmBlock({ entry }: { entry: HomeEntry }) {
  const c = entry.reply?.confirm;
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  if (!c) return null;
  const press = (yes: boolean) => (ev: MouseEvent) => {
    if (busy || !personPressed(ev)) return;
    setBusy(true);
    setSaid("");
    api<{ entry: HomeEntry }>("/api/home/confirm", { method: "POST", json: { entry: entry.id, confirm: c.id, yes } }).then(
      (res) => {
        setBusy(false);
        putEntry(res.entry);
      },
      (err) => {
        setBusy(false);
        setSaid(refusalWords(err));
      }
    );
  };
  return (
    <div className="home-confirm">
      <div className="home-confirm-words">{c.words}</div>
      {c.state === "asked" ? (
        <div className="home-leg-acts">
          <Button size="sm" variant="primary" disabled={busy} onClick={press(true)}>
            {confirmButton(c)}
          </Button>
          <Button size="sm" variant="quiet" disabled={busy} onClick={press(false)}>
            Not now
          </Button>
        </div>
      ) : c.state === "doing" ? (
        <div className="home-muted">Doing it now.</div>
      ) : c.state === "declined" ? (
        <div className="home-muted">Not done: you said not now.</div>
      ) : null}
      {c.results?.length ? (
        <ul className="home-confirm-results">
          {c.results.map((r) => (
            <li key={r.computer + "::" + r.session} className={r.ok ? "" : "is-failed"}>
              <b>{r.session}</b> · {r.computer}: {r.words}
            </li>
          ))}
        </ul>
      ) : null}
      {said ? (
        <div className="home-leg-said" role="status">
          {said}
        </div>
      ) : null}
    </div>
  );
}

/** Home's agent's terminal, as a pane (the Assistant's window). */
export function openHomeAgent(): void {
  const ui = useUi.getState();
  if (ui.specialOpen.includes("chat")) ui.touchMru(windowKey("chat"));
  else ui.toggleSpecial("chat");
}

/** Under Home's agent's part: Stop while it works (the person's press;
 * Esc in the field never stops it), then "Open Home's agent" to see its
 * pane, on the computer it runs on. */
export function ReplyActs({ entry, here }: { entry: HomeEntry; here: boolean }) {
  const r = entry.reply;
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  if (!r) return null;
  if (replyOpen(r)) {
    const stop = (ev: MouseEvent) => {
      if (busy || !personPressed(ev)) return;
      setBusy(true);
      setSaid("");
      api<{ entry: HomeEntry }>("/api/home/stop", { method: "POST", json: { entry: entry.id } }).then(
        (res) => {
          setBusy(false);
          putEntry(res.entry);
        },
        (err) => {
          setBusy(false);
          setSaid(refusalWords(err));
        }
      );
    };
    return (
      <>
        {r.agent_asks && here ? (
          <Button size="sm" variant="secondary" className="home-reply-open" onClick={openHomeAgent}>
            Open Home's agent
          </Button>
        ) : null}
        <Button size="sm" variant="quiet" className="home-reply-stop" disabled={busy} onClick={stop}>
          Stop
        </Button>
        {said ? <span className="home-reply-said">{said}</span> : null}
      </>
    );
  }
  if (!here || r.state === "waiting" || r.state === "off") return null;
  return (
    <Button size="sm" variant="quiet" className="home-reply-how-btn" onClick={openHomeAgent}>
      Open Home's agent
    </Button>
  );
}
