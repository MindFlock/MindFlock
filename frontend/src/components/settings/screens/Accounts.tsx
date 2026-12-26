/** Settings › Accounts & limits (SPEC §9.4, T-073): your accounts in order,
 * the room each has, the rules per agent, and where the plan went.
 *
 *   a card per agent pool   Claude Code, Codex (accounts/PoolCard.tsx): the
 *                           accounts in order with their bars, ⋯ actions and
 *                           the rules inside the card; one account says what
 *                           happens at its limit and offers a second
 *   API keys                accounts/ApiKeysCard.tsx: keys instead of logins,
 *                           and the account new sessions start on
 *   your other computers    accounts/RemoteSignIn.tsx: add a Claude Code
 *                           account on one, its sign-in shown here
 *   Where your plan went    accounts/PlanWent.tsx
 *   the safety line         always visible
 *
 * Spending (budgets, resume, model downshift, warm windows) is the next
 * part of the section (Spending.tsx).
 *
 * Reads: the profiles (useAuthProfiles), the pools
 * (/api/settings/auth-profiles/pools), each account's meters
 * (/api/usage?refresh=1, the popover's read) and who each account is
 * (/api/connections/accounts). Nothing here shows a key or a token. */

import { accountInUseTitle } from "./accountWords";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import type { AuthProfile, AuthProfilesResponse } from "../../../api/types";
import { Icon } from "../../../icons";
import { toast } from "../../../lib/toast";
import { queryClient, refreshAuthProfiles, refreshUsage, useAuthProfiles } from "../../../state/queries";
import { takeAccountsIntent } from "../../setup/accountsIntent";
import { SignInWindow } from "../../dialogs/AgentSignIn";
import { Confirm } from "../../ui/Confirm";
import { Dialog } from "../../ui/Dialog";
import { Field } from "../../ui/Field";
import { poolsOf, type UsageAnswer } from "../../bars/items/usage/usageItemModel";
import { flashSaved } from "../savedCue";
import type { ScreenProps } from "../SettingsDialog";
import { AddAccount } from "./accounts/AddAccount";
import { ApiKeysCard } from "./accounts/ApiKeysCard";
import { PlanWent } from "./accounts/PlanWent";
import { PoolCard } from "./accounts/PoolCard";
import { OtherComputers } from "./accounts/RemoteSignIn";
import {
  OWN_LOGIN,
  SAFETY_LINE,
  planWent,
  poolViews,
  profilesInPoolOrder,
  type AccountAction,
  type AccountLoginInfo,
  type AccountRow,
  type PoolConfig,
} from "./accounts/accountsModel";
import "./accounts/accounts.css";

/** The id a new account is saved under: what was typed, else one made from
 * its label ("Work laptop" → "work-laptop"). */
export function accountId(id: string, label: string): string {
  const typed = (id || "").trim().toLowerCase();
  if (typed) return typed;
  return (label || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/^[-_]+|-+$/g, "")
    .slice(0, 64);
}

const POOLS_KEY = ["auth-pools"];
/** Under "usage", so every usage refresh reads the meters again. */
const METERS_KEY = ["usage", "accounts"];
const LOGINS_KEY = ["auth-logins"];

/** A removal waiting for its answer: first the plain one, then (when the
 * server refuses because sessions still use the account) "Remove anyway". */
type Removing = { profile: AuthProfile; force?: string };

