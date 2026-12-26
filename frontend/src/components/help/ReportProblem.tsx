/** Help › Report a problem… (SPEC §5.7, T-143). A dialog:
 *
 *   What happened?  (required)
 *   ☑ Attach the last 200 lines of the log   tokens and keys are removed first
 *   ☑ Attach versions                        MindFlock 1.0.0 · macOS 15.1 · Claude Code 2.1.3
 *   ☐ Attach a screenshot of this window     (the desktop app only)
 *   What will be on the page: the exact text
 *                                   Save to a file instead · Cancel · Open on GitHub ↗
 *
 * Every text is cleaned on the server (backend/web/core/diagnostics.py:
 * tokens, keys, passwords, e-mail addresses, home paths and the person's
 * session names, branches and tasks) and shown here, exactly, before
 * anything opens. MindFlock itself sends nothing: "Open on GitHub ↗" opens
 * the pre-filled issues/new page in the browser, where nothing is filed
 * until the person presses Create; with no network (or by choice) the report
 * is written to a file and the dialog says where. A link cannot carry a
 * picture, so a screenshot is saved to a file for the person to drag in. */

import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { Dialog } from "../ui/Dialog";
import { inShell } from "../../lib/shell";
import { openInBrowser, useHelpUi } from "./helpUi";
import "./help.css";

export interface ReportAttachments {
  log: { text: string; lines: number; removed: number };
  versions: string[];
  repo: string;
}

export interface ReportComposed {
  title: string;
  body: string;
  url: string;
  full: string;
  removed: number;
  log_lines: number;
  log_lines_in_link: number;
  screenshot_name: string;
}

type Done = { via: "github"; shot: string } | { via: "file"; path: string; shot: string };

/** The desktop app's window capture (electron/preload.js `winctl.capture`). */
export function captureBridge(): (() => Promise<string>) | null {
  if (typeof window === "undefined") return null;
  const w = (window as unknown as { winctl?: { capture?: () => Promise<string> } }).winctl;
  return typeof w?.capture === "function" ? w.capture : null;
}

/** The browser says there is no network. */
export function offlineNow(): boolean {
  return typeof navigator !== "undefined" && navigator.onLine === false;
}

/** What the dialog says once it is done. */
export function doneLines(d: Done): string[] {
  const out =
    d.via === "github"
      ? ["GitHub opened in your browser with the report filled in. Nothing is filed until you press Create there."]
      : ["Saved the report to " + d.path + "."];
  if (d.shot) out.push((d.via === "github" ? "Drag the screenshot into the issue: " : "The screenshot is beside it: ") + d.shot);
  return out;
}

const nextFrame = () => new Promise<void>((r) => requestAnimationFrame(() => r()));

export function ReportProblem() {
  const open = useHelpUi((s) => s.report);
  return open ? <ReportProblemDialog onClose={() => useHelpUi.getState().closeReport()} /> : null;
}

