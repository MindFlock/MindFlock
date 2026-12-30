/** Special grid panes (ports app.js sections 17/18's logs / system-logs /
 * assistant-chat panes, plus verify watch windows and extension panes). They
 * hold grid slots and drag like session panes. Every head carries the same ✕
 * its sidebar window row has — both close the WINDOW only (a verify run
 * keeps going, a log keeps tailing). */

import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { useWsTerm } from "../../lib/wsTerm";
import { useUi } from "../../state/store";
import { useExtensions, useTestPlans } from "../../state/queries";
import { openBehaviors } from "../../lib/behaviorsFocus";
import { ExtPaneBody } from "../../extensions/ExtPaneBody";
import { closeExtPaneByKey, parseTarget, runCommand } from "../../extensions/host";
import { TODO_PANE_KEY, openTodoAsDialog } from "../../lib/todoHub";
import { selectWindow } from "../../lib/sessionActions";
import { dropSideFor } from "./layout";
import { sentinel, type DragCtx, type SpecialPaneDesc } from "./TerminalGrid";
import { Icon } from "../../icons";
import { Picker } from "../ui/Picker";
import { usePagesChunk } from "../../lib/pagesChunk";
import { liftHome } from "../home/homeOpen";

export function SpecialPane({ desc, drag }: { desc: SpecialPaneDesc; drag: DragCtx }) {
  const title = sentinel(desc.kind, (desc.kind === "ext" ? desc.extKey : desc.session) || "");
  const paneRef = useRef<HTMLElement | null>(null);

  const headDrag = {
    draggable: true,
    onDragStart: (ev: React.DragEvent) => {
      const t = ev.target as HTMLElement;
      if (t.closest("select, input, textarea, .ui-picker")) {
        ev.preventDefault();
        return;
      }
      ev.dataTransfer.setData("text/plain", title);
      ev.dataTransfer.effectAllowed = "move";
      drag.start(title);
    },
    onDragEnd: () => drag.end(),
  };
  const paneDrag = {
    onDragOver: (ev: React.DragEvent) => {
      if (!drag.dragTitle) return;
      ev.preventDefault();
      if (title === drag.dragTitle) return;
      const rect = paneRef.current!.getBoundingClientRect();
      drag.hover(title, dropSideFor(rect, ev.clientX, ev.clientY));
    },
    onDrop: (ev: React.DragEvent) => {
      ev.preventDefault();
      drag.commit();
    },
  };

  return (
    <section
      ref={paneRef as React.RefObject<HTMLElement>}
      className={
        "pane focused " +
        (desc.kind === "logs"
          ? "logs-pane"
          : desc.kind === "syslogs"
            ? "syslogs-pane"
            : desc.kind === "verify"
              ? "verify-pane"
              : desc.kind === "ext"
                ? "ext-pane"
                : desc.kind === "home"
                  ? "home-pane"
                  : "chat-pane")
      }
      data-title={title}
      // Interacting with a window pane selects it (MRU head), exactly as a
      // session pane's mousedown runs selectSession — it's what makes a
      // following Ctrl+Tab step from HERE rather than from the row selected
      // before it.
      onMouseDown={() => selectWindow(title)}
      {...paneDrag}
    >
      {desc.kind === "verify" && <VerifyBody desc={desc} headDrag={headDrag} />}
      {desc.kind === "logs" && <LogsBody headDrag={headDrag} />}
      {desc.kind === "syslogs" && <SysLogsBody headDrag={headDrag} />}
      {desc.kind === "chat" && <ChatBody headDrag={headDrag} />}
      {desc.kind === "home" && <HomeBody headDrag={headDrag} />}
      {desc.kind === "ext" && <ExtBody desc={desc} headDrag={headDrag} />}
    </section>
  );
}

type HeadDrag = {
  draggable: boolean;
  onDragStart(ev: React.DragEvent): void;
  onDragEnd(): void;
};

/** The header ✕ — the exact action the window's sidebar Windows row runs, so
 * the two controls can never drift: it closes the WINDOW, never the work
 * behind it (a verify run keeps going, an extension body is disposed through
 * the host so its keep-alive DOM goes with the slot). Wrapped in .head-tail
 * so it stays pinned to the right edge while the header scrolls. */
function CloseBtn({ desc }: { desc: Pick<SpecialPaneDesc, "kind" | "session" | "extKey"> }) {
  return (
    <div className="head-tail">
      <button
        className="act pane-close"
        type="button"
        aria-label="Close window"
        title="Close window"
        onClick={(e) => {
          e.stopPropagation();
          if (desc.kind === "verify") useUi.getState().closeVerifyPane(desc.session || "");
          else if (desc.kind === "ext") closeExtPaneByKey(desc.extKey || "");
          else useUi.getState().toggleSpecial(desc.kind);
        }}
      >
        <Icon name="x" size={14} />
      </button>
    </div>
  );
}

