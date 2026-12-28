/** The New form's Agent / Account / Model fields, and the account pick that
 * steers the agent. */

import type { Dispatch, MutableRefObject, SetStateAction } from "react";
import { api } from "../../../api/client";
import type { AuthProfile, AuthProfilesResponse } from "../../../api/types";
import { openSettings } from "../../../lib/openSettings";
import { Picker } from "../../ui/Picker";
import { agentPickNote, modelLabel, type InstalledMap, type Provider } from "../newSession";
import { agentPickerItem } from "../../ui/AgentLogo";

type Set<T> = Dispatch<SetStateAction<T>>;

export interface AccountCtx {
  authProfiles: AuthProfilesResponse | undefined;
  program: string;
  profileModels: Record<string, string[]>;
  canonAgent(raw: string): string;
  setAgent(value: string): void;
  setProfileId: Set<string>;
  setProfileModel: Set<string>;
  setProfileModels: Set<Record<string, string[]>>;
}

/** setAccount, built per render from the form it writes into. */
export function accountSetter(ctx: AccountCtx) {
  const {
    authProfiles,
    program,
    profileModels,
    canonAgent,
    setAgent,
    setProfileId,
    setProfileModel,
    setProfileModels,
  } = ctx;
  /** Picking an account steers the Agent field: with an OpenRouter (or any
   * key) account the identity is the choice that matters, so an agent the
   * account can't route is auto-swapped to one it can — the alternative is a
   * session that silently launches on the CLI's own login. A profile with raw
   * env overrides applies to every CLI, so it never steers. */
  const setAccount = (id: string, agentNow?: string) => {
    setProfileId(id);
    setProfileModel("");
    const prof = (authProfiles?.profiles || []).find((p) => p.id === id);
    if (!prof) return;
    const supported = prof.supported_agents || [];
    const hasEnv = !!prof.env && Object.keys(prof.env).length > 0;
    if (supported.length && !hasEnv && !supported.includes(canonAgent(agentNow || program))) {
      const preferred =
        prof.provider && supported.includes(prof.provider) ? prof.provider : supported[0];
      setAgent(preferred);
    }
    // OpenRouter accounts get a model picker: ask the key what it can reach
    // (cached per profile; a failed fetch just leaves the free-text field).
    if (prof.kind === "openrouter" && !profileModels[id]) {
      (async () => {
        try {
          const r = await api<{ ok?: boolean; models?: string[] }>(
            "/api/settings/test/openrouter",
            { json: { profile_id: id } }
          );
          if (r?.ok && r.models?.length)
            setProfileModels((m) => ({ ...m, [id]: r.models || [] }));
        } catch {
          /* the free-text input still works */
        }
      })();
    }
  };
  return setAccount;
}

/** " (needs sign-in)" after an agent's name in the picker; "" for none. */
const noteSuffix = (note: string) => (note ? " (" + note + ")" : "");

export function AgentFields({
  scope = "new",
  defaultLabel,
  program,
  providers,
  installed = null,
  signedOut = null,
  setAgent,
  device,
  authProfiles,
  profileId,
  pendingProfile,
  setAccount,
  closeDialog,
  foldMissing = false,
}: {
  /** List only the agents installed here (and the one chosen), the rest
   * folded into one "Not installed · N more" row that unfolds them — a fresh
   * machine has one agent and six "(not installed)" rows otherwise. */
  foldMissing?: boolean;
  /** Whose fields: "new" (the New form) or "tpl" (a template's editor). */
  scope?: string;
  /** A first "" row ("Your default agent") for a form that may leave the
   * agent to the device that runs it — a template's. */
  defaultLabel?: string;
  program: string;
  providers: Provider[];
  /** Which agents this device has (null = unknown): a missing one is
   * marked "not installed" in the list, and Create refuses it. */
  installed?: InstalledMap | null;
  /** Agents this device's setup check knows aren't signed in: marked
   * "needs sign-in", still pickable. */
  signedOut?: Record<string, boolean> | null;
  setAgent(value: string): void;
  device: string;
  /** The account picker's data; a form without one (a template's) leaves
   * these out and draws Agent alone. */
  authProfiles?: AuthProfilesResponse | undefined;
  profileId?: string;
  pendingProfile?: MutableRefObject<unknown>;
  setAccount?(id: string, agentNow?: string): void;
  closeDialog(): void;
}) {
  const hidden = (p: Provider) =>
    foldMissing && !!installed && installed[p.name] === false && p.name !== program;
  const shown = providers.filter((p) => !hidden(p));
  const folded = providers.filter(hidden);
  return (
    <>
      {/* Divs with a <label> for the words only: Manage is a button, and
          inside the label it became part of the picker's name. */}
      <div className="nf-agent">
        <span className="nf-agent-head">
          <label htmlFor={scope + "-program"}>Agent</label>
          <button
            type="button"
            id={scope + "-agent-manage"}
            className="linklike"
            title="Install, sign in and pick your default agent in Settings → Agents"
            onClick={() => {
              closeDialog();
              openSettings("coding");
            }}
          >
            Manage
          </button>
        </span>
        <Picker
          id={scope + "-program"}
          label="Agent"
          title={defaultLabel ? "The agent each session from this template runs" : "The agent this session runs"}
          value={program}
          onChange={setAgent}
          searchPlaceholder="Find an agent…"
          items={[
            ...(defaultLabel !== undefined ? [{ id: "", label: defaultLabel }] : []),
            ...(!providers.some((p) => p.name === program) && program ? [agentPickerItem(program)] : []),
            ...shown.map((p) => agentPickerItem(p.name, p.name + noteSuffix(agentPickNote(p.name, installed, signedOut)))),
          ]}
          // The folded ones stay pickable (Create then says to install it).
          unusable={
            folded.length
              ? { label: "Not installed", items: folded.map((p) => agentPickerItem(p.name)), onPick: (it) => setAgent(it.id) }
              : undefined
          }
        />
      </div>
      {/* Accounts are THIS device's logins; a session on another
          device signs in with that device's own. */}
      {!device && setAccount && (authProfiles?.profiles || []).length > 0 && (
        <div className="nf-agent">
          <span className="nf-agent-head">
            <label htmlFor="new-account">Account</label>
            <button
              type="button"
              id="new-account-manage"
              className="linklike"
              title="Manage accounts in Settings"
              onClick={() => {
                closeDialog();
                openSettings("accounts");
              }}
            >
              Manage
            </button>
          </span>
          <Picker
            id="new-account"
            label="Account"
            title="Which identity this session's CLI runs as"
            value={profileId ?? ""}
            onChange={(id) => {
              if (pendingProfile) pendingProfile.current = null;
              setAccount(id);
            }}
            items={[
              {
                id: "",
                label: authProfiles?.default_profile
                  ? `App default (${authProfiles.default_profile})`
                  : "App default (CLI's own login)",
              },
              { id: "default", label: "CLI's own login" },
              ...(authProfiles?.profiles || []).map((p) => ({ id: p.id, label: p.label || p.id })),
            ]}
          />
        </div>
      )}
    </>
  );
}

