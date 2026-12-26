/** A check card in full: what the agent says it did, which claims have proof,
 * the check-it-yourself steps, and the verdict bar (docs/vision/todo.md
 * "Check cards"). Errors stay on the card — never alert/confirm/prompt:
 * Electron has none. */

import { logAnswer, markUndone } from "../../../lib/answerLog";
import { UNDO_MS } from "../../../lib/deckSend";
import { useState } from "react";
import type { Instance } from "../../../api/types";
import { useInstances } from "../../../state/queries";
import { useUi } from "../../../state/store";
import { selectSession } from "../../../lib/sessionActions";
import { relTime } from "../../../lib/format";
import { toast } from "../../../lib/toast";
import { btnClass } from "../../ui/Button";
import { postCheck, postStep, postVerdict, useReviewQuery } from "./data";
import {
  byLabel,
  checkInFlight,
  filesLabel,
  looksGoodNote,
  looksLikeCommand,
  proofCount,
  sendBackDefault,
  verdictToast,
  verdictUndoable,
  verdictWord,
} from "./model";
import { SessChip, StatusChip } from "./ReadyToCheckGroup";
import type { ReviewCard, ReviewClaim, ReviewStep, ReviewVerdict } from "./types";
import { Icon } from "../../../icons";

/** A claim with no proof, said plainly ("claim only" read as jargon to a
 * newcomer: first-time judge, finding 9). */
export const NO_PROOF = "Not checked: only the agent says so";

export interface CheckCardDetailProps {
  id: string;
  onClose?(): void;
  /** Called after Open diff / Open session took you to the session, so the
   * dialog can get out of the way. */
  onOpened?(): void;
}

/** The detail for card `id`, fed by the live cards and sessions. */
export function CheckCardDetail(p: CheckCardDetailProps) {
  const q = useReviewQuery();
  const sessions = useInstances();
  const card = (q.data || []).find((c) => c.id === p.id) || null;
  if (!card) {
    return (
      <div className="rv-detail rv-empty">
        {q.isLoading ? "Loading…" : "This card is gone — it was checked, or its session closed."}
      </div>
    );
  }
  const inst = (sessions.data || []).find((s: Instance) => s.title === card.session) || null;
  return (
    <CheckCardView
      card={card}
      lane={inst?.lane?.target ?? null}
      sessionLive={sessions.data ? !!inst : true}
      onClose={p.onClose}
      onOpenDiff={() => {
        useUi.getState().openDiff(card.session);
        p.onOpened?.();
      }}
      onOpenSession={() => {
        selectSession(card.session);
        p.onOpened?.();
      }}
    />
  );
}

export interface CheckCardViewProps {
  card: ReviewCard;
  /** The session's Fast-track rung (Instance.lane.target), for the Looks good note. */
  lane: string | null;
  /** False when the session is gone: Open diff / Open session are off. */
  sessionLive: boolean;
  onClose?(): void;
  onOpenDiff(): void;
  onOpenSession(): void;
  /** Seeds the Send back box open (the tests render it). */
  initialSendBack?: boolean;
}

