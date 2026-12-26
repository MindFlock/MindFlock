/** "Sign in to <agent>" — the agent CLI's own login flow in a real terminal.
 *
 * Sign-in was the last onboarding step that still sent people to a terminal:
 * Setup ② could only report "no sign of a login was found". The server already
 * hosts the CLI's login command in a throwaway terminal
 * (`/api/providers/<name>/login-terminal` — tmux, or a plain PTY on a host that
 * has no tmux yet); this opens it in the same window the installer uses. On
 * close the terminal is torn down (`login-close`) and `onDone` re-runs whatever
 * reported the missing login, so the ✗ clears without a manual re-check.
 *
 * The window's words describe what the terminal really shows. Claude Code's
 * first run asks for a text style and a login method BEFORE any link appears,
 * so "copy the link below" pointed at nothing; the steps are spelled out per
 * agent (`signInSteps`), and the window watches the login probe so it can
 * say "✓ Signed in" the moment it lands (`/api/setup` → `logins`). */

import { useEffect, useRef, useState } from "react";
import { Dialog } from "../ui/Dialog";
import { api } from "../../api/client";
import { useWsTerm } from "../../lib/wsTerm";
import { notifyConnectionsChanged } from "../settings/screens/Connections";
import { agentName } from "../../lib/agentNames";
import "./ConnectGitHub.css";
import { Icon } from "../../icons";

/** Esc closes a terminal window before the terminal inside it sees the key:
 * xterm takes every key it can (Esc included) and stops it there, so the
 * dialog's own Esc would never hear it. A capture-phase listener on window,
 * for a key pressed inside this window's layer (`layerId`) only, so Esc in a
 * window opened over it, or anywhere else, is left alone. Shared by the agent
 * sign-in, the GitHub CLI sign-in and the installer. */
export function useEscapeFirst(layerId: string, onEscape: () => void) {
  const fn = useRef(onEscape);
  fn.current = onEscape;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || e.isComposing) return;
      const layer = document.getElementById(layerId);
      if (!layer || !(e.target instanceof Node) || !layer.contains(e.target)) return;
      e.preventDefault();
      e.stopPropagation();
      fn.current();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [layerId]);
}

/** The doctor row shape this needs (a subset of DoctorCheckItem). */
export interface SignInCheck {
  id?: string;
  status?: string;
  cmd?: string;
  provider?: string;
}

/** Which provider a check offers a sign-in for, or `null`.
 *
 * Only an `agent-auth` row that found no login (`warn`) AND carries a runnable
 * `cmd` — the doctor sets one only for a login flow the provider DECLARED, so a
 * CLI with no login command (aider reads API keys) never gets a button that
 * would just drop the user into its REPL. */
export function signInTarget(c: SignInCheck | null | undefined): string | null {
  if (!c || c.id !== "agent-auth" || c.status !== "warn") return null;
  if (!c.cmd || !c.provider) return null;
  return c.provider;
}

/** "claude" → "Claude Code": the product name, for the button and title. */
export function agentDisplayName(name: string): string {
  return name ? agentName(name) : name;
}

/** What the person will actually see in the terminal, in order. Claude Code
 * asks two first-run questions before it prints a link; the other agents go
 * straight to their own login prompts. */
export function signInSteps(provider: string): string[] {
  if (provider === "claude")
    return [
      "Pick a text style (any is fine) and press Enter.",
      "Choose how to log in — usually your Claude account.",
      "Open the link it shows, sign in, and paste the code back here if asked.",
    ];
  return [
    "Answer " + agentDisplayName(provider) + "'s prompts in the terminal below.",
    "If it shows a link, open it in your browser and sign in.",
  ];
}

/** The terminal's connection as a person reads it, for the install and
 * sign-in windows' header (`useWsTerm`'s raw states are "connecting",
 * "disconnected"…). "" while it streams: the terminal speaks for itself. */
export function termStateText(state: string): string {
  switch (state) {
    case "streaming":
      return "";
    case "connecting":
      return "Opening the terminal…";
    case "starting":
      return "Starting…";
    case "reconnecting":
      return "Reconnecting…";
    case "disconnected":
      return "The terminal closed.";
    default:
      return "";
  }
}

/** How often the window re-checks the login while it is open. */
export const SIGNIN_POLL_MS = 3000;

/** Who an account's login is, as the CLI wrote it in the account's folder
 * (`GET /api/connections/accounts` → `profiles[id]`). Never a token. */
export interface AccountIdentity {
  email: string;
  plan: string;
}

