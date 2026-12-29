/** Decisions — carrying a card's action out (lib/decisions holds the map).
 * Every op goes through the helper its own surface already uses: the
 * AnswerStrip's fresh-read answer, the ask pop-up's dialog-safe /send and
 * select sequences, the bell's Waiting-row buttons, the route stops' Done /
 * Carry on / Skip and a failed stop's fix (op/fix: the agent fixes it, then
 * the stop runs again by itself) / Run it again, To-do's check-card
 * verdicts. Nothing here talks
 * to the server a new way. Resolves true when the decision went through. */

import type { Dialog, Instance, OutboxWaiting } from "../api/types";
import { freshPrompt, type DecisionCard, type DecisionOp } from "./decisions";
import { api, instApi, ApiError } from "../api/client";
import { devicePath } from "./devices";
import { isMemoryCancel, sleptLine, withMemoryConfirm } from "./memoryConfirm";
import { answerFresh, fetchDialog, whatChanged } from "./flockActions";
import { dismissQuestion, sendAnswer } from "./ask";
import { answerSelect, runSelect, selectPosts, type SelectPost } from "./askSelect";
import { controlFlight, flightPath, refreshFlightsOnly, stepDone, stepPath } from "./flightsApi";
import { cancelRun } from "./runsApi";
import { makePrSession } from "./sessionActions";
import { confirmVerified, dismissVerify, fixInSession } from "./verifyActions";
import { openBehaviors } from "./behaviorsFocus";
import { errorPop } from "./errorPop";
import { errMsg } from "./format";
import { answerToastId } from "./answerToast";
import { toast } from "./toast";
import { windowName } from "./windowName";
import { queryClient, refreshInstances } from "../state/queries";
import { forceActivity } from "./sessionState";
import { sweepToast, type SweepResult } from "../components/sidebar/OfflineBar";
import { refreshRuns } from "../state/runs";
import { approveShip, doWaitAction, skipPausedStop } from "../components/outbox/WaitingRow";
import { shipMessage } from "../components/decisions/kinds/extra";
import { runExtraOp } from "../components/decisions/kinds/extraRun";
import { postVerdict } from "../components/todo/review/data";
import { ONE_LIST_KEY } from "./oneList";
import type { Flight } from "./flights";
import type { OutboxResponse } from "../api/types";
import { remoteRouteAct } from "./routeRemote";

export interface RunContext {
  /** The prompt the card showed and when it was read (permission / choice). */
  dialog?: Dialog | null;
  loadedAt?: number;
  /** The words typed into the note form (a No's why, "Tell it
   * something…"). */
  text?: string;
  /** Bring the session back first (the action's `revive`). */
  revive?: boolean;
  /** Heard when the session turned out to be gone (a 404 that says so): the
   * deck turns the card into a "start fresh / dismiss" card. */
  onGone?(title: string): void;
  /** Heard when a session is being brought back with words waiting for it. */
  onReviving?(r: { title: string; was: string; how: string; queued: boolean }): void;
  /** Heard INSTEAD of the error pop when the decision did not go through:
   * one plain line saying why. The deck sends at the click and takes the
   * card away at once, so a refusal has to bring the card back with its
   * reason on it, not pop over whatever the person is reading by then.
   * `changed`: the prompt itself changed under the press, so the session's
   * card as it is now is the one that says why (any other refusal stays on
   * its own card). */
  onFail?(why: string, changed?: boolean): void;
  /** Heard when it went through: what the server really did, and — only
   * where the server can take it back — the way to undo it. */
  onDone?(d: { line?: string; undo?: () => Promise<void> }): void;
}

/** Why a pinned answer typed nothing (409 dialog_changed), in one line. */
export const PROMPT_CHANGED = "The prompt changed before your answer arrived, so nothing was pressed. This is the one on screen now.";
/** After the line that says what changed (lib/flockActions whatChanged). */
export const ANSWER_AGAIN = "Its card shows the prompt as it is now: answer again if you still mean it.";
/** The same, when no prompt is up any more. */
export const PROMPT_GONE = "That prompt is no longer on screen (it was answered somewhere else, or the agent moved on), so nothing was pressed.";

