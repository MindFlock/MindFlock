/** Recently sent (SPEC §8.4.1, T-056): the last 20 tasks sent to a session
 * or started as one, from the top box, the work box or New, newest first.
 * It is where the 0.x prompt window's history went.
 *
 *   ➤ “Make the reset tokens last 15 minutes”          Send again
 *     to api-auth · 4 min ago · waiting its turn          Wrong one? ▾
 *
 * - the session's name opens it;
 * - **Send again** puts the words back in the box you are writing in (the
 *   top box, or New), so you see where they go before Enter;
 * - **Wrong one?** (a send that reached a running session) sends it to the
 *   session you pick instead, with the same 4 s Undo as any send, and marks
 *   the first one "wrong one";
 * - the head holds **Always ask before sending** (the work box then never
 *   pre-selects Send) and **Clear**.
 *
 * Data: GET /api/router (omnibox/placer). Never for a guest: the server
 * refuses one, and the top box offers no way here. */

import { useCallback, useEffect, useState } from "react";
import { Icon } from "../../icons";
import { instances } from "../../lib/sessionActions";
import { windowName } from "../../lib/windowName";
import { Button } from "../ui/Button";
import { Empty } from "../ui/Empty";
import { Switch } from "../ui/Switch";
import {
  agoWords,
  canCorrect,
  clearSent,
  loadSent,
  recentFirst,
  sendLater,
  setAskFirst,
  statusWord,
  whyLine,
  type SentItem,
} from "../omnibox/placer";
import { WrongOne, type WorkSession } from "./WorkBox";
import "./recentlySent.css";

export type RecentlySentProps = {
  /** Send again: the words go back in the box. */
  onAgain(text: string): void;
  /** The session's name was clicked. */
  onOpen(title: string): void;
};

function errText(err: unknown): string {
  return err instanceof Error ? err.message : "Couldn't reach MindFlock. Try again.";
}

/** The sessions a "Wrong one?" can go to: this computer's, shown, not
 * `without` (a send reaches this computer's sessions only, as the server's
 * own candidates). */
export function otherSessions(without: string): WorkSession[] {
  return instances()
    .filter((i) => i.title && i.title !== without && !i.device && !i.title.includes("::") && !i.pending && !i.hidden_by && !i.quiet)
    .map((i) => ({ title: i.title, agent: i.provider || i.program || "" }));
}

/** "to api-auth · 4 min ago · waiting its turn": what a row says under its
 * text, without the name (drawn as a button). */
export function rowMeta(item: SentItem, nowMs: number = Date.now()): string[] {
  return [agoWords(item.at, nowMs), statusWord(item)].filter(Boolean);
}

export function RecentlySent({ onAgain, onOpen }: RecentlySentProps) {
  const [items, setItems] = useState<SentItem[] | null>(null);
  const [askFirst, setAskFirstState] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    loadSent()
      .then((s) => {
        setItems(s.items);
        setAskFirstState(s.ask_first);
        setError("");
      })
      .catch((err) => {
        setItems((xs) => xs ?? []);
        setError(errText(err));
      });
  }, []);
  useEffect(load, [load]);

  const toggleAsk = async (on: boolean) => {
    setAskFirstState(on);
    try {
      setAskFirstState((await setAskFirst(on)).ask_first);
    } catch (err) {
      setAskFirstState(!on);
      setError(errText(err));
    }
  };

  const clear = async () => {
    try {
      setItems((await clearSent()).items);
    } catch (err) {
      setError(errText(err));
    }
  };

  const correct = (item: SentItem, s: WorkSession) =>
    sendLater({ text: item.text, target: s.title, how: "corrected", reason: "", corrects: item.id }, { onSent: load });

  const rows = items ? recentFirst(items) : [];
  return (
    <div className="rs" aria-label="Recently sent">
      <div className="rs-head">
        <Icon name="send" size={12} />
        <span className="rs-title">Recently sent{rows.length ? " · " + rows.length : ""}</span>
        <span className="rs-grow" />
        <label className="rs-ask">
          <Switch checked={askFirst} onChange={(on) => void toggleAsk(on)} label="Always ask before sending" />
          <span>Always ask before sending</span>
        </label>
        {rows.length > 0 && (
          <Button size="sm" variant="ghost" onClick={() => void clear()} title="Forget everything listed here">
            Clear
          </Button>
        )}
      </div>
      {error && <p className="rs-error">{error}</p>}
      {items && !rows.length && !error ? (
        <Empty icon="send" title="Nothing sent yet" line="What you send to a session from this box shows here, newest first." />
      ) : null}
      {rows.map((it) => (
        <div key={it.id} className={"rs-row" + (it.wrong ? " is-wrong" : "") + (it.status === "failed" ? " is-failed" : "")} data-sent={it.id}>
          <span className="rs-text" title={it.text}>
            {it.text}
          </span>
          <span className="rs-acts">
            <Button size="sm" variant="quiet" onClick={() => onAgain(it.text)} title="Put it back in the box, to send again">
              Send again
            </Button>
          </span>
          <span className="rs-meta" title={whyLine(it) || undefined}>
            {it.target ? (
              <>
                to{" "}
                <button type="button" className="linklike rs-link" title={"Open " + windowName(it.target)} onClick={() => onOpen(it.target)}>
                  {windowName(it.target)}
                </button>
              </>
            ) : (
              "to nowhere"
            )}
            {rowMeta(it).map((w) => (
              <span key={w}>{" · " + w}</span>
            ))}
          </span>
          <span className="rs-acts">{canCorrect(it) ? <WrongOne others={otherSessions(it.target)} onPick={(s) => correct(it, s)} /> : null}</span>
        </div>
      ))}
    </div>
  );
}