/** A verify run, watched. Read-only ON PURPOSE.
 *
 * `useWsTerm(..., false)` sets `disableStdin`, so this is a window you look at
 * and not one you talk to. That is the point: the run is working a checklist it
 * was given, and its answers are the artifact — typing at it mid-run would
 * produce a report about a conversation nobody can reconstruct later. If you
 * want to take over, the session is real and the pane says where it is.
 *
 * The same websocket an ordinary session pane uses, so what you see here is
 * exactly what the agent is doing, live. Closing this pane does NOT stop the
 * run: it keeps working and writes its results file, and the Behaviors card
 * (its ⋯ "Open the checking run") reopens the window for as long as the
 * session exists. */
function VerifyBody({ desc, headDrag }: { desc: SpecialPaneDesc; headDrag: HeadDrag }) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const session = desc.session || "";
  // The behaviors this run is checking: the back button flies to their card.
  const plans = useTestPlans().data?.plans;
  const planId = (plans || []).find((p) => p.run_session === session)?.id || "";
  const state = useWsTerm(
    hostRef,
    "/api/instances/" + encodeURIComponent(session) + "/terminal",
    false
  );
  return (
    <>
      <div className="pane-head" {...headDrag}>
        <span className="grip" title="Drag to move this window">
          <Icon name="grip" size={14} />
        </span>
        <span className="title">Verifying</span>
        <span className="branch">{session}</span>
        <span className="state">{state}</span>
        <div className="actions">
          {/* The way back. Watch is a ONE-WAY trip without it: the run is
              opened from the Behaviors card on the Canvas, and this pane lives in
              Terminals — so the button flies back to the card it came from
              (openBehaviors, docs/behaviors.md §4). (The head's Close closes the
              window; the run keeps going either way.) */}
          <button
            className="act verify-pane-back"
            title="Back to this Verify on the route, on the Canvas (Alt+V: the next Verify stop that needs you)"
            onClick={(e) => {
              e.stopPropagation();
              openBehaviors(planId ? { planId } : { next: true });
            }}
          >
            Behaviors
          </button>
        </div>
        <CloseBtn desc={desc} />
      </div>
      <div className="pane-body">
        <div className="pane-term" ref={hostRef} />
      </div>
    </>
  );
}

function LogsBody({ headDrag }: { headDrag: HeadDrag }) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const state = useWsTerm(hostRef, "/api/mindflock/logs", false);
  return (
    <>
      <div className="pane-head" {...headDrag}>
        <span className="grip" title="Drag to move this window">
          <Icon name="grip" size={14} />
        </span>
        <span className="title">MindFlock logs</span>
        <span className="branch">logs/mindflock-ui.log</span>
        <span className="state">{state}</span>
        <CloseBtn desc={{ kind: "logs" }} />
      </div>
      <div className="pane-body">
        <div className="pane-term" ref={hostRef} />
      </div>
    </>
  );
}

/** The Assistant's chat window.
 *
 * No state chip in the head, deliberately: the pane header carries no status
 * label for ANY window (`.pane-head .stagechip` is display:none — a session's
 * chip is written there and never rendered), because the rail row is where
 * status lives. The Assistant's row carries its agent's state like every
 * session's does — see AssistantChip. */
function ChatBody({ headDrag }: { headDrag: HeadDrag }) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const state = useWsTerm(hostRef, "/api/assistant/terminal", true);
  return (
    <>
      <div className="pane-head" {...headDrag}>
        <span className="grip" title="Drag to move this window">
          <Icon name="grip" size={14} />
        </span>
        <span className="title">Assistant</span>
        <span className="state">{state}</span>
        {/* Its standing instructions, from the window they shape (the
            sidebar bar's "Instructions" opens the same editor). */}
        <button
          id="assistant-agent-head-btn"
          className="act"
          type="button"
          title="Edit the assistant's agent file — its standing instructions"
          onClick={(e) => {
            e.stopPropagation();
            useUi.getState().openDialogFor("assistant-agent");
          }}
        >
          Instructions
        </button>
        <CloseBtn desc={{ kind: "chat" }} />
      </div>
      <div className="pane-body">
        <div className="pane-term" ref={hostRef} />
      </div>
    </>
  );
}

/** Home (components/home): one pane for every computer. Its head is the
 * grid's, so it drags and closes like any window; the thread is drawn by the
 * lazy chunk, the moment it is in (lib/pagesChunk, no Suspense). */
function HomeBody({ headDrag }: { headDrag: HeadDrag }) {
  const pages = usePagesChunk(true);
  return (
    <>
      <div className="pane-head" {...headDrag}>
        <span className="grip" title="Drag to move this window">
          <Icon name="grip" size={14} />
        </span>
        <span className="title">Home</span>
        <button type="button" className="act home-place" title="Open Home large, over the grid, from now on" onClick={liftHome}>
          Open large
        </button>
        <CloseBtn desc={{ kind: "home" }} />
      </div>
      <div className="pane-body">{pages ? <pages.HomePane /> : null}</div>
    </>
  );
}

