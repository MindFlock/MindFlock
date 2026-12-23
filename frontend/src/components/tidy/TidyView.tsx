/** The To-do window's "Left over" tab — finished agent sessions you can tidy
 * up (one name for it everywhere: the tab, its help, the docs) (backend core/leftovers.py).
 *
 * Every session an agent started that is finished but still open, grouped by
 * the session that started it (or "parent gone"), oldest pile first. Each
 * row says why it is still open, how long it has been quiet, its branch,
 * and the safe action:
 *  - Close: nothing to lose (ticked by default);
 *  - Close, keep branch: unmerged commits — the branch stays in git; ticked
 *    only with "Include unmerged work" or by hand;
 *  - Needs a look: uncommitted changes or a live background job — never
 *    ticked, never closed from here; Open it.
 * One button closes the ticked rows; the server re-judges each and refuses
 * what is no longer safe, and says why. Closing is the session's own ✕:
 * folder and branch stay, Recently closed reopens it. */

import { useEffect, useMemo, useRef, useState } from "react";
import { displayName } from "../../state/store";
import { errMsg } from "../../lib/format";
import { openSession } from "../../lib/quietSession";
import {
  ACTION_LABEL,
  KIND_LABEL,
  ageText,
  closeLabel,
  closeTitle,
  groupByParent,
  groupLabel,
  resultLine,
  selectAllSafe,
  tallyLine,
  teardownHead,
  teardownLeft,
  tickable,
  toClose,
  toggle,
  type FailedTeardown,
  type Leftover,
} from "./tidyModel";
import { closeLeftovers, dismissTeardown, retryTeardown, useLeftovers } from "./useLeftovers";
import { btnClass } from "../ui/Button";
import { stateChipClass } from "../ui/StateChip";
import "./TidyView.css";

export const TIDY_INTRO =
  "Finished agent sessions you can tidy up. Closing keeps the folder and branch; reopen any from Recently closed.";

