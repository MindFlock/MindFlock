/** The doctor model and its two renderers, shared by the setup checklist's
 * "Engine and tools" step and Settings → Doctor:
 *   DoctorList       — the check list, with "Install everything missing"
 *   useDoctorWarn    — the sidebar's ⚠ chip state
 *   useDoctorAutoShow — headless: load + 5-min probe; honours `?setup=1`
 *
 * (Moved out of dialogs/SetupDialog.tsx, which re-exports them, so the Setup
 * modal and the checklist it renders can import this without a cycle.) */

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { create } from "zustand";
import type { DoctorCheckItem, DoctorPayload } from "../../api/types";
import { reprobeDoctor, useDoctor } from "../../state/queries";
import { useUi } from "../../state/store";
import { InstallMissing } from "../dialogs/InstallTerminal";
import { AgentSignIn, signInTarget } from "../dialogs/AgentSignIn";
import { api } from "../../api/client";
import { toast } from "../../lib/toast";
import { copyText } from "../../lib/clipboard";
import { asksGitIdentity, checkLabel, consumeSetupIntent, requiredChecks, stepProblems } from "./setupModel";
import "./setup.css";
import { Icon, type IconName } from "../../icons";

// --- Doctor model -------------------------------------------------------------

// The payload is GET /api/doctor's, cached once in state/queries (useDoctor).
export type { DoctorCheckItem, DoctorPayload };

const DOCTOR_ICON: Record<string, IconName> = { ok: "check", info: "help", warn: "k-failed", fail: "st-failed" };

interface DoctorWarnState {
  failing: boolean;
  dismissed: boolean;
  dismiss(): void;
  _setFailing(f: boolean): void;
}

const useDoctorWarnStore = create<DoctorWarnState>((set) => ({
  failing: false,
  dismissed: false, // per page load; its close button hides it until reload
  dismiss: () => set({ dismissed: true }),
  _setFailing: (failing) => set({ failing }),
}));

/** F8 doctor-warn chip state for the sidebar. */
export function useDoctorWarn() {
  return useDoctorWarnStore();
}

/** Headless doctor probe: on load + every 5 minutes (never on the 4s poll).
 *
 * The probe only feeds the sidebar's ⚠ chip now. It used to pop the Setup
 * modal at a first-run user whenever a required tool was missing and a
 * session existed — a third first-run surface on top of the welcome tour and
 * the grid card. The checklist is one surface now: the card on an empty grid
 * while a required step is to do, the "Setup 3/5" chip after, and this modal
 * when either of those (or the palette, or the doctor chip) opens it.
 *
 * The one auto-open left is the desktop app's hand-off: after a first-launch
 * engine install it opens the app with `?setup=1`, asking for the checklist
 * (tmux and the agent CLI are still missing — the engine install can't do
 * them without a terminal). */
export function useDoctorAutoShow() {
  useEffect(() => {
    if (consumeSetupIntent()) useUi.getState().openDialogFor("setup");
  }, []);
  // Any fresh payload — this probe's, or a re-probe from the doctor list —
  // re-reads the chip. A failed fetch keeps the last answer (an unreachable
  // backend is the conn-banner's job).
  const { data } = useDoctor({ refetchInterval: 300_000 });
  useEffect(() => {
    if (data !== undefined) useDoctorWarnStore.getState()._setFailing(!(data && data.ok));
  }, [data]);
}

/** A doctor sentence as prose: the server quotes commands in backticks
 * ("`claude` not found on PATH"), which read as stray punctuation in the UI —
 * the runnable command is the row's own fix line. */
