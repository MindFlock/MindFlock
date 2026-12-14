/** A row of To-do's "Blocking an agent" group, and its detail.
 *
 * The row is the one the bell's Needs-you section drew (it moved here when
 * the bell became a feed — docs/vision/todo.md): an approval or escalation
 * is its waiting row with its own buttons (outbox/WaitingRow — a route at a
 * Wait for me stop gets Done / Skip, a halted one Retry / Skip, a halt point
 * Carry on), a question carries the answer strip, a plan waiting for Go its
 * "review & Go" line, a Verify waiting on a person its Confirm row. The
 * primary action runs right in the row; a press on the row itself selects
 * it, and the dialog's right side shows `BlockingDetail`. */

import { useMemo } from "react";
import { useInstances } from "../../state/queries";
import { displayName, useUi } from "../../state/store";
import { openSession } from "../../lib/quietSession";
import { windowName } from "../../lib/windowName";
import { childrenByParent, inFamily, workerOf } from "../../lib/agentMessages";
import { openThread } from "../../lib/flockActions";
import { openAsk } from "../../lib/ask";
import { btnClass } from "../ui/Button";
// The bell's Needs-you parts, in the order the bell imported them (the bell
// imports this file where it imported them: the bundle's CSS order follows
// the import graph).
import { AnswerStrip } from "../AnswerStrip";
import { useRuns } from "../../state/runs";
import { REASON_LABEL, verifyOf } from "../../lib/sessionState";
import { VerifyConfirm } from "../behaviors/VerifyConfirm";
import { WaitingRow } from "../outbox/WaitingRow";
import type { NeedsYouKind, NeedsYouRow } from "../../lib/needsYou";
import { openBehaviors } from "../../lib/behaviorsFocus";
import { isFailing } from "../dialogs/verify";

/** "Verify needs you" — Verify's words for a person's turn (the bell's feed
 * rows say it too). */
export const VERIFY_NEEDS_YOU = "Verify needs you";

/** What each Blocking kind is, said in the detail's head. */
export const BLOCKING_KIND_LABEL: Partial<Record<NeedsYouKind, string>> = {
  asking: "Asking you",
  approval: "Waiting for your approval",
  wait_for_me: "Waiting for you",
  halted: "Halted — retry or skip",
  plan: "Plan ready — review & Go",
};

/** A row's line of words: its reason (the waiting row's, the session's). */
export function blockingReason(r: NeedsYouRow): string {
  if (r.plan) return "Plan ready — review & Go";
  if (r.waiting) return r.waiting.reason || r.waiting.text || "";
  if (r.behaviors) return isFailing(r.behaviors) ? REASON_LABEL.verify_failed : VERIFY_NEEDS_YOU;
  return r.attn?.reason || "";
}

/** A row's name: its session's shown name, else its route / plan / group. */
export function blockingName(r: NeedsYouRow): string {
  if (r.title) return windowName(r.title);
  if (r.flight) return r.flight.subject?.title || r.flight.plan_name || "Route";
  if (r.behaviors) return r.behaviors.title || r.behaviors.id;
  return r.waiting?.run?.name || r.waiting?.text || "Waiting";
}

/** A MindFlock MCP family's worker (or orchestrator): its question names
 * whose worker it is, and the answer strip can redirect it to the lead's
 * Thread. */
function useFamilyOf(): (title: string) => { parent: string } | null {
  const { data: instances = [] } = useInstances();
  return useMemo(() => {
    const families = childrenByParent(instances);
    const byTitle = new Map(instances.map((i) => [i.title, i]));
    return (title: string) => {
      const inst = byTitle.get(title);
      if (!inst || inst.device) return null;
      const parent = inst.parent && families.get(inst.parent)?.includes(inst) ? inst.parent : "";
      return inFamily(inst, !!parent, families.get(title)?.length ?? 0) ? { parent } : null;
    };
  }, [instances]);
}

/** Enter / Space on a row that is a click target (role="button") clicks it —
 * only when the row itself has focus, never a button inside it. */
function rowKey(e: React.KeyboardEvent<HTMLElement>) {
  if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
  e.preventDefault();
  e.currentTarget.click();
}

export interface BlockingRowProps {
  it: NeedsYouRow;
  /** A press on the row (not one of its buttons). */
  onSelect(): void;
  /** Close whatever holds the row before navigating away. */
  leave(): void;
  selected?: boolean;
  flashing?: boolean;
}

