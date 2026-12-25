/** Add an account (SPEC §9.4): a second login of an agent, in three steps.
 *
 *   1. Name      — what the account is called ("Work"); creates its entry.
 *   2. Sign in   — the agent's own login runs in a small terminal under
 *                  "Show sign-in details" (the browser opens from it);
 *                  "Copy sign-in link" for a private window. The step
 *                  watches the account's folder and reads back who signed
 *                  in: "✓ Signed in as you@company.com · Team plan", or
 *                  "That's the same account as Personal…" (it adds nothing).
 *   3. Place in order — where it goes in the agent's list of accounts.
 *
 * Logins are never copied: the account signs in once, in its own folder.
 * Leaving before the sign-in lands leaves nothing behind — the terminal
 * closes and the server removes the new entry and its folder
 * (`login-close?discard=1`), which it does only for an account holding no
 * login of its own. Nothing here signs in by itself: the person runs the
 * sign-in. */

import { useEffect, useRef, useState } from "react";
import { api } from "../../../../api/client";
import type { AuthProfile, AuthProfilesResponse } from "../../../../api/types";
import { Icon } from "../../../../icons";
import { copyText } from "../../../../lib/clipboard";
import { toast } from "../../../../lib/toast";
import { useWsTerm } from "../../../../lib/wsTerm";
import { refreshAuthProfiles } from "../../../../state/queries";
import {
  agentDisplayName,
  closeLoginTerminal,
  identityLine,
  loginClosePath,
  loginTerminalPath,
  sameAccountText,
  signInLink,
  signInSteps,
  termStateText,
  useAccountLoginWatch,
  type AccountLogin,
} from "../../../dialogs/AgentSignIn";
import { notifyConnectionsChanged } from "../Connections";
import { AgentLogo } from "../../../ui/AgentLogo";
import { Button } from "../../../ui/Button";
import { Dialog } from "../../../ui/Dialog";
import { Field } from "../../../ui/Field";
import { Row } from "../../../ui/Row";
import { Segment } from "../../../ui/Segment";
import { Tooltip } from "../../../ui/Tooltip";
import { accountId } from "../Accounts";
import "./AddAccount.css";

/** Agents a second login can be added for (an `account` route each). */
export const ADD_ACCOUNT_AGENTS = ["claude", "codex"] as const;

export type AddStep = "name" | "signin" | "order";

const STEPS: AddStep[] = ["name", "signin", "order"];
const STEP_NAMES: Record<AddStep, string> = { name: "Name", signin: "Sign in", order: "Place in order" };

/** "Step 2 of 3 · Sign in". */
export function stepLine(step: AddStep): string {
  return "Step " + (STEPS.indexOf(step) + 1) + " of " + STEPS.length + " · " + STEP_NAMES[step];
}

/** The id the new account is saved under: made from its name, made unique
 * among `taken` ("work", "work-2", …). "" when the name makes no id. */
export function newAccountId(name: string, taken: string[]): string {
  const base = accountId("", name).slice(0, 60);
  if (!base || base === "default") return base ? "default-2" : "";
  const used = new Set(taken);
  if (!used.has(base)) return base;
  for (let n = 2; n < 100; n++) if (!used.has(base + "-" + n)) return base + "-" + n;
  return "";
}

/** Why the name cannot be used, or "". */
export function nameProblem(name: string, agent: string, profiles: AuthProfile[]): string {
  const t = name.trim();
  if (!t) return "Give the account a name.";
  if (!accountId("", t)) return "Use at least one letter or digit in the name.";
  const same = profiles.find(
    (p) => p.kind === "account" && (p.provider || "claude") === agent && (p.label || p.id).trim().toLowerCase() === t.toLowerCase(),
  );
  return same ? "There's already an account named " + (same.label || same.id) + "." : "";
}

/** `order` with `id` moved one place up (-1) or down (+1). */
export function moveInOrder(order: string[], id: string, by: -1 | 1): string[] {
  const at = order.indexOf(id);
  const to = at + by;
  if (at < 0 || to < 0 || to >= order.length) return order;
  const next = order.slice();
  next.splice(at, 1);
  next.splice(to, 0, id);
  return next;
}