export function ReportProblemDialog({ onClose }: { onClose: () => void }) {
  const [what, setWhat] = useState("");
  const [withLog, setWithLog] = useState(true);
  const [withVersions, setWithVersions] = useState(true);
  const [withShot, setWithShot] = useState(false);
  const [shot, setShot] = useState("");
  const [capturing, setCapturing] = useState(false);
  const [info, setInfo] = useState<ReportAttachments | null>(null);
  const [preview, setPreview] = useState<ReportComposed | null>(null);
  const [stale, setStale] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState<Done | null>(null);
  const [offline, setOffline] = useState(offlineNow());
  const whatRef = useRef<HTMLTextAreaElement>(null);
  const capture = inShell() ? captureBridge() : null;

  useEffect(() => {
    let live = true;
    api<ReportAttachments>("/api/help/report")
      .then((r) => live && setInfo(r))
      .catch((e) => live && setErr(String((e as Error)?.message || e)));
    const on = () => setOffline(offlineNow());
    window.addEventListener("online", on);
    window.addEventListener("offline", on);
    return () => {
      live = false;
      window.removeEventListener("online", on);
      window.removeEventListener("offline", on);
    };
  }, []);

  // The exact report, composed on the server as the person types (a short
  // pause first). Open stays off until the text shown is the text sent.
  useEffect(() => {
    if (!what.trim()) {
      setPreview(null);
      setStale(false);
      return;
    }
    setStale(true);
    let live = true;
    const t = setTimeout(() => {
      api<ReportComposed>("/api/help/report/compose", {
        json: { what, log: withLog, versions: withVersions, screenshot: withShot && !!shot },
      })
        .then((r) => {
          if (!live) return;
          setPreview(r);
          setStale(false);
          setErr("");
        })
        .catch((e) => live && setErr(String((e as Error)?.message || e)));
    }, 350);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [what, withLog, withVersions, withShot, shot]);

  const takeShot = async (on: boolean) => {
    setWithShot(on);
    if (!on || !capture) return setShot("");
    // The window without this dialog over it.
    setCapturing(true);
    await nextFrame();
    await nextFrame();
    let png = "";
    try {
      png = await capture();
    } catch {
      png = "";
    }
    setCapturing(false);
    setShot(png);
    if (!png) {
      setWithShot(false);
      setErr("The window couldn't be captured.");
    }
  };

  const openOnGitHub = async () => {
    if (!preview || stale) return;
    setBusy(true);
    setErr("");
    try {
      let shotPath = "";
      if (withShot && shot && preview.screenshot_name) {
        const r = await api<{ path: string }>("/api/help/report/screenshot", { json: { png: shot, name: preview.screenshot_name } });
        shotPath = r.path;
      }
      openInBrowser(preview.url);
      setDone({ via: "github", shot: shotPath });
    } catch (e) {
      setErr(String((e as Error)?.message || e));
    } finally {
      setBusy(false);
    }
  };

  const saveToFile = async () => {
    if (!what.trim()) return;
    setBusy(true);
    setErr("");
    try {
      const r = await api<{ path: string; screenshot: string }>("/api/help/report/save", {
        json: { what, log: withLog, versions: withVersions, screenshot: withShot && shot ? shot : "" },
      });
      setDone({ via: "file", path: r.path, shot: r.screenshot });
    } catch (e) {
      setErr(String((e as Error)?.message || e));
    } finally {
      setBusy(false);
    }
  };

  if (capturing) return null;

  if (done) {
    return (
      <Dialog size="M" title="Report a problem" onCancel={onClose} noCancel verb={{ label: "Done", onRun: onClose }}>
        {doneLines(done).map((l) => (
          <p key={l} className="report-done" role="status">
            {l}
          </p>
        ))}
      </Dialog>
    );
  }

  const canOpen = !!preview && !stale && !busy && !!what.trim();
  const verb = offline
    ? { label: busy ? "Saving…" : "Save to a file", onRun: () => void saveToFile(), disabled: busy || !what.trim() }
    : { label: busy ? "Opening…" : "Open on GitHub ↗", onRun: () => void openOnGitHub(), disabled: !canOpen };

  return (
    <Dialog
      size="M"
      title="Report a problem"
      purpose={
        offline
          ? "There is no network, so the report is saved to a file on this computer."
          : "It opens a new issue on GitHub, filled in. Nothing is sent until you press Create there."
      }
      onCancel={onClose}
      verb={verb}
      quiet={offline ? undefined : { label: "Save to a file instead", onClick: () => void saveToFile() }}
      initialFocus={whatRef}
      className="report-dialog"
    >
      <div className="report-form" id="report-problem">
        <label className="report-label">
          <span>What happened?</span>
          <textarea
            ref={whatRef}
            id="report-what"
            className="report-what"
            rows={4}
            maxLength={4000}
            required
            value={what}
            placeholder="What you did, what you expected, and what happened instead"
            onChange={(e) => setWhat(e.target.value)}
          />
        </label>
        <fieldset className="report-boxes">
          <label className="report-box">
            <input type="checkbox" id="report-log" checked={withLog} onChange={(e) => setWithLog(e.target.checked)} />
            <span>
              Attach the last 200 lines of the log
              <span className="report-box-sub">
                Tokens, keys, passwords, e-mail addresses, your home folder and your sessions' names are removed first
                {info && info.log.removed > 0 ? " (" + info.log.removed + " removed)" : ""}.
              </span>
            </span>
          </label>
          <label className="report-box">
            <input type="checkbox" id="report-versions" checked={withVersions} onChange={(e) => setWithVersions(e.target.checked)} />
            <span>
              Attach versions
              <span className="report-box-sub">{info ? info.versions.join(" · ") : "MindFlock, the system and your agents"}</span>
            </span>
          </label>
          <label className={"report-box" + (capture ? "" : " is-disabled")}>
            <input
              type="checkbox"
              id="report-shot"
              checked={withShot}
              disabled={!capture || busy}
              onChange={(e) => void takeShot(e.target.checked)}
            />
            <span>
              Attach a screenshot of this window
              <span className="report-box-sub">
                {capture
                  ? "Saved to a file for you to drag into the issue. It shows what is on screen, terminals included: look at it first."
                  : "Only in the desktop app."}
              </span>
              {shot && <img className="report-shot" src={shot} alt="The screenshot that would be attached" />}
            </span>
          </label>
        </fieldset>
        <p className="report-preview-head">What will be on the page{preview && preview.log_lines_in_link < preview.log_lines ? " (the oldest log lines are left out to fit a link; a saved file has them all)" : ""}</p>
        <pre className="report-preview" id="report-preview" aria-live="polite">
          {preview ? "# " + preview.title + "\n\n" + preview.body : "Say what happened to see the report."}
        </pre>
        {err && (
          <p className="report-note" role="alert">
            {err}
          </p>
        )}
      </div>
    </Dialog>
  );
}
