/** Queue tab content (port of renderQueueInto/loadQueueInto, section 6):
 * the send/queue console — composer, auto-run flags, loop timer, usage-limit
 * hold status, and the reorderable item list with inline editing. */

import { setCapped } from "../../lib/capMap";
import { ElsewhereHint } from "../dispatch/ElsewhereHint";
import { dismissElsewhere } from "../dispatch/elsewhere";
import { noteSent } from "../../lib/tileSent";
import { sendPrompt } from "../../lib/sendPrompt";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { instApi } from "../../api/client";
import { fmtDurationShort } from "../../lib/format";
import { displayName } from "../../state/store";
import { toast } from "../../lib/toast";
import { CHECK_SESSION_LABEL, answerUnsure, checkSession, plainUnconfirmed, sendFailedLine, toastUnconfirmed, unconfirmedLine, unsureLines, type UnsureLine } from "../../lib/sendOutcome";
import type { KeptSentence, UnconfirmedSend, UnsureAction, UnsureSend } from "../../api/types";
import { heldQueuedText, heldWasQueued, isHeldRefusal } from "../../lib/heldOffline";
import { dropIndex, hoverSlot, reorderItems } from "./queueDnd";
import { promptsFromFile } from "./queueImport";
import { useHubComposer } from "../hub/HubAttach";
import { Icon, type IconName } from "../../icons";
import { useExperiment } from "../../lib/experiments";

interface QueueItem {
  id: string;
  text: string;
}

interface QueueStatePayload {
  items?: QueueItem[];
  enabled?: boolean;
  loop?: boolean;
  loop_interval?: number | string;
  last_sent?: number;
  wait_for_limit?: boolean;
  limited_until?: number;
  /** The newest send that couldn't be confirmed (lib/sendOutcome). */
  unconfirmed?: UnconfirmedSend | null;
  /** The item held because it may not have reached the agent, and the
   * person's sentences kept in no queue: each with Send again / It arrived. */
  unsure?: UnsureSend | null;
  kept?: KeptSentence[];
}

const queueCache = new Map<string, QueueStatePayload>();
/** Queues kept for an instant repaint; a session past these fetches again. */
export const QUEUE_CACHE_MAX = 48;

/** The composer's keys: Ctrl/⌘+Enter sends now, Alt+Enter adds to the queue;
 * a plain Enter is a newline (prompts are often several lines). */
export function composerKey(e: {
  key: string;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
  shiftKey?: boolean;
}): "send" | "add" | null {
  if (e.key !== "Enter" || e.shiftKey) return null;
  if ((e.ctrlKey || e.metaKey) && !e.altKey) return "send";
  if (e.altKey && !e.ctrlKey && !e.metaKey) return "add";
  return null;
}

function qApi<T = QueueStatePayload>(title: string, path: string, opts?: RequestInit & { json?: unknown }) {
  return instApi<T>(title, path, opts);
}

