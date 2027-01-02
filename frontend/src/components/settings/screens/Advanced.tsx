/** Settings › Updates (SPEC §9.3; key "advanced", was "Updates & restart"),
 * on ui/Card + ui/Row: Install updates (Automatically · Ask me · Off) · this
 * version and Check now · Restart server & UI · Uninstall (desktop app
 * only); on Windows, the WSL distro and the Windows Terminal command. The
 * ticket-sessions pointer that sat here is New work › Ticket sessions now. */

import { useCallback, useEffect, useRef, useState } from "react";
import { shortCommit } from "../../../lib/build";
import { useSettings } from "../useSettings";
import { useServerRestart } from "../useServerRestart";
import { api } from "../../../api/client";
import { toast } from "../../../lib/toast";
import { flashSaved } from "../savedCue";
import type { ScreenProps } from "../SettingsDialog";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import { Segment } from "../../ui/Segment";
import { Switch } from "../../ui/Switch";
import { savedAt, SettingTextRow } from "../rows";
import {
  autoUpdateHint,
  shellUpdateMode,
  showAutoUpdateSwitch,
  type ShellUpdateFlags,
} from "../../../lib/shellUpdate";
import {
  installPath,
  restartLanded,
  runFailText,
  UPDATE_MODES,
  updateAvailable,
  updateButtonLabel,
  updateModeOf,
  updateStateLine,
  vLabel,
  type UpdateCheck,
  type UpdateMode,
  type UpdateRun,
} from "../../../lib/updates";
import { clearUpdateRestart, expectUpdateRestart } from "../../../lib/updateRestart";

/** Whether this viewer is on Windows: a Windows browser (the UA says so even
 * when the server runs inside WSL), or the desktop shell on win32 — read off
 * the same preload bridge lib/shell reads, since it exports no platform getter. */
function onWindows(): boolean {
  if (typeof navigator !== "undefined" && /Windows/.test(navigator.userAgent || "")) return true;
  if (typeof window === "undefined") return false;
  return (window as unknown as { mfshell?: { platform?: string } }).mfshell?.platform === "win32";
}

export function Advanced(_: ScreenProps) {
  const s = useSettings();
  const { restarting, timedOut, restart } = useServerRestart();
  // Platform's two fields only mean something on Windows. Shown there, or
  // anywhere they already hold a value (a config carried over from a Windows
  // box must stay visible to be cleared) — and nowhere else, where a heading
  // that says "(Windows / WSL only)" was a section telling you to skip it.
  const showPlatform =
    onWindows() ||
    !!String(s.get("platform", "wsl_distro") ?? "").trim() ||
    !!String(s.get("platform", "wt_command") ?? "").trim();
  return (
    <>
      <UpdatesBlock />
      <Card title="Server">
        <Row
          id="upd-restart"
          label="Restart server & UI"
          help="Your sessions keep running; this window reloads once it answers"
        >
          <Button size="sm" disabled={restarting} onClick={() => restart({ reload: true })}>
            {restarting ? "Restarting…" : "Restart"}
          </Button>
        </Row>
      </Card>
      {timedOut && (
        <p className="error">
          The server didn’t come back within 30s. Check Settings › Health › System logs, or restart it from the
          terminal.
        </p>
      )}
      {showPlatform && (
        <Card title="Windows" sub="Only used on Windows">
          <SettingTextRow
            id="platform.wsl_distro"
            group="platform"
            field="wsl_distro"
            placeholder="(your default distro)"
            label="WSL distro"
            help="The Linux distro MindFlock runs in; blank is your default (wsl -l -v)"
          />
          <SettingTextRow
            id="platform.wt_command"
            group="platform"
            field="wt_command"
            placeholder="wt.exe"
            label="Windows Terminal command"
            help="The command that opens Windows Terminal · Default: wt.exe"
          />
        </Card>
      )}
      <UninstallSection />
    </>
  );
}

