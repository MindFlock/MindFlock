/** The To-do window's "Couldn't do" view (lib/couldntDo): every task an agent
 * did not finish, with what went wrong and why. Left, a one-line count by
 * reason over the rows ("5 unclear · 3 no way to check · 1 model can't
 * yet") — most turn out fixable, which is the point of the list — then the
 * rows: the task, the reason as a chip, the model, the tries and, when the
 * agent now offers a model the item was not tried with, a note naming it.
 * Right, the picked item: sort it, edit what went wrong, Try again (New,
 * prefilled), Mark done, Remove from the list. */

import { useEffect, useMemo, useState } from "react";
import { displayName } from "../../state/store";
import { errMsg, relTime } from "../../lib/format";
import { toast } from "../../lib/toast";
import {
  REASONS,
  REASON_LABEL,
  dropItem,
  fixableNote,
  markDone,
  newestNewer,
  patchItem,
  reasonSummary,
  triesLabel,
  tryAgain,
  useCouldntDo,
  type CouldntDoItem,
} from "../../lib/couldntDo";
import type { StateTone } from "../../lib/stateWords";
import { btnClass } from "../ui/Button";
import { stateChipClass } from "../ui/StateChip";
import "./CouldntDoView.css";

/** A reason's chip tone (the system's chips): unclear asks you, a model limit
 * is a hard stop, the rest quiet. */
const REASON_TONE: Record<string, StateTone> = { unclear: "attention", model_limit: "failed", no_check: "quiet", "": "quiet" };

/** The model a row names: what it ran on, else its agent's own default. */
export function modelLabel(it: Pick<CouldntDoItem, "model" | "program">): string {
  if (it.model) return it.model;
  return it.program ? `${it.program} · default model` : "";
}