/** A sequence (No, then your words; a typed answer) that another prompt cut
 * short: the first key went in, the rest was held back. */
export const PROMPT_INTERRUPTED = "Only the first key went in: another prompt came up before the rest, so your words were not typed into it. Open the session to see where it stands.";

/** Say a failure: on the card when the caller put it back (`onFail`), else
 * the error pop every other surface uses. */
function fail(ctx: RunContext, title: string, why: string, changed = false): false {
  if (ctx.onFail) ctx.onFail(why, changed);
  else errorPop(title, why);
  return false;
}

/** A refusal because the prompt moved on between the card and the press
 * (the server's 409 `code: "changed"` / `dialog_changed`). */
function promptChanged(err: unknown): boolean {
  const body = (err as ApiError | null)?.body as { code?: unknown; dialog_changed?: unknown } | null | undefined;
  return (err as ApiError | null)?.status === 409 && !!body && (body.code === "changed" || !!body.dialog_changed);
}

/** The server's answer to POST /revive-send. */
export interface ReviveSendAnswer {
  title: string;
  how: "up" | "resumed" | "woke" | "restarted" | "reopened";
  queued: boolean;
}

const HOW_ING: Record<string, string> = { resumed: "Resuming", woke: "Waking", restarted: "Restarting", reopened: "Reopening" };

/** "Restarting api…, your note goes in when it's ready" — what a revive
 * with words says (the toast, and the deck's line while it comes back). */
export function revivingLine(name: string, how: string, queued: boolean): string {
  const ing = HOW_ING[how];
  if (!ing) return queued ? "Queued for " + name + " — it goes in when it's ready" : name + " is up";
  return ing + " " + name + "…" + (queued ? ", your note goes in when it's ready" : "");
}

/** A failure that says the session is not there at all. */
export function isGoneError(err: unknown): boolean {
  const e = err as Partial<ApiError> | null;
  if (!e || typeof e !== "object" || (e.status !== 404 && e.status !== 409 && e.status !== 410)) return false;
  const b = (e.body || {}) as { code?: string; error?: string };
  if (b.code === "gone" || (e.status === 404 && b.code === "closed")) return true;
  return e.status === 404 && /instance not found/i.test(String(b.error || e.message || ""));
}

/** Bring `card`'s session back and leave `text` on its queue (POST
 * /revive-send — the drain types it once the agent is idle). */
async function reviveSend(card: DecisionCard, text: string, ctx: RunContext, noteFollows = false): Promise<boolean> {
  const name = windowName(card.title);
  let r: ReviveSendAnswer;
  try {
    r = await withMemoryConfirm(
      name,
      (anyway) => instApi<ReviveSendAnswer>(card.title, "/revive-send", { json: anyway ? { text, start_anyway: true } : { text } }),
      (a) => toast(sleptLine(a))
    );
  } catch (e) {
    if (isMemoryCancel(e)) return false;
    if (isGoneError(e)) {
      ctx.onGone?.(card.title);
      toast(name + " is gone — start a new session with this, or dismiss it");
      return false;
    }
    // A device that predates /revive-send answers a bare 404: say where.
    if (card.device && (e as ApiError)?.status === 404) {
      toast("Couldn't reach it from here — open it on " + card.device);
      return false;
    }
    throw e;
  }
  const title = r?.title || card.title;
  const queued = !!r?.queued || noteFollows;
  toast(revivingLine(windowName(title), r?.how || "up", queued));
  if (r?.how !== "up" || queued) ctx.onReviving?.({ title, was: card.title, how: r?.how || "up", queued });
  return true;
}

/** Start a new session in the gone one's place (POST /api/instances, the
 * create every New session uses), seeded with the card's context. */