export function TidyView({ onLeave, target = "", nonce = 0 }: { onLeave(): void; target?: string; nonce?: number }) {
  const q = useLeftovers();
  const items = useMemo(() => q.data?.items ?? [], [q.data]);
  const groups = useMemo(() => groupByParent(items), [items]);
  const teardowns = useMemo(() => q.data?.teardowns ?? [], [q.data]);
  const [keepBranch, setKeepBranch] = useState(false);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string>("");
  // The safe rows start ticked once, when the list first arrives; after
  // that the person's ticks stand (a row that leaves the list drops out of
  // what is sent: toClose).
  const seeded = useRef(false);
  useEffect(() => {
    if (seeded.current || !q.data) return;
    seeded.current = true;
    setSel(selectAllSafe(items, false));
  }, [q.data, items]);

  // A session picked on the rail (Decisions, lib/decisionsPick): its row is
  // marked and scrolled into view.
  const picked = target && items.some((i) => i.title === target) ? target : "";
  useEffect(() => {
    if (!picked) return;
    requestAnimationFrame(() =>
      [...document.querySelectorAll<HTMLElement>("#tidy-view [data-leftover]")]
        .find((el) => el.dataset.leftover === picked)
        ?.scrollIntoView({ block: "nearest" })
    );
  }, [picked, nonce]);

  const sending = toClose(items, sel);
  const tally = tallyLine(items);

  const onKeepBranch = (on: boolean) => {
    setKeepBranch(on);
    setSel((prev) => {
      const next = new Set(prev);
      for (const it of items) if (it.action === "close_keep_branch") on ? next.add(it.title) : next.delete(it.title);
      return next;
    });
  };

  const doClose = async () => {
    if (!sending.length || busy) return;
    setBusy(true);
    setResult("");
    try {
      const r = await closeLeftovers(sending);
      setResult(resultLine(r));
      setSel((prev) => {
        const next = new Set(prev);
        for (const c of r.closed) next.delete(c.title);
        return next;
      });
    } catch (err) {
      setResult("Couldn’t close: " + errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  const open = (title: string) => {
    openSession(title);
    onLeave();
  };

  return (
    <div className="tidy-body" id="tidy-view">
      {/* The tab says "Left over" and its count; this says what they are. */}
      {items.length > 0 && (
        <div className="tidy-head">
          <p className="tidy-intro muted">{TIDY_INTRO}</p>
          {tally && (
            <p className="tidy-tally" id="tidy-tally">
              {tally}
            </p>
          )}
        </div>
      )}
      {teardowns.length > 0 && (
        <section className="tidy-failed" id="tidy-failed" aria-label="Not fully cleaned up">
          <h4 className="tidy-group-head">
            Not fully cleaned up
            <span className="muted"> · {teardowns.length}</span>
          </h4>
          <ul className="tidy-rows">
            {teardowns.map((t) => (
              <li key={t.id}>
                <TeardownRow t={t} />
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="tidy-list" aria-label="Left over sessions">
        {q.isLoading ? (
          <p className="tidy-empty muted">Loading…</p>
        ) : q.error ? (
          <p className="tidy-empty muted">Couldn’t load the list: {errMsg(q.error)}</p>
        ) : !items.length && teardowns.length ? null : !items.length ? (
          <p className="tidy-empty todo-empty-line muted" id="tidy-empty">
            Nothing left over. Finished agent sessions that can’t close by themselves (unmerged commits, uncommitted
            changes, a job still running) show up here.
          </p>
        ) : (
          groups.map((g) => (
            <section
              className={"tidy-group" + (g.gone ? " is-gone" : "")}
              key={(g.gone ? "gone:" : "live:") + g.parent}
              aria-label={groupLabel(g)}
            >
              <h4 className="tidy-group-head">
                {g.parent ? (g.gone ? g.parent : displayName(g.parent)) : ""}
                <span className="muted">
                  {g.gone ? " · parent gone" : g.parent ? "" : "No parent"} · {g.items.length}
                </span>
              </h4>
              <ul className="tidy-rows">
                {g.items.map((it) => (
                  <li key={it.title}>
                    <TidyRow
                      it={it}
                      ticked={sel.has(it.title)}
                      picked={picked === it.title}
                      onTick={() => setSel((s) => toggle(s, it))}
                      onOpen={() => open(it.title)}
                    />
                  </li>
                ))}
              </ul>
            </section>
          ))
        )}
      </div>
      {/* Nothing left over: nothing to select or close — no footer of
          live-looking controls under the one sentence. */}
      {items.length > 0 && (
      <div className="tidy-foot">
        <button
          type="button"
          className={btnClass("secondary")}
          id="tidy-select-safe"
          title="Tick every row with nothing to lose"
          onClick={() => setSel(selectAllSafe(items, keepBranch))}
        >
          Select all safe
        </button>
        <label className="tidy-keep" title="Also close sessions whose commits are not merged — their branch stays in git">
          <input type="checkbox" className="tidy-check" checked={keepBranch} onChange={(e) => onKeepBranch(e.target.checked)} />
          Include unmerged work (keep branch)
        </label>
        <span className="tidy-result muted" id="tidy-result" aria-live="polite">
          {result}
        </span>
        <button
          type="button"
          className={btnClass("primary")}
          id="tidy-close"
          disabled={!sending.length || busy}
          title={closeTitle(sending.length, busy)}
          onClick={doClose}
        >
          {busy ? "Closing…" : closeLabel(sending.length)}
        </button>
      </div>
      )}
    </div>
  );
}

/** A closed or deleted session whose cleaning up failed: what is still
 * there, Try again, and Dismiss for one dealt with by hand. */
function TeardownRow({ t }: { t: FailedTeardown }) {
  const [state, setState] = useState<"" | "trying" | "dismissing">("");
  const [err, setErr] = useState("");
  const act = async (what: "trying" | "dismissing") => {
    if (state) return;
    setState(what);
    setErr("");
    try {
      await (what === "trying" ? retryTeardown(t.id) : dismissTeardown(t.id));
    } catch (e) {
      setErr((what === "trying" ? "Couldn’t try again: " : "Couldn’t dismiss it: ") + errMsg(e));
      setState("");
      return;
    }
    // Trying again answers at once and works behind the answer: the row
    // leaves when it is done, or comes back able to be tried once more.
    if (what === "trying") setTimeout(() => setState(""), 5000);
  };
  return (
    <div className="tidy-row tidy-failed-row" data-teardown={t.id}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-top">
          <span className="tidy-title">{teardownHead(t, displayName(t.title))}</span>
        </div>
        <div className="tidy-reason">{teardownLeft(t)}</div>
        {err && (
          <div className="tidy-reason tidy-failed-err" role="alert">
            {err}
          </div>
        )}
      </div>
      <div className="tidy-acts">
        <button
          type="button"
          className={btnClass("secondary", "sm")}
          disabled={!!state}
          title="Stop listing it. Nothing more is removed"
          onClick={() => void act("dismissing")}
        >
          Dismiss
        </button>
        <button
          type="button"
          className={btnClass("primary", "sm") + " tidy-retry"}
          disabled={!!state}
          title="Finish cleaning up after this session"
          onClick={() => void act("trying")}
        >
          {state === "trying" ? "Trying…" : "Try again"}
        </button>
      </div>
    </div>
  );
}

function TidyRow({
  it,
  ticked,
  picked = false,
  onTick,
  onOpen,
}: {
  it: Leftover;
  ticked: boolean;
  /** The session picked on the rail: marked. */
  picked?: boolean;
  onTick(): void;
  onOpen(): void;
}) {
  const can = tickable(it);
  return (
    <div
      className={"tidy-row tidy-" + it.action + (ticked ? " is-ticked" : "") + (picked ? " is-picked" : "")}
      data-leftover={it.title}
      aria-current={picked ? "true" : undefined}
    >
      {/* A row that is never closed from here has no box to tick at all —
          an empty cell keeps the rows' text in one column. */}
      {can ? (
        <input
          type="checkbox"
          className="tidy-tick tidy-check"
          checked={ticked}
          title={ACTION_LABEL[it.action]}
          aria-label={"Close " + displayName(it.title)}
          onChange={onTick}
        />
      ) : (
        <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      )}
      <div className="tidy-main">
        <div className="tidy-top">
          <span className="tidy-title">{displayName(it.title)}</span>
          <span className={stateChipClass("quiet") + " tidy-chip tidy-chip-" + it.kind}>{KIND_LABEL[it.kind]}</span>
          {!can && (
            <span className={stateChipClass("attention") + " tidy-look"} title="Never closed from here — open it">
              {ACTION_LABEL[it.action]}
            </span>
          )}
          <span className="tidy-age muted" title={it.asleep ? "Asleep" : "Idle"}>
            quiet {ageText(it.age_s)}
          </span>
        </div>
        <div className="tidy-reason">{it.reason}</div>
        {(it.branch || it.report) && (
          <div className="tidy-meta muted">
            {it.branch && <code className="tidy-branch">{it.branch}</code>}
            {it.report && (
              <span className="tidy-report">
                {" "}
                · reported {it.report.status}
                {it.report.summary ? ": " + it.report.summary : ""}
              </span>
            )}
          </div>
        )}
        {it.kind === "job" && it.jobs.length > 0 && (
          <ul className="tidy-jobs">
            {it.jobs.map((j) => (
              <li key={j.id || j.command} className="muted">
                <code>{(j.command.split("\n")[0] || "").slice(0, 100)}</code>
                {j.state ? ` · ${j.state}` : ""}
                {j.age_s != null ? ` · started ${ageText(j.age_s)} ago` : ""}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="tidy-acts">
        {can && <span className={"tidy-action tidy-action-" + it.action}>{ACTION_LABEL[it.action]}</span>}
        <button type="button" className={btnClass("secondary", "sm") + " tidy-open"} onClick={onOpen} title={"Open " + displayName(it.title)}>
          Open
        </button>
      </div>
    </div>
  );
}