/** The Model row — the agent's own models (Fable, Opus…) for any session,
 * or, with a key/OpenRouter account picked, that account's models instead —
 * the route warning, and the provider datalist. */
export function ModelRow({
  selectedProfile,
  profileId,
  profileModel,
  setProfileModel,
  profileModels,
  program,
  canonAgent,
  agentModels = [],
  accountPin = "",
}: {
  selectedProfile: AuthProfile | undefined;
  profileId: string;
  profileModel: string;
  setProfileModel: Set<string>;
  profileModels: Record<string, string[]>;
  program: string;
  canonAgent(raw: string): string;
  /** newSession.agentModelChoices: the chosen agent's models, [] = no
   * picker (another CLI, or a key account that names its own). */
  agentModels?: string[];
  /** The model the session's account already pins ("" = none): what
   * "Default" means when nothing is picked. */
  accountPin?: string;
}) {
  // The route warning for the CURRENT combination (the auto-swap above keeps
  // this rare — it appears when the user manually re-picks an unrouted agent).
  const routeWarning = (() => {
    if (!selectedProfile) return "";
    const supported = selectedProfile.supported_agents || [];
    const hasEnv = !!selectedProfile.env && Object.keys(selectedProfile.env).length > 0;
    if (hasEnv || !supported.length) return "";
    if (supported.includes(canonAgent(program))) return "";
    return (
      `“${selectedProfile.label || selectedProfile.id}” has no route for ${program || "this agent"} — ` +
      `the session would run on the CLI's own login. It works with: ${supported.join(", ")}.`
    );
  })();
  // A key/OpenRouter account picked here has its own Model row below; the
  // agent's picker would be a second, competing Model field.
  const keyAccount = !!selectedProfile && selectedProfile.kind !== "account";
  return (
    <>
      {!keyAccount && agentModels.length > 0 && (
        <div className="nf-quick">
          <label className="nf-agent" style={{ flex: 1 }}>
            <span className="nf-agent-head">Model</span>
            <Picker
              id="new-model"
              label="Model"
              title="The model this session starts on. Default sends nothing: the agent uses whatever it normally uses."
              value={profileModel}
              onChange={setProfileModel}
              items={[
                // "" sends NO profile_model: never a pin nobody chose.
                { id: "", label: accountPin ? `Default (${accountPin})` : "Default (agent's own)" },
                // A value from elsewhere (not one of this agent's) stays
                // VISIBLE and selected, never shown as Default while sent.
                ...(profileModel && !agentModels.includes(profileModel)
                  ? [{ id: profileModel, label: `${profileModel} (custom)` }]
                  : []),
                ...agentModels.map((m) => ({ id: m, label: modelLabel(m) })),
              ]}
            />
          </label>
        </div>
      )}
      {keyAccount && (
        <div className="nf-quick">
          <label className="nf-agent" style={{ flex: 1 }}>
            <span className="nf-agent-head">Model</span>
            {(profileModels[profileId] || []).length ? (
              <Picker
                id="new-account-model"
                label="Model"
                title="Model this session runs on (through the selected account)"
                value={profileModel}
                onChange={setProfileModel}
                items={[
                  {
                    id: "",
                    label: selectedProfile.model ? `Account default (${selectedProfile.model})` : "Account default",
                  },
                  // A value typed before the catalog landed (or absent from
                  // it) stays VISIBLE and selected — coercing the display
                  // to "Account default" while still submitting it would
                  // launch a model the form no longer shows.
                  ...(profileModel && !(profileModels[profileId] || []).includes(profileModel)
                    ? [{ id: profileModel, label: `${profileModel} (custom)` }]
                    : []),
                  ...(profileModels[profileId] || []).map((m) => ({ id: m, label: m })),
                ]}
              />
            ) : (
              <input
                id="new-account-model"
                type="text"
                autoComplete="off"
                placeholder={
                  selectedProfile.model
                    ? `Account default (${selectedProfile.model})`
                    : "anthropic/claude-sonnet-4.5"
                }
                value={profileModel}
                onChange={(e) => setProfileModel(e.target.value)}
              />
            )}
          </label>
        </div>
      )}

      {routeWarning && <p className="nf-git-nudge">{routeWarning}</p>}
      {/* The datalist mount slots.js populates from /api/providers. */}
      <datalist id="provider-list"></datalist>
    </>
  );
}
