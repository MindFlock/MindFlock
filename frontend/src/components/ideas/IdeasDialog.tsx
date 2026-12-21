/** Ideas (backend core/idea_backlog.py, docs/web-ui.md "Ideas"): a backlog
 * of ideas MindFlock starts by itself, one at a time, when there are free
 * cycles. Opened from the top bar's Ideas and the palette's "Ideas…"
 * (dialog "ideas"). The box on top adds (Enter; Shift+Enter is a new line;
 * a paste of several lines asks "Add as N ideas?" inline — the desktop app
 * has no window.confirm). The status line says what the picker is doing now,
 * in its own words. The list: drag or ↑/↓ to reorder the waiting ones,
 * Start now, Delete; a Running chip opens its session. Settings at the
 * bottom. Refetched on the bus's `ideas.changed`. */

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryClient } from "../../state/queries";
import { displayName, useUi } from "../../state/store";
import { selectSession } from "../../lib/sessionActions";
import { errorPop } from "../../lib/errorPop";
import { errMsg } from "../../lib/format";
import { toast } from "../../lib/toast";
import { DialogHead, Modal } from "../Modal";
import {
  IDEAS_KEY,
  IDEAS_PATH,
  dropId,
  headLine,
  ideasRefreshOn,
  moveId,
  pasteSplitCount,
  splitPaste,
  splitQuestion,
  statusChip,
  tally,
  type Idea,
  type IdeaSettings,
  type IdeasListing,
} from "./ideaWords";
import "./IdeasDialog.css";

const refresh = () => queryClient.invalidateQueries({ queryKey: IDEAS_KEY });

async function call<T = unknown>(path: string, method: string, json?: unknown): Promise<T | null> {
  try {
    return await api<T>(path, { method, ...(json === undefined ? {} : { json }) });
  } catch (err) {
    errorPop("Ideas", errMsg(err));
    return null;
  } finally {
    void refresh();
  }
}

export function IdeasDialog() {
  const open = useUi((s) => s.openDialog === "ideas");
  if (!open) return null;
  return <IdeasPanel />;
}

function IdeasPanel() {
  const close = () => useUi.getState().closeDialog();
  const { data, error, isLoading } = useQuery({
    queryKey: IDEAS_KEY,
    queryFn: () => api<IdeasListing>(IDEAS_PATH),
    // The status line moves with usage and memory, not only with edits.
    refetchInterval: 30_000,
    retry: false,
  });
  useEffect(() => {
    const ev = window.mindflock?.events;
    if (!ev) return;
    return ev.subscribe("*", (env) => {
      if (ideasRefreshOn(env?.event)) void refresh();
    });
  }, []);

  const ideas = data?.ideas ?? [];
  const waiting = ideas.filter((i) => i.status === "waiting");
  const waitingIds = waiting.map((i) => i.id);

  const reorder = (ids: string[]) => {
    if (ids.join() === waitingIds.join()) return;
    // Show the new order at once; the answer (and the bus) confirm it.
    queryClient.setQueryData<IdeasListing>(IDEAS_KEY, (old) =>
      old
        ? {
            ...old,
            ideas: [
              ...old.ideas.filter((i) => i.status === "started"),
              ...ids.map((id) => old.ideas.find((i) => i.id === id)).filter((i): i is Idea => !!i),
              ...old.ideas.filter((i) => i.status === "done" || i.status === "dropped"),
            ],
          }
        : old
    );
    void call(IDEAS_PATH + "/reorder", "POST", { ids });
  };

  return (
    <Modal id="ideas-dialog" onClose={close}>
      <div id="ideas-panel">
        <DialogHead
          title="Ideas"
          meta={
            <span className="muted" id="ideas-total">
              {tally(ideas)}
            </span>
          }
          onClose={close}
          closeId="ideas-close"
        />
        <AddBox />
        <p id="ideas-status" className={"ideas-status" + (data?.ready ? " is-ready" : "")} aria-live="polite">
          {isLoading ? "Loading…" : headLine(data)}
        </p>
        {error && <p className="error">{(error as Error).message}</p>}
        {!isLoading && !error && !ideas.length && (
          <p className="muted" id="ideas-empty">
            No ideas yet. Type one above — anything you'd like built some day. It starts by itself when there's room.
          </p>
        )}
        <ul id="ideas-list" className="ideas-list">
          {ideas.map((idea) => (
            <IdeaRow
              key={idea.id}
              idea={idea}
              waitingIds={waitingIds}
              onReorder={reorder}
            />
          ))}
        </ul>
        {data?.settings && <SettingsRow settings={data.settings} />}
      </div>
    </Modal>
  );
}

function AddBox() {
  const [text, setText] = useState("");
  const [split, setSplit] = useState<{ text: string; n: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLTextAreaElement | null>(null);
  useEffect(() => ref.current?.focus(), []);

  const add = async (texts: string[]) => {
    const clean = texts.map((t) => t.trim()).filter(Boolean);
    if (!clean.length || busy) return;
    setBusy(true);
    const r = await call<{ ideas: Idea[] }>(IDEAS_PATH, "POST", clean.length === 1 ? { text: clean[0] } : { texts: clean });
    setBusy(false);
    if (r) {
      setText("");
      setSplit(null);
      toast(clean.length === 1 ? "Idea added" : clean.length + " ideas added");
      ref.current?.focus();
    }
  };

  return (
    <div className="ideas-add">
      <textarea
        ref={ref}
        id="ideas-input"
        rows={3}
        value={text}
        placeholder="An idea for later… (Enter adds it, Shift+Enter for a new line)"
        aria-label="New idea"
        onChange={(e) => setText(e.target.value)}
        onPaste={(e) => {
          const pasted = e.clipboardData.getData("text");
          const n = pasteSplitCount(pasted);
          if (!n || text.trim()) return; // one line, or pasting into a draft: as typed
          e.preventDefault();
          setText(pasted);
          setSplit({ text: pasted, n });
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            if (split && split.text === text) void add(splitPaste(text));
            else void add([text]);
          }
        }}
      />
      {split && split.text === text && (
        <div className="ideas-split" role="group" aria-label="Pasted several lines">
          <span>{splitQuestion(split.n)}</span>
          <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void add(splitPaste(text))}>
            Add {split.n} ideas
          </button>
          <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => void add([text])}>
            Keep as one
          </button>
        </div>
      )}
    </div>
  );
}

