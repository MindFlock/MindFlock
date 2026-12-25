/** Settings → Accounts: auth profiles — run different sessions as different
 * identities without logging any CLI out.
 *
 * Three kinds: `account` (a second login of the CLI itself, isolated in its
 * own config dir — the personal-vs-work Claude case), `api_key` (a vendor key
 * injected at launch), `openrouter` (an OpenRouter key, with Test reporting
 * the key's real spend and the models it can reach — which also turns the
 * model field into a dropdown). The list round-trips masked: a key showing
 * "•••set" stays stored until replaced. */

import { useEffect, useMemo, useState } from "react";
import { takeAccountsIntent } from "../../setup/accountsIntent";
import { api } from "../../../api/client";
import type {
  AccountHomesResponse,
  AuthProfile,
  AuthProfilesResponse,
} from "../../../api/types";
import { AccountHome } from "../../accounts/AccountHome";
import { LIMIT_SWAP_LABELS } from "../../accounts/accountHomeText";
import { toast } from "../../../lib/toast";
import { flashSaved } from "../savedCue";
import { InfoTip } from "../../InfoTip";
import { agentName } from "../../../lib/agentNames";
import { refreshAuthProfiles, useAuthProfiles } from "../../../state/queries";
import { AgentSignIn } from "../../dialogs/AgentSignIn";
import { InlineConfirm, SECRET_MASK } from "../useSettings";
import type { ScreenProps } from "../SettingsDialog";
import { Icon } from "../../../icons";
import { AddAccount } from "./accounts/AddAccount";

const KINDS: Array<{ id: string; label: string; hint: string }> = [
  {
    id: "account",
    label: "CLI account",
    hint: "A separate login of the CLI itself (e.g. a work Claude subscription) in its own config dir.",
  },
  {
    id: "api_key",
    label: "API key",
    hint: "A vendor API key injected for the session's CLI (metered, no subscription).",
  },
  {
    id: "openrouter",
    label: "OpenRouter",
    hint: "Route the CLI through OpenRouter under its own key, with an optional model pin.",
  },
];

const AGENTS_BY_KIND: Record<string, string[]> = {
  account: ["claude", "codex"],
  api_key: ["claude", "codex", "aider", "goose"],
  openrouter: ["", "claude", "codex", "aider", "goose"],
};

interface OrProbe {
  ok?: boolean;
  usage?: number | null;
  limit?: number | null;
  models?: string[];
  error?: string;
}

const ID_RE = /^[a-z0-9][a-z0-9_-]{0,63}$/;

/** The id a new account is saved under: what was typed, else one made from
 * its label ("Work laptop" → "work-laptop"). A newcomer fills in the label
 * and leaves the id alone; that used to fail with "id must be lowercase
 * letters/digits/-/_ (max 64)". */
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