/** What the server says about one account's login. */
export interface AccountLogin {
  signed_in?: boolean | null;
  identity?: AccountIdentity | null;
  /** The other logins of the same agent that are this same account. */
  same_account_as?: string[];
}

/** "you@company.com · Team plan" (either part alone when the other is
 * unknown; "" for no identity). */
export function identityLine(id?: AccountIdentity | null): string {
  if (!id) return "";
  return [id.email, id.plan].filter(Boolean).join(" · ");
}

function isSignedIn(a: AccountLogin | null | undefined): boolean {
  return !!a && (a.signed_in === true || !!a.identity);
}

/** Whether a sign-in has landed, from the account's login when the watch
 * started (`before`) to now: signed in where it was not, or signed in as
 * someone else (a "Sign in again" with another account). */
export function loginLanded(before: AccountLogin | null, now: AccountLogin | null): boolean {
  if (!isSignedIn(now)) return false;
  if (!isSignedIn(before)) return true;
  return (now?.identity?.email || "") !== (before?.identity?.email || "");
}

/** The refusal for a second sign-in of one account (SPEC §9.4). */
export function sameAccountText(labels: string[]): string {
  return "That's the same account as " + labels.join(" and ") + ", so it adds no room. Sign in with a different one.";
}

/** One read of an account's login; null when unknown. */
export async function readAccountLogin(profile: string): Promise<AccountLogin | null> {
  const d = await api<{ profiles?: Record<string, AccountLogin> }>("/api/connections/accounts");
  return d?.profiles?.[profile] ?? null;
}

/** An account profile's login, re-checked every SIGNIN_POLL_MS while
 * `active`: null until a sign-in lands (`loginLanded`), then what it landed
 * as (with `same_account_as` when it is a second login of one account). */
export function useAccountLoginWatch(profile: string | undefined, active = true): AccountLogin | null {
  const [landed, setLanded] = useState<AccountLogin | null>(null);
  useEffect(() => {
    setLanded(null);
    if (!profile || !active) return;
    let live = true;
    let before: AccountLogin | null | undefined;
    const check = async () => {
      try {
        const now = await readAccountLogin(profile);
        if (!live) return;
        if (before === undefined) {
          before = now;
          return;
        }
        if (loginLanded(before, now)) {
          setLanded(now);
          window.clearInterval(t);
        }
      } catch {
        /* the conn banner owns an unreachable server */
      }
    };
    void check();
    const t = window.setInterval(check, SIGNIN_POLL_MS);
    return () => {
      live = false;
      window.clearInterval(t);
    };
  }, [profile, active]);
  return landed;
}

/** Whether `provider`'s login has landed, re-checked every SIGNIN_POLL_MS
 * while `active`: the ambient login (`/api/setup` → `logins`), or with a
 * `profile` that account's own login (`useAccountLoginWatch`). Shared by the
 * sign-in window and the first-run card's in-place sign-in. */
export function useLoginWatch(provider: string, profile?: string, active = true): boolean {
  const [signedIn, setSignedIn] = useState(false);
  const account = useAccountLoginWatch(profile, active);
  useEffect(() => {
    if (profile || !active) return;
    let live = true;
    const t = window.setInterval(async () => {
      try {
        const d = await api<{ logins?: Array<{ name: string; logged_in: boolean | null }> }>("/api/setup");
        if (!live) return;
        if ((d?.logins || []).some((l) => l.name === provider && l.logged_in === true)) {
          setSignedIn(true);
          window.clearInterval(t);
        }
      } catch {
        /* the conn banner owns an unreachable server */
      }
    }, SIGNIN_POLL_MS);
    return () => {
      live = false;
      window.clearInterval(t);
    };
  }, [provider, profile, active]);
  return profile ? !!account : signedIn;
}

/** The login terminal's path (`?profile=` runs it in that account's dir). */
export function loginTerminalPath(provider: string, profile?: string): string {
  const query = profile ? "?profile=" + encodeURIComponent(profile) : "";
  return "/api/providers/" + encodeURIComponent(provider) + "/login-terminal" + query;
}

/** What `login-close?discard=1` answers: whether the new account went. */
export interface DiscardResult {
  discarded?: boolean;
  reason?: string;
}

/** The `login-close` path (POST), `discard=1` with a profile. */
export function loginClosePath(provider: string, profile?: string, discard = false): string {
  const params = new URLSearchParams();
  if (profile) params.set("profile", profile);
  if (discard && profile) params.set("discard", "1");
  const query = params.toString() ? "?" + params.toString() : "";
  return "/api/providers/" + encodeURIComponent(provider) + "/login-close" + query;
}