/** Updates: ONE block, the same in a browser and in the desktop app
 * (docs/web-ui.md "Updates"). The choice (Automatic / Ask me / Off) is the
 * server's `updates.mode` (`POST /api/update/mode`); the version, what is
 * available and the one line of state come from `GET /api/update/check`.
 *
 * Who installs when the button is pressed (lib/updates installPath): the
 * desktop shell where it manages this engine (`window.mfengine.install`, so
 * the app updates too, and the shell reloads this window), else the server
 * itself (`/api/update/start`) — a development checkout included, with the
 * same button and progress as every other install. An older server sends no
 * `mode` / `managed_by_shell` / `dev`: then no choice is drawn (the desktop
 * app keeps its own automatic-updates switch) and the split is today's. */

/** How long to wait for the server to come back on a finished install. */
const NEW_BUILD_WAIT_MS = 180000;

/** "<what failed>: <reason>." — the reason a rejected call carried, or just
 * "<what failed>." when it carried none. */
export function failSentence(what: string, err: unknown): string {
  const why = String((err as { message?: unknown } | null)?.message ?? (typeof err === "string" ? err : "")).trim();
  return why ? what + ": " + why.replace(/\.$/, "") + "." : what + ".";
}

/** What `mfengine.updateInfo()` answers (electron/main.js
 * `engine:update-info`). `checked` comes from shells that report whether the
 * check succeeded. */
type EngineInfo = ShellUpdateFlags & {
  available?: boolean;
  checked?: boolean;
  current?: string;
  latest?: string;
  /** The app is behind too: Update does both halves. */
  appUpdate?: boolean;
  /** The engine has run ahead of this app (one line, nothing to click). */
  skew?: string;
};
type EngineRun = { state?: string; step?: string; message?: string; code?: number | null; lines?: string[] };
type ShellEngine = {
  updateInfo?: () => Promise<EngineInfo>;
  install?: () => Promise<unknown>;
  installState?: () => Promise<EngineRun>;
};
type ShellUpdate = {
  setAuto?: (on: boolean) => Promise<{ autoUpdate?: boolean }>;
};