export function QueueTab({ title, active }: { title: string; active: boolean }) {
  const [state, setState] = useState<QueueStatePayload | null>(queueCache.get(title) || null);
  const [draft, setDraft] = useState("");
  const draftBox = useRef<HTMLTextAreaElement | null>(null);
  // Shared files in this box: file: picker, paperclip, pasted files (HubAttach).
  const hubc = useHubComposer({ box: draftBox, value: draft, setValue: setDraft, title });
  const [editing, setEditing] = useState<{ id: string; value: string } | null>(null);
  // Drag-and-drop reorder: the id in flight and the insertion slot the pointer
  // is over (0..items.length). A ref mirrors the drag so the poll can't yank
  // the list out from under the pointer mid-drag.
  const [dragId, setDragId] = useState<string | null>(null);
  const [dropSlot, setDropSlot] = useState<number | null>(null);
  const draggingRef = useRef(false);
  // Inline "add above/below" composer: the slot the new prompt goes into.
  const [inserting, setInserting] = useState<{ index: number; value: string } | null>(null);
  // A file (not a queue row) is being dragged over the tab.
  const [fileHover, setFileHover] = useState(false);
  // A Send now / Add to queue in flight: both buttons disable and the keys
  // are ignored, so a double click or a second Ctrl+Enter can't send the same
  // prompt twice. The ref guards within one tick, the state paints it.
  const [sending, setSending] = useState(false);
  const sendingRef = useRef(false);
  // The first load failed (nothing cached to show): say so, with a Retry.
  const [loadFailed, setLoadFailed] = useState(false);

  const reload = useCallback(async () => {
    if (draggingRef.current) return; // don't reshuffle rows under a drag
    try {
      const st = await qApi(title, "/queue");
      setCapped(queueCache, title, st, QUEUE_CACHE_MAX);
      setState((prev) => (JSON.stringify(prev) === JSON.stringify(st) ? prev : st));
      setLoadFailed(false);
    } catch {
      /* keep the last render on error */
      setLoadFailed(true);
    }
  }, [title]);

  const mutate = useCallback(
    async (path: string, opts?: RequestInit & { json?: unknown }): Promise<boolean> => {
      try {
        const st = await qApi(title, path, opts);
        setCapped(queueCache, title, st, QUEUE_CACHE_MAX);
        setState(st);
        return true;
      } catch (err) {
        toast("Queue update failed: " + ((err as Error).message || ""));
        return false;
      }
    },
    [title]
  );

  const flags = (f: Record<string, unknown>) => mutate("/queue/flags", { json: f });

  // Send again / It arrived on a sentence that may not have reached the
  // agent: the answer comes back as the queue's state.
  const [answering, setAnswering] = useState(false);
  const answer = async (u: UnsureLine, op: UnsureAction["op"]) => {
    setAnswering(true);
    try {
      const st = (await answerUnsure(title, u, op)) as QueueStatePayload;
      if (st && typeof st === "object" && "items" in st) {
        setCapped(queueCache, title, st, QUEUE_CACHE_MAX);
        setState(st);
      } else reload();
    } catch (err) {
      toast(sendFailedLine(err));
      reload();
    } finally {
      setAnswering(false);
    }
  };

  // Revalidate on activation + refresh every 15s while active.
  useEffect(() => {
    if (!active) return;
    reload();
    const t = setInterval(() => {
      if (!document.hidden) reload();
    }, 15000);
    return () => clearInterval(t);
  }, [active, reload]);

  // Every hook before the Loading… return below: a hook called only once
  // the queue has arrived throws React #310 on that render.
  const loopsExperiment = useExperiment("loops");

  if (!state) {
    return loadFailed ? (
      <div className="queue-loading muted" role="alert">
        Couldn't load the queue.{" "}
        <button type="button" className="btn btn-secondary btn-sm queue-retry" onClick={() => void reload()}>
          Try again
        </button>
      </div>
    ) : (
      <div className="queue-loading muted">Loading…</div>
    );
  }

  const items = state.items || [];
  const enabled = state.enabled !== false;
  const loop = !!state.loop;
  const loopInterval = Math.max(0, parseInt(String(state.loop_interval ?? 0), 10) || 0);
  // Loop and "every N min" are Settings › Experimental › Queue loops; a queue
  // that already loops keeps its controls, so it can always be stopped.
  const loopsOn = loopsExperiment || loop;
  const lastSent = state.last_sent ? state.last_sent * 1000 : 0;
  const waitLimit = state.wait_for_limit !== false;
  const limitedUntil = state.limited_until ? state.limited_until * 1000 : 0;
  const limitMs = limitedUntil - Date.now();

  let statusCls = "queue-status muted";
  let statusText: string;
  let statusIcon: IconName | null = null;
  if (limitMs > 0 && waitLimit) {
    statusCls = "queue-status queue-limited";
    statusIcon = "st-waiting";
    statusText = "Usage limit reached · auto-resumes in " + fmtDurationShort(limitMs);
  } else if (limitMs > 0) {
    statusCls = "queue-status queue-stopped";
    statusIcon = "st-paused";
    statusText =
      "Usage limit reached · queue stopped (turn on “Wait out usage limits” to auto-resume)";
  } else if (!items.length) {
    statusText = "Queue is empty — add prompts above and they auto-run when the agent is idle.";
  } else if (!enabled) {
    statusText = items.length + " queued · auto-run is OFF (turn it on above to send)";
  } else if (loop && loopInterval > 0) {
    const nextMs = lastSent ? lastSent + loopInterval * 60000 - Date.now() : 0;
    statusText =
      nextMs > 0
        ? `${items.length} queued · loops every ${loopInterval} min · next send in ${fmtDurationShort(nextMs)}`
        : `${items.length} queued · loops every ${loopInterval} min · sends when idle`;
  } else {
    statusText = loop
      ? items.length + " queued · next sends when idle, then re-queues (loop)"
      : items.length + " queued · next sends automatically when idle";
  }

  /** Run one Send now / Add to queue, unless one is already in flight. */
  const once = async (go: () => Promise<void>) => {
    if (sendingRef.current) return;
    sendingRef.current = true;
    setSending(true);
    try {
      await go();
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  };
  const send = () => once(sendText);
  const add = () => once(addText);

  const sendText = async () => {
    const text = draft.trim();
    if (!text) return;
    dismissElsewhere(title, text); // sent here anyway: the hint is not shown again for it
    try {
      const r = (await qApi(title, "/send", { json: { text } })) as {
        hub_note?: string;
        unconfirmed?: boolean;
      } | null;
      setDraft("");
      noteSent(title, text); // its tile says "You sent: …", with Move it…
      // Typed but never seen in the agent's box: say so, with the one action.
      if (r?.unconfirmed) toastUnconfirmed(title);
      // A code to nothing went as typed: say so (lib/hub).
      else toast(r?.hub_note ? "Sent to " + displayName(title) + " — " + r.hub_note : "Sent to " + displayName(title));
      reload();
    } catch (err) {
      // Held offline after a crash: the server queued it, sent after Start.
      if (isHeldRefusal(err)) {
        setDraft("");
        toast(heldQueuedText(displayName(title), heldWasQueued(err)));
        reload();
        return;
      }
      toast(sendFailedLine(err));
      reload();
    }
  };
  const addText = async () => {
    const text = draft.trim();
    if (!text) return;
    dismissElsewhere(title, text);
    try {
      const st: QueueStatePayload & { hub_note?: string } = await qApi(title, "/queue", { json: { text } });
      setCapped(queueCache, title, st, QUEUE_CACHE_MAX);
      setDraft("");
      setState(st);
      if (st.hub_note) toast(st.hub_note);
    } catch (err) {
      toast("Queue failed: " + ((err as Error).message || ""));
    }
  };

  /** ✕ on a queued prompt: gone at once, with an Undo that puts the same
   * words back in the same place. */
  const remove = async (it: QueueItem, index: number) => {
    if (!(await mutate("/queue?item=" + encodeURIComponent(it.id), { method: "DELETE" }))) return;
    toast("Removed from the queue", {
      action: {
        label: "Undo",
        ariaLabel: "Undo removing the queued prompt",
        onClick: () => void mutate("/queue", { json: { text: it.text, index } }),
      },
    });
  };

  const saveEdit = () => {
    if (!editing) return;
    const t = editing.value.trim();
    if (!t) return;
    setEditing(null);
    mutate("/queue/edit", { json: { id: editing.id, text: t } });
  };

  const saveInsert = () => {
    if (!inserting) return;
    const t = inserting.value.trim();
    if (!t) return;
    const at = inserting.index;
    setInserting(null);
    mutate("/queue", { json: { text: t, index: at } });
  };

  /** Dropped file(s) → one queued prompt per CSV row / text line, appended to
   * the end of the queue in one bulk call. */
  const importFiles = async (files: FileList) => {
    const texts: string[] = [];
    for (const f of Array.from(files)) {
      try {
        texts.push(...promptsFromFile(f.name, await f.text()));
      } catch {
        toast("Could not read " + f.name);
      }
    }
    if (!texts.length) {
      toast("No prompts found in the dropped file", { error: true });
      return;
    }
    try {
      const st = await qApi<QueueStatePayload & { added?: number; skipped?: number }>(
        title,
        "/queue",
        { json: { texts } }
      );
      setCapped(queueCache, title, st, QUEUE_CACHE_MAX);
      setState(st);
      const added = st.added ?? texts.length;
      toast(
        "Queued " +
          added +
          (added === 1 ? " prompt" : " prompts") +
          (st.skipped ? " — " + st.skipped + " skipped (queue full)" : "")
      );
    } catch (err) {
      toast("Queue failed: " + ((err as Error).message || ""));
    }
  };

  const endDrag = () => {
    draggingRef.current = false;
    setDragId(null);
    setDropSlot(null);
  };

  const finishDrop = () => {
    const id = dragId;
    const slot = dropSlot;
    endDrag();
    if (!id || slot == null) return;
    const from = items.findIndex((x) => x.id === id);
    if (from < 0) return;
    const to = dropIndex(from, slot);
    if (to == null) return; // dropped back onto its own edges
    // Optimistic: settle the row where it was dropped, then let the server
    // response (via mutate) confirm the order.
    const optimistic = { ...state, items: reorderItems(items, from, to) };
    setCapped(queueCache, title, optimistic, QUEUE_CACHE_MAX);
    setState(optimistic);
    mutate("/queue/reorder", { json: { id, index: to } });
  };

  return (
    <div
      className={"queue-console" + (fileHover ? " file-hover" : "")}
      onDragOver={(e) => {
        // Files only — internal row drags carry dragId and are handled per row.
        if (dragId || !e.dataTransfer.types.includes("Files")) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = "copy";
        setFileHover(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setFileHover(false);
      }}
      onDrop={(e) => {
        if (!fileHover) return;
        e.preventDefault();
        setFileHover(false);
        if (e.dataTransfer.files?.length) void importFiles(e.dataTransfer.files);
      }}
    >
      <div className="queue-pop-head">
        <span className="queue-pop-title">{displayName(title)}</span>
        <span className="queue-pop-sub muted">
          Send a prompt now, or queue prompts to auto-run when the agent goes idle — the run keeps
          going unattended and resumes when usage limits reset. Drop a .csv or .txt file anywhere
          here to queue every row as its own prompt.
        </span>
      </div>
      <div
        className="queue-input-wrap"
        data-hub-drop={hubc.dropping ? "" : undefined}
        onDragOver={hubc.onDragOver}
        onDragLeave={hubc.onDragLeave}
        onDrop={hubc.onDrop}
      >
      {hubc.popup}
      {hubc.chips}
      <textarea
        ref={draftBox}
        className="queue-input"
        rows={3}
        placeholder="Type a prompt — Add to queue (Alt+Enter), or Send now (Ctrl+Enter)"
        aria-label={"Prompt for " + displayName(title)}
        value={draft}
        onChange={(e) => {
          setDraft(e.target.value);
          hubc.onInput(e.target);
        }}
        onPaste={hubc.onPaste}
        onKeyDown={(e) => {
          if (hubc.onKeyDown(e)) return;
          const k = composerKey(e);
          if (!k) return;
          e.preventDefault();
          e.stopPropagation();
          void (k === "send" ? send() : add());
        }}
      />
      </div>
      <ElsewhereHint
        here={title}
        text={draft}
        onSendThere={(other) => {
          const text = draft.trim();
          void sendPrompt(other, text).then((ok) => {
            if (ok) setDraft((d) => (d.trim() === text ? "" : d));
          });
        }}
      />
      <div className="queue-actions">
        {hubc.attach}
        <button className="btn btn-secondary queue-send" type="button" title="Send now (Ctrl+Enter)" disabled={sending} onClick={send}>
          Send now
        </button>
        <button className="btn btn-primary queue-add" type="button" title="Add to queue (Alt+Enter)" disabled={sending} onClick={add}>
          Add to queue
        </button>
      </div>
      <div className="queue-flags">
        <label>
          <input
            type="checkbox"
            className="queue-enabled"
            checked={enabled}
            onChange={(e) => flags({ enabled: e.target.checked })}
          />{" "}
          Auto-run queue when idle
        </label>
        {loopsOn && (
          <>
            <label title="Re-queue each sent prompt so a single self-improving prompt cycles forever">
              <input
                type="checkbox"
                className="queue-loop"
                checked={loop}
                onChange={(e) => flags({ loop: e.target.checked })}
              />{" "}
              Loop (keep re-running)
            </label>
            <label
              className={"queue-loop-timer" + (loop ? "" : " disabled")}
              title="With Loop on, only re-send every N minutes (0 = re-send as soon as the agent is idle)"
            >
              every{" "}
              <input
                type="number"
                className="queue-loop-interval"
                min={0}
                max={1440}
                step={1}
                defaultValue={loopInterval}
                disabled={!loop}
                onChange={(e) => {
                  let n = parseInt(e.target.value, 10);
                  if (!(n >= 0)) n = 0;
                  if (n > 1440) n = 1440;
                  flags({ loop_interval: n });
                }}
              />{" "}
              min
            </label>
          </>
        )}
        <label title="When the agent hits its usage limit, wait out the window and auto-resume the moment it resets. Turn off to stop the queue when limited instead of waiting.">
          <input
            type="checkbox"
            className="queue-wait"
            checked={waitLimit}
            onChange={(e) => flags({ wait_for_limit: e.target.checked })}
          />{" "}
          Wait out usage limits (auto-resume on reset)
        </label>
      </div>
      <div className="queue-list">
        <div className={statusCls}>
          {statusIcon && <><Icon name={statusIcon} size={12} />{" "}</>}{statusText}
        </div>
        {unsureLines(state).map((u) => (
          <div key={u.key} className="queue-status queue-unconfirmed queue-unsure" role="status">
            <span aria-hidden="true">◌ </span>
            {u.words}{" "}
            {u.actions.map((a) => (
              <button key={a.op} type="button" className="btn btn-secondary btn-sm" disabled={answering} onClick={() => answer(u, a.op)}>
                {a.label}
              </button>
            ))}
          </div>
        ))}
        {plainUnconfirmed(state) ? (
          <div className="queue-status queue-unconfirmed" role="status">
            <span aria-hidden="true">◌ </span>
            {unconfirmedLine(plainUnconfirmed(state)!)}{" "}
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => checkSession(title)}>
              {CHECK_SESSION_LABEL}
            </button>
          </div>
        ) : null}
        {items.map((it, i) => (
          <Fragment key={it.id}>
            {inserting?.index === i && (
              <InsertComposer
                value={inserting.value}
                onChange={(v) => setInserting({ index: i, value: v })}
                onSave={saveInsert}
                onCancel={() => setInserting(null)}
              />
            )}
          <div
            className={
              "queue-item" +
              (i === 0 ? " queue-next" : "") +
              (editing?.id === it.id ? " editing" : "") +
              (dragId === it.id ? " dragging" : "") +
              (dragId && dropSlot === i ? " drop-before" : "") +
              (dragId && i === items.length - 1 && dropSlot === items.length ? " drop-after" : "")
            }
            data-item-id={it.id}
            onDragOver={(e) => {
              if (!dragId) return;
              e.preventDefault();
              e.dataTransfer.dropEffect = "move";
              const rect = e.currentTarget.getBoundingClientRect();
              setDropSlot(hoverSlot(i, e.clientY - rect.top, rect.height));
            }}
            onDrop={(e) => {
              e.preventDefault();
              finishDrop();
            }}
          >
            <span
              className="qi-drag"
              title="Drag to reorder"
              draggable
              onDragStart={(e) => {
                const row = (e.currentTarget as HTMLElement).closest(".queue-item");
                if (row) e.dataTransfer.setDragImage(row, 16, 16);
                e.dataTransfer.effectAllowed = "move";
                e.dataTransfer.setData("text/plain", it.id);
                draggingRef.current = true;
                setDragId(it.id);
              }}
              onDragEnd={endDrag}
            >
              <Icon name="grip" size={14} />
            </span>
            <span className="queue-item-pos" title={i === 0 ? "Sends next" : "Position " + (i + 1)}>
              {i === 0 ? <Icon name="play" size={12} /> : String(i + 1)}
            </span>
            {editing?.id === it.id ? (
              <div className="queue-item-edit">
                <textarea
                  autoFocus
                  rows={Math.min(10, Math.max(3, editing.value.split("\n").length + 1))}
                  value={editing.value}
                  onChange={(e) => setEditing({ id: it.id, value: e.target.value })}
                />
                <div className="queue-item-edit-btns">
                  <button type="button" className="btn btn-secondary btn-sm qi-cancel" onClick={() => { setEditing(null); reload(); }}>
                    Cancel
                  </button>
                  <button type="button" className="btn btn-primary btn-sm qi-save" onClick={saveEdit}>
                    Save
                  </button>
                </div>
              </div>
            ) : (
              <>
                <span
                  className="queue-item-text"
                  title="Double-click to edit"
                  onDoubleClick={() => setEditing({ id: it.id, value: it.text })}
                >
                  {it.text}
                </span>
                <span className="queue-item-ctrls">
                  <button
                    type="button"
                    className="qi-send"
                    aria-label={"Send prompt " + (i + 1) + " now"}
                    title="Send this prompt now — skips the idle wait, cooldowns and any usage-limit hold"
                    onClick={async () => {
                      try {
                        const st = await qApi(title, "/queue/send_now", { json: { id: it.id } });
                        setCapped(queueCache, title, st, QUEUE_CACHE_MAX);
                        setState(st);
                        const sentAt = Date.now() / 1000 - 30;
                        const unc = (st as QueueStatePayload | null)?.unconfirmed;
                        if (unc && unc.at >= sentAt) toastUnconfirmed(title);
                        else toast("Sent to " + displayName(title));
                      } catch (err) {
                        toast("Send failed: " + ((err as Error).message || ""));
                      }
                    }}
                  >
                    <Icon name="play" size={12} />
                  </button>
                  <button
                    type="button"
                    className="qi-edit"
                    aria-label={"Edit prompt " + (i + 1)}
                    title="Edit"
                    onClick={() => setEditing({ id: it.id, value: it.text })}
                  >
                    ✎
                  </button>
                  <button
                    type="button"
                    className="qi-add-above"
                    aria-label={"Add a prompt above prompt " + (i + 1)}
                    title="Add a prompt above this one"
                    onClick={() => setInserting({ index: i, value: "" })}
                  >
                    +↑
                  </button>
                  <button
                    type="button"
                    className="qi-add-below"
                    aria-label={"Add a prompt below prompt " + (i + 1)}
                    title="Add a prompt below this one"
                    onClick={() => setInserting({ index: i + 1, value: "" })}
                  >
                    +↓
                  </button>
                  <button
                    type="button"
                    className="qi-del"
                    aria-label={"Remove prompt " + (i + 1)}
                    title="Remove (Undo in the toast)"
                    onClick={() => void remove(it, i)}
                  >
                    <Icon name="x" size={12} />
                  </button>
                </span>
              </>
            )}
          </div>
          </Fragment>
        ))}
        {inserting && inserting.index >= items.length && (
          <InsertComposer
            value={inserting.value}
            onChange={(v) => setInserting({ index: inserting.index, value: v })}
            onSave={saveInsert}
            onCancel={() => setInserting(null)}
          />
        )}
        {items.length > 0 && (
          <button type="button" className="btn btn-ghost btn-broken queue-clear" onClick={() => mutate("/queue", { method: "DELETE" })}>
            Clear all
          </button>
        )}
      </div>
    </div>
  );
}

/** Inline composer a +↑/+↓ button opens in place: a new prompt written at the
 * exact slot it will occupy, styled like the row editor so the list reads as
 * one column. */
function InsertComposer({
  value,
  onChange,
  onSave,
  onCancel,
}: {
  value: string;
  onChange(v: string): void;
  onSave(): void;
  onCancel(): void;
}) {
  return (
    <div className="queue-item queue-item-insert">
      <span className="queue-item-pos" title="New prompt goes here">
        +
      </span>
      <div className="queue-item-edit">
        <textarea
          autoFocus
          rows={Math.min(10, Math.max(3, value.split("\n").length + 1))}
          placeholder="New prompt for this spot…"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") onCancel();
          }}
        />
        <div className="queue-item-edit-btns">
          <button type="button" className="btn btn-secondary btn-sm qi-cancel" onClick={onCancel}>
            Cancel
          </button>
          <button type="button" className="btn btn-primary btn-sm qi-save" onClick={onSave}>
            Add here
          </button>
        </div>
      </div>
    </div>
  );
}
