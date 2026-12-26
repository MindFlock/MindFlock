/** The Team run tab (id "thread"; it was the Thread tab, a choice in
 * Customize, until 2026-12-15): drawn only on a session that LEADS a team
 * run (lib/thread leadsTeamRun) — the run's plan and merge order to approve
 * (RunLeadPanel), its workers, what each one needs from you, what passed
 * between them, and a composer that types into a member's prompt AS YOU.
 *
 * Two kinds of action, never mixed (the MCP UX contract):
 *  - DIRECT: a worker's dialog buttons (/answer, through AnswerStrip), and
 *    the composer (/send now, or /queue for when the session is free) — your
 *    words go in as you, never through the agents' mailbox;
 *  - PASTE: Check on workers, Wrap up and Merge into … render a named prompt
 *    and type it into the orchestrator's input box. Nothing runs until you
 *    press Enter there.
 *
 * The "Between sessions" log is read-only: `GET …/thread` never marks mail
 * read, so looking at it cannot eat a report an orchestrator is waiting for.
 * The pure half (rows, badge, log cards, send routing) is lib/thread.ts. */

import { setCapped } from "../../lib/capMap";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FinishedChild, Instance, ThreadResponse } from "../../api/types";
import { instApi } from "../../api/client";
import { holdWorking, releaseWorking, useConfig, useInstances } from "../../state/queries";
import { displayName, useUi } from "../../state/store";
import { effectiveActivity, stageMeta } from "../../lib/stage";
import { errMsg, relTime } from "../../lib/format";
import { selectSession } from "../../lib/sessionActions";
import { toast } from "../../lib/toast";
import { isHeldRefusal } from "../../lib/heldOffline";
import { fetchDialog } from "../../lib/flockActions";
import { flockAvailable, openWorkersMenu } from "../../lib/workersRequest";
import { forkBlockReason, runPlaybook } from "../../lib/playbooks";
import {
  ALL_WORKERS,
  chipFor,
  claimComposeRequest,
  clockTime,
  codeSpans,
  composeChips,
  composePlaceholder,
  decidePrompt,
  deliveryText,
  diffText,
  familyOf,
  finishedStatus,
  headerSummary,
  logEntries,
  mergeOlder,
  normThread,
  progressOf,
  reportedCount,
  sendPlan,
  workerRows,
  workerStatus,
  type LogEntry,
  type LogFilter,
  type WorkerRow,
} from "../../lib/thread";
import { AnswerStrip } from "../AnswerStrip";
import { sayOnSend } from "../../lib/voiceDesktop";
import { useRun } from "../../state/runs";
import { RunLeadPanel } from "./RunLeadPanel";
import { OrderDiagram } from "./OrderDiagram";
import { composerKey } from "./QueueTab";
import { fenceChips, orderWorthShowing } from "../../lib/order";
import { onSessionRenamed, renameMapKey } from "../../lib/renameSession";
import { useHubComposer } from "../hub/HubAttach";
import { Icon } from "../../icons";

/** How often an open, visible Thread re-reads the family (events refresh it
 * sooner; this catches what no event announces, like a spawn). */
export const THREAD_POLL_MS = 8000;

/** The last thread body per session, so a remounted pane draws at once. */
const threadCache = new Map<string, ThreadResponse>();
/** Threads kept for an instant repaint; a session past these fetches again. */
export const THREAD_CACHE_MAX = 24;
/** The composer's unsent text per session — a grid move remounts the pane. */
const drafts = new Map<string, string>();
/** Who the composer is addressed to, per session — survives a remount the
 * same way the draft does. */
const toKeys = new Map<string, string>();
// A rename keeps the unsent text, the addressee and the last body.
onSessionRenamed((from, to) => {
  renameMapKey(threadCache, from, to);
  renameMapKey(drafts, from, to);
  renameMapKey(toKeys, from, to, { values: true });
});

const nameOf = (t: string) => displayName(t);

/** What a failed load says. "failed": nothing to show yet — the error with a
 * Retry. "stale": a refresh failed under messages already on screen — they
 * stay, with Map's "may be out of date · Retry" note. null: nothing to say. */