export function CouldntDoView({ onLeave, target = "", nonce = 0 }: { onLeave(): void; target?: string; nonce?: number }) {
  const q = useCouldntDo();
  const items = useMemo(() => q.data?.items ?? [], [q.data]);
  const [pick, setPick] = useState<string | null>(null);
  // A session picked on the rail (Decisions, lib/decisionsPick): its open
  // item is the one shown, and its row scrolled into view.
  const targetId = target ? items.find((i) => i.session === target && i.state === "open")?.id || "" : "";
  useEffect(() => {
    if (!targetId) return;
    setPick(targetId);
    requestAnimationFrame(() => document.querySelector<HTMLElement>(".cd-row.selected")?.scrollIntoView({ block: "nearest" }));
  }, [targetId, nonce]);
  const shown = items.find((i) => i.id === pick) ?? items[0] ?? null;
  useEffect(() => {
    if (pick && !items.some((i) => i.id === pick)) setPick(null);
  }, [items, pick]);

  const summary = reasonSummary(q.data?.counts);
  const fixable = fixableNote(q.data?.counts);

  // Nothing here: ONE line, one column (no "0" head, no "pick something"
  // beside an empty list).
  if (q.data && !q.error && !items.length)
    return (
      <div className="todo-body cd-body is-empty" id="couldnt-do-view">
        <p className="todo-empty-line muted" id="couldnt-do-empty">
          Nothing here. Tasks an agent couldn’t finish land here — from a session’s menu (Couldn’t do this…) or a worker’s failed report.
        </p>
      </div>
    );

  return (
    <div className="todo-body cd-body" id="couldnt-do-view">
      <div className="todo-list" aria-label="Couldn’t do">
        <section className="todo-group cd-group">
          <h3 className="todo-group-head mf-section-label">
            Couldn’t do
            <span className="todo-count">{items.length}</span>
          </h3>
          {summary && (
            <p className="cd-summary" id="couldnt-do-summary">
              {summary}
            </p>
          )}
          {fixable && <p className="cd-fixable muted">{fixable}</p>}
          {q.isLoading ? (
            <p className="cd-empty muted">Loading…</p>
          ) : q.error ? (
            <p className="cd-empty muted">Couldn’t load the list: {errMsg(q.error)}</p>
          ) : !items.length ? (
            <p className="cd-empty muted" id="couldnt-do-empty">
              Nothing here. When an agent can’t finish a task, put it here from the session’s menu (Couldn’t do this…),
              or let it land here by itself when a worker reports it failed.
            </p>
          ) : (
            <ul className="cd-rows">
              {items.map((it) => (
                <li key={it.id}>
                  <CouldntDoRow it={it} selected={shown?.id === it.id} onSelect={() => setPick(it.id)} />
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
      <div className="todo-detail-pane" aria-live="polite">
        {shown ? (
          <CouldntDoDetail key={shown.id} it={shown} onLeave={onLeave} />
        ) : (
          <div className="todo-detail-empty muted">Pick something on the left to see it here.</div>
        )}
      </div>
    </div>
  );
}

function ReasonChip({ reason }: { reason: CouldntDoItem["reason"] }) {
  return <span className={stateChipClass(REASON_TONE[reason || ""] || "quiet") + " cd-chip cd-chip-" + (reason || "unsorted")}>{REASON_LABEL[reason]}</span>;
}

function CouldntDoRow({ it, selected, onSelect }: { it: CouldntDoItem; selected: boolean; onSelect(): void }) {
  const newer = newestNewer(it);
  const model = modelLabel(it);
  const tries = triesLabel(it.tries);
  return (
    <button type="button" className={"cd-row" + (selected ? " selected" : "")} aria-pressed={selected} onClick={onSelect}>
      <span className="cd-row-top">
        <span className="cd-row-task">{firstLine(it.task)}</span>
        <ReasonChip reason={it.reason} />
      </span>
      <span className="cd-row-meta">
        {model && <span>{model}</span>}
        {tries ? <span>{tries}</span> : <span>not tried again yet</span>}
        <span>{relTime(it.created)}</span>
      </span>
      {newer && <span className="cd-newer">A newer model is available: {newer}</span>}
    </button>
  );
}

function CouldntDoDetail({ it, onLeave }: { it: CouldntDoItem; onLeave(): void }) {
  const [wrong, setWrong] = useState(it.what_went_wrong);
  const [busy, setBusy] = useState(false);
  const newer = newestNewer(it);
  const last = it.tries[it.tries.length - 1];
  const act = async (what: string, fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
    } catch (err) {
      toast(`${what}: ${errMsg(err)}`, { duration: 6000 });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="todo-detail cd-detail" id="couldnt-do-detail">
      <div className="todo-detail-kind">
        Couldn’t do · {it.source === "report" ? "a worker reported it failed" : "added by you"}
        {it.session ? ` · ${displayName(it.session)}` : ""}
      </div>
      <h3 className="todo-detail-title cd-task">{it.task}</h3>
      <div className="cd-reason-pick" role="radiogroup" aria-label="Why it wasn’t done">
        {REASONS.map((r) => (
          <button
            key={r}
            type="button"
            role="radio"
            aria-checked={it.reason === r}
            className={btnClass("secondary", "sm") + " cd-pick cd-pick-" + r + (it.reason === r ? " on" : "")}
            disabled={busy}
            onClick={() => void act("Couldn’t sort it", () => patchItem(it.id, { reason: it.reason === r ? "" : r }))}
          >
            {REASON_LABEL[r]}
          </button>
        ))}
      </div>
      <label className="todo-detail-label cd-wrong-label">
        What went wrong
        <textarea
          className="cd-wrong"
          rows={6}
          value={wrong}
          onChange={(e) => setWrong(e.target.value)}
          onBlur={() => {
            if (wrong.trim() !== it.what_went_wrong.trim())
              void act("Couldn’t save it", () => patchItem(it.id, { what_went_wrong: wrong }));
          }}
        />
      </label>
      <div className="cd-facts muted">
        {modelLabel(it) && <span>Ran on {modelLabel(it)}</span>}
        {it.repo && <span title={it.repo}>in {it.repo.split(/[\\/]/).filter(Boolean).pop()}</span>}
        <span>added {relTime(it.created)}</span>
      </div>
      {newer && <p className="cd-newer">A newer model is available: {newer}. Try again starts on it.</p>}
      {it.tries.length > 0 && (
        <div className="cd-tries">
          <div className="todo-detail-label">Tries</div>
          <ul>
            {it.tries
              .slice()
              .reverse()
              .map((t, i) => (
                <li key={i}>
                  {displayName(t.session)} · {t.model || "default model"} · {outcomeWord(t.outcome)} · {relTime(t.ts)}
                </li>
              ))}
          </ul>
        </div>
      )}
      {last?.outcome === "done" && (
        <p className="cd-last-done">The last try reported done. If its work holds up, mark this done.</p>
      )}
      <div className="todo-detail-acts">
        <button
          type="button"
          className={btnClass("primary")}
          disabled={busy}
          title="Opens New with the task, what went wrong last time, and a request to say first how the result will be checked"
          onClick={() => {
            onLeave();
            tryAgain(it);
          }}
        >
          Try again…
        </button>
        <button type="button" className={btnClass("secondary")} disabled={busy} onClick={() => void act("Couldn’t mark it done", () => markDone(it.id))}>
          Mark done
        </button>
        <button
          type="button"
          className={btnClass("danger")}
          disabled={busy}
          title="Takes it off the list"
          onClick={() => void act("Couldn’t remove it", () => dropItem(it.id))}
        >
          Remove from the list
        </button>
      </div>
    </div>
  );
}

function firstLine(s: string): string {
  const line = s.split("\n").find((l) => l.trim()) || s;
  return line.length > 140 ? line.slice(0, 139) + "…" : line;
}

function outcomeWord(o: string): string {
  if (o === "done") return "reported done";
  if (o === "failed") return "failed";
  if (o === "blocked") return "blocked";
  return "started";
}