const isPicture = (link: string) => /\.(png|jpe?g|gif|webp|svg)(\?|#|$)/i.test(link);

/** The card, given its data — what the tests render. */
export function CheckCardView(p: CheckCardViewProps) {
  const { card } = p;
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [sending, setSending] = useState(!!p.initialSendBack);
  const [note, setNote] = useState("");
  const checking = checkInFlight(card);
  const { proved, total } = proofCount(card.claims);

  const run = async (what: string, fn: () => Promise<unknown>, after?: (r: unknown) => void) => {
    setBusy(what);
    setErr("");
    try {
      const r = await fn();
      after?.(r);
    } catch (e) {
      setErr((e as Error)?.message || "That didn't work.");
    } finally {
      setBusy("");
    }
  };

  const verdict = (v: ReviewVerdict, text?: string) =>
    run(v, () => postVerdict(card.id, v, text, v === "looks_good" && card.ship ? { far: card.ship.far, words: { effect: card.ship.effect } } : undefined), (r) => {
      // Written down (History › What you answered), and taken back with
      // Undo where the server can: a Looks good that shipped nothing, a
      // dismissal. The List had no Undo; the cards did.
      const key = "review:" + card.id;
      logAnswer({ title: card.session || "", want: card.title || "Work to check", answer: verdictWord(v), key, from: "list" });
      const back = verdictUndoable(v, r)
        ? {
            duration: UNDO_MS,
            action: {
              label: "Undo",
              ariaLabel: "Undo " + verdictWord(v),
              onClick: () =>
                void postVerdict(card.id, "reopen").then(
                  () => {
                    markUndone(key);
                    toast("Undone. It is back on your list.");
                  },
                  (e) => toast("Couldn't undo it: " + ((e as Error)?.message || "try again"), { error: true })
                ),
            },
          }
        : undefined;
      toast(verdictToast(v, card, r), back);
      setSending(false);
      p.onClose?.();
    });

  const check = () => run("check", () => postCheck(card.id), () => toast("An agent is checking “" + (card.title || card.session) + "”"));

  const step = (i: number, s: ReviewStep, result: "works" | "doesnt") =>
    run("step" + i, () => postStep(card.id, i, s.result === result ? null : result));

  return (
    <div className="rv-detail" aria-label={"Check card: " + (card.title || card.session)}>
      <header className="rv-head">
        <div className="rv-head-top">
          <h3 className="rv-title">{card.title || card.session}</h3>
          <StatusChip card={card} />
          {p.onClose ? (
            <button type="button" className="rv-x" aria-label="Close" title="Close" onClick={p.onClose}>
              ×
            </button>
          ) : null}
        </div>
        <div className="rv-meta">
          <SessChip session={card.session} />
          {card.branch ? (
            <span className="rv-branch" title={card.ahead + " commit" + (card.ahead === 1 ? "" : "s") + " not on " + (card.base || "its base")}>
              {card.branch}
              {card.base ? <span className="rv-dim"> → {card.base}</span> : null}
            </span>
          ) : null}
          <span className="rv-stat">
            <span className="rv-add">+{card.diff?.added || 0}</span> <span className="rv-del">{"−" + (card.diff?.removed || 0)}</span>
          </span>
          <span className="rv-dim">{filesLabel(card.diff?.files || 0)}</span>
          {card.pr ? (
            <a className="rv-link" href={card.pr.url} target="_blank" rel="noreferrer">
              PR #{card.pr.number}
              {card.pr.state && card.pr.state !== "open" ? " · " + card.pr.state : ""}
            </a>
          ) : null}
          {card.finished_at ? <span className="rv-dim">finished {relTime(card.finished_at)}</span> : null}
        </div>
        <div className="rv-head-acts">
          <button type="button" className={btnClass("secondary")} disabled={!p.sessionLive} title={p.sessionLive ? "What this session changed" : "The session is closed"} onClick={p.onOpenDiff}>
            Open diff
          </button>
          <button type="button" className={btnClass("secondary")} disabled={!p.sessionLive} title={p.sessionLive ? "Go to the session" : "The session is closed"} onClick={p.onOpenSession}>
            Open session
          </button>
        </div>
      </header>

      <div className="rv-body">
        <section className="rv-sec">
          <h4>What the agent says it did</h4>
          {card.claims.length ? (
            <ul className="rv-says">
              {card.claims.map((c, i) => (
                <li key={i}>{c.text}</li>
              ))}
            </ul>
          ) : (
            <p className="rv-dim">The agent didn't say.</p>
          )}
        </section>

        {card.claims.length ? (
          <section className="rv-sec">
            <h4>
              Checked <span className="rv-dim">· {proved} of {total} claim{total === 1 ? " has" : "s have"} proof</span>
            </h4>
            <ul className="rv-claims">
              {card.claims.map((c, i) => (
                <ClaimRow key={i} claim={c} checking={checking} busy={busy === "check"} onCheck={check} />
              ))}
            </ul>
          </section>
        ) : null}

        {card.steps.length ? (
          <section className="rv-sec">
            <h4>Check it yourself</h4>
            <ol className="rv-steps">
              {card.steps.map((s, i) => (
                <li key={i} className={"rv-step" + (s.result ? " rv-step-" + s.result : "")}>
                  <div className="rv-step-text">
                    <div>{s.text}</div>
                    {s.expect ? <div className="rv-expect">Expect: {s.expect}</div> : null}
                  </div>
                  <div className="rv-step-acts" role="group" aria-label={"Step " + (i + 1)}>
                    <button
                      type="button"
                      className={btnClass("secondary", "sm") + " rv-works" + (s.result === "works" ? " on" : "")}
                      aria-pressed={s.result === "works"}
                      disabled={busy === "step" + i}
                      onClick={() => void step(i, s, "works")}
                    >
                      Works
                    </button>
                    <button
                      type="button"
                      className={btnClass("secondary", "sm") + " rv-doesnt" + (s.result === "doesnt" ? " on" : "")}
                      aria-pressed={s.result === "doesnt"}
                      disabled={busy === "step" + i}
                      onClick={() => void step(i, s, "doesnt")}
                    >
                      Doesn't
                    </button>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        ) : null}
      </div>

      <footer className="rv-verdict">
        {err ? (
          <div className="rv-err" role="alert">
            {err}
          </div>
        ) : null}
        {sending ? (
          <div className="rv-sendback">
            <label className="rv-dim" htmlFor={"rv-note-" + card.id}>
              What should {card.session} fix? (failed claims and steps go along)
            </label>
            <textarea
              id={"rv-note-" + card.id}
              rows={3}
              autoFocus
              value={note}
              placeholder={sendBackDefault(card) || "e.g. the empty state still shows the old copy"}
              onChange={(e) => setNote(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.stopPropagation();
                  setSending(false);
                } else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                  void verdict("send_back", note.trim() || sendBackDefault(card));
                }
              }}
            />
            <div className="rv-acts">
              <button type="button" className={btnClass("ghost")} disabled={!!busy} onClick={() => setSending(false)}>
                Cancel
              </button>
              <button type="button" className={btnClass("primary")} disabled={!!busy} onClick={() => void verdict("send_back", note.trim() || sendBackDefault(card))}>
                {busy === "send_back" ? "Sending…" : "Send back"}
              </button>
            </div>
          </div>
        ) : (
          <>
            <p className="rv-note">{looksGoodNote(p.lane, card)}</p>
            <div className="rv-acts">
              <button type="button" className={btnClass("secondary")} disabled={checking || !!busy} onClick={() => void check()}>
                {checking ? "Agent checking…" : "Have an agent check all"}
              </button>
              <span className="rv-grow" />
              <button type="button" className={btnClass("secondary")} disabled={!!busy} onClick={() => setSending(true)}>
                Send back…
              </button>
              <button type="button" className={btnClass("primary")} disabled={!!busy} onClick={() => void verdict("looks_good")}>
                {busy === "looks_good" ? "Working…" : <><Icon name="check" size={12} /> Looks good</>}
              </button>
            </div>
          </>
        )}
      </footer>
    </div>
  );
}

/** One claim and its proof: check pass / failed fail / ? none. */
function ClaimRow({ claim, checking, busy, onCheck }: { claim: ReviewClaim; checking: boolean; busy: boolean; onCheck(): void }) {
  const e = claim.evidence || { result: "none" };
  const mark = e.result === "pass" ? <Icon name="check" size={12} /> : e.result === "fail" ? <Icon name="st-failed" size={12} /> : "?";
  const who = byLabel(e.by);
  return (
    <li className={"rv-claim rv-claim-" + e.result}>
      <span className="rv-mark" aria-label={e.result === "none" ? "no proof" : e.result}>
        {mark}
      </span>
      <div className="rv-claim-body">
        <div className="rv-claim-text">{claim.text}</div>
        {e.result === "none" ? (
          <div className="rv-claim-proof">
            <span className="rv-dim">{NO_PROOF}</span>
            <button type="button" className={btnClass("secondary", "sm")} disabled={checking || busy} onClick={onCheck}>
              {checking ? "Agent checking…" : "Have an agent check"}
            </button>
          </div>
        ) : (
          <div className="rv-claim-proof">
            {e.how ? looksLikeCommand(e.how) ? <code className="rv-how">{e.how}</code> : <span>{e.how}</span> : null}
            {who ? <span className="rv-who">{who}</span> : null}
            {e.at ? <span className="rv-dim">{relTime(e.at)}</span> : null}
            {e.link ? (
              <a className="rv-link" href={e.link} target="_blank" rel="noreferrer">
                {isPicture(e.link) ? "picture" : "link"}
              </a>
            ) : null}
          </div>
        )}
        {e.output ? (
          <details className="rv-output">
            <summary>output</summary>
            <pre>{e.output}</pre>
          </details>
        ) : null}
      </div>
    </li>
  );
}
