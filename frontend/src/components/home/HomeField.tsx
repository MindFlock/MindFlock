/** Home's field: where you say what you want done. The same draft as the
 * top box (lib/topBoxOpen's topBoxDraft): words typed in one are in the
 * other, and kept until sent. Typing never waits for the server: Enter
 * clears the field and the send shows under the thread at once ("Sending"),
 * then becomes the server's entry; one that didn't go stays, with its words,
 * one press from going again. */

import { useEffect, useRef, useState, useSyncExternalStore, type KeyboardEvent } from "react";
import { homeSay } from "./homeSay";
import { Button } from "../ui/Button";
import { useUi } from "../../state/store";
import { topBoxDraft } from "../../lib/topBoxOpen";
import { putEntry } from "./useHome";
import { giveBackToField, refusalWords } from "./homeActs";
import { newRequestId, type HomeAgent, type HomeComputer, type HomeMode } from "./homeApi";
import { keepHomeMode, keptHomeMode, onHomeNew, takeHomeNew, useHomeOver } from "./homeOpen";
import { takeHeldKeys } from "./heldKeys";
import { codesOnly, pressEnter, useTopBoxFiles } from "../omnibox/topBoxFiles";
import { NewStart } from "./NewStart";
import { queryClient } from "../../state/queries";
import { TARGET_KEY, talkTo, talkingName, useTalking } from "./homeTalk";
import { fieldCodes, fieldValue, fieldWords, joinField } from "./fieldCodes";
import { addressedAll, namesAnd, unknownName } from "../dialogs/newSession/startWords";

/** A send on its way, or one that didn't go. */
export interface PendingSend {
  request_id: string;
  text: string;
  mode: HomeMode;
  here: string | null;
  /** Who the field talked to when it was sent ("" = Best place). */
  target?: string;
  state: "sending" | "failed";
  error?: string;
  at: number;
}

let pending: PendingSend[] = [];
const subs = new Set<() => void>();
function setPending(next: PendingSend[]): void {
  pending = next;
  for (const f of [...subs]) f();
}
const pendingNow = () => pending;
function subscribePending(f: () => void): () => void {
  subs.add(f);
  return () => void subs.delete(f);
}

/** Send to Home (POST /api/home/say). Sent again with the same request id,
 * the server answers the first entry and nothing goes twice. */
export function sendSay(p: Pick<PendingSend, "text" | "mode" | "here" | "target"> & { request_id?: string }): void {
  const request_id = p.request_id || newRequestId();
  const one: PendingSend = { request_id, text: p.text, mode: p.mode, here: p.here, target: p.target, state: "sending", at: Date.now() / 1000 };
  setPending([...pending.filter((x) => x.request_id !== request_id), one]);
  homeSay({ text: p.text, mode: p.mode, here: p.here, target: p.target, via: "home", request_id }).then(
    (entry) => {
      putEntry(entry);
      setPending(pending.filter((x) => x.request_id !== request_id));
      // A send is attention: who it went to is who Home talks to now.
      void queryClient.invalidateQueries({ queryKey: TARGET_KEY });
    },
    (err) => {
      setPending(pending.map((x) => (x.request_id === request_id ? { ...x, state: "failed", error: refusalWords(err) } : x)));
    }
  );
}

/** The sends not in the thread yet, newest last. */
export function PendingSends() {
  const list = useSyncExternalStore(subscribePending, pendingNow, pendingNow);
  if (!list.length) return null;
  return (
    <>
      {list.map((p) => (
        <article key={p.request_id} className="home-entry is-pending" aria-label={p.state === "sending" ? "Sending" : "Didn't go"}>
          <span className="home-time" />
          <div className="home-said">
            <div className="home-text">{p.text}</div>
          </div>
          <div className="home-legs">
            {p.state === "sending" ? (
              <div className="home-muted">Sending…</div>
            ) : (
              <div className="home-leg is-failed">
                <div className="home-leg-head">
                  <b>Didn't go</b>
                </div>
                {p.error ? <div className="home-leg-why">{p.error}</div> : null}
                <div className="home-leg-acts">
                  <Button size="sm" variant="primary" onClick={() => sendSay(p)}>
                    Send again
                  </Button>
                  <Button
                    size="sm"
                    variant="quiet"
                    onClick={() => {
                      giveBackToField(p.text);
                      setPending(pending.filter((x) => x.request_id !== p.request_id));
                    }}
                  >
                    Back in the field
                  </Button>
                </div>
              </div>
            )}
          </div>
        </article>
      ))}
    </>
  );
}

const MODES: Array<{ mode: HomeMode; label: string; hint: string }> = [
  { mode: "auto", label: "Best place", hint: "Home sends each part to the session that has it, or starts one" },
  { mode: "new", label: "New session", hint: "Each line starts a new session" },
  { mode: "ask", label: "Ask Home", hint: "Home's agent answers about your sessions and computers" },
];

