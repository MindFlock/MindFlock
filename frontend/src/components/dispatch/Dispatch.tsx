/** Dispatch (SPEC §8.3, T-140): the trail of what you sent and where each
 * piece went, and the docked panel for long writing and the full history.
 *
 *   <DispatchTrail batch variant="box" />   the top box's trail right after
 *                                           Enter (components/omnibox/TopBox)
 *   <DispatchPanel />                       the docked panel, mounted once in
 *                                           App: 460 px at the right, between
 *                                           the lower and the bottom bar, no
 *                                           scrim; the grid shows two panes
 *                                           while it is open (dockedRows)
 *   openDispatch({text?, listen?})          open it (Everything you have
 *                                           sent…, Ctrl+Shift+Space, voice)
 *
 * The state is the server's (dispatchStore.ts): each piece is drawn from
 * what the server last said of it, its words as given (`head`,
 * `undo.words`, `kept_by.words`, `stopping.words`). Undo is shown only when
 * the server says it can; a piece typed into an agent offers "Send a
 * correction…" instead. A piece reads "Taken back" only once the server's
 * state is `undone`.
 *
 * Every string from a session or the model is drawn as React text, never
 * as markup. */

import { Fragment, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { Icon, type IconName } from "../../icons";
import { Button } from "../ui/Button";
import { Kbd } from "../ui/Kbd";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { useUi } from "../../state/store";
import { useConfig, useInstances } from "../../state/queries";
import { windowName } from "../../lib/windowName";
import { clockWords, tileStatus } from "../../lib/tileState";
import { deriveSessionState } from "../../lib/sessionState";
import { DISPATCH_TOGGLE_EVENT, VOICE_TALK_EVENT } from "../../lib/keymap";
import { useBarItemShown } from "../bars/BarItem";
import { EXAMPLE_TEXT } from "../omnibox/omniModel";
import { splitThoughts } from "../omnibox/thoughts";
import { bareTitle, computerOf } from "../omnibox/placeChoice";
import type { Instance } from "../../api/types";
import { busyFor, dropKept, noteFor, undoKeep, offerFor, useDispatch, type DBatch, type DPiece, type DPlace } from "./dispatchStore";
import { KEEP_AS_IDEA } from "./sentMove";
import { WAIT_WORDS, pressEnter, useTopBoxFiles } from "../omnibox/topBoxFiles";
import "./Dispatch.css";

/** A message becomes at most this many pieces (the engine's PIECES_MAX). */
export const PIECES_MAX = 12;

// --------------------------------------------------------------------------- //
// Opening
// --------------------------------------------------------------------------- //

/** Open the docked panel; `text` lands in its box, `listen` starts the mic
 * on it. The top box closes: the panel is where you write now. */
export function openDispatch(opts: { text?: string; listen?: boolean } = {}): void {
  const ui = useUi.getState();
  if (ui.openDialog === "palette") ui.closeDialog();
  useDispatch.getState().openPanel(opts);
}

export function closeDispatch(): void {
  useDispatch.getState().closePanel();
}

// --------------------------------------------------------------------------- //
// Words for a place
// --------------------------------------------------------------------------- //

/** Where a piece went, as its row says it after "→". */
export function placeLabel(p: DPlace): string {
  switch (p.kind) {
    case "session":
      return [p.title, ...(p.also || [])].map(nameOf).join(", ") + onComputer(p);
    case "new":
      return (p.title ? "New session · " + windowName(p.title) : "New session") + onComputer(p);
    case "idea":
      return "Saved as an idea";
    case "remind":
      return "Your list" + (p.when ? " · " + p.when : "");
    case "schedule":
      return p.when ? "Scheduled · " + p.when : "Scheduled";
    case "ticket":
      return "Started " + p.id;
  }
}

/** A held piece's button for one of its places. */
export function choiceLabel(p: DPlace): string {
  switch (p.kind) {
    case "session":
      return p.when_back ? "Send when " + computerOf(p) + " is back" : "Send to " + nameOf(p.title) + onComputer(p);
    case "new":
      return p.when_back ? "Start on " + computerOf(p) + " when it is back" : "Start a new session" + onComputer(p);
    case "idea":
      return "Save as an idea";
    case "remind":
      return "Put it on Your list" + (p.when ? " · " + p.when : "");
    case "schedule":
      return p.when ? "Schedule it · " + p.when : "Schedule it";
    case "ticket":
      return "Start " + p.id;
  }
}

/** A session's name for a person: another computer's own name for it
 * ("trainer" of "ml-rig::trainer"; its computer follows), else as renamed. */
function nameOf(title: string): string {
  return title.includes("::") ? bareTitle(title) : windowName(title);
}

/** " on ML-Rig-2023", " on this computer" or "": where a place runs. */
function onComputer(p: DPlace): string {
  const c = computerOf(p as { title?: string; device?: string; device_label?: string; here?: boolean });
  return c ? " on " + c : "";
}

export function placeIcon(p: DPlace): IconName {
  return p.kind === "session" ? "terminal" : p.kind === "new" ? "plus" : p.kind === "idea" ? "idea" : p.kind === "remind" ? "check" : p.kind === "schedule" ? "schedule" : "incoming";
}

/** "just now", "4 min ago", "3:40 pm": when a batch was sent. */
export function whenWords(atS: number, now: number = Date.now()): string {
  const s = Math.max(0, now / 1000 - atS);
  if (s < 60) return "just now";
  if (s < 3600) return Math.floor(s / 60) + " min ago";
  return clockWords(atS);
}

/** What the row says after the place while the server still moves it. */
export function movingWords(p: Pick<DPiece, "state" | "goes_at" | "seconds_left"> & Partial<Pick<DPiece, "to">>, now: number = Date.now()): string {
  if (p.state === "waiting") {
    const left = p.goes_at ? Math.max(0, Math.ceil(p.goes_at - now / 1000)) : Math.ceil(p.seconds_left || 0);
    return left > 0 ? "goes in " + left + " s" : "going now";
  }
  if (p.state === "sending") return "sending…";
  if (p.state === "undoing") return "taking it back…";
  if (p.state === "later") return "waits for " + (p.to ? computerOf(p.to as { title?: string; device?: string; device_label?: string }) || "its computer" : "its computer");
  if (p.state === "queued" && p.to?.kind === "session" && p.to.title.includes("::")) return "in its queue there";
  if (p.state === "queued") return "in its queue";
  // It lives on another computer: the words are left on its queue there.
  if (p.state === "sent" && p.to?.kind === "session" && Object.keys(p.to.away || {}).length) return "in its queue there";
  return "";
}

/** "6 thoughts so far": the live count under the box (the server splits
 * again on Send; a message becomes at most 12 pieces). */
export function thoughtsSoFar(text: string): string {
  const n = Math.min(PIECES_MAX, splitThoughts(text).length);
  return n ? n + (n === 1 ? " thought" : " thoughts") + " so far" : "";
}

// --------------------------------------------------------------------------- //
// One piece
// --------------------------------------------------------------------------- //

function SessionMark({ title, byTitle }: { title: string; byTitle: Map<string, Instance> }) {
  const inst = byTitle.get(title);
  if (!inst) return <Icon name="terminal" size={12} />;
  const st = tileStatus(inst, deriveSessionState(inst));
  return <Icon name={st.icon} size={12} label={st.word} />;
}

/** A piece that landed somewhere (going, sent, in a queue) is moved, with
 * the tile's own words: "Move it…", "Keep it as an idea" (judge 10, D3); a
 * held, taken-back or failed one is sent elsewhere. */
export function movesLanded(p: Pick<DPiece, "state">): boolean {
  return p.state === "waiting" || p.state === "sent" || p.state === "queued";
}

function Elsewhere({ piece, batch, held }: { piece: DPiece; batch: string; held: boolean }) {
  const m = useMenuTrigger();
  const { data: instances } = useInstances();
  const d = useDispatch();
  const here = piece.to?.kind === "session" ? piece.to.title : "";
  const sessions = (instances || []).filter((i) => i.title && i.title !== here);
  const go = (to: DPlace) => {
    dropKept(piece);
    return held ? d.pick(batch, piece.id, to) : d.move(batch, piece.id, to);
  };
  const moves = !held && movesLanded(piece);
  const entries: MenuEntry[] = [
    ...(sessions.length ? [{ kind: "group" as const, label: "Sessions" }] : []),
    ...sessions.map((i) => ({ id: "s:" + i.title, label: windowName(i.title), icon: "terminal" as IconName, onSelect: () => void go({ kind: "session", title: i.title }) })),
    { kind: "group" as const },
    { id: "new", label: "Start a new session", icon: "plus" as IconName, onSelect: () => void go({ kind: "new" }) },
    { id: "idea", label: moves ? KEEP_AS_IDEA : "Save as an idea", icon: "idea" as IconName, onSelect: () => void go({ kind: "idea" }) },
    { id: "remind", label: "Put it on Your list", icon: "check" as IconName, onSelect: () => void go({ kind: "remind" }) },
  ];
  return (
    <>
      <Button size="sm" variant="quiet" {...m.triggerProps}>
        {moves ? "Move it…" : "Elsewhere…"}
      </Button>
      {m.open ? <Menu {...m.menuProps} label={moves ? "Move it to" : "Send it elsewhere"} side="bottom" align="end" entries={entries} /> : null}
    </>
  );
}

export function PieceRow({ batch, piece, byTitle, onCorrect }: { batch: string; piece: DPiece; byTitle: Map<string, Instance>; onCorrect: (title: string) => void }) {
  const d = useDispatch();
  const note = noteFor(d, batch, piece.id);
  const offer = offerFor(d, batch, piece.id);
  const busy = busyFor(d, batch, piece.id);
  const p = piece;
  const held = p.state === "held";
  const gone = p.state === "undone";
  const failed = p.state === "failed";
  const to = p.to;
  const moving = movingWords(p);
  const typedSession = to?.kind === "session" && (p.state === "sent" || p.state === "queued") && !p.undo.can;

  // The line under the place: the server's words when the piece is not
  // where it was sent (taken back, never went, stopping), else the why.
  const why = gone ? "" : failed || p.state === "stopping" ? p.undo.words : p.why || "";

  const acts: ReactNode[] = [];
  // Undo · Elsewhere… are quiet; a held piece's two places are buttons,
  // the likelier one filled.
  const act = (key: string, label: string, run: () => void, opts: { primary?: boolean; title?: string } = {}) =>
    acts.push(
      <Button key={key} size="sm" variant={held ? (opts.primary ? "primary" : "secondary") : "quiet"} title={opts.title} disabled={busy} onClick={run}>
        {label}
      </Button>
    );
  if (held) {
    (p.choices || []).slice(0, 2).forEach((c, k) => act("c" + k, choiceLabel(c), () => void d.pick(batch, p.id, k), { primary: k === 0 }));
  } else if (gone) {
    act("again", "Send it again", () => {
      dropKept(p);
      void d.move(batch, p.id);
    });
  } else if (failed) {
    // It may have started on the other computer: asking again asks for the
    // same start there, never a second one.
    const again = p.memory_confirm ? "Start anyway" : p.maybe_started ? "Ask again" : "Try again";
    act("again", again, () => void d.move(batch, p.id, undefined, !!p.memory_confirm), p.maybe_started ? { title: p.error } : {});
  } else if (p.undo.can) {
    act("undo", "Undo", () => void undoKeep(batch, p), { title: p.undo.words });
  } else if (typedSession && to?.kind === "session") {
    // Another computer's session is named with its computer ("@trainer on ml-rig").
    const named = to.title.includes("::") ? bareTitle(to.title) + " on " + to.title.slice(0, to.title.indexOf("::")) : to.title;
    act("fix", "Send a correction…", () => onCorrect(named), { title: p.undo.words });
  }
  const canMove = !busy && (held || gone || failed || p.state === "waiting" || p.state === "sent" || p.state === "queued");

  return (
    <div className={"dsp-piece" + (held ? " is-held" : "") + (gone ? " is-gone" : "") + (failed ? " is-failed" : "")} data-state={p.state}>
      <div className="dsp-q">“{p.quote}”</div>
      <div className="dsp-to">
        {held ? (
          <>
            <Icon name="st-asks" size={12} className="dsp-mark" />
            <b className="dsp-warn">Not sure where this goes</b>
          </>
        ) : gone ? (
          <span className="dsp-muted">{p.undo.words}</span>
        ) : failed ? (
          <>
            <Icon name="st-failed" size={12} />
            <b>Didn't go</b>
          </>
        ) : to ? (
          <>
            <span className="dsp-arrow" aria-hidden="true">
              →
            </span>
            {to.kind === "session" ? <SessionMark title={to.title} byTitle={byTitle} /> : <Icon name={placeIcon(to)} size={12} />}
            <b>{placeLabel(to)}</b>
            {moving ? <span className="dsp-muted">· {moving}</span> : null}
          </>
        ) : null}
      </div>
      <div className="dsp-why">
        <span className="dsp-muted">{why}</span>
        <span className="dsp-acts">
          {acts}
          {canMove ? <Elsewhere piece={p} batch={batch} held={held} /> : null}
        </span>
      </div>
      {p.stopping?.words ? <div className="dsp-extra">{p.stopping.words}</div> : null}
      {p.kept_by?.words ? <div className="dsp-extra">{p.kept_by.words}</div> : null}
      {p.undo_error ? <div className="dsp-extra dsp-warn">{p.undo_error}</div> : null}
      {note ? (
        <div className="dsp-extra dsp-warn" role="alert">
          {note}
          {offer ? (
            <>
              {" "}
              <Button size="sm" variant="secondary" disabled={busy} onClick={() => void d.move(batch, p.id, offer, false, true)}>
                Send without undoing
              </Button>
            </>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** Redraw every half second while a grace runs, so its seconds count down. */
function useTicking(on: boolean): void {
  const [, tick] = useState(0);
  useEffect(() => {
    if (!on) return;
    const id = setInterval(() => tick((n) => n + 1), 500);
    return () => clearInterval(id);
  }, [on]);
}

function useByTitle(): Map<string, Instance> {
  const { data } = useInstances();
  return useMemo(() => new Map((data || []).map((i) => [i.title, i])), [data]);
}

// --------------------------------------------------------------------------- //
// A batch
// --------------------------------------------------------------------------- //

/** One message as its pieces. `variant` "box" is the top box's trail (its
 * head says how long each waits); "panel" is a batch in the panel's log. */
export function DispatchTrail({ batch, variant, onCorrect, onMore }: { batch: DBatch; variant: "box" | "panel" | "phone"; onCorrect?: (title: string) => void; onMore?: () => void }) {
  const byTitle = useByTitle();
  const grace = useDispatch((s) => s.settings?.grace_s);
  useTicking(batch.pieces.some((p) => p.state === "waiting"));
  const correct = onCorrect ?? ((title: string) => openDispatch({ text: "@" + title + " " }));
  const anyWaiting = batch.pieces.some((p) => p.state === "waiting");
  // The head as the server wrote it; its "1 needs you" part in amber.
  const parts = String(batch.head || "").split(" · ");
  return (
    <div className={"dsp-batch dsp-" + variant} role={variant === "box" ? "status" : undefined} aria-live={variant === "box" ? "polite" : undefined}>
      <div className="dsp-head">
        {variant === "box" ? <Icon name={batch.pieces.some((p) => p.state === "held" || p.state === "failed") ? "st-asks" : anyWaiting ? "st-waiting" : "check"} size={12} /> : <span className="dsp-muted">{whenWords(batch.at)}</span>}
        <span className="dsp-headline">
          {parts.map((part, i) => (
            <Fragment key={i}>
              {i ? " · " : ""}
              <span className={/\bneeds? you\b/.test(part) ? "dsp-warn" : undefined}>{part}</span>
            </Fragment>
          ))}
        </span>
        <span className="dsp-grow" />
        {variant === "box" && anyWaiting && grace ? <span className="dsp-muted">each waits {grace} s, so Undo stops it</span> : null}
      </div>
      {batch.pieces.map((p) => (
        <PieceRow key={p.id} batch={batch.id} piece={p} byTitle={byTitle} onCorrect={correct} />
      ))}
      {onMore ? (
        <button type="button" className="tbx-more" onClick={onMore}>
          Everything you have sent, and room to write more
          <Icon name="chev-r" size={12} />
        </button>
      ) : null}
    </div>
  );
}

// --------------------------------------------------------------------------- //
// The docked panel
// --------------------------------------------------------------------------- //

/** Lines the panel's box shows: 4, growing to 9 as you write. */
export function boxRows(text: string): number {
  const lines = String(text || "").split("\n").reduce((n, l) => n + Math.max(1, Math.ceil(l.length / 52)), 0);
  return Math.min(9, Math.max(4, lines));
}

/** Start the mic on the focused box: the voice engine types into a focused
 * text field and never presses Enter (components/TopBarMic). */
function listenInto(field: HTMLTextAreaElement | null): void {
  if (!field || typeof window === "undefined") return;
  field.focus();
  window.dispatchEvent(new CustomEvent(VOICE_TALK_EVENT, { detail: { phase: "down" } }));
}

export function DispatchPanel() {
  const open = useDispatch((s) => s.panelOpen);
  const { data: config } = useConfig();
  // A guest link finds; it never sends (the server refuses it too).
  if (!open || config?.guest) return <DispatchKeys />;
  return (
    <>
      <DispatchKeys />
      <PanelBody />
    </>
  );
}

/** Ctrl+Shift+Space (lib/keymap) opens or closes the panel. */
function DispatchKeys() {
  useEffect(() => {
    const onToggle = () => {
      if (useDispatch.getState().panelOpen) closeDispatch();
      else openDispatch();
    };
    window.addEventListener(DISPATCH_TOGGLE_EVENT, onToggle);
    return () => window.removeEventListener(DISPATCH_TOGGLE_EVENT, onToggle);
  }, []);
  return null;
}

function PanelBody() {
  const d = useDispatch();
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const fieldRef = useRef<HTMLTextAreaElement | null>(null);
  const logRef = useRef<HTMLDivElement | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);
  const micShown = useBarItemShown("upper.mic");
  const batches = d.batches;

  // Opening: the box has the focus; words handed over land in it.
  useEffect(() => {
    const t = setTimeout(() => fieldRef.current?.focus(), 0);
    return () => clearTimeout(t);
  }, []);
  useEffect(() => {
    if (d.handed === null) return;
    setText(d.handed);
    useDispatch.setState({ handed: null });
    setTimeout(() => {
      const f = fieldRef.current;
      if (f) {
        f.focus();
        f.setSelectionRange(f.value.length, f.value.length);
      }
    }, 0);
  }, [d.handed]);
  useEffect(() => {
    if (!d.listen) return;
    useDispatch.setState({ listen: false });
    setTimeout(() => listenInto(fieldRef.current), 0);
  }, [d.listen]);

  // The newest message is at the bottom, in view.
  const lastId = batches.length ? batches[batches.length - 1].id : "";
  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [lastId]);

  // Esc closes it while the focus is in it (a terminal's Esc stays its own).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      const a = document.activeElement;
      const inside = !!(a && panelRef.current?.contains(a));
      if (!inside && a !== document.body) return;
      if (document.querySelector(".mf-float[role='menu']")) return; // a menu closes first
      e.preventDefault();
      closeDispatch();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Pictures and files: chips at once, a send waits for them (topBoxFiles).
  const files = useTopBoxFiles(fieldRef, text, setText);
  const send = async () => {
    if (files.waitThen(() => pressEnter(fieldRef.current))) return;
    const t = text.trim();
    if (!t || d.sending) return;
    setError("");
    try {
      await d.send(t);
      setText("");
      // The top box's trail is for the box; the panel shows its own log.
      d.hideTrail();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const onKey = (e: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    if (e.nativeEvent.isComposing) return;
    if (files.composer.onKeyDown(e)) return; // the file: picker took the key
    if (e.key === "Enter" && !e.shiftKey && !e.altKey && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      void send();
    }
  };

  const soFar = thoughtsSoFar(text);
  return (
    <aside className="dsp-dock" ref={panelRef} role="complementary" aria-label="Dispatch">
      <div className="dsp-top">
        <b>
          <Icon name="send" size={14} /> Dispatch
        </b>
        <span className="dsp-grow" />
        <Button size="sm" variant="quiet" icon="x" aria-label="Close" title="Close · Esc" onClick={closeDispatch} />
        <span className="dsp-sub">Write it all at once. Each thought goes where it belongs.</span>
      </div>
      <div className={"dsp-log" + (batches.length ? "" : " is-empty")} ref={logRef}>
        {batches.length ? (
          batches.map((b) => <DispatchTrail key={b.id} batch={b} variant="panel" onCorrect={(title) => (setText("@" + title + " "), fieldRef.current?.focus())} />)
        ) : (
          <div className="dsp-empty">
            <b>Sends each thought to the right session</b>
            <span>
              Names it if you say “tell api-auth…”. Starts a new session when nothing fits. Saves “eventually…” as an idea and “every Friday…” as a schedule. Each
              piece waits a few seconds before it goes, so Undo can stop it. After that you can still move it.
            </span>
            <Button size="sm" variant="secondary" onClick={() => (setText(EXAMPLE_TEXT), fieldRef.current?.focus())}>
              Try an example
            </Button>
          </div>
        )}
      </div>
      <div className="dsp-box">
        <textarea
          ref={fieldRef}
          className="dsp-field"
          rows={boxRows(text)}
          placeholder="Tell your agents anything…"
          aria-label="Tell your agents anything"
          value={text}
          spellCheck
          onPaste={files.composer.onPaste}
          onDragOver={files.composer.onDragOver}
          onDragLeave={files.composer.onDragLeave}
          onDrop={files.composer.onDrop}
          onChange={(e) => {
            setText(e.target.value);
            files.composer.onInput(e.target);
            if (error) setError("");
          }}
          onKeyDown={onKey}
        />
        {files.composer.chips}
        {files.composer.popup}
        {error ? (
          <div className="dsp-extra dsp-warn" role="alert">
            {error}
          </div>
        ) : null}
        <div className="dsp-row">
          {micShown ? <Button size="sm" variant="quiet" icon="mic" aria-label="Speak instead" title="Speak instead: the words land in this box" onClick={() => listenInto(fieldRef.current)} /> : null}
          {files.composer.attach}
          <span className="dsp-muted">{files.composer.busy ? WAIT_WORDS : d.sending ? "Splitting it into thoughts…" : soFar || "Enter sends · Shift+Enter for a new line"}</span>
          <span className="dsp-grow" />
          <Button size="sm" variant="primary" disabled={(!text.trim() && !files.composer.busy) || d.sending} onClick={() => void send()}>
            Send <Kbd>↵</Kbd>
          </Button>
        </div>
      </div>
    </aside>
  );
}