/** What step 2 shows under its buttons, from what the watch saw. */
export function signInStatus(landed: AccountLogin | null): { kind: "wait" | "ok" | "same"; text: string } {
  if (!landed) return { kind: "wait", text: "Waiting for you to sign in…" };
  const same = landed.same_account_as || [];
  if (same.length) return { kind: "same", text: sameAccountText(same) };
  const who = identityLine(landed.identity);
  return { kind: "ok", text: who ? "Signed in as " + who : "Signed in" };
}

interface Pool {
  order: string[];
  labels: Record<string, string>;
}

/** The agent's own login reads as a place in the list, not as a name. */
function poolLabel(pool: Pool, id: string): string {
  const label = pool.labels[id] || id;
  return label === "your own login" ? "Your own login" : label;
}

export function AddAccount({
  agent: fixedAgent,
  onClose,
  onAdded,
}: {
  /** The agent whose card opened it; without one, step 1 asks. */
  agent?: string;
  onClose(): void;
  /** The account was added (it is signed in and in the order). */
  onAdded?(id: string): void;
}) {
  const [agent, setAgent] = useState<string>(fixedAgent || "claude");
  const [step, setStep] = useState<AddStep>("name");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [profileId, setProfileId] = useState("");
  // A remount of the sign-in terminal ("Sign in with a different one").
  const [attempt, setAttempt] = useState(0);
  const [detailsOpen, setDetailsOpen] = useState(agent === "claude");
  const [pool, setPool] = useState<Pool | null>(null);
  const [order, setOrder] = useState<string[]>([]);
  // Who signed in, kept for step 3 (the watch stops after step 2).
  const [signedAs, setSignedAs] = useState("");
  const landed = useAccountLoginWatch(profileId || undefined, step === "signin" && !!profileId);
  const status = signInStatus(landed);

  // What to undo if the dialog goes away mid-sign-in (Settings closed, the
  // page left): the account made in step 1 and not yet signed in.
  const pending = useRef<{ agent: string; id: string } | null>(null);
  useEffect(() => {
    // A tab closed or reloaded mid-sign-in never unmounts: the same cleanup
    // goes as a beacon (same origin, so it carries the sign-in cookie).
    const onHide = () => {
      const p = pending.current;
      if (p && typeof navigator !== "undefined" && navigator.sendBeacon)
        navigator.sendBeacon(loginClosePath(p.agent, p.id, true));
    };
    window.addEventListener("pagehide", onHide);
    return () => {
      window.removeEventListener("pagehide", onHide);
      const p = pending.current;
      if (p) void closeLoginTerminal(p.agent, p.id, true).then(() => refreshAuthProfiles());
    };
  }, []);

  const loadProfiles = () => api<AuthProfilesResponse>("/api/settings/auth-profiles");

  /** Step 1 → 2: the account's entry is made, so its sign-in has a folder. */
  const create = async () => {
    setError("");
    setBusy(true);
    try {
      const view = await loadProfiles();
      const profiles = view.profiles || [];
      const problem = nameProblem(name, agent, profiles);
      if (problem) {
        setError(problem);
        return;
      }
      const id = newAccountId(name, profiles.map((p) => p.id));
      if (!id) {
        setError("Pick a shorter name.");
        return;
      }
      const mine: AuthProfile = { id, label: name.trim(), kind: "account", provider: agent };
      await api<AuthProfilesResponse>("/api/settings/auth-profiles", {
        json: { profiles: [...profiles, mine] },
        method: "PUT",
      });
      pending.current = { agent, id };
      setProfileId(id);
      setDetailsOpen(agent === "claude");
      setStep("signin");
      void refreshAuthProfiles();
    } catch (err) {
      setError((err as Error).message || "Couldn't add the account.");
    } finally {
      setBusy(false);
    }
  };

  /** Close the sign-in terminal; with `discard`, the new account goes too. */
  const endSignIn = async (discard: boolean) => {
    const p = pending.current;
    if (!p) return null;
    const res = await closeLoginTerminal(p.agent, p.id, discard);
    if (!discard || res?.discarded) pending.current = null;
    void refreshAuthProfiles();
    notifyConnectionsChanged();
    return res;
  };

  /** A second login of one account adds nothing: it goes, and a fresh
   * entry of the same name signs in again. */
  const tryAnother = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await endSignIn(true);
      if (res && !res.discarded) {
        setError(res.reason || "Couldn't start again.");
        return;
      }
      setProfileId("");
      await create();
      setAttempt((n) => n + 1);
    } finally {
      setBusy(false);
    }
  };

  /** Step 2 → 3: the terminal closes; the account is kept. */
  const toOrder = async () => {
    setBusy(true);
    setSignedAs(status.text);
    await endSignIn(false);
    pending.current = null;
    try {
      const d = await api<{ pools?: Record<string, Pool> }>("/api/settings/auth-profiles/pools");
      const p = d?.pools?.[agent] || null;
      setPool(p);
      setOrder(p ? p.order : []);
    } catch {
      setPool(null);
    } finally {
      setBusy(false);
    }
    setStep("order");
  };

  const finish = async () => {
    setBusy(true);
    try {
      if (pool && order.join() !== pool.order.join()) {
        await api("/api/settings/auth-profiles/pools/" + encodeURIComponent(agent), {
          json: { order },
          method: "PUT",
        });
      }
      toast(name.trim() + " added");
      onAdded?.(profileId);
      onClose();
    } catch (err) {
      setError((err as Error).message || "Couldn't save the order.");
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    if (step === "signin" && status.kind !== "ok") {
      const res = await endSignIn(true);
      if (res && !res.discarded && res.reason) toast("Kept " + name.trim() + ": " + res.reason);
    } else if (step === "signin") {
      // Signed in to an account of its own: it stays, last in the order.
      await endSignIn(false);
      pending.current = null;
      toast(name.trim() + " added at the end of the order");
      onAdded?.(profileId);
    }
    onClose();
  };

  const verb =
    step === "name"
      ? { label: "Next", onRun: () => void create(), disabled: busy || !name.trim() }
      : step === "signin"
        ? { label: "Next", onRun: () => void toOrder(), disabled: busy || status.kind !== "ok" }
        : { label: "Add " + (name.trim() || "account"), onRun: () => void finish(), disabled: busy };

  return (
    <Dialog
      size="M"
      title="Add an account"
      purpose={stepLine(step)}
      onCancel={() => void cancel()}
      verb={verb}
      className="add-acct"
    >
      {step === "name" && (
        <div className="add-acct-step" data-step="name">
          {!fixedAgent && (
            <Row label="Agent" help="Whose account this is">
              <Segment
                options={ADD_ACCOUNT_AGENTS.map((a) => ({ value: a, label: agentDisplayName(a) }))}
                value={agent}
                onChange={(v) => setAgent(v)}
              />
            </Row>
          )}
          <Row label="Name" help="How it shows in lists and on sessions">
            <Field id="add-acct-name" value={name} onChange={setName} placeholder="Work" autoComplete="off" />
          </Row>
          <p className="add-acct-note">
            Logins are never copied. This account signs in once, in its own folder, and keeps
            your skills, settings and MCP servers.
          </p>
        </div>
      )}

      {step === "signin" && profileId && (
        <SignInStep
          key={profileId + ":" + attempt}
          agent={agent}
          profileId={profileId}
          name={name.trim()}
          status={status}
          detailsOpen={detailsOpen}
          onToggleDetails={() => setDetailsOpen((o) => !o)}
          onTryAnother={() => void tryAnother()}
          busy={busy}
        />
      )}

      {step === "order" && (
        <div className="add-acct-step" data-step="order">
          {pool && order.length > 1 ? (
            <>
              <p className="add-acct-lede">
                Sessions use {agentDisplayName(agent)} accounts in this order. When one hits its limit, the next one takes
                over.
              </p>
              <ol className="add-acct-order" id="add-acct-order">
                {order.map((id, i) => (
                  <li key={id} className={"add-acct-place" + (id === profileId ? " is-new" : "")}>
                    <span className="add-acct-pos" aria-hidden="true">
                      {i + 1}
                    </span>
                    <AgentLogo agent={agent} size={16} decorative />
                    <span className="add-acct-name">{poolLabel(pool, id)}</span>
                    {id === profileId && (
                      <span className="add-acct-moves">
                        <Tooltip label="Move up">
                          <Button
                            variant="quiet"
                            size="sm"
                            icon="chev-u"
                            aria-label={"Move " + name.trim() + " up"}
                            disabled={i === 0}
                            onClick={() => setOrder((o) => moveInOrder(o, id, -1))}
                          />
                        </Tooltip>
                        <Tooltip label="Move down">
                          <Button
                            variant="quiet"
                            size="sm"
                            icon="chev-d"
                            aria-label={"Move " + name.trim() + " down"}
                            disabled={i === order.length - 1}
                            onClick={() => setOrder((o) => moveInOrder(o, id, 1))}
                          />
                        </Tooltip>
                      </span>
                    )}
                  </li>
                ))}
              </ol>
            </>
          ) : (
            <p className="add-acct-lede">
              {name.trim()} is ready. Pick it for a session in New, or let MindFlock move to it when an account hits its
              limit.
            </p>
          )}
          <p className="add-acct-ok" role="status">
            <Icon name="check" size={12} /> {signedAs}
          </p>
        </div>
      )}

      {error && (
        <p className="add-acct-error" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}

/** Step 2: the agent's own login in a small terminal, and who signed in. */
function SignInStep({
  agent,
  profileId,
  name,
  status,
  detailsOpen,
  onToggleDetails,
  onTryAnother,
  busy,
}: {
  agent: string;
  profileId: string;
  name: string;
  status: ReturnType<typeof signInStatus>;
  detailsOpen: boolean;
  onToggleDetails(): void;
  onTryAnother(): void;
  busy: boolean;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const state = useWsTerm(hostRef, loginTerminalPath(agent, profileId), true);
  const conn = termStateText(state);
  const copyLink = async () => {
    const url = await signInLink(agent, profileId);
    if (!url) {
      toast("No sign-in link yet. Open the sign-in details and answer its questions first.");
      return;
    }
    toast((await copyText(url)) ? "Sign-in link copied. Open it in a private window." : "Couldn't copy the link");
  };
  return (
    <div className="add-acct-step" data-step="signin">
      <p className="add-acct-lede">
        Your browser opens to sign in to {agentDisplayName(agent)}. Sign in with the account you want as {name}.
        {agent === "claude" && " Claude Code asks two short questions first, in the sign-in details below."}
      </p>
      <div className="add-acct-actions">
        <Button variant="secondary" size="sm" icon="copy" id="add-acct-copy-link" onClick={() => void copyLink()}>
          Copy sign-in link
        </Button>
        <span className="add-acct-hint">For a private window, when your browser is signed in to another account.</span>
      </div>
      <p className={"add-acct-status is-" + status.kind} id="add-acct-status" role="status">
        {status.kind === "ok" && (
          <>
            <Icon name="check" size={12} />{" "}
          </>
        )}
        {status.text}
      </p>
      {status.kind === "same" && (
        <Button variant="secondary" size="sm" id="add-acct-again" className="add-acct-details" disabled={busy} onClick={onTryAnother}>
          Sign in with a different one
        </Button>
      )}
      <Button
        variant="quiet"
        size="sm"
        icon={detailsOpen ? "chev-d" : "chev-r"}
        className="add-acct-details"
        aria-expanded={detailsOpen}
        aria-controls="add-acct-term"
        onClick={onToggleDetails}
      >
        {detailsOpen ? "Hide sign-in details" : "Show sign-in details"}
      </Button>
      {/* Mounted while hidden: the login keeps running when the details
          are closed. */}
      <div id="add-acct-term" className="add-acct-detail" hidden={!detailsOpen}>
        <ol className="add-acct-steps">
          {signInSteps(agent).map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ol>
        {conn && <p className="add-acct-hint">{conn}</p>}
        <div className="add-acct-term login-term-dark" ref={hostRef} />
      </div>
    </div>
  );
}