export function plainDetail(text: string | undefined): string {
  return (text || "").replace(/`([^`]*)`/g, "$1");
}

/** A fix that is a command goes in a Copy box; prose stays prose. Shared by
 * the doctor rows here and Connect GitHub's push check. */
export function isCommand(fix: string | undefined): boolean {
  return /^(git|gh|ssh-keygen|ssh-add|sudo|brew|winget|xcode-select|curl|npm|npx|pipx?|uv|apt|apt-get|dnf|pacman|zypper|tailscale|wsl|powershell|mindflock)\s/.test(
    (fix || "").trim()
  );
}

/** What a doctor row's Copy puts on the clipboard: the command alone, without
 * a trailing aside like " (or: brew install git)" or " (until reboot); …".
 * Null when the fix is prose. */
export function fixCommand(fix: string | undefined): string | null {
  const text = plainDetail(fix).trim();
  if (!isCommand(text)) return null;
  return text.replace(/\s+\((?:or|until)\b.*$/, "").trim();
}

/** The git identity row's own fix in a browser: the name and email, written
 * to the global git config (the endpoint Connect GitHub's "Use these" uses).
 * Enter in either field saves, the same as the button. Its terminal command
 * stays folded underneath for whoever prefers it. */
export function GitIdentityForm({ fix, onSaved }: { fix?: string; onSaved(): void }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ready = !!name.trim() && !!email.trim();
  const save = () => {
    if (busy || !ready) return;
    setBusy(true);
    setError("");
    api("/api/github/identity", { json: { name: name.trim(), email: email.trim() } }).then(
      () => {
        setBusy(false);
        toast("git now knows who you are");
        onSaved();
      },
      (err) => {
        setBusy(false);
        setError((err as Error).message || "couldn't save");
      }
    );
  };
  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    e.stopPropagation();
    save();
  };
  return (
    <span className="doctor-identity">
      <span className="doctor-identity-row">
        <input
          className="doctor-ident-name"
          placeholder="Your Name"
          aria-label="Your name for commits"
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={onKeyDown}
          onClick={(e) => e.stopPropagation()}
        />
        <input
          className="doctor-ident-email"
          placeholder="you@example.com"
          aria-label="Your email for commits"
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          onKeyDown={onKeyDown}
          onClick={(e) => e.stopPropagation()}
        />
        <button
          type="button"
          className="btn btn-primary btn-sm doctor-ident-save"
          disabled={busy || !ready}
          title={ready ? undefined : "Fill in both your name and email"}
          onClick={(e) => {
            e.stopPropagation();
            save();
          }}
        >
          {busy ? "Saving…" : "Save"}
        </button>
      </span>
      {error ? <span className="error doctor-ident-error">{error}</span> : null}
      <span className="set-hint">
        The name and email your commits carry — saved in your global git config (~/.gitconfig).
      </span>
      {fix ? (
        <details className="doctor-ident-cli" onClick={(e) => e.stopPropagation()}>
          <summary>Or in a terminal</summary>
          <code>{plainDetail(fix)}</code>
        </details>
      ) : null}
    </span>
  );
}

/** The Copy beside a fix command: the same button and toast as Connect
 * GitHub's push fix and the install window. */
function CopyFix({ command }: { command: string }) {
  return (
    <button
      type="button"
      className="btn btn-secondary doctor-fix-copy"
      aria-label={"Copy " + command}
      onClick={(e) => {
        e.stopPropagation();
        void copyText(command).then((ok) => toast(ok ? "Copied — paste it into a terminal" : "Copy failed"));
      }}
    >
      Copy
    </button>
  );
}

/** One doctor row: icon, label, detail, the fix, a sign-in button on an
 * agent row, and the name/email form on the git identity row. */
export function CheckRow({ c, onSignedIn }: { c: DoctorCheckItem; onSignedIn(): void }) {
  const identity = asksGitIdentity(c);
  return (
    <li className={"doctor-check st-" + (c.status || "info")}>
      <span className="doctor-ico">
        <Icon name={DOCTOR_ICON[c.status || ""] || "dot"} size={14} />
      </span>
      <span className="doctor-label">{checkLabel(c)}</span>
      <span className="doctor-detail">
        {plainDetail(c.detail)}
        {identity ? (
          <GitIdentityForm fix={c.fix} onSaved={onSignedIn} />
        ) : (
          c.fix &&
          c.status !== "ok" && (
            <span className="doctor-fix">
              {" "}
              fix: <code>{plainDetail(c.fix)}</code>
              {fixCommand(c.fix) && <CopyFix command={fixCommand(c.fix) as string} />}
            </span>
          )
        )}
        {signInTarget(c) && (
          <AgentSignIn provider={signInTarget(c) as string} className="doctor-signin" onDone={onSignedIn} />
        )}
      </span>
    </li>
  );
}

/** The doctor check list (setup checklist step 1 + Settings → Doctor).
 * `onChange` fires after an install or a sign-in finished, so the checklist
 * can re-read its steps.
 *
 * `essential` is the setup checklist's view: the install button, then ONLY
 * the problems getting started cares about (`isEssentialCheck` — no phone,
 * Tailscale, peer-link or local-model rows), with every check folded under
 * "All checks". Settings → Doctor draws the full list.
 *
 * A re-check that fails keeps the last good result on screen with a line
 * under it, rather than replacing the list (and its Install button) with the
 * error. `onChecking` reports a re-check in flight, so the caller's Re-check
 * button can say "Checking…" and hold still. */
export function DoctorList({
  reprobeKey,
  onChange,
  onChecking,
  essential = false,
  fallback,
  tourNext = false,
}: {
  reprobeKey?: number;
  onChange?(): void;
  /** True while a re-check runs, false when it lands (or fails). */
  onChecking?(busy: boolean): void;
  essential?: boolean;
  /** The last known doctor payload (the setup payload carries one) to draw
   * while /api/doctor is in flight, so step ① never sits empty. */
  fallback?: DoctorPayload | null;
  /** The install button is the checklist's next action (its tour hook). */
  tourNext?: boolean;
}) {
  // Bumped when the install window finishes, so the list re-probes itself.
  const [installed, setInstalled] = useState(0);
  const reprobe = (reprobeKey || 0) > 0 || installed > 0;
  // A plain open reads the shared payload (refetched on mount); a re-probe is
  // asked for explicitly below and lands in the same cache.
  const query = useDoctor({ enabled: !reprobe });
  const [reprobeError, setReprobeError] = useState("");
  const [probing, setProbing] = useState(false);
  const checkingRef = useRef(onChecking);
  checkingRef.current = onChecking;

  useEffect(() => {
    if (!reprobe) return;
    let live = true;
    setProbing(true);
    checkingRef.current?.(true);
    reprobeDoctor()
      .then(
        () => {
          if (!live) return;
          setReprobeError("");
          onChange?.();
        },
        (e) => {
          if (live) setReprobeError((e as Error).message || "failed");
        }
      )
      .finally(() => {
        if (!live) return;
        setProbing(false);
        checkingRef.current?.(false);
      });
    return () => {
      live = false;
      // Unmounted (or superseded) mid-probe: never leave the caller's
      // button stuck on "Checking…" (a superseding run sets it again).
      checkingRef.current?.(false);
    };
    // onChange is a notification, not an input: re-running the probe because
    // the parent re-rendered with a new closure would re-probe forever.
  }, [reprobeKey, installed]);

  const doctor = query.data ?? (essential ? fallback : null) ?? null;
  const error = reprobe ? reprobeError : query.error ? (query.error as Error).message : "";

  // Nothing to keep on screen: say the checks didn't run (the reason is the
  // server's, kept in the tooltip).
  if (error && !doctor?.checks?.length)
    return (
      <p className="error doctor-failed" title={error}>
        Couldn't run the checks. Try again.
      </p>
    );
  if (!doctor && essential) return <DoctorSkeleton />;
  if (!doctor) return <p className="muted">Checking dependencies…</p>;
  if (!doctor.checks || !doctor.checks.length) return <p className="muted">No checks to show yet. Try again.</p>;
  const bump = () => setInstalled((n) => n + 1);
  // A failed re-check under the last good result; a re-check in flight on a
  // screen without its own "Checking…" button (Settings → Doctor).
  const note = error ? (
    <p className="muted doctor-recheck-failed" role="status" title={error}>
      Couldn't re-check. Try again.
    </p>
  ) : probing && !essential ? (
    <p className="muted doctor-checking" role="status">
      Checking…
    </p>
  ) : null;
  const all = (
    <ul className="doctor-list">
      {doctor.checks.map((c, i) => (
        <CheckRow key={c.id || i} c={c} onSignedIn={bump} />
      ))}
    </ul>
  );
  if (!essential)
    return (
      <>
        <InstallMissing steps={doctor.install?.steps} onDone={bump} />
        {all}
        {note}
      </>
    );
  // Step ①'s view: the install button, the problems it does NOT fix, and —
  // folded — every check that can block getting started. Phone, Tailscale,
  // MTU and other extras live in Settings (Your phone, Doctor), never here.
  const steps = doctor.install?.steps;
  const problems = stepProblems(doctor.checks);
  const required = requiredChecks(doctor.checks);
  const nothingToDo = !problems.length && !steps?.length;
  return (
    <>
      <InstallMissing steps={steps} onDone={bump} tourNext={tourNext} />
      {problems.length ? (
        <ul className="doctor-list doctor-list-essential">
          {problems.map((c, i) => (
            <CheckRow key={c.id || i} c={c} onSignedIn={bump} />
          ))}
        </ul>
      ) : nothingToDo ? (
        <p className="setup-hint setup-tools-ok">
          <Icon name="check" size={14} /> Everything needed is installed.
        </p>
      ) : null}
      <details className="setup-allchecks" onClick={(e) => e.stopPropagation()}>
        <summary>All checks ({required.length})</summary>
        <ul className="doctor-list">
          {required.map((c, i) => (
            <CheckRow key={c.id || i} c={c} onSignedIn={bump} />
          ))}
        </ul>
      </details>
      {note}
    </>
  );
}

/** Step ①'s first paint while nothing is known yet: the shape of the install
 * row, not an empty card with a word in it. */
function DoctorSkeleton() {
  return (
    <div className="setup-skel" aria-busy="true" aria-label="Checking what's installed">
      <span className="setup-skel-btn" />
      <span className="setup-skel-line" />
      <span className="muted setup-skel-note">Checking what's installed…</span>
    </div>
  );
}