export function Accounts(_: ScreenProps) {
  const { data } = useAuthProfiles();
  const profiles: AuthProfile[] = data?.profiles || [];
  const defaultId = data?.default_profile || "";
  // $MINDFLOCK_AUTH_PROFILE beats the stored default at launch.
  const envPinned = data?.default_profile_env || "";
  // Setup's "Add an API key" link: open the key form, once, for that agent.
  const [intent] = useState(takeAccountsIntent);

  const pools = useQuery({
    queryKey: POOLS_KEY,
    queryFn: () => api<{ pools?: Record<string, PoolConfig> }>("/api/settings/auth-profiles/pools"),
  });
  const meters = useQuery({
    queryKey: METERS_KEY,
    queryFn: () => api<UsageAnswer>("/api/usage?refresh=1"),
    staleTime: 60_000,
  });
  const logins = useQuery({
    queryKey: LOGINS_KEY,
    queryFn: () => api<{ profiles?: Record<string, AccountLoginInfo> }>("/api/connections/accounts"),
  });

  const [error, setError] = useState("");
  const [adding, setAdding] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<{ agent: string; id: string; name: string } | null>(null);
  const [signingIn, setSigningIn] = useState<{ agent: string; id: string } | null>(null);
  const [removing, setRemoving] = useState<Removing | null>(null);

  const reloadAll = () => {
    void refreshAuthProfiles();
    void queryClient.invalidateQueries({ queryKey: POOLS_KEY });
    void queryClient.invalidateQueries({ queryKey: LOGINS_KEY });
    void refreshUsage();
  };

  /** Save the whole profiles list. `from`: the control, for "✓ Saved". */
  const save = async (next: AuthProfile[], nextDefault?: string, force?: boolean, from?: Element | null, said = "Accounts saved"): Promise<void> => {
    setError("");
    try {
      const body: Record<string, unknown> = { profiles: next };
      if (nextDefault !== undefined) body.default_profile = nextDefault;
      if (force) body.force = true;
      await api<AuthProfilesResponse>("/api/settings/auth-profiles", { json: body, method: "PUT" });
      reloadAll();
      if (!(from && flashSaved(from))) toast(said);
    } catch (err) {
      // 409: sessions still run on an account being removed. Ask once more.
      const msg = (err as Error).message || "";
      const gone = profiles.find((p) => !next.some((n) => n.id === p.id));
      if (/still in use by/.test(msg) && gone) {
        setRemoving({ profile: gone, force: accountInUseTitle(gone.label || gone.id, msg) });
        return;
      }
      setError(msg || "Couldn't save the accounts.");
    }
  };

  /** Change one pool; the order and rules show at once, then the server's. */
  const savePool = async (agent: string, changes: Partial<PoolConfig> & { reserve_id?: string | null }, from?: Element | null) => {
    setError("");
    const before = queryClient.getQueryData<{ pools?: Record<string, PoolConfig> }>(POOLS_KEY);
    if (before?.pools?.[agent]) {
      queryClient.setQueryData(POOLS_KEY, { pools: { ...before.pools, [agent]: { ...before.pools[agent], ...changes } } });
    }
    try {
      const r = await api<{ pool?: PoolConfig }>("/api/settings/auth-profiles/pools/" + encodeURIComponent(agent), {
        json: changes,
        method: "PUT",
      });
      const now = queryClient.getQueryData<{ pools?: Record<string, PoolConfig> }>(POOLS_KEY);
      if (r?.pool) queryClient.setQueryData(POOLS_KEY, { pools: { ...(now?.pools || {}), [agent]: r.pool } });
      // The order is the one the usage popover and new sessions read; the
      // profiles list follows it, for the lists that read that (New, the
      // account chip).
      void refreshUsage();
      if (changes.order) {
        const next = profilesInPoolOrder(profiles, agent, changes.order);
        if (next.some((p, i) => p.id !== profiles[i]?.id)) {
          await save(next, undefined, undefined, from);
          return;
        }
      }
      if (!(from && flashSaved(from))) toast("Saved");
    } catch (err) {
      if (before) queryClient.setQueryData(POOLS_KEY, before);
      setError((err as Error).message || "Couldn't save that.");
    }
  };

  const poolMap = pools.data?.pools || {};
  const views = poolViews(poolMap, poolsOf(meters.data), logins.data?.profiles);

  const onAction = (agent: string, a: AccountRow, action: AccountAction) => {
    const pool = poolMap[agent];
    if (!pool) return;
    const row = document.getElementById("acct-" + agent + "-" + a.id);
    if (action === "rename") setRenaming({ agent, id: a.id, name: a.name });
    else if (action === "signin") setSigningIn({ agent, id: a.id });
    else if (action === "keep") void savePool(agent, { reserve_id: a.kept ? "" : a.id }, row);
    else if (action === "leave-out") {
      const out = pool.left_out || [];
      void savePool(agent, { left_out: a.leftOut ? out.filter((x) => x !== a.id) : [...out, a.id] }, row);
    } else if (action === "remove") {
      const p = profiles.find((x) => x.id === a.id);
      if (p) setRemoving({ profile: p });
    }
  };

  return (
    <div className="acct-screen">
      <div className="acct-pools" id="accounts-pools">
        {views.map((v) => (
          <PoolCard key={v.agent} view={v} pool={poolMap[v.agent]} savePool={savePool} onAction={onAction} onAdd={setAdding} />
        ))}
      </div>
      {pools.isSuccess && !views.length && (
        <p className="acct-one-line" id="acct-none">
          No agent with accounts is signed in on this computer yet.{" "}
          <button type="button" className="linklike" id="acct-add-signin" onClick={() => setAdding("")}>
            Add an account
          </button>
        </p>
      )}

      <ApiKeysCard
        profiles={profiles}
        defaultId={defaultId}
        envPinned={envPinned}
        intentProvider={intent?.provider}
        save={save}
        onRemove={(p) => setRemoving({ profile: p })}
        setError={setError}
      />

      <OtherComputers />

      <PlanWent views={planWent(poolsOf(meters.data))} />

      {error && (
        <p className="acct-error" role="alert">
          {error}
        </p>
      )}

      <p className="acct-safety" id="accounts-safety">
        <Icon name="k-permission" size={14} />
        <span>{SAFETY_LINE}</span>
      </p>

      {adding != null && <AddAccount agent={adding || undefined} onClose={() => setAdding(null)} onAdded={reloadAll} />}

      {signingIn && (
        <SignInWindow
          provider={signingIn.agent}
          profile={signingIn.id === OWN_LOGIN ? undefined : signingIn.id}
          onClose={() => {
            setSigningIn(null);
            reloadAll();
          }}
        />
      )}

      {renaming && (
        <RenameDialog
          name={renaming.name}
          onCancel={() => setRenaming(null)}
          onRename={(label) => {
            const { agent, id } = renaming;
            setRenaming(null);
            void save(
              profiles.map((p) => (p.id === id ? { ...p, label } : p)),
              undefined,
              undefined,
              document.getElementById("acct-" + agent + "-" + id),
            );
          }}
        />
      )}

      {removing && (
        <Confirm
          destructive
          title={removing.force ? removing.force + "." : "Remove " + (removing.profile.label || removing.profile.id) + "?"}
          body={
            removing.force
              ? "Remove it anyway? Those sessions run on the agent's own login until you give them another account."
              : "MindFlock stops using it. Sessions you start later can't pick it."
          }
          verb={removing.force ? "Remove anyway" : "Remove"}
          onCancel={() => setRemoving(null)}
          onConfirm={() => {
            const r = removing;
            setRemoving(null);
            void save(
              profiles.filter((x) => x.id !== r.profile.id),
              defaultId === r.profile.id ? "" : undefined,
              !!r.force,
              null,
              "Removed " + (r.profile.label || r.profile.id),
            );
          }}
        />
      )}
    </div>
  );
}

/** Rename an account: one field. */
function RenameDialog({ name, onCancel, onRename }: { name: string; onCancel(): void; onRename(label: string): void }) {
  const [v, setV] = useState(name);
  const ok = !!v.trim() && v.trim() !== name;
  return (
    <Dialog
      size="S"
      title={"Rename " + name}
      purpose="Only the name changes. Its login and its place in the order stay."
      onCancel={onCancel}
      verb={{ label: "Rename", onRun: () => ok && onRename(v.trim()), disabled: !ok }}
    >
      <Field label="Name" value={v} onChange={setV} autoComplete="off" />
    </Dialog>
  );
}