/** The words the field shows before you type, for each choice. */
export function fieldPlaceholder(mode: HomeMode): string {
  if (mode === "new") return "What should the new session do?";
  if (mode === "ask") return "Ask about your sessions and computers";
  return "Say what you want done";
}

/** The choices a person has: Ask Home only while Home's agent is on (the
 * Assistant setting); with it off Home still sends. */
export function fieldModes(agent: Pick<HomeAgent, "enabled">): HomeMode[] {
  return MODES.filter((m) => m.mode !== "ask" || agent.enabled).map((m) => m.mode);
}

export interface HomeFieldProps {
  agent: Pick<HomeAgent, "enabled">;
  computers?: HomeComputer[];
  /** The choice changed (Home folds its thread for New session). */
  onMode?: (mode: HomeMode) => void;
  /** Escape in the field: true when it was used (the thread came back). */
  onEscape?: () => boolean;
}

/** Said when Enter is pressed on a picture with no words. */
export const PICTURE_ALONE = "Add a few words: what should be done with the picture?";

export function HomeField({ agent, computers = [], onMode, onEscape }: HomeFieldProps) {
  // The field's value: its words, then its pictures' and files' codes,
  // which show as chips only (./fieldCodes); the textarea shows the words.
  const [text, setText] = useState(() => fieldValue(topBoxDraft.read()));
  const mine = useRef(text);
  mine.current = text;
  const box = useRef<HTMLTextAreaElement | null>(null);
  // The grid's focused session, unless Home open large hides it
  // (homeOpen.hereFor).
  const homeOver = useHomeOver();
  const focusedNow = useUi((s) => s.focused);
  const here = homeOver ? null : focusedNow;
  const [mode, setMode] = useState<HomeMode>(keptHomeMode);
  const modes = fieldModes(agent);
  // Who a line that names nothing goes to (Best place only): shown on the
  // field and on Send, so the destination is seen before Enter.
  const talking = useTalking(mode === "auto");
  const talkName = talking ? talkingName(talking) : "";
  useEffect(() => {
    if (!modes.includes(mode)) setMode("auto");
  }, [modes.join(), mode]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    keepHomeMode(mode);
    onMode?.(mode);
  }, [mode]); // eslint-disable-line react-hooks/exhaustive-deps

  // The top box's words, as they change there (and Undo's words back).
  useEffect(
    () =>
      topBoxDraft.subscribe(() => {
        const d = topBoxDraft.read();
        if (d !== (mine.current.trim() ? mine.current : "")) setText(fieldValue(d));
      }),
    []
  );

  const write = (raw: string) => {
    const t = fieldValue(raw);
    mine.current = t;
    setText(t);
    topBoxDraft.save(t);
  };
  // The textarea's words, with the codes the field already holds.
  const writeWords = (w: string) => write(joinField(w, fieldCodes(mine.current)));
  // Pictures and files: pasted, dropped or picked, a chip at once, and a
  // send waits until they are in (the top box's own: omnibox/topBoxFiles).
  const files = useTopBoxFiles(box, text, write);
  // Enter on a picture with no words: said under the field until words come.
  const [alone, setAlone] = useState(false);
  if (alone && !codesOnly(text.trim())) setAlone(false);

  // + New: New session chosen, with its words or its project.
  const [repoFirst, setRepoFirst] = useState<string>("");
  const [keepFirst, setKeepFirst] = useState<{ kind: "schedule" | "setup"; n: number } | null>(null);
  useEffect(() => {
    const take = () => {
      const w = takeHomeNew();
      if (!w) return;
      setMode("new");
      if (w.text) write(w.text);
      setRepoFirst(w.repo || "");
      if (w.keep) setKeepFirst((k) => ({ kind: w.keep!, n: (k?.n || 0) + 1 }));
      requestAnimationFrame(() => box.current?.focus());
    };
    take();
    return onHomeNew(take);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const startNow = useRef<(() => void) | null>(null);

  // "@name …" in New session: an order to that session, never a start. A
  // name that matches no session is said under the field, and nothing is
  // sent, to any of the names, until every one matches (New's rule, T-176).
  // Read when drawn (each letter draws it), as Move it… does: no query of
  // its own.
  const rows = queryClient.getQueryData<Array<{ title: string }>>(["instances"]);
  const live = (rows || []).flatMap((r) => (r.title.includes("::") ? [r.title, r.title.split("::").pop() || ""] : [r.title]));
  const ordered = mode === "new" && text.trim().startsWith("@");
  const badName = ordered && rows ? unknownName(text.trim(), live) : "";
  const goesTo = ordered && !badName ? addressedAll(null, text.trim(), live) : [];

  const send = () => {
    const t = text.trim();
    if (!t || badName) return;
    if (files.waitThen(() => pressEnter(box.current))) return;
    // Only a picture: nothing guesses where it goes.
    if (codesOnly(t)) return void setAlone(true);
    // A typed @name is an order: it goes, in New too.
    if (mode === "new" && !t.startsWith("@")) return startNow.current?.();
    sendSay({ text: t, mode: mode === "new" ? "auto" : mode, here: here || null, target: mode === "auto" ? talking?.title ?? "" : undefined });
    write("");
    box.current?.focus();
  };
  const newMode = mode === "new" && !text.trim().startsWith("@");
  const onKey = (ev: KeyboardEvent<HTMLTextAreaElement>) => {
    if (files.composer.onKeyDown(ev)) return; // the file picker took the key
    if (ev.key === "Escape" && onEscape?.()) {
      ev.preventDefault();
      ev.stopPropagation();
      return;
    }
    if (ev.key === "Enter" && !ev.shiftKey && !ev.altKey && !ev.nativeEvent.isComposing) {
      ev.preventDefault();
      send();
    }
  };

  return (
    <div className={"home-field" + (text.trim() ? " has-text" : "") + (files.composer.dropping ? " is-dropping" : "")}>
      <div className="home-modes" role="radiogroup" aria-label="Where it goes">
        {MODES.filter((m) => modes.includes(m.mode)).map((m) => (
          <button
            key={m.mode}
            type="button"
            role="radio"
            aria-checked={mode === m.mode}
            className={"home-mode" + (mode === m.mode ? " is-on" : "")}
            title={m.hint}
            onClick={() => {
              setMode(m.mode);
              box.current?.focus();
            }}
          >
            {m.label}
          </button>
        ))}
        {talking ? (
          <span className="home-talking" role="status">
            Talking to <b>{talkName}</b>
            <button type="button" className="home-talking-off" aria-label="Best place" title="Best place: Home picks where each line goes" onClick={() => void talkTo("")}>
              ×
            </button>
          </span>
        ) : null}
        <span className="home-attach">{files.composer.attach}</span>
      </div>
      {files.composer.chips}
      {files.composer.popup}
      <textarea
        ref={box}
        className="home-input"
        rows={2}
        value={fieldWords(text)}
        placeholder={fieldPlaceholder(mode)}
        aria-label="Say what you want done"
        onChange={(e) => {
          writeWords(e.target.value);
          files.composer.onInput(e.target);
        }}
        onPaste={files.composer.onPaste}
        onDragOver={files.composer.onDragOver}
        onDragLeave={files.composer.onDragLeave}
        onDrop={files.composer.onDrop}
        onKeyDown={onKey}
        onFocus={(e) => {
          // What was typed while this field was on its way (./heldKeys).
          // Put in at once, caret after them: a caret set a frame later
          // jumped back in front of letters typed in that frame ("quick
          // heron" arrived as "qick heronu").
          const k = takeHeldKeys();
          if (!k) return;
          const el = e.currentTarget;
          const t = el.value + k;
          el.value = t;
          el.setSelectionRange(t.length, t.length);
          writeWords(t);
        }}
      />
      {alone ? (
        <p className="home-hint is-bad home-alone" role="status">
          {PICTURE_ALONE}
        </p>
      ) : null}
      {newMode ? (
        <NewStart
          text={text}
          // Where a new session starts: the focused session's project, also
          // under Home open large (a project, not a place the words go: the
          // router's `here` stays out while Home hides it). Without it the
          // plan had no project, and Enter or "Start 3" started nothing.
          here={focusedNow || null}
          repoFirst={repoFirst}
          keepFirst={keepFirst}
          computers={computers}
          hint="Enter starts · Shift+Enter: one more session"
          bind={(f) => (startNow.current = f)}
          onDone={() => {
            setRepoFirst("");
            write("");
            box.current?.focus();
          }}
        />
      ) : (
        <div className="home-field-foot">
          <span className={"home-hint" + (badName ? " is-bad" : "")} id="home-sendto" role={ordered ? "status" : undefined}>
            {talking && !badName && !goesTo.length ? <span className="home-hint-talk">{"Lines that name nothing go to " + talkName + " · "}</span> : null}
            {badName || (goesTo.length ? "Goes to " + namesAnd(goesTo) : "Enter sends · Shift+Enter for a new line")}
          </span>
          <Button size="sm" variant="primary" disabled={!text.trim() || !!badName} onClick={send}>
            {goesTo.length > 1 ? "Send to " + goesTo.length + " sessions" : goesTo.length === 1 ? "Send to " + goesTo[0] : talking ? "Send to " + talkName : "Send"}
          </Button>
        </div>
      )}
    </div>
  );
}