function UpdatesBlock() {
  const w = window as unknown as { mfengine?: ShellEngine; mfupdate?: ShellUpdate };
  const mfengine = w.mfengine;
  const mfupdate = w.mfupdate;
  const [info, setInfo] = useState<UpdateCheck | null>(null);
  const [shellInfo, setShellInfo] = useState<EngineInfo | null>(null);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [lines, setLines] = useState<string[]>([]);
  const [run, setRun] = useState<EngineRun | null>(null);
  /** The install finished: waiting for the server to answer on it. */
  const [waiting, setWaiting] = useState(false);
  const [waitTimedOut, setWaitTimedOut] = useState(false);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const check = useCallback(
    async (refresh: boolean) => {
      const shellAsk = mfengine?.updateInfo
        ? mfengine
            .updateInfo()
            .then(setShellInfo)
            .catch(() => {})
        : Promise.resolve();
      try {
        setInfo(await api<UpdateCheck>("/api/update/check" + (refresh ? "?refresh=1" : "")));
      } catch (err) {
        setError((err as Error).message);
      }
      await shellAsk;
    },
    [mfengine]
  );

  useEffect(() => {
    void check(false);
    return () => {
      if (timer.current) clearInterval(timer.current);
    };
  }, [check]);

  const checkNow = () => {
    if (checking) return;
    setChecking(true);
    setError("");
    void check(true).finally(() => setChecking(false));
  };

  // Installed but not running yet — on this screen's first look, or after
  // the server's install below: the server restarts itself onto it, so wait
  // until it answers without `restart_pending`, then reload onto the new
  // bundle. Gaps while it restarts are expected.
  const pending = !!info?.restart_pending;
  useEffect(() => {
    if (!pending && !waiting) return;
    const t0 = Date.now();
    const t = setInterval(async () => {
      if (Date.now() - t0 > NEW_BUILD_WAIT_MS) {
        clearInterval(t);
        setWaitTimedOut(true);
        return;
      }
      try {
        const c = await api<UpdateCheck>("/api/update/check");
        if (restartLanded(c)) {
          clearInterval(t);
          window.location.reload();
        }
      } catch {
        /* restarting */
      }
    }, 2000);
    return () => clearInterval(t);
  }, [pending, waiting]);

  const path = installPath({
    desktop: !!mfengine?.install,
    shellSource: shellUpdateMode(shellInfo) === "source",
    managedByShell: info?.managed_by_shell,
  });
  const mode = updateModeOf(info);

  // --- the choice --------------------------------------------------------- //
  const setMode = async (next: UpdateMode, el: Element | null) => {
    const prev = info?.mode;
    setInfo((i) => ({ ...(i || {}), mode: next, mode_set: true }));
    try {
      // The server holds the mode. The desktop app keeps its own copy (it
      // drives a packaged app's updates), told only once the server has the
      // new mode: its setAuto(false) posts "ask" itself while it still thinks
      // the mode is auto, so told first (or at once) it could turn "off"
      // into "ask".
      const r = await api<{ mode?: string }>("/api/update/mode", { json: { mode: next } });
      setInfo((i) => ({ ...(i || {}), mode: r?.mode || next }));
      await mfupdate?.setAuto?.(next === "auto").catch(() => {});
      if (!(el && flashSaved(el))) toast("Saved");
      void check(false); // auto.why follows the mode
    } catch (err) {
      setInfo((i) => ({ ...(i || {}), mode: prev }));
      toast(failSentence("Couldn't change automatic updates", err));
    }
  };

  // An older server and the desktop app: the shell's own switch, as before.
  const legacyAuto = !mode && path === "shell" && showAutoUpdateSwitch(shellInfo);
  const setLegacyAuto = (on: boolean) => {
    setShellInfo((i) => ({ ...(i || {}), autoUpdate: on }));
    mfupdate
      ?.setAuto?.(on)
      .then((r) => setShellInfo((i) => ({ ...(i || {}), autoUpdate: r?.autoUpdate !== false })))
      .catch((err: unknown) => {
        // The switch must not claim a change that didn't happen.
        setShellInfo((i) => ({ ...(i || {}), autoUpdate: !on }));
        toast(failSentence("Couldn't change automatic updates", err));
      });
  };

  // --- installing ------------------------------------------------------------ //
  const viaShell = () => {
    if (busy || !mfengine?.install) return;
    setBusy(true);
    setRun(null);
    expectUpdateRestart(shellInfo?.latest || info?.latest || "");
    mfengine.install().catch((err: unknown) => {
      // The run never started: stop the poll and say so.
      if (timer.current) clearInterval(timer.current);
      timer.current = null;
      setBusy(false);
      clearUpdateRestart();
      setRun({ state: "failed", message: failSentence("The update didn't start", err) });
    });
    if (timer.current) clearInterval(timer.current);
    timer.current = setInterval(async () => {
      try {
        const st = await mfengine.installState?.();
        if (!st) return;
        setRun(st);
        // The shell owns the whole run: once it reports done the new server
        // is answering (and this window is reloaded by the shell itself).
        if (st.state === "done" || st.state === "failed") {
          if (timer.current) clearInterval(timer.current);
          timer.current = null;
          setBusy(false);
          if (st.state === "failed") clearUpdateRestart();
          if (st.state === "done") void check(false);
        }
      } catch {
        /* transient — keep polling */
      }
    }, 1000);
  };

  const viaServer = async () => {
    setBusy(true);
    setError("");
    setLines([]);
    try {
      await api("/api/update/start", { method: "POST", json: {} });
    } catch (err) {
      setBusy(false);
      setError(failSentence("The update didn't start", err));
      return;
    }
    expectUpdateRestart(info?.latest || "");
    if (timer.current) clearInterval(timer.current);
    timer.current = setInterval(async () => {
      let st: UpdateRun;
      try {
        st = await api<UpdateRun>("/api/update/state");
      } catch {
        // The install replaces what this server runs out of, so a gap here is
        // expected. Keep polling; the restart below ends this loop.
        return;
      }
      setLines(st.log || []);
      if (st.restarting || st.state === "done") {
        if (timer.current) clearInterval(timer.current);
        timer.current = null;
        // The server restarts itself onto the install: wait for the new
        // build to answer and reload onto its bundle.
        setWaiting(true);
      } else if (st.state === "failed" || st.state === "rolled_back") {
        if (timer.current) clearInterval(timer.current);
        timer.current = null;
        setBusy(false);
        clearUpdateRestart();
        setError(runFailText(st));
        void check(false);
      }
    }, 2000);
  };

  // --- what to say --------------------------------------------------------- //
  const shellDrives = path === "shell" && !!shellInfo;
  const current = vLabel(info?.current || shellInfo?.current) || "unknown";
  const available = shellDrives ? !!shellInfo?.available : updateAvailable(info);
  const latest = vLabel(shellDrives ? shellInfo?.latest || info?.latest : info?.latest);
  const checked = shellDrives ? shellInfo?.checked !== false : !!info?.checked || !!info?.dev;
  const dev = info?.dev || null;
  const installing = info?.state === "started";
  const last = info?.last || {};
  const stateLine = updateStateLine(info) || (dev ? "" : String(info?.blocked || "").trim());
  const cantUpdate = dev ? dev.can_update === false : !!info?.blocked;
  const failed = run?.state === "failed";
  const lastNote =
    error || pending || waiting
      ? ""
      : info?.state === "rolled_back"
        ? vLabel(last.version || "?") + " didn’t start, so " + vLabel(last.from_version || "?") +
          " was put back (Settings → System logs has the installer output)."
        : info?.state === "failed" && last.error === "interrupted"
          ? "The last update was interrupted. Try again."
          : info?.state === "failed"
            ? "The last update failed. Settings → System logs has the installer output."
            : "";
  const buttonLabel = shellDrives ? (latest ? "Update to " + latest : "Update") : updateButtonLabel(info);
  const showButton = available && !pending && !waiting && !installing;

  const output = lines.length ? lines : run?.lines || [];
  const versionLine = (info || shellInfo) && (
    <span id="upd-version">
      This is {current}
      {shortCommit(info?.commit) ? (
        <>
          , build <span title={info?.commit}>{shortCommit(info?.commit)}</span>
        </>
      ) : null}
      {dev?.branch ? <> (a development checkout on {dev.branch})</> : null}
      {available && latest ? (
        <>
          {" "}
          · {latest} is available
          {info?.release_url && !dev ? (
            <>
              {" "}
              (
              <a href={info.release_url} target="_blank" rel="noreferrer">
                release notes
              </a>
              )
            </>
          ) : null}
        </>
      ) : available && dev?.behind ? (
        <>
          {" "}
          · {dev.behind} new commit{dev.behind === 1 ? "" : "s"} on {dev.default_branch || dev.branch}
        </>
      ) : null}
    </span>
  );
  const versionHelp =
    info && checked && !available && !cantUpdate
      ? "It’s the newest version"
      : info && !checked
        ? "Couldn’t check for a newer version just now"
        : shellDrives && available && shellInfo?.appUpdate
          ? "The app is behind too: Update does both"
          : undefined;

  return (
    <div id="set-updates" className="set-updates">
      <Card
        title="Updates"
        more={output.length ? { summary: "Installer output", children: <pre className="upd-log">{output.join("\n")}</pre> } : undefined}
      >
        {mode && (
          <Row id="upd-mode-row" setting="updates.mode" label="Install updates" help={UPDATE_MODES.find((m) => m.value === mode)?.hint}>
            <span id="upd-mode-label">
              <Segment
                value={mode}
                onChange={(v) => void setMode(v as UpdateMode, document.getElementById("upd-mode-row"))}
                options={UPDATE_MODES.map((m) => ({ value: m.value, label: m.label }))}
              />
            </span>
          </Row>
        )}
        {legacyAuto && (
          <Row id="upd-auto-row" label="Install updates automatically" help={autoUpdateHint(shellInfo?.autoUpdate !== false)}>
            <Switch
              id="upd-auto"
              checked={shellInfo?.autoUpdate !== false}
              disabled={!mfupdate?.setAuto}
              onChange={(on) => {
                setLegacyAuto(on);
                savedAt("upd-auto-row");
              }}
            />
          </Row>
        )}
        <Row id="upd-version-row" label={versionLine || "This version"} help={versionHelp}>
          {showButton && (
            <Button size="sm" id="upd-install" disabled={busy} onClick={() => (path === "shell" ? viaShell() : void viaServer())}>
              {busy ? "Updating…" : failed ? "Try again" : buttonLabel}
            </Button>
          )}
          <Button size="sm" variant="quiet" disabled={checking || busy || waiting} onClick={checkNow}>
            {checking ? "Checking…" : "Check now"}
          </Button>
        </Row>
      </Card>
      {shellInfo?.skew && !available ? (
        <p className="set-hint" id="upd-skew">
          {shellInfo.skew}
        </p>
      ) : null}
      {stateLine && (
        <p className="set-hint" id="upd-state">
          {stateLine}
        </p>
      )}
      {pending || waiting ? (
        <p className="set-hint" id="upd-restarting">
          Installed{last.version ? " " + vLabel(last.version) : ""}. Restarting onto it; this window
          reloads on its own once the server answers again.
        </p>
      ) : installing ? (
        <p className="set-hint" id="upd-installing">
          Installing{last.version ? " " + vLabel(last.version) : " the update"}…
        </p>
      ) : null}
      {lastNote && (
        <p className="set-hint" id="upd-last">
          {lastNote}
        </p>
      )}
      {run?.message ? (
        <p className={failed ? "error" : "set-hint"} id="upd-run">
          {run.message}
        </p>
      ) : failed ? (
        <p className="error">The update didn’t finish. Try again, or check Settings › Health › System logs.</p>
      ) : null}
      {error && <p className="error">{error}</p>}
      {waitTimedOut && (
        <p className="error">
          The update finished, but the server didn’t come back on it. Check Settings › Health › System logs,
          or run <code>mindflock restart</code> on that machine.
        </p>
      )}
    </div>
  );
}

/** Uninstall, but only inside the desktop shell — a plain browser can't remove
 * an engine it merely connects to. On Windows we point at Add/Remove Programs
 * (its customUnInstall clears the engine); on mac/Linux the shell has no OS
 * uninstall hook, so the app does the teardown itself. See electron/main.js
 * `app:uninstall`. */
function UninstallSection() {
  const shell = (window as unknown as { mfshell?: { platform?: string } }).mfshell;
  const mfapp = (window as unknown as { mfapp?: { uninstall?: () => Promise<unknown> } }).mfapp;
  if (!shell) return null; // web build / plain browser
  const isWindows = shell.platform === "win32";
  return (
    <Card title="Uninstall">
      <Row
        id="upd-uninstall"
        label={isWindows ? "Uninstall from Windows Settings › Apps" : "Uninstall MindFlock"}
        help={
          isWindows
            ? "Removes the app and the engine inside WSL; your history and settings stay"
            : "Removes the app, its engine and its changes to your repos; then it quits"
        }
      >
        <Button size="sm" variant="quiet" onClick={() => mfapp?.uninstall?.()}>
          {isWindows ? "Open Windows uninstall…" : "Uninstall…"}
        </Button>
      </Row>
    </Card>
  );
}