async function startFresh(card: DecisionCard, text: string): Promise<boolean> {
  const w = card.where;
  const prompt = freshPrompt(card, text);
  const body: Record<string, unknown> = w?.repoPath
    ? { title: "", repo_path: w.repoPath, prompt }
    : { title: "", repo_path: "", general: true, prompt };
  if (w?.provider) body.program = w.provider;
  let inst: Instance;
  try {
    inst = await withMemoryConfirm(
      "a new session",
      (anyway) => api<Instance>(devicePath(card.device, "/api/instances"), { json: anyway ? { ...body, start_anyway: true } : body }),
      (a) => toast(sleptLine(a))
    );
  } catch (e) {
    if (isMemoryCancel(e)) return false;
    throw e;
  }
  toast("Started " + windowName(inst?.title || "a new session") + (w?.repo ? " in " + w.repo : " as a General session") + " — it has the card's context" + (text.trim() ? " and your note" : ""));
  return true;
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** What a failed stop's three ops say once the server took them (SPEC
 * §6.2): the stop's name, and what happens next. */
export function stopOpLine(verb: "fix" | "retry" | "skip", stepTitle = ""): string {
  const stop = stepTitle ? "“" + stepTitle + "”" : "The stop";
  if (verb === "fix") return "The agent is fixing it. " + stop + " runs again by itself after";
  if (verb === "retry") return "Running " + (stepTitle ? stop : "the stop") + " again, as it is";
  return "Skipped " + (stepTitle ? stop : "the stop") + ". The route goes on";
}

/** A failed stop's op from its card: Please fix it (op/fix — the agent
 * fixes it, then the stop runs again by itself, no second visit), Run it
 * again, Skip this stop. The endpoints the route's own buttons use; a
 * refusal comes back onto the card (`onFail`), not as a pop-up over
 * whatever the person reads by then. */
async function stopOp(ctx: RunContext, f: NonNullable<DecisionCard["flight"]>, verb: "fix" | "retry" | "skip"): Promise<boolean> {
  const path = verb === "fix" ? flightPath(f.id, "/steps/" + encodeURIComponent(f.step_id) + "/op/fix") : stepPath(f.id, f.step_id, verb);
  try {
    await api(path, { json: {} });
  } catch (e) {
    return fail(ctx, (verb === "fix" ? "Couldn't hand it to the agent" : verb === "retry" ? "Couldn't run it again" : "Couldn't skip it") + (f.stepTitle ? " — " + f.stepTitle : ""), errMsg(e));
  } finally {
    void refreshFlightsOnly();
  }
  const line = stopOpLine(verb, f.stepTitle);
  if (ctx.onDone) ctx.onDone({ line });
  else toast(line);
  return true;
}

/** The waiting row behind a team / ship card, from the bell's cache. */
function waitingRow(card: DecisionCard): OutboxWaiting | null {
  const outbox = queryClient.getQueryData<OutboxResponse | null>(["outbox"]);
  const rows = outbox?.groups?.waiting || [];
  // A MindFlock helper's row (backend core/self_watch) is about no session:
  // its card carries the row's own key ("wait:helper::<id>@<since>").
  const helper = card.key.match(/^wait:(helper::[^@]+)@/);
  if (helper) return rows.find((w) => w.key === helper[1]) || null;
  if (card.kind === "unattended") return rows.find((w) => w.kind === "unattended" && card.key.startsWith("unattended:" + (w.unattended?.key || w.key || w.title) + "@")) || null;
  return rows.find((w) => w.title === card.title && (!card.run || w.run?.id === card.run.id)) || null;
}

async function viaSelect(title: string, d: Dialog, posts: SelectPost[], ctx: RunContext = {}): Promise<boolean> {
  const out = await runSelect(d, posts, {
    answer: (keys, id, text, seq) => answerSelect(title, keys, id, text, seq),
    send: (text) => sendAnswer(title, text),
    fetch: () => fetchDialog(title),
    sleep,
  });
  if (out.kind === "done" || out.kind === "already") return true;
  if (out.kind === "changed") {
    const why = out.partial ? PROMPT_INTERRUPTED : out.dialog ? PROMPT_CHANGED : PROMPT_GONE;
    if (ctx.onFail) ctx.onFail(why, true);
    else toast(out.partial ? why : "The prompt changed — here's the new one");
    return false;
  }
  return fail(ctx, "Couldn't answer " + windowName(title), errMsg(out.error));
}