function IdeaRow({ idea, waitingIds, onReorder }: { idea: Idea; waitingIds: string[]; onReorder: (ids: string[]) => void }) {
  const [over, setOver] = useState(false);
  const chip = statusChip(idea, displayName);
  const isWaiting = idea.status === "waiting";
  const pos = waitingIds.indexOf(idea.id);
  const start = async () => {
    const r = await call<{ session: string }>(IDEAS_PATH + "/" + encodeURIComponent(idea.id) + "/start", "POST");
    if (r?.session) toast("Started " + displayName(r.session));
  };
  const openSession = () => {
    if (!idea.session) return;
    useUi.getState().closeDialog();
    selectSession(idea.session);
  };
  return (
    <li
      className={"idea-row idea-" + idea.status + (over ? " is-over" : "")}
      data-id={idea.id}
      draggable={isWaiting}
      onDragStart={(e) => {
        e.dataTransfer.setData("text/x-idea", idea.id);
        e.dataTransfer.effectAllowed = "move";
      }}
      onDragOver={(e) => {
        if (!isWaiting || !e.dataTransfer.types.includes("text/x-idea")) return;
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        setOver(false);
        const id = e.dataTransfer.getData("text/x-idea");
        if (id && isWaiting) onReorder(dropId(waitingIds, id, idea.id));
      }}
    >
      {isWaiting ? (
        <span className="idea-moves">
          <button type="button" className="btn btn-ghost btn-sm idea-move" title="Move up" aria-label="Move up" disabled={pos <= 0} onClick={() => onReorder(moveId(waitingIds, idea.id, -1))}>
            ↑
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm idea-move"
            title="Move down"
            aria-label="Move down"
            disabled={pos < 0 || pos >= waitingIds.length - 1}
            onClick={() => onReorder(moveId(waitingIds, idea.id, 1))}
          >
            ↓
          </button>
        </span>
      ) : (
        <span className="idea-moves" aria-hidden="true" />
      )}
      <span className="idea-main">
        <span className="idea-text">{idea.text}</span>
        {idea.note && <span className="idea-note muted">{idea.note}</span>}
      </span>
      {chip.kind === "running" && idea.session_open ? (
        <button type="button" className={"btn btn-ghost btn-sm idea-chip is-" + chip.kind} title="Open this session" onClick={openSession}>
          {chip.label}
        </button>
      ) : (
        <span className={"idea-chip is-" + chip.kind}>{chip.label}</span>
      )}
      <span className="idea-acts">
        {isWaiting && (
          <button type="button" className="btn btn-primary btn-sm idea-start" title="Start it now, whatever the usage" onClick={() => void start()}>
            Start now
          </button>
        )}
        {(idea.status === "done" || idea.status === "dropped") && (
          <button
            type="button"
            className="btn btn-ghost btn-sm idea-again"
            title="Put it back in line"
            onClick={() => void call(IDEAS_PATH + "/" + encodeURIComponent(idea.id), "PATCH", { status: "waiting" })}
          >
            Again
          </button>
        )}
        <button
          type="button"
          className="btn btn-ghost btn-sm idea-delete"
          title="Delete this idea (its session, if any, is not touched)"
          onClick={() => void call(IDEAS_PATH + "/" + encodeURIComponent(idea.id), "DELETE")}
        >
          Delete
        </button>
      </span>
    </li>
  );
}

function SettingsRow({ settings }: { settings: IdeaSettings }) {
  const put = (patch: Partial<IdeaSettings>) => void call(IDEAS_PATH + "/settings", "PUT", patch);
  return (
    <div className="ideas-settings" id="ideas-settings">
      <label className="ideas-auto">
        <input type="checkbox" checked={settings.auto} onChange={(e) => put({ auto: e.target.checked })} />
        Pick up ideas by myself
      </label>
      <NumberField label="5-hour window under" suffix="%" value={settings.session_limit} min={1} max={100} onSave={(v) => put({ session_limit: v })} />
      <NumberField label="Week under" suffix="%" value={settings.weekly_limit} min={1} max={100} onSave={(v) => put({ weekly_limit: v })} />
      <NumberField label="At once" value={settings.max_running} min={1} max={10} onSave={(v) => put({ max_running: v })} />
    </div>
  );
}

/** A small number box saved when you leave it (or press Enter); a value out
 * of range snaps back. */
function NumberField({
  label,
  suffix,
  value,
  min,
  max,
  onSave,
}: {
  label: string;
  suffix?: string;
  value: number;
  min: number;
  max: number;
  onSave: (v: number) => void;
}) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);
  const commit = () => {
    const v = Math.round(Number(draft));
    if (!Number.isFinite(v) || v < min || v > max) {
      setDraft(String(value));
      return;
    }
    if (v !== value) onSave(v);
  };
  return (
    <label className="ideas-num">
      {label}
      <input
        type="number"
        min={min}
        max={max}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        }}
      />
      {suffix}
    </label>
  );
}
