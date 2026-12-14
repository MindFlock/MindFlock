/** Decisions — carrying a card's action out (lib/decisions holds the map).
 * Every op goes through the helper its own surface already uses: the
 * AnswerStrip's fresh-read answer, the ask pop-up's dialog-safe /send and
 * select sequences, the bell's Waiting-row buttons, the route stops' Done /
 * Skip / Retry / Carry on, To-do's check-card verdicts. Nothing here talks
 * to the server a new way. Resolves true when the decision went through. */

import type { Dialog, OutboxWaiting } from "../api/types";
import type { DecisionCard, DecisionOp } from "./decisions";
import { answerFresh, fetchDialog } from "./flockActions";
import { dismissQuestion, sendAnswer } from "./ask";
import { answerSelect, runSelect, selectPosts, type SelectPost } from "./askSelect";
import { controlFlight, stepDone, stepRetry, stepSkip } from "./flightsApi";
import { cancelRun } from "./runsApi";
import { makePrSession } from "./sessionActions";
import { errorPop } from "./errorPop";
import { errMsg } from "./format";
import { toast } from "./toast";
import { windowName } from "./windowName";
import { queryClient, refreshInstances } from "../state/queries";
import { refreshRuns } from "../state/runs";
import { approveShip, doWaitAction, skipPausedStop } from "../components/outbox/WaitingRow";
import { postVerdict } from "../components/todo/review/data";
import type { Flight } from "./flights";
import type { OutboxResponse } from "../api/types";

export interface RunContext {
  /** The prompt the card showed and when it was read (permission / choice). */
  dialog?: Dialog | null;
  loadedAt?: number;
  /** The words typed into the Steer box. */
  text?: string;
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** The waiting row behind a team / ship card, from the bell's cache. */
function waitingRow(card: DecisionCard): OutboxWaiting | null {
  const outbox = queryClient.getQueryData<OutboxResponse | null>(["outbox"]);
  const rows = outbox?.groups?.waiting || [];
  return rows.find((w) => w.title === card.title && (!card.run || w.run?.id === card.run.id)) || null;
}

async function viaSelect(title: string, d: Dialog, posts: SelectPost[]): Promise<boolean> {
  const out = await runSelect(d, posts, {
    answer: (keys, id, text) => answerSelect(title, keys, id, text),
    send: (text) => sendAnswer(title, text),
    fetch: () => fetchDialog(title),
    sleep,
  });
  if (out.kind === "done" || out.kind === "already") return true;
  if (out.kind === "changed") toast("The prompt changed — here's the new one");
  else errorPop("Couldn't answer " + windowName(title), errMsg(out.error));
  return false;
}

/** Run `op` for `card`. */
export async function runDecision(card: DecisionCard, op: DecisionOp, ctx: RunContext = {}): Promise<boolean> {
  const title = card.title;
  const name = windowName(title);
  const text = (ctx.text || "").trim();
  try {
    switch (op.op) {
      case "answer": {
        const d = ctx.dialog;
        if (!d) return false;
        const out = await answerFresh(title, op.key, d, ctx.loadedAt || 0);
        if (out.kind === "answered" || out.kind === "already") return true;
        if (out.kind === "changed") toast("The prompt changed — here's the new one");
        else errorPop("Couldn't answer " + name, errMsg(out.error));
        return false;
      }
      case "answer_then_send": {
        const d = ctx.dialog;
        if (!d || !text) return false;
        const opt = d.options.find((o) => o.key === op.key);
        if (!opt) return false;
        // "No…", a beat for the CLI to take it, then the words — the ask
        // pop-up's "Chat about this" sequence, with its in_dialog retries.
        return viaSelect(title, d, [{ to: "answer", keys: opt.keys?.length ? opt.keys : [opt.key] }, { to: "settle" }, { to: "send", text }]);
      }
      case "select": {
        const d = ctx.dialog;
        if (!d) return false;
        if (op.act === "cancel") return viaSelect(title, d, selectPosts(d, { type: "cancel" }));
        if (!text || !op.key) return false;
        return viaSelect(title, d, selectPosts(d, { type: op.act, key: op.key, text }));
      }
      case "send": {
        if (!text) return false;
        const r = await sendAnswer(title, text);
        toast((r?.queued ? "Queued for " : "Sent to ") + name);
        return true;
      }
      case "dismiss_question":
        await dismissQuestion(title);
        return true;
      case "ship_now":
        await approveShip(title);
        void refreshRuns();
        return true;
      case "wait": {
        const w = waitingRow(card);
        if (!w || !card.run) return false;
        return await doWaitAction(op.key, w, card.run.id, card.run.task);
      }
      case "cancel_run":
        return card.run ? await cancelRun(card.run.id, card.run.name) : false;
      case "flight": {
        const f = card.flight;
        if (!f) return false;
        if (op.verb === "done") return await stepDone(f.id, f.step_id);
        if (op.verb === "skip") return await stepSkip(f.id, f.step_id);
        if (op.verb === "retry") return await stepRetry(f.id, f.step_id);
        if (op.verb === "resume") return await controlFlight(f.id, "resume");
        const full = (queryClient.getQueryData<Flight[] | null>(["flights"]) || []).find((x) => x.id === f.id);
        return !!(await skipPausedStop({ id: f.id, step: { id: f.step_id } }, full));
      }
      case "verdict":
        if (!card.review) return false;
        await postVerdict(card.review, op.verdict, op.verdict === "send_back" && text ? text : undefined);
        return true;
      case "make_pr":
        makePrSession(title);
        return true;
    }
  } catch (err) {
    errorPop("Couldn't do it — " + (name || "MindFlock"), errMsg(err));
    return false;
  } finally {
    void refreshInstances();
  }
  return false;
}
