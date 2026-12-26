/** Settings › Health › System logs (a drill-in, SPEC §9.3; the screen key
 * stays "logs"): a read-only tail of the server / ingestion log on one card —
 * which log, follow it (every 3 s), Refresh, Copy log, the file's path (reveal
 * or copy), and Open as pane when Experimental › Logs as a pane is on — then
 * the first-start report. */

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../../api/client";
import { copyText } from "../../../lib/clipboard";
import { toast } from "../../../lib/toast";
import type { ScreenProps } from "../SettingsDialog";
import { useSetup } from "../../setup/useSetup";
import { InfoTip } from "../../InfoTip";
import { useExperiment } from "../../../lib/experiments";
import { Button, btnClass } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import { ChoiceControl } from "../rows";
import "./connections.css";

/** Reveal-in-file-manager bridge — present only inside the desktop shell. */
function shellShowItem(): ((p: string) => Promise<{ ok?: boolean }>) | undefined {
  return (window as unknown as { mfshell?: { showItem?: (p: string) => Promise<{ ok?: boolean }> } })
    .mfshell?.showItem;
}

interface LogsPayload {
  sources?: Array<{ name: string; label: string; path?: string }>;
  selected?: string;
  text?: string;
  size?: number;
  exists?: boolean;
  truncated?: boolean;
}

/** What the log pane shows: the last good text, else why there is none. */
export function logViewText(text: string | null, exists: boolean, failed: boolean): string {
  if (text === null) return failed ? "" : "Loading…";
  return text || (exists ? "(log is empty)" : "(no log file yet)");
}