/** Tear the login terminal down (`login-close`); never throws. `discard`
 * (Add an account, left before it finished) also removes the new account
 * and its folder, when the server agrees it holds no login of its own. */
export async function closeLoginTerminal(provider: string, profile?: string, discard = false): Promise<DiscardResult | null> {
  try {
    return await api<DiscardResult>(loginClosePath(provider, profile, discard), { method: "POST" });
  } catch {
    /* closing the window is what the user asked for either way */
    return null;
  }
}

/** The sign-in link the login terminal printed, or "" before it shows one
 * (`login-link`): for "Copy sign-in link", to sign in from a private window
 * with an account other than the browser's. */
export async function signInLink(provider: string, profile?: string): Promise<string> {
  const query = profile ? "?profile=" + encodeURIComponent(profile) : "";
  try {
    const d = await api<{ url?: string }>("/api/providers/" + encodeURIComponent(provider) + "/login-link" + query);
    return d?.url || "";
  } catch {
    return "";
  }
}

export function SignInWindow({
  provider,
  profile,
  onClose,
}: {
  provider: string;
  /** An auth profile id: the login runs in that account's own config dir
   * (`?profile=`), so a second account signs in without touching the first. */
  profile?: string;
  onClose(): void;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const state = useWsTerm(hostRef, loginTerminalPath(provider, profile), true);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  // An account's sign-in is watched in its own folder, and says who it
  // landed as; the CLI's own login is watched through /api/setup.
  const account = useAccountLoginWatch(profile);
  const ambient = useLoginWatch(provider, undefined, !profile);
  const signedIn = profile ? !!account : ambient;
  const who = identityLine(account?.identity);
  const same = account?.same_account_as || [];

  const close = async () => {
    await closeLoginTerminal(provider, profile);
    closeRef.current();
  };

  const status = same.length
    ? sameAccountText(same)
    : signedIn
    ? who
      ? "Signed in as " + who + ". You can close this window."
      : "Signed in. You can close this window."
    : state === "disconnected"
      ? "The terminal closed. If you didn't finish, close this and try again."
      : termStateText(state);

  // Escape is caught in the capture phase: it must close this window before
  // the terminal inside it (or the dialog under it) sees the key.
  useEscapeFirst("signin-dialog", () => void close());

  return (
    <Dialog
      size="L"
      id="signin-dialog"
      className="prov-login-panel"
      title={"Sign in to " + agentDisplayName(provider) + (profile ? " (" + profile + ")" : "")}
      purpose="The agent's own sign-in runs in the terminal below. Closing this window ends it."
      onCancel={() => void close()}
      // Done once signed in: until then Cancel (or the ×) leaves.
      verb={{
        id: "signin-close",
        label: "Done",
        onRun: () => void close(),
        disabled: !signedIn,
        title: signedIn ? undefined : "Sign in through the terminal first",
      }}
    >
      <p className={signedIn && !same.length ? "signin-ok" : "muted"} id="signin-status" role="status">
        {signedIn && !same.length && (
          <>
            <Icon name="check" size={12} />{" "}
          </>
        )}
        {status}
      </p>
      {!signedIn && (
        <ol className="signin-steps muted" id="signin-steps">
          {signInSteps(provider).map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ol>
      )}
      <div className="prov-login-term login-term-dark" ref={hostRef} />
    </Dialog>
  );
}

/** The button + its window. `onDone` runs after the window closes. `profile`
 * signs an auth profile's own account in (Settings → Accounts); `label`
 * replaces the "Sign in to <Agent>" text (a row that already names the agent
 * just says "Sign in"). */
export function AgentSignIn({
  provider,
  profile,
  label,
  onDone,
  className,
  dataTour,
  primary,
}: {
  provider: string;
  profile?: string;
  label?: string;
  onDone(): void;
  className?: string;
  /** A tour hook (`data-tour`), e.g. "setup-next" on the checklist's step ②. */
  dataTour?: string;
  /** The step to do next (the setup checklist): the system's primary. */
  primary?: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        className={(primary ? "btn btn-primary" : "btn btn-secondary") + " agent-signin-btn" + (className ? " " + className : "")}
        data-tour={dataTour}
        onClick={(e) => {
          e.stopPropagation();
          setOpen(true);
        }}
      >
        {label || "Sign in to " + agentDisplayName(provider)}
      </button>
      {open && (
        <SignInWindow
          provider={provider}
          profile={profile}
          onClose={() => {
            setOpen(false);
            notifyConnectionsChanged();
            onDone();
          }}
        />
      )}
    </>
  );
}