/** An extension pane (Addon API v3). The chrome is the host's — grip, title,
 * an optional back button and the ✕ — and the body is the extension's
 * keep-alive container, adopted by ExtPaneBody. The title lives in the UI store (retitleExtPane) so an
 * extension's setTitle lands here without the host reaching into its DOM.
 *
 * The back button is the verify-pane-back precedent generalised: a surface
 * that declares `back_command` gets a button running it. It exists for the
 * same reason Verify's does — the explorer dialog has to CLOSE to open this
 * pane (it is a full-screen modal), so without it the dialog→pane flow is a
 * one-way trip. The label stays a plain "Back" because the host does not know
 * the extension's nouns; the command's palette title rides in the tooltip. */
function ExtBody({ desc, headDrag }: { desc: SpecialPaneDesc; headDrag: HeadDrag }) {
  const extKey = desc.extKey || "";
  const { data: extensions } = useExtensions();
  const { extId, surfaceId } = parseTarget(extKey);
  const ext = extensions?.find((e) => e.id === extId);
  const surface = ext?.extension.surfaces.find((s) => s.id === surfaceId && s.kind === "pane");
  const backCommand = surface?.back_command || "";
  const backTitle = ext?.extension.commands.find((c) => c.id === backCommand)?.title;
  return (
    <>
      <div className="pane-head" {...headDrag}>
        <span className="grip" title="Drag to move this window">
          <Icon name="grip" size={14} />
        </span>
        <span className="title">{desc.title}</span>
        <div className="actions">
          {extKey === TODO_PANE_KEY && (
            // The pinned To-do pane's way back (lib/todoHub): un-pins,
            // closes this pane and opens your list in Decisions.
            <button
              className="act todo-pane-unpin"
              title="Open your list in Needs you again (and stop opening it here)"
              onClick={(e) => {
                e.stopPropagation();
                closeExtPaneByKey(extKey);
                openTodoAsDialog();
              }}
            >
              Open in Needs you
            </button>
          )}
          {backCommand && (
            <button
              className="act ext-pane-back"
              title={backTitle || "Back"}
              onClick={(e) => {
                e.stopPropagation();
                void runCommand(extId, backCommand);
              }}
            >
              <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
                <path
                  d="M6.5 1.5 3 5l3.5 3.5"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
              Back
            </button>
          )}
        </div>
        <CloseBtn desc={desc} />
      </div>
      <div className="pane-body">
        <ExtPaneBody extKey={extKey} />
      </div>
    </>
  );
}

interface LogsPayload {
  sources?: Array<{ name: string; label: string }>;
  selected?: string;
  text?: string;
  size?: number;
  exists?: boolean;
  truncated?: boolean;
}

function SysLogsBody({ headDrag }: { headDrag: HeadDrag }) {
  const [sources, setSources] = useState<Array<{ name: string; label: string }>>([]);
  const [selected, setSelected] = useState("server");
  const [text, setText] = useState("Loading…");
  const [meta, setMeta] = useState("");
  const viewRef = useRef<HTMLPreElement | null>(null);

  useEffect(() => {
    let live = true;
    const load = async () => {
      let d: LogsPayload;
      try {
        d = await api<LogsPayload>("/api/logs?name=" + encodeURIComponent(selected));
      } catch {
        if (live) setMeta("error");
        return;
      }
      if (!live) return;
      setSources(d.sources || []);
      const t = d.text || (d.exists ? "(log is empty)" : "(no log file yet)");
      const view = viewRef.current;
      const atBottom = view
        ? view.scrollTop + view.clientHeight >= view.scrollHeight - 4
        : true;
      setText(t);
      if (atBottom && view) requestAnimationFrame(() => (view.scrollTop = view.scrollHeight));
      const kb = Math.round((d.size || 0) / 1024);
      setMeta(kb + " KB" + (d.truncated ? " (last 256 KB)" : ""));
    };
    load();
    // Live tail every 2s while visible; a hidden tab catches up next tick.
    const timer = setInterval(() => {
      if (!document.hidden) load();
    }, 2000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [selected]);

  return (
    <>
      <div className="pane-head" {...headDrag}>
        <span className="grip" title="Drag to move this window">
          <Icon name="grip" size={14} />
        </span>
        <span className="title">System logs</span>
        {/* A press on the picker stays off the pane head (as the select's did). */}
        <span onClick={(e) => e.stopPropagation()}>
          <Picker
            className="syslogs-source"
            label="Log"
            title="Which log to view"
            value={selected}
            onChange={(v) => {
              setText("Loading…");
              setSelected(v);
            }}
            items={sources.map((s) => ({ id: s.name, label: s.label }))}
          />
        </span>
        <span className="state">{meta}</span>
        <CloseBtn desc={{ kind: "syslogs" }} />
      </div>
      <div className="pane-body">
        <pre className="syslogs-view" ref={viewRef}>
          {text}
        </pre>
      </div>
    </>
  );
}