export function Accounts(_: ScreenProps) {
  const { data } = useAuthProfiles();
  const [profiles, setProfiles] = useState<AuthProfile[]>([]);
  const [defaultId, setDefaultId] = useState("");
  // $MINDFLOCK_AUTH_PROFILE beats the stored default at launch. Showing the
  // picker as live would let someone "set" a default that every session then
  // ignores.
  const [envPinned, setEnvPinned] = useState("");
  // Setup's "Add an API key" link leaves a one-shot intent: open the add form
  // on the API-key kind for that agent instead of the CLI-account default.
  const [intent] = useState(takeAccountsIntent);
  const [addOpen, setAddOpen] = useState(!!intent);
  const [draft, setDraft] = useState<AuthProfile>(
    intent ? { id: "", kind: "api_key", provider: intent.provider } : { id: "", kind: "api_key" }
  );
  // A second sign-in of an agent goes through Add an account (three steps,
  // the login never copied); this screen's own form is for keys.
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const [probes, setProbes] = useState<Record<string, OrProbe>>({});
  const [testing, setTesting] = useState<string>("");
  // A removal the server refused because sessions still use the account: the
  // save that was refused, held until someone answers the inline confirm below.
  const [pendingForce, setPendingForce] = useState<{
    next: AuthProfile[];
    nextDefault?: string;
    msg: string;
  } | null>(null);

  // What each CLI account shares with the real CLI home, its copied-login
  // warning, and the history / limit-swap options (GET /api/connections/accounts).
  const [homes, setHomes] = useState<AccountHomesResponse | null>(null);
  const loadHomes = () =>
    api<AccountHomesResponse>("/api/connections/accounts")
      .then(setHomes)
      .catch(() => setHomes(null));
  useEffect(() => {
    void loadHomes();
  }, [data]);
  const saveHomes = async (body: Record<string, unknown>, from?: Element | null) => {
    setError("");
    try {
      const r = await api<AccountHomesResponse>("/api/connections/accounts", { json: body });
      setHomes(r);
      if (r.warning) setError(r.warning);
      else if (!(from && flashSaved(from))) toast("Saved");
    } catch (err) {
      setError((err as Error).message || "could not save");
    }
  };

  useEffect(() => {
    setProfiles(data?.profiles || []);
    setDefaultId(data?.default_profile || "");
    setEnvPinned(data?.default_profile_env || "");
  }, [data]);

  /** `from`: the control the save is about, for the inline "Saved" cue by its
   * row; a button outside a row (Make default, Remove, Add) gets the toast. */
  const save = async (next: AuthProfile[], nextDefault?: string, force?: boolean, from?: Element | null) => {
    setError("");
    setPendingForce(null);
    try {
      const body: Record<string, unknown> = { profiles: next };
      if (nextDefault !== undefined) body.default_profile = nextDefault;
      if (force) body.force = true;
      const r = await api<AuthProfilesResponse>("/api/settings/auth-profiles", {
        json: body,
        method: "PUT",
      });
      setProfiles(r.profiles || []);
      setDefaultId(r.default_profile || "");
      setEnvPinned(r.default_profile_env || "");
      void refreshAuthProfiles();
      if (!(from && flashSaved(from))) toast("Accounts saved");
    } catch (err) {
      // 409: sessions are still pinned to an account being removed. They would
      // silently fall back to the CLI's own login, so the server refuses until
      // someone has actually read the list — offer that decision here rather
      // than reporting a dead end. Inline, because the desktop app has no
      // native confirm (see InlineConfirm).
      const msg = (err as Error).message || "";
      if (/still in use by/.test(msg)) {
        setPendingForce({
          next,
          nextDefault,
          msg: msg.replace(/, or resend with force.*$/, ""),
        });
        return;
      }
      setError(msg);
    }
  };

  const patch = (id: string, p: Partial<AuthProfile>, from?: Element | null) =>
    save(
      profiles.map((x) => (x.id === id ? { ...x, ...p } : x)),
      undefined,
      undefined,
      from
    );

  const addDraft = () => {
    const id = accountId(draft.id, draft.label || "");
    if (!ID_RE.test(id)) {
      setError(
        id
          ? "The short name can only use lowercase letters, digits, - and _ (64 at most)."
          : "Give the account a label or a short name."
      );
      return;
    }
    if (profiles.some((p) => p.id === id)) {
      setError(`'${id}' already exists`);
      return;
    }
    if (draft.kind !== "account" && !(draft.api_key || "").trim()) {
      setError("this kind needs an API key");
      return;
    }
    void save([...profiles, { ...draft, id }]);
    setDraft({ id: "", kind: "api_key" });
    setAddOpen(false);
  };

  const testOpenrouter = async (p: AuthProfile) => {
    setTesting(p.id);
    try {
      const r = await api<OrProbe>("/api/settings/test/openrouter", {
        json: { profile_id: p.id, api_key: p.api_key, base_url: p.base_url },
      });
      setProbes((m) => ({ ...m, [p.id]: r }));
      toast(r?.ok ? "OpenRouter key works" : "OpenRouter test failed");
    } catch (err) {
      setProbes((m) => ({ ...m, [p.id]: { ok: false, error: (err as Error).message } }));
    } finally {
      setTesting("");
    }
  };

  const kindMeta = useMemo(
    () => Object.fromEntries(KINDS.map((k) => [k.id, k])),
    []
  );

  return (
    <>
      <p className="set-hint set-block-hint">
        A personal Claude subscription next to a work one, or an OpenRouter key with its own
        model, without logging any CLI out.
        <InfoTip>
          Pick one per session in the New dialog or the pane header's account chip; swapping a
          live session just restarts its agent under the new identity. Each Claude account's
          usage is tracked separately in the cost panel.
        </InfoTip>
      </p>

      <label className="set-row">
        <span className="set-label">Default for new sessions</span>
        <select
          id="acct-default"
          value={defaultId}
          disabled={!!envPinned}
          onChange={(e) => save(profiles, e.target.value, undefined, e.target)}
        >
          <option value="">Each CLI's own login (no profile)</option>
          {profiles.map((p) => (
            <option key={p.id} value={p.id}>
              {p.label || p.id}
            </option>
          ))}
        </select>
        <span className="set-hint">
          {envPinned
            ? `Pinned by $MINDFLOCK_AUTH_PROFILE=${envPinned} in the server's
               environment, which wins over anything saved here. Unset it to
               choose from this screen.`
            : "Sessions created without an explicit account run as this identity."}
        </span>
      </label>

      {homes?.limit_swap_wired && (
        <label className="set-row">
          <span className="set-label">When a session hits its limit</span>
          <select
            id="acct-limit-swap"
            value={homes.limit_swap}
            onChange={(e) => void saveHomes({ limit_swap: e.target.value }, e.target)}
          >
            {(homes.limit_swap_modes || ["off"]).map((m) => (
              <option key={m} value={m}>
                {LIMIT_SWAP_LABELS[m] || m}
              </option>
            ))}
          </select>
          <span className="set-hint">
            Another account of the same agent, signed in and not known to be
            spent. The move is the account chip's swap: the agent restarts on
            that account.
          </span>
        </label>
      )}

      <div className="prov-conn-list" id="acct-list">
        {profiles.map((p) => {
          const probe = probes[p.id];
          const models = probe?.models || [];
          return (
            <div className="prov-conn" key={p.id} data-account={p.id}>
              <div className="prov-conn-head">
                <span className="prov-name">{p.label || p.id}</span>
                <span className="prov-badge">{kindMeta[p.kind]?.label || p.kind}</span>
                {p.kind !== "openrouter" && (
                  <span className="prov-badge prov-badge-src">{agentName(p.provider || "claude")}</span>
                )}
                {p.id === defaultId && <span className="prov-badge">default</span>}
              </div>

              {p.kind === "account" ? (
                <>
                  <p className="set-hint">
                    Lives in <code>{p.resolved_config_dir || p.config_dir || "…"}</code>.
                  </p>
                  <AccountHome
                    id={p.id}
                    home={homes?.profiles?.[p.id]}
                    onShareHistory={(on, from) =>
                      void saveHomes({ profile_id: p.id, share_history: on }, from)
                    }
                  />
                  {/* The CLI's own sign-in, scoped to this account's config dir
                      (`?profile=`), in an in-app terminal — the command stays
                      as the copyable fallback for a terminal of your own. */}
                  <div className="prov-conn-actions setup-acct-row">
                    <AgentSignIn
                      provider={p.provider || "claude"}
                      profile={p.id}
                      label="Sign in"
                      onDone={() => {
                        void refreshAuthProfiles();
                        void loadHomes();
                      }}
                    />
                    {p.login_command && (
                      <button
                        type="button"
                        className="linklike"
                        onClick={() => {
                          void navigator.clipboard?.writeText(p.login_command || "");
                          toast("Login command copied");
                        }}
                      >
                        Copy login command
                      </button>
                    )}
                  </div>
                  {p.login_command && (
                    <p className="set-hint">
                      In a terminal: <code>{p.login_command}</code> — or{" "}
                      <code>mindflock accounts login {p.id}</code>
                    </p>
                  )}
                </>
              ) : (
                <>
                  <label className="set-row">
                    <span className="set-label">API key</span>
                    <input
                      type="password"
                      autoComplete="off"
                      placeholder={p.api_key === SECRET_MASK ? "•••set (saved)" : "paste a key"}
                      defaultValue=""
                      onBlur={(e) => {
                        if (e.target.value.trim()) patch(p.id, { api_key: e.target.value.trim() }, e.target);
                      }}
                    />
                  </label>
                  <label className="set-row">
                    <span className="set-label">Model</span>
                    {models.length ? (
                      <select
                        value={p.model || ""}
                        onChange={(e) => patch(p.id, { model: e.target.value }, e.target)}
                      >
                        <option value="">CLI's own default</option>
                        {/* A stored pin missing from the fetched catalog must
                            stay visible, not read as "CLI's own default". */}
                        {!!p.model && !models.includes(p.model) && (
                          <option value={p.model}>{p.model} (saved)</option>
                        )}
                        {models.map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        type="text"
                        autoComplete="off"
                        placeholder={
                          p.kind === "openrouter" ? "anthropic/claude-sonnet-4.5" : "model id"
                        }
                        defaultValue={p.model || ""}
                        onBlur={(e) => {
                          if (e.target.value !== (p.model || ""))
                            patch(p.id, { model: e.target.value.trim() }, e.target);
                        }}
                      />
                    )}
                    {p.kind === "openrouter" && (
                      <span className="set-hint">
                        Test lists the models this key can reach, turning this into a picker.
                      </span>
                    )}
                  </label>
                </>
              )}

              <div className="prov-conn-actions">
                {p.kind === "openrouter" && (
                  <span className="test-row">
                    <button
                      type="button"
                      className="test-btn"
                      disabled={testing === p.id}
                      onClick={() => testOpenrouter(p)}
                    >
                      Test key
                    </button>
                    <span className={"test-result" + (probe ? (probe.ok ? " ok" : " bad") : "")}>
                      {testing === p.id
                        ? "testing…"
                        : probe
                          ? probe.ok
                            ? <>
                                <Icon name="check" size={12} />{" "}
                                {`spent $${Number(probe.usage ?? 0).toFixed(2)}` +
                                  (probe.limit != null ? ` of $${probe.limit}` : "") +
                                  ` · ${models.length} models`}
                              </>
                            : <>
                                <Icon name="st-failed" size={12} /> {probe.error || "failed"}
                              </>
                          : ""}
                    </span>
                  </span>
                )}
                {p.id !== defaultId && (
                  <button className="btn btn-secondary btn-sm" type="button" onClick={() => save(profiles, p.id)}>
                    Make default
                  </button>
                )}
                <button
                  className="btn btn-ghost btn-sm btn-broken"
                  type="button"
                  onClick={() => save(profiles.filter((x) => x.id !== p.id))}
                >
                  Remove
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {addOpen ? (
        <div className="prov-form" id="acct-add-form">
          <label className="set-row">
            <span className="set-label">Kind</span>
            <select
              value={draft.kind}
              onChange={(e) =>
                setDraft((d) => ({ ...d, kind: e.target.value, provider: "" }))
              }
            >
              {KINDS.filter((k) => k.id !== "account").map((k) => (
                <option key={k.id} value={k.id}>
                  {k.label}
                </option>
              ))}
            </select>
            <span className="set-hint">{kindMeta[draft.kind]?.hint || ""}</span>
          </label>
          <label className="set-row">
            <span className="set-label">Label</span>
            <input
              type="text"
              autoComplete="off"
              placeholder="Work"
              value={draft.label || ""}
              onChange={(e) => setDraft((d) => ({ ...d, label: e.target.value }))}
            />
          </label>
          <label className="set-row">
            <span className="set-label">Short name</span>
            <input
              type="text"
              autoComplete="off"
              value={draft.id}
              placeholder={accountId("", draft.label || "") || "work"}
              onChange={(e) => setDraft((d) => ({ ...d, id: e.target.value }))}
            />
            <span className="set-hint">Optional: names the account's folder. Made from the label when empty.</span>
          </label>
          <label className="set-row">
            <span className="set-label">Agent</span>
            <select
              value={draft.provider || ""}
              onChange={(e) => setDraft((d) => ({ ...d, provider: e.target.value }))}
            >
              {(AGENTS_BY_KIND[draft.kind] || ["claude"]).map((a) => (
                <option key={a || "any"} value={a}>
                  {a ? agentName(a) : "any (route by session's CLI)"}
                </option>
              ))}
            </select>
          </label>
          {draft.kind !== "account" && (
            <label className="set-row">
              <span className="set-label">API key</span>
              <input
                type="password"
                autoComplete="off"
                placeholder={draft.kind === "openrouter" ? "sk-or-…" : "key"}
                value={draft.api_key || ""}
                onChange={(e) => setDraft((d) => ({ ...d, api_key: e.target.value }))}
              />
            </label>
          )}
          <div className="prov-form-actions">
            <button type="button" className="btn btn-secondary" onClick={() => setAddOpen(false)}>
              Cancel
            </button>
            <button type="button" className="btn btn-primary" onClick={addDraft}>
              Add account
            </button>
          </div>
        </div>
      ) : (
        <div className="prov-conn-actions">
          <button className="btn btn-primary" type="button" id="acct-add-signin" onClick={() => setAdding(true)}>
            Add an account
          </button>
          <button className="btn btn-secondary" type="button" id="acct-add" onClick={() => setAddOpen(true)}>
            Add an API key
          </button>
        </div>
      )}
      {adding && (
        <AddAccount
          onClose={() => setAdding(false)}
          onAdded={() => {
            void refreshAuthProfiles();
            void loadHomes();
          }}
        />
      )}

      {pendingForce && (
        <InlineConfirm
          id="acct-force-confirm"
          title={pendingForce.msg + "."}
          body="Remove it anyway? Those sessions will run on the CLI's own login until you give them a new account."
          confirmLabel="Remove anyway"
          onConfirm={() => {
            const p = pendingForce;
            setPendingForce(null);
            void save(p.next, p.nextDefault, true);
          }}
          onCancel={() => {
            // Nothing was saved: put the list back to what the server holds.
            setPendingForce(null);
            setProfiles(data?.profiles || []);
          }}
        />
      )}
      {error && <p className="error">{error}</p>}
    </>
  );
}