export function BlockingRow({ it, onSelect, leave, selected, flashing }: BlockingRowProps) {
  const { data: instances = [] } = useInstances();
  const { data: runs } = useRuns();
  const familyOf = useFamilyOf();
  const byTitle = useMemo(() => new Map(instances.map((i) => [i.title, i])), [instances]);
  // Rows are named by windowName, which reads renames from the store.
  useUi((s) => s.aliases);
  const sel = (selected ? " is-selected" : "") + (flashing ? " flash" : "");
  const jump = (title: string) => {
    if (!byTitle.has(title)) return;
    leave();
    // A quiet session (an agent check) is opened as an ordinary one first.
    openSession(title);
  };
  // A press anywhere on the row selects it; its own buttons still act (the
  // press bubbles here after they ran).
  const pick = { onClick: onSelect, "data-needs": it.key, "aria-current": selected ? ("true" as const) : undefined };

  if (it.waiting) {
    // An approval, an escalation or a route waiting on you: the waiting row
    // itself, with its preview and buttons — the action lives on those.
    const w = it.waiting;
    const runId = w.run?.id || "";
    return (
      <div
        className={"attn-wait todo-row" + sel}
        data-attn={it.title || undefined}
        data-run={runId || undefined}
        data-kind={it.kind}
        {...pick}
      >
        <WaitingRow
          w={w}
          row={it.title ? byTitle.get(it.title) : undefined}
          shown={windowName}
          group={runId ? w.run?.name || runs?.find((r) => r.id === runId)?.name || "" : ""}
          runInfo={runId ? runs?.find((r) => r.id === runId) : undefined}
        />
      </div>
    );
  }
  if (it.behaviors) {
    const plan = it.behaviors;
    return (
      <div className={"attn-item p2 todo-row" + sel} role="button" tabIndex={0} onKeyDown={rowKey} data-kind={it.kind} {...pick}>
        <span className="attn-dot" />
        <span className="attn-title">{plan.title || plan.id}</span>
        <span className="attn-reason">{blockingReason(it)}</span>
      </div>
    );
  }
  if (it.plan) {
    // A plan waiting for Go: its button goes straight to the Map's Plan section.
    return (
      <div className={"attn-item p1 todo-row" + sel} role="button" tabIndex={0} onKeyDown={rowKey} data-attn={it.title} data-kind={it.kind} {...pick}>
        <span className="attn-dot" />
        <span className="attn-title">{windowName(it.title)}</span>
        <span className="attn-reason">Plan ready</span>
        <button
          type="button"
          // The row's one action: primary (a row that needs you leads with it).
          className={btnClass("primary", "sm") + " todo-row-act"}
          onClick={(e) => {
            e.stopPropagation();
            leave();
            useUi.getState().openMap(it.title, { section: "plan" });
          }}
        >
          Review &amp; Go
        </button>
        <div className="attn-snippet">
          {it.plan} planned file{it.plan === 1 ? "" : "s"}
        </div>
      </div>
    );
  }
  const a = it.attn!;
  // A prompt (p0) is answerable: the answer strip stands in for the snippet
  // with the dialog's own question. Only a family's can redirect to a Thread.
  const fam = a.p === 0 ? familyOf(it.title) : null;
  // A verify waiting on a person: its steps and Confirm verified / Not
  // verified… right on the row (VerifyConfirm); its name opens the steps.
  const v = verifyOf(byTitle.get(it.title) || {});
  const toSteps = (title: string) => {
    leave();
    openBehaviors({ planId: v?.plan || title, title });
  };
  if (v?.state === "needs_you")
    return (
      <div className={"attn-item p" + a.p + " todo-row" + sel} data-attn={it.title} data-kind={it.kind} {...pick}>
        <span className="attn-dot" />
        <button type="button" className="attn-title linklike" title="See its Verify steps" onClick={() => toSteps(it.title)}>
          {windowName(it.title)}
        </button>
        <span className="attn-reason">{VERIFY_NEEDS_YOU}</span>
        <div className="attn-verify">
          <VerifyConfirm verify={v} />
        </div>
      </div>
    );
  return (
    <div
      className={"attn-item p" + a.p + " todo-row" + sel}
      data-attn={it.title}
      data-kind={it.kind}
      // A keyboard stop — except a question's row, which holds the answer
      // strip's own buttons (its ↗ opens the session).
      role={a.p === 0 ? undefined : "button"}
      tabIndex={a.p === 0 ? undefined : 0}
      onKeyDown={a.p === 0 ? undefined : rowKey}
      {...pick}
    >
      <span className="attn-dot" />
      <span className="attn-title">{windowName(it.title)}</span>
      <span className="attn-reason">{a.reason}</span>
      {fam?.parent && <span className="attn-lineage">{workerOf(fam.parent, displayName)}</span>}
      {a.p === 0 ? (
        <AnswerStrip
          title={it.title}
          // A question asked in plain words: the question and Reply (the ask
          // pop-up) — no buttons to press.
          activity={a.question !== undefined ? "idle" : "clarify"}
          question={a.question}
          variant="bell"
          onOpen={() => jump(it.title)}
          onReply={() => {
            leave();
            openAsk(it.title);
          }}
          onRedirect={
            fam
              ? () => {
                  leave();
                  openThread(fam.parent || it.title, it.title);
                }
              : undefined
          }
        />
      ) : (
        !!a.snippet && (
          <div className="attn-snippet">“{typeof a.snippet === "string" ? a.snippet : JSON.stringify(a.snippet)}”</div>
        )
      )}
    </div>
  );
}