export function threadLoadNote(hasData: boolean, loadErr: string): "failed" | "stale" | null {
  if (!loadErr) return null;
  return hasData ? "stale" : "failed";
}

function Spans({ text }: { text: string }) {
  return (
    <>
      {codeSpans(text).map((s, i) => (s.code ? <code key={i}>{s.text}</code> : <span key={i}>{s.text}</span>))}
    </>
  );
}

export function ThreadTab({ title, active }: { title: string; active: boolean }) {
  const { data: rowsData } = useInstances();
  const rows = useMemo(() => (rowsData ?? []) as Instance[], [rowsData]);
  const me = rows.find((r) => r.title === title && !r.device);
  const { data: config } = useConfig();
  const { parent, children } = useMemo(() => familyOf(title, rows), [title, rows]);
  // A split's lead (or a one-for-all group's): MindFlock merges its workers
  // back itself, so its Thread shows the plan, the workers and the one PR —
  // not the paste buttons a hand-run lead uses.
  const leadOf = me?.run?.role === "lead" ? me.run : null;
  const { data: leadRun } = useRun(leadOf?.id);
  const [data, setData] = useState<ThreadResponse | null>(threadCache.get(title) ?? null);
  const [filter, setFilter] = useState<LogFilter>("all");
  const [loadErr, setLoadErr] = useState("");
  const [busy, setBusy] = useState<string>("");

  // --- Loading -------------------------------------------------------------------
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);
  const reload = useCallback(async () => {
    try {
      const body = normThread(await instApi<unknown>(title, "/thread?limit=50"), title);
      if (!live.current) return;
      // Keep older pages the user already pulled in: everything the shown
      // list holds before the new page's first item.
      const prev = threadCache.get(title);
      const firstId = body.items[0]?.id;
      const idx = prev && firstId ? prev.items.findIndex((i) => i.id === firstId) : -1;
      const next =
        idx > 0 ? { ...body, items: prev!.items.slice(0, idx).concat(body.items), more: prev!.more } : body;
      setCapped(threadCache, title, next, THREAD_CACHE_MAX);
      setData((cur) => (JSON.stringify(cur) === JSON.stringify(next) ? cur : next));
      setLoadErr("");
    } catch (err) {
      if (live.current) setLoadErr(errMsg(err));
    }
  }, [title]);

  const older = async () => {
    const first = data?.items[0];
    if (!first) return;
    try {
      const body = normThread(
        await instApi<unknown>(title, "/thread?limit=50&before=" + encodeURIComponent(first.id)),
        title
      );
      const cur = threadCache.get(title) ?? data!;
      const next = { ...cur, items: mergeOlder(body.items, cur.items), more: body.more };
      setCapped(threadCache, title, next, THREAD_CACHE_MAX);
      setData(next);
    } catch (err) {
      toast("Couldn't load older messages: " + errMsg(err));
    }
  };

  // While open and on screen: now, every few seconds, and whenever a family
  // member sends or receives a message.
  const familyKey = [title, parent, ...children.map((c) => c.title)].join("\n");
  useEffect(() => {
    if (!active) return;
    void reload();
    const tick = () => {
      if (document.visibilityState === "visible") void reload();
    };
    const timer = window.setInterval(tick, THREAD_POLL_MS);
    const ev = window.mindflock?.events;
    const fam = new Set(familyKey.split("\n").filter(Boolean));
    let soon: number | undefined;
    const off = ev?.subscribe("session.message", (env) => {
      const from = String((env.data as { from?: unknown } | undefined)?.from || "");
      if (!fam.has(env.session) && !fam.has(from)) return;
      clearTimeout(soon);
      soon = window.setTimeout(() => void reload(), 300);
    });
    return () => {
      clearInterval(timer);
      clearTimeout(soon);
      off?.();
    };
  }, [active, reload, familyKey]);

  // --- The family ---------------------------------------------------------------------
  const actOfRow = useCallback((r: Partial<Instance>) => effectiveActivity(r), []);
  const actOf = useCallback(
    (t: string) => {
      const r = rows.find((x) => x.title === t && !x.device);
      if (r) return effectiveActivity(r);
      return data?.members.find((m) => m.title === t)?.activity || "idle";
    },
    [rows, data]
  );
  const workers = useMemo(
    () => workerRows(children, data?.members ?? [], actOfRow),
    [children, data, actOfRow]
  );
  const reported = reportedCount(workers);
  const myName = nameOf(title);
  // Pastes go into THIS session's input box; they can't while it is on a
  // dialog (the paste would answer it).
  const pasteBlocked = me ? forkBlockReason(me) : "";

  const paste = async (key: string, id: string, args: Record<string, string> = {}, label?: string) => {
    if (busy) return;
    setBusy(key);
    try {
      await runPlaybook(title, id, args, label);
    } finally {
      if (live.current) setBusy("");
    }
  };

  // --- The composer -------------------------------------------------------------------
  const target = useUi((s) => (s.threadComposeTarget?.title === title ? s.threadComposeTarget : null));
  const [toKey, setToKeyState] = useState<string>(() => toKeys.get(title) || title);
  const setToKey = (to: string) => {
    toKeys.set(title, to);
    setToKeyState(to);
  };
  const [draft, setDraftState] = useState(drafts.get(title) ?? "");
  const setDraft = (v: string) => {
    drafts.set(title, v);
    setDraftState(v);
  };
  const [sending, setSending] = useState(false);
  const box = useRef<HTMLTextAreaElement | null>(null);
  // Shared files in this box: file: picker, paperclip, pasted files (HubAttach).
  const hubc = useHubComposer({ box, value: draft, setValue: setDraft, title });
  const chips = composeChips(
    title,
    parent,
    children.map((c) => c.title),
    nameOf
  );
  const chip = chipFor(chips, toKey);
  const plan = sendPlan(chip.titles, actOf);

  // Every threadOpen (Ctrl+K S / T, the palette, Message…, a "No…" answer)
  // bumps `seq`: address the composer and take the caret, once the tab is
  // actually on screen (the pane may still be switching to it).
  const seq = target?.seq ?? 0;
  useEffect(() => {
    // Once per request (claimComposeRequest): not again when the tab comes
    // back on screen, nor when the pane remounts in another grid slot.
    if (!seq || !active || !target || !claimComposeRequest(title, seq)) return;
    setToKey(target.to || title);
    let tries = 0;
    let timer: number | undefined;
    const focus = () => {
      const el = box.current;
      if (el && el.offsetParent !== null) {
        el.focus();
        const n = el.value.length;
        el.setSelectionRange(n, n);
        return;
      }
      if (++tries < 20) timer = window.setTimeout(focus, 30);
    };
    timer = window.setTimeout(focus, 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seq, active]);

  const address = (to: string) => {
    setToKey(to);
    setTimeout(() => box.current?.focus(), 0);
  };

  const send = async (mode: "now" | "idle") => {
    const text = draft.trim();
    if (!text || sending) return;
    const plannedNow = mode === "now" ? plan.now : [];
    const plannedLater = mode === "now" ? plan.later : chip.titles;
    setSending(true);
    // "Now" is the server's call, not this tab's: its view of each agent is
    // a poll behind, and Enter typed into a permission prompt approves it.
    // `dialog_safe` re-checks the agent live and QUEUES instead when it is
    // on a prompt or at the usage limit. With "Read replies aloud" on
    // Everything, `say` has the agent write the line that is read.
    const body = sayOnSend(false) ? { text, dialog_safe: true, say: true } : { text, dialog_safe: true };
    // The rows say "Working" at the click (state/queries holdWorking); one
    // that was refused or queued goes back to what the server says.
    plannedNow.forEach((t) => holdWorking(t));
    const results = await Promise.allSettled([
      ...plannedNow.map((t) => instApi<{ queued?: boolean }>(t, "/send", { json: body })),
      ...plannedLater.map((t) => instApi(t, "/queue", { json: { text } })),
    ]);
    plannedNow.forEach((t, i) => {
      const r = results[i];
      if (r.status === "rejected" || (r.value as { queued?: boolean } | null)?.queued) releaseWorking(t);
    });
    if (!live.current) return;
    setSending(false);
    // The Send button was disabled while sending, which dropped the focus
    // to the page — give it back to the box, where Delete edits text.
    setTimeout(() => box.current?.focus(), 0);
    const who = [...plannedNow, ...plannedLater];
    // Held offline after a crash (lib/heldOffline): the server queued it,
    // sent after Start — not a failure.
    const held = results.flatMap((r, i) => (r.status === "rejected" && isHeldRefusal(r.reason) ? [who[i]] : []));
    const failed = results
      .map((r, i) =>
        r.status === "rejected" && !isHeldRefusal(r.reason) ? nameOf(who[i]) + ": " + errMsg(r.reason) : ""
      )
      .filter(Boolean);
    if (failed.length === results.length) {
      toast("Couldn't send: " + failed.join("; "), { duration: 6000 });
      return;
    }
    const now: string[] = [];
    const later: string[] = [];
    results.forEach((r, i) => {
      if (r.status !== "fulfilled") return;
      const queuedByServer =
        i < plannedNow.length && !!(r.value as { queued?: boolean } | null)?.queued;
      (i < plannedNow.length && !queuedByServer ? now : later).push(who[i]);
    });
    setDraft("");
    // A code to nothing went as typed: say so (lib/hub).
    const hubNote = results
      .map((r) => (r.status === "fulfilled" ? (r.value as { hub_note?: string } | null)?.hub_note : ""))
      .find(Boolean);
    if (hubNote) setTimeout(() => toast(hubNote), 2500);
    const names = (ts: string[]) => (ts.length > 2 ? ts.length + " sessions" : ts.map(nameOf).join(" and "));
    const said: string[] = [];
    if (now.length) said.push("Sent to " + names(now));
    if (later.length)
      said.push(
        (now.length ? "queued for " : "Queued for ") +
          names(later) +
          (mode === "now" ? " — it gets it when it's free" : " — it runs when idle")
      );
    if (held.length)
      said.push(
        (said.length ? "queued" : "Queued") +
          " — " +
          names(held) +
          (held.length === 1 ? " is offline; press Restart to send it" : " are offline; press Restart to send them")
      );
    toast(said.join("; ") + (failed.length ? ". Failed: " + failed.join("; ") : ""), {
      duration: failed.length ? 6000 : 3000,
    });
  };

  const decide = async (worker: string) => {
    if (busy) return;
    setBusy("decide:" + worker);
    try {
      const dialog = await fetchDialog(worker).catch(() => null);
      // The worker's TITLE, not its alias: the orchestrator addresses
      // sessions by title, and an alias may be another session's title.
      await instApi(title, "/queue", { json: { text: decidePrompt(worker, dialog, me?.provider) } });
      toast(`Asked ${myName} to decide — queued, it runs when ${myName} is free`, { duration: 4000 });
    } catch (err) {
      toast(`Couldn't queue it for ${myName}: ` + errMsg(err), { duration: 6000 });
    } finally {
      if (live.current) setBusy("");
    }
  };

  // --- Render -------------------------------------------------------------------------
  const finished = data?.finished ?? [];
  const summary = headerSummary(workers, finished.length);
  const progress = progressOf(workers, finished);
  const entries = logEntries(data?.items ?? [], filter);
  const loadNote = threadLoadNote(!!data, loadErr);
  // Finished workers count: an orchestrator whose workers are all done still
  // shows them (and its progress), not "No workers yet".
  const hasWorkers = workers.length > 0 || finished.length > 0;
  const selfMember = data?.members.find((m) => m.role === "self");

  return (
    <div className="thread-root">
      <div className="thread-scroll">
        {leadOf ? (
          <RunLeadPanel title={title} me={me} run={leadRun} rows={rows} />
        ) : (
        <header className="thread-head">
          {hasWorkers ? (
            <>
              <h2 className="thread-title">{myName}'s workers</h2>
              <p className="thread-sub">
                {summary.map((p, i) => (
                  <span key={i}>
                    {i > 0 && p.cls !== "sha" ? " · " : ""}
                    {p.cls === "sha" ? <b className="th-sha">{p.text}</b> : <span className={p.cls ? "th-" + p.cls : undefined}>{p.text}</span>}
                  </span>
                ))}
                . Buttons below either answer directly or paste a prompt into {myName} — nothing is typed
                without you.
              </p>
              <ThreadProgress p={progress} />
            </>
          ) : parent ? (
            <>
              <h2 className="thread-title">{myName}</h2>
              <p className="thread-sub">
                Worker of <b>{nameOf(parent)}</b>
                {selfMember?.base_sha ? (
                  <>
                    {" "}
                    · forked from <b className="th-sha">{selfMember.base_sha.slice(0, 7)}</b>
                  </>
                ) : null}
                . Its reports and messages are below; {nameOf(parent)}'s Thread has all its workers.
              </p>
              {me?.order?.state === "held" && (
                <p className="thread-sub od-self">
                  <b>Waiting its turn</b> — MindFlock gives it its task {me.order.detail ? me.order.detail : "when its turn comes"}.
                </p>
              )}
              {!!me?.order?.fence && (
                <div className="od-chips od-self" title={me.order.fence.reason ? "Fence: " + me.order.fence.reason : "Its fence — enforced on every edit"}>
                  {fenceChips(me.order.fence).map((ch) => (
                    <span key={ch.text} className={"od-chip k-" + ch.kind}>
                      {ch.text}
                    </span>
                  ))}
                </div>
              )}
              {/* A worker on a dialog: answer it here too, as on the rail. */}
              <div className="th-self-answer">
                <AnswerStrip
                  title={title}
                  activity={actOf(title)}
                  variant="thread"
                  onRedirect={() => address(title)}
                />
              </div>
              <div className="thread-head-btns">
                <button type="button" className="th-btn" onClick={() => useUi.getState().threadOpen(parent)}>
                  Open {nameOf(parent)}'s Thread
                </button>
              </div>
            </>
          ) : (
            <>
              <h2 className="thread-title">{myName}</h2>
              <p className="thread-sub">
                No workers yet — Workers… lets the agent split this now, or asks for workers once or on
                every prompt. Or write to {myName} below; it is typed into its prompt as you.
              </p>
              {flockAvailable(me, config) && (
                <div className="thread-head-btns">
                  <button type="button" className="th-btn" onClick={() => openWorkersMenu(title)}>
                    Workers…
                  </button>
                </div>
              )}
            </>
          )}
        </header>
        )}

        {!leadOf && orderWorthShowing(data?.order) && (
          <OrderDiagram title={title} order={data!.order!} onChanged={() => void reload()} />
        )}

        {workers.length > 0 && !leadOf && (
          <section className="thread-sec">
            <div className="thread-sec-head">
              <span className="thread-label">Workers</span>
              <span className="th-sp" />
              <button
                type="button"
                className="th-btn"
                disabled={!!busy || !!pasteBlocked}
                title={pasteBlocked || `Paste “Check on workers” into ${myName} — one line per worker; you press Enter`}
                onClick={() => paste("workers", "workers")}
              >
                Check on workers
              </button>
              <button
                type="button"
                className="th-btn"
                disabled={!!busy || !!pasteBlocked || !reported}
                title={
                  pasteBlocked ||
                  (reported
                    ? `Paste “Wrap up workers” into ${myName} — it merges each reported worker and runs the tests; you press Enter`
                    : "No worker has reported yet")
                }
                onClick={() => paste("wrapup", "wrapup")}
              >
                Wrap up ({reported} reported)
              </button>
            </div>
            <div className="thread-workers">
              {workers.map((w) => (
                <WorkerItem
                  key={w.title}
                  row={w}
                  parentName={myName}
                  busy={busy}
                  pasteBlocked={pasteBlocked}
                  onDecide={() => decide(w.title)}
                  onMerge={() =>
                    paste("merge:" + w.title, "wrapup", { only: w.title }, `Merge ${nameOf(w.title)} into ${myName}`)
                  }
                  onRedirect={() => address(w.title)}
                />
              ))}
            </div>
          </section>
        )}

        {finished.length > 0 && !leadOf && <FinishedSection finished={finished} />}

        <section className="thread-sec">
          <div className="thread-sec-head">
            <span className="thread-label">Between sessions</span>
            <span className="th-sp" />
            <div className="th-seg" role="tablist" aria-label="Show">
              <button
                type="button"
                role="tab"
                aria-selected={filter === "all"}
                className={filter === "all" ? "on" : ""}
                onClick={() => setFilter("all")}
              >
                All
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={filter === "reports"}
                className={filter === "reports" ? "on" : ""}
                onClick={() => setFilter("reports")}
              >
                Reports
              </button>
            </div>
          </div>
          {data?.more && (
            <button type="button" className="th-older" onClick={older}>
              Show older
            </button>
          )}
          {entries.length ? (
            <div className="thread-log">
              {entries.map((e) => (
                <LogCard key={e.key} entry={e} />
              ))}
            </div>
          ) : loadNote === "failed" ? (
            <p className="thread-empty" role="alert">
              Couldn't load the thread: {loadErr}{" "}
              <button type="button" className="th-retry" onClick={() => void reload()}>
                Try again
              </button>
            </p>
          ) : (
            <p className="thread-empty">
              {!data
                ? "Loading…"
                : filter === "reports"
                  ? "No reports yet."
                  : "Nothing between sessions yet — spawns, messages and reports show up here."}
            </p>
          )}
          {loadNote === "stale" && (
            <p className="th-stale" role="status" title={loadErr}>
              thread may be out of date ·{" "}
              <button type="button" className="th-retry" onClick={() => void reload()}>
                Try again
              </button>
            </p>
          )}
        </section>
      </div>

      <div
        className="thread-compose"
        data-hub-drop={hubc.dropping ? "" : undefined}
        onDragOver={hubc.onDragOver}
        onDragLeave={hubc.onDragLeave}
        onDrop={hubc.onDrop}
      >
        {hubc.popup}
        <div className="th-to">
          <span className="th-to-label">To</span>
          {chips.map((c) => (
            <button
              key={c.key}
              type="button"
              className={"th-chip" + (c.key === chip.key ? " on" : "") + (c.key === ALL_WORKERS ? " all" : "")}
              aria-pressed={c.key === chip.key}
              onClick={() => address(c.key)}
            >
              {c.label}
            </button>
          ))}
        </div>
        {hubc.chips}
        <textarea
          ref={box}
          className="thread-input"
          rows={3}
          placeholder={composePlaceholder(chip)}
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
            hubc.onInput(e.target);
          }}
          onPaste={hubc.onPaste}
          onKeyDown={(e) => {
            if (hubc.onKeyDown(e)) return;
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
              e.preventDefault();
              void send("now");
            } else if (composerKey(e) === "add") {
              // Alt+Enter: "When idle", as it adds to the queue in the Queue tab.
              e.preventDefault();
              void send("idle");
            }
          }}
        />
        <div className="th-compose-foot">
          {hubc.attach}
          <span className="th-hint">
            {plan.later.length
              ? (plan.later.length === 1
                  ? nameOf(plan.later[0]) + " is on a prompt"
                  : plan.later.length + " are on a prompt") +
                " — queued for when it's free · Ctrl+Enter · Alt+Enter when idle"
              : "Typed in as you, like the Queue tab · Ctrl+Enter sends now · Alt+Enter when idle"}
          </span>
          <button
            type="button"
            className="th-btn th-idle"
            disabled={sending || !draft.trim()}
            title="Queue it — it runs when the session is next idle (the Queue tab's queue) (Alt+Enter)"
            onClick={() => void send("idle")}
          >
            When idle
          </button>
          <button
            type="button"
            className="th-btn primary th-send"
            disabled={sending || !draft.trim()}
            title={
              plan.now.length
                ? "Type it into the prompt and press Enter, as you (Ctrl+Enter)"
                : "It is on a prompt — queue it for when it's free instead of typing into the dialog (Ctrl+Enter)"
            }
            onClick={() => void send("now")}
          >
            {plan.label}
          </button>
        </div>
      </div>
    </div>
  );
}