export function SystemLogs({ onOpenSysLogsPane }: ScreenProps) {
  // "Open as pane": Settings › Experimental › Logs as a pane.
  const asPane = useExperiment("logs-pane");
  const [sources, setSources] = useState<Array<{ name: string; label: string; path?: string }>>([]);
  const [selected, setSelected] = useState("server");
  /** The last log text that loaded (null = none yet). A failed refresh keeps
   *  it on screen and says so on its own line, instead of replacing the log
   *  with the error — and Copy log only ever copies a real log. */
  const [text, setText] = useState<string | null>(null);
  /** The log file exists (an empty text then reads "(log is empty)"). */
  const [exists, setExists] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [meta, setMeta] = useState("");
  const [path, setPath] = useState("");
  const [follow, setFollow] = useState(false);
  const viewRef = useRef<HTMLPreElement | null>(null);

  const revealPath = useCallback(async () => {
    if (!path) return;
    // Only the Electron shell bridge can open the file manager on the machine
    // the USER is at. A server-side open would run wherever the server lives
    // (e.g. WSL while the user is on Windows in a browser) — the wrong machine —
    // so everywhere else we copy the path, which is always useful.
    const show = shellShowItem();
    if (show) {
      try {
        const r = await show(path);
        if (r && r.ok !== false) return;
      } catch {
        /* fall through to copy */
      }
    }
    // Select the visible path too: it's unmistakable feedback that the click
    // registered, and lets the user Ctrl+C manually if the clipboard API is
    // blocked in their context (some browsers over plain http).
    const el = document.getElementById("logs-path");
    if (el) {
      const sel = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(el);
      sel?.removeAllRanges();
      sel?.addRange(range);
    }
    let ok = false;
    try {
      ok = await copyText(path);
    } catch {
      /* clipboard blocked — the selection above is the fallback */
    }
    toast(ok ? "Log path copied — paste it anywhere" : "Path selected — press Ctrl+C to copy");
  }, [path]);

  const copyLog = useCallback(async () => {
    if (!text) return; // nothing loaded yet (or an empty log): nothing to copy
    const ok = await copyText(text);
    toast(ok ? "Log copied to clipboard" : "Copy failed");
  }, [text]);

  const load = useCallback(async () => {
    let d: LogsPayload;
    try {
      d = await api<LogsPayload>("/api/logs?name=" + encodeURIComponent(selected || "server"));
    } catch {
      setLoadFailed(true);
      return;
    }
    setLoadFailed(false);
    setSources(d.sources || []);
    const view = viewRef.current;
    const atBottom = view ? view.scrollTop + view.clientHeight >= view.scrollHeight - 4 : true;
    setText(d.text || "");
    setExists(!!d.exists);
    if (atBottom && view) requestAnimationFrame(() => (view.scrollTop = view.scrollHeight));
    const src = (d.sources || []).find((s) => s.name === d.selected);
    const kb = Math.round((d.size || 0) / 1024);
    setPath(src?.path || "");
    setMeta(kb + " KB" + (d.truncated ? " (showing last 256 KB)" : ""));
  }, [selected]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!follow) return;
    const t = setInterval(() => {
      if (!document.hidden) load();
    }, 3000);
    return () => clearInterval(t);
  }, [follow, load]);

  return (
    <>
      <Card
        id="logs-card"
        className="logs-card"
        title="The log"
        sub={
          <>
            Reporting a bug? <strong>Paste the relevant tail into the GitHub issue.</strong>
            <InfoTip>
              The server's log plus the ingestion pipeline's, newest last (up to 256 KB each). The ingestion
              pipeline's is the one to grab for PR-review or ticket problems.
            </InfoTip>
          </>
        }
      >
        <Row id="logs-source-row" label="Which log" help="The server's, or the ticket and PR pipeline's">
          <span id="logs-source" className="logs-source" title="Which log to view">
            <ChoiceControl
              value={selected}
              options={sources.length ? sources.map((s) => ({ value: s.name, label: s.label })) : [{ value: "server", label: "Server" }]}
              onChange={(v) => {
                // Another log: the one shown no longer applies.
                setText(null);
                setSelected(v);
              }}
            />
          </span>
        </Row>
        <Row id="logs-follow-row" label="Follow the log" help="Reads it again every 3 seconds while this is open">
          <Switch id="logs-follow" checked={follow} onChange={setFollow} />
        </Row>
        <div className="logs-toolbar">
          <Button size="sm" id="logs-refresh" onClick={() => void load()}>
            Refresh
          </Button>
          <Button
            size="sm"
            id="logs-copy"
            title="Copy everything shown here (the last 256 KB) to the clipboard"
            disabled={!text} onClick={copyLog}
          >
            Copy log
          </Button>
          {asPane && (
            <button
              type="button"
              id="logs-open-pane"
              className={btnClass("secondary", "sm")}
              title="Open the log as a live pane beside your sessions"
              onClick={onOpenSysLogsPane}
            >
              Open as pane
            </button>
          )}
          <span id="logs-meta" className="muted">{meta}</span>
        </div>
        {path && (
          <button
            type="button"
            id="logs-path"
            className="logs-path"
            title={
              shellShowItem()
                ? "Reveal this log file in Finder / your file manager"
                : "Copy this log file's full path"
            }
            onClick={revealPath}
          >
            {path}
          </button>
        )}
        {loadFailed && (
          <p className="set-hint logs-load-state" id="logs-load-state" role="alert">
            Couldn't load the log.{" "}
            <button type="button" className="linklike" onClick={() => void load()}>
              Read it again
            </button>
          </p>
        )}
        <pre id="logs-view" className="logs-view" ref={viewRef}>
          {logViewText(text, exists, loadFailed)}
        </pre>
      </Card>
      <FirstStartReport />
    </>
  );
}

/** What `mindflock serve` printed at its first start (GET /api/setup
 * `report`): a CLI transcript, so it lives here with the logs — not in the
 * first-hour Setup checklist, where it told a GUI user to open the GUI. */
function FirstStartReport() {
  const { data } = useSetup();
  const report = data?.report || "";
  if (!report) return null;
  return (
    <Card
      id="logs-first-start"
      className="logs-first-start"
      title="First-start report"
      more={{ summary: "What mindflock serve printed", children: <pre className="logs-view">{report}</pre> }}
    >
      <Row label="When MindFlock first started" help="The command line's own report, kept for a bug report" />
    </Card>
  );
}