/** Run `op` for `card`. */
export async function runDecision(card: DecisionCard, op: DecisionOp, ctx: RunContext = {}): Promise<boolean> {
  const title = card.title;
  const name = windowName(title);
  const text = (ctx.text || "").trim();
  try {
    if (ctx.revive && op.op !== "revive_send" && op.op !== "fresh" && op.op !== "dismiss") {
      // A note rides with the op (a check card's Send back): it goes in once
      // the agent is ready, like the queued words.
      if (!(await reviveSend(card, "", ctx, !!text))) return false;
    }
    switch (op.op) {
      case "revive_send": {
        const words = (op.text || text).trim();
        if (!words) return false;
        return await reviveSend(card, words, ctx);
      }
      case "fresh":
        return await startFresh(card, text);
      case "dismiss": {
        // A No that only takes the card off the list may carry words for
        // the agent (Not now…, No… on an edit outside its zone).
        if (text && title && !card.review) await sendAnswer(title, text);
        const id = card.review;
        if (id) await postVerdict(id, "dismiss");
        // A dismissed check card changed nothing outside itself: Undo
        // reopens it on the server.
        ctx.onDone?.({ undo: id ? async () => void (await postVerdict(id, "reopen")) : undefined });
        return true;
      }
      case "answer": {
        const d = ctx.dialog;
        if (!d) return false;
        const out = await answerFresh(title, op.key, d, ctx.loadedAt || 0);
        if (out.kind === "answered" || out.kind === "already") return true;
        if (out.kind === "changed") {
          // Say WHAT changed; the card is back with the prompt now on
          // screen, and its own button sends the answer to that one.
          if (ctx.onFail) ctx.onFail(out.dialog ? whatChanged(d, out.dialog) + " " + ANSWER_AGAIN : PROMPT_GONE, true);
          else toast(out.dialog ? whatChanged(d, out.dialog) : PROMPT_GONE);
          return false;
        }
        return fail(ctx, "Couldn't answer " + name, errMsg(out.error));
      }
      case "answer_then_send": {
        const d = ctx.dialog;
        if (!d || !text) return false;
        const opt = d.options.find((o) => o.key === op.key);
        if (!opt) return false;
        // "No…", a beat for the CLI to take it, then the words — the ask
        // pop-up's "Chat about this" sequence, with its in_dialog retries.
        return viaSelect(title, d, [{ to: "answer", keys: opt.keys?.length ? opt.keys : [opt.key] }, { to: "settle" }, { to: "send", text }], ctx);
      }
      case "select": {
        const d = ctx.dialog;
        if (!d) return false;
        if (op.act === "cancel") return viaSelect(title, d, selectPosts(d, { type: "cancel" }), ctx);
        if (!text || !op.key) return false;
        return viaSelect(title, d, selectPosts(d, { type: op.act, key: op.key, text }), ctx);
      }
      case "send": {
        if (!text) return false;
        const r = await sendAnswer(title, text);
        const line = (r?.queued ? "Queued for " : "Sent to ") + name;
        if (ctx.onDone) ctx.onDone({ line });
        else toast(line);
        return true;
      }
      case "dismiss_question":
        await dismissQuestion(title);
        return true;
      case "ship_now":
        // The message typed over the card's (its "The message" fold) goes
        // with it; the server's own otherwise.
        await approveShip(title, shipMessage.get(card.key));
        shipMessage.clear(card.key);
        void refreshRuns();
        return true;
      case "wait": {
        const w = waitingRow(card);
        if (w && w.kind === "helper_memory") return await doWaitAction(op.key, w, "", "");
        // A run that started by itself: addressed by its own key, no run.
        if (w?.kind === "unattended") return await doWaitAction(op.key, w, "", "");
        if (!w || !card.run) return false;
        return await doWaitAction(op.key, w, card.run.id, card.run.task);
      }
      case "cancel_run":
        return card.run ? await cancelRun(card.run.id, card.run.name) : false;
      case "flight": {
        const f = card.flight;
        if (!f) return false;
        // A route on another of your devices: moved on there, addressed by
        // its session, guarded by the stop this card shows.
        // Ending a route is offered only for a route on this device.
        // Sending a stop's words to the agent stays on its own device too.
        if (card.device) return op.verb === "cancel" || op.verb === "fix" ? false : await remoteRouteAct(card, op.verb);
        if (op.verb === "fix" || op.verb === "retry" || op.verb === "skip") return await stopOp(ctx, f, op.verb);
        if (op.verb === "done") return await stepDone(f.id, f.step_id);
        if (op.verb === "resume") return await controlFlight(f.id, "resume");
        if (op.verb === "cancel") {
          // Stop here: the agent reads why first, then the route ends. The
          // work and the branch stay.
          if (text && title) await sendAnswer(title, text).catch(() => undefined);
          return await controlFlight(f.id, "cancel");
        }
        const full = (queryClient.getQueryData<Flight[] | null>(["flights"]) || []).find((x) => x.id === f.id);
        return !!(await skipPausedStop({ id: f.id, step: { id: f.step_id } }, full));
      }
      case "verdict":
        if (!card.review) return false;
        {
          const id = card.review;
          // A Looks good says how far its button said it goes (and its
          // words): the server does exactly that, or nothing (409 changed),
          // and the card shows its sentence and the new words.
          const seen = op.verdict === "looks_good" && op.far !== undefined ? { far: op.far, words: op.words } : undefined;
          let r: { shipping?: string | null; detail?: string; already?: boolean } | null;
          try {
            r = (await postVerdict(id, op.verdict, op.verdict === "send_back" && text ? text : undefined, seen, answerToastId(title || card.key))) as typeof r;
          } catch (e) {
            // How far it goes changed since the card was drawn: nothing was
            // sent; the list is read again so the button says the new words
            // before it can be pressed again (the refusal's sentence is the
            // card's "Not sent" line).
            if ((e as ApiError)?.status === 409) void queryClient.invalidateQueries({ queryKey: ONE_LIST_KEY });
            throw e;
          }
          // Undo only where nothing left the card: a Looks good that
          // shipped nothing. A Send back has typed its note into the agent
          // and a Fast-track ship has started: the server refuses both.
          const reversible = op.verdict === "looks_good" && !r?.shipping;
          ctx.onDone?.({ line: r?.detail || undefined, undo: reversible ? async () => void (await postVerdict(id, "reopen")) : undefined });
        }
        return true;
      case "make_pr":
        makePrSession(title);
        return true;
      case "restart":
        return await reviveSend(card, "", ctx);
      case "restart_all": {
        // The rail's Restart all (components/sidebar/OfflineBar): the server
        // paces the starts, asks first while memory is low, and what cannot
        // fit yet waits for memory. The toast says what really started.
        const titles = op.titles;
        let r: SweepResult;
        try {
          r = await withMemoryConfirm(
            titles.length + " stopped agents",
            (anyway) => api<SweepResult>("/api/server/revive-all", { method: "POST", json: anyway ? { titles, start_anyway: true } : { titles } }),
            (a) => toast(sleptLine(a))
          );
        } catch (e) {
          if (isMemoryCancel(e)) return false;
          throw e;
        }
        for (const t of r.revived || []) forceActivity(t, "idle");
        ctx.onDone?.({ line: sweepToast(r, titles) });
        return true;
      }
      case "extra":
        return await runExtraOp(card, op, text, ctx.onDone);
      case "verify":
        switch (op.act) {
          case "verified":
            return await confirmVerified(op.plan, true, "", { session: name });
          case "not_verified":
            if (!text) return false;
            return await confirmVerified(op.plan, false, text, { session: name });
          case "fix":
            return await fixInSession(op.plan, title);
          case "dismiss":
            return await dismissVerify(op.plan, name);
          case "open":
            openBehaviors({ planId: op.plan });
            return true;
        }
    }
  } catch (err) {
    if (title && isGoneError(err)) {
      ctx.onGone?.(title);
      toast(name + " is gone — start a new session with this, or dismiss it");
      return false;
    }
    return fail(ctx, "Couldn't do it — " + (name || "MindFlock"), errMsg(err), promptChanged(err));
  } finally {
    void refreshInstances();
  }
  return false;
}