function WorkerItem({
  row,
  parentName,
  busy,
  pasteBlocked,
  onDecide,
  onMerge,
  onRedirect,
}: {
  row: WorkerRow;
  parentName: string;
  busy: string;
  pasteBlocked: string;
  onDecide(): void;
  onMerge(): void;
  onRedirect(): void;
}) {
  const st = workerStatus(row, parentName);
  const name = nameOf(row.title);
  const ds = diffText(row.diff);
  const reported = row.state === "done" || row.state === "blocked" || row.state === "failed";
  return (
    <div className={"th-worker is-" + row.state} data-title={row.title}>
      <div className="th-w-head">
        <span className={"th-dot " + st.cls} aria-hidden="true" />
        <button
          type="button"
          className="th-w-name"
          title={`Open ${name}`}
          onClick={() => selectSession(row.title)}
        >
          {name}
        </button>
        <span className={"th-w-word " + st.cls}>{st.word}</span>
        {st.detail && <span className="th-w-detail">· {st.detail}</span>}
        <span className="th-sp" />
        {row.stage && (
          <span className="th-w-stage" title="How far its branch has got">
            {stageMeta(row.stage).label}
          </span>
        )}
        {ds && <span className="th-w-diff">{ds}</span>}
      </div>
      {row.state === "ask" && (
        <div className="th-w-body">
          <AnswerStrip
            title={row.title}
            activity={row.activity}
            variant="thread"
            onOpen={() => selectSession(row.title)}
            onRedirect={onRedirect}
          >
            <button
              type="button"
              className="fa-decide"
              disabled={!!busy}
              title={`Queue a prompt asking ${parentName} to look at this dialog and answer it if it is safe`}
              onClick={onDecide}
            >
              Let {parentName} decide
            </button>
          </AnswerStrip>
        </div>
      )}
      {reported && (
        <div className="th-w-body">
          {row.report?.summary && (
            <p className="th-w-summary">
              <Spans text={row.report.summary} />
            </p>
          )}
          <div className="th-w-acts">
            <button
              type="button"
              className="th-btn"
              title={`${name}'s Diff tab — its change since it forked`}
              onClick={() => useUi.getState().openDiff(row.title)}
            >
              Review diff
            </button>
            <button
              type="button"
              className="th-btn"
              title={`${name}'s Map — the files it changed, on the tree`}
              onClick={() => useUi.getState().openMap(row.title, { section: "changed" })}
            >
              Map
            </button>
            <button
              type="button"
              className="th-btn"
              disabled={!!busy || !!pasteBlocked}
              title={
                pasteBlocked ||
                `Paste “Wrap up ${name}” into ${parentName}: merge its branch, run the tests — you press Enter`
              }
              onClick={onMerge}
            >
              Merge into {parentName}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/** The header's progress bar: every worker, live and finished, as coloured
 * runs (done · failed/blocked · needs you · working · idle) plus "3 of 5 done". */
function ThreadProgress({ p }: { p: ReturnType<typeof progressOf> }) {
  if (!p.total) return null;
  const said = p.segs.map((s) => s.n + " " + s.label).join(", ");
  return (
    <div className="th-progress" role="img" aria-label={p.text + " — " + said}>
      <div className="th-prog-bar">
        {p.segs.map((s) => (
          <span
            key={s.key}
            className={"th-prog-seg k-" + s.key}
            style={{ flexGrow: s.n }}
            title={s.n + " " + s.label}
          />
        ))}
      </div>
      <span className="th-prog-text" title={said}>
        {p.text}
      </span>
    </div>
  );
}

/** Workers that are gone — closed or deleted — newest first, so "my three
 * workers finished" is visible after they leave the rail. Hideable. */
function FinishedSection({ finished }: { finished: FinishedChild[] }) {
  const [open, setOpen] = useState(true);
  const newestFirst = [...finished].reverse();
  return (
    <section className="thread-sec th-finished">
      <div className="thread-sec-head">
        <span className="thread-label">Finished ({finished.length})</span>
        <span className="th-sp" />
        <button
          type="button"
          className="th-btn"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          {open ? "Hide" : "Show"}
        </button>
      </div>
      {open && (
        <div className="thread-workers">
          {newestFirst.map((f) => (
            <FinishedItem key={f.title + ":" + f.created_at} f={f} />
          ))}
        </div>
      )}
    </section>
  );
}

function FinishedItem({ f }: { f: FinishedChild }) {
  const st = finishedStatus(f);
  const ds = diffText(f.diff_stat);
  const ended = f.ended_at ? " " + relTime(f.ended_at) : "";
  return (
    <div className={"th-worker th-gone is-" + (st.cls || "none")} data-title={f.title}>
      <div className="th-w-head">
        <span className={"th-dot " + st.cls} aria-hidden="true" />
        <span className="th-w-name th-gone-name" title={f.branch ? "Branch " + f.branch : undefined}>
          {nameOf(f.title)}
        </span>
        <span className={"th-w-word " + st.cls}>{st.word}</span>
        <span className="th-w-detail">
          · {f.how === "closed" ? "closed" : "deleted"}
          {ended}
        </span>
        <span className="th-sp" />
        {f.stage && (
          <span className="th-w-stage" title="How far its branch got">
            {stageMeta(f.stage).label}
          </span>
        )}
        {ds && <span className="th-w-diff">{ds}</span>}
      </div>
      {(f.last_report?.summary || f.pr_url || f.how === "closed") && (
        <div className="th-w-body">
          {f.last_report?.summary && (
            <p className="th-w-summary">
              <Spans text={f.last_report.summary} />
            </p>
          )}
          <div className="th-w-acts">
            {f.pr_url && (
              <button type="button" className="th-btn" onClick={() => window.open(f.pr_url, "_blank")}>
                View PR <Icon name="external" size={12} />
              </button>
            )}
            {f.how === "closed" && (
              <button
                type="button"
                className="th-btn"
                title="Closed sessions can be reopened from Recently closed"
                onClick={() => useUi.getState().openDialogFor("recent")}
              >
                Recently closed…
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function LogCard({ entry }: { entry: LogEntry }) {
  const [all, setAll] = useState(false);
  const first = entry.items[0];
  const n = entry.items.length;
  const chipText =
    entry.kind === "spawn" ? "spawned" : entry.kind === "result" ? "result · " + (first.status || "sent") : "message";
  const chipCls =
    entry.kind === "result"
      ? first.status === "blocked" || first.status === "failed"
        ? " bad"
        : " ok"
      : entry.kind === "spawn"
        ? " spawn"
        : "";
  const foot =
    entry.kind === "spawn"
      ? first.base_sha
        ? "forked from " + first.base_sha.slice(0, 7)
        : ""
      : deliveryText(first.state, nameOf(first.to));
  return (
    <div className={"th-card k-" + entry.kind}>
      <div className="th-card-head">
        <b>{nameOf(entry.from)}</b>
        <span className="th-arrow">→</span>
        <b className="th-card-to">{entry.to.map(nameOf).join(", ")}</b>
        <span className={"th-kind" + chipCls}>{chipText}</span>
        <span className="th-sp" />
        <span className="th-time" title={new Date(entry.ts * 1000).toLocaleString()}>
          {clockTime(entry.ts)}
        </span>
      </div>
      {all && n > 1 ? (
        <div className="th-card-many">
          {entry.items.map((it) => (
            <div key={it.id} className="th-card-one">
              <b>{nameOf(it.to)}</b>
              <p className="th-card-text">{it.text ? <Spans text={it.text} /> : <i>no prompt recorded</i>}</p>
            </div>
          ))}
        </div>
      ) : first.text ? (
        <p className="th-card-text">
          <Spans text={first.text} />
        </p>
      ) : entry.kind === "spawn" ? null : (
        <p className="th-card-text">
          <i>(empty)</i>
        </p>
      )}
      {(foot || n > 1) && (
        <div className="th-card-foot">
          <span>{foot}</span>
          <span className="th-sp" />
          {n > 1 && (
            <button type="button" className="th-btn" onClick={() => setAll((v) => !v)}>
              {all ? "Show less" : "Show all " + n}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
