/** API keys (SPEC §9.4): the agents that run on a key rather than a second
 * login. A row per key — its name, "API key · Claude Code" or "OpenRouter ·
 * any agent", and ⋯ Change key or model · Test key (OpenRouter) · Remove.
 * "Add an API key" opens the form: who it is for first, then where the key
 * is from, its name and the key (the old form asked for a "Kind" first).
 *
 * A saved key never comes back: the list round-trips masked ("•••set"), and
 * the field for a new one starts empty. More options holds the account new
 * sessions start on (`default_profile`), which an env var can pin. */

import { useEffect, useState } from "react";
import { api } from "../../../../api/client";
import type { AuthProfile } from "../../../../api/types";
import { agentName } from "../../../../lib/agentNames";
import { Icon } from "../../../../icons";
import { SECRET_MASK } from "../../useSettings";
import { AgentLogo } from "../../../ui/AgentLogo";
import { Button } from "../../../ui/Button";
import { Card } from "../../../ui/Card";
import { Field } from "../../../ui/Field";
import { Menu, useMenuTrigger, type MenuEntry } from "../../../ui/Menu";
import { Picker } from "../../../ui/Picker";
import { Row } from "../../../ui/Row";
import { Segment } from "../../../ui/Segment";
import { accountId } from "../Accounts";
import { KEY_AGENTS, KEY_SOURCES, keyLine, keyProfiles } from "./accountsModel";

interface OrProbe {
  ok?: boolean;
  usage?: number | null;
  limit?: number | null;
  models?: string[];
  error?: string;
}

const ID_RE = /^[a-z0-9][a-z0-9_-]{0,63}$/;

export interface ApiKeysCardProps {
  profiles: AuthProfile[];
  defaultId: string;
  envPinned: string;
  /** Open the add form for this agent (Setup's "Add an API key" link). */
  intentProvider?: string;
  save(next: AuthProfile[], nextDefault?: string, force?: boolean, from?: Element | null): Promise<void>;
  onRemove(p: AuthProfile): void;
  setError(msg: string): void;
}

/** "OpenRouter key works · spent $1.20 of $10 · 312 models". */
function probeText(p: OrProbe): string {
  if (!p.ok) return p.error || "The key didn't work";
  return (
    "Works · spent $" +
    Number(p.usage ?? 0).toFixed(2) +
    (p.limit != null ? " of $" + p.limit : "") +
    " · " +
    (p.models || []).length +
    " models"
  );
}

function KeyRow({
  p,
  probe,
  testing,
  editing,
  onEdit,
  onTest,
  onRemove,
  patch,
}: {
  p: AuthProfile;
  probe?: OrProbe;
  testing: boolean;
  editing: boolean;
  onEdit(): void;
  onTest(): void;
  onRemove(): void;
  patch(changes: Partial<AuthProfile>, from?: Element | null): void;
}) {
  const m = useMenuTrigger();
  const entries: MenuEntry[] = [
    { id: "edit", label: "Change key or model", checked: editing ? true : undefined, onSelect: onEdit },
    ...(p.kind === "openrouter" ? [{ id: "test", label: "Test key", disabled: testing ? "Testing now" : undefined, onSelect: onTest }] : []),
    { id: "remove", label: "Remove", danger: true, onSelect: onRemove },
  ];
  const models = probe?.models || [];
  const rowId = "acct-key-" + p.id;
  return (
    <>
      <div className="acct-key" id={rowId} data-account={p.id}>
        <span className="acct-name">
          <AgentLogo agent={p.provider || "openrouter"} name={p.provider ? agentName(p.provider) : "OpenRouter"} size={16} decorative />
          <b>{p.label || p.id}</b>
        </span>
        <span className="acct-sub">
          {keyLine(p)}
          {p.api_key === SECRET_MASK ? " · Key saved" : ""}
          {probe ? " · " + probeText(probe) : testing ? " · Testing…" : ""}
        </span>
        <Button size="sm" variant="quiet" icon="more" className="acct-more" aria-label={"More for " + (p.label || p.id)} {...m.triggerProps} />
        {m.open && <Menu {...m.menuProps} label={p.label || p.id} entries={entries} align="end" />}
      </div>
      {editing && (
        <div className="acct-key-edit">
          <Row label="New key" help="Replaces the saved one when you leave the field">
            <NewKeyField saved={p.api_key === SECRET_MASK} onSave={(v, el) => patch({ api_key: v }, el)} />
          </Row>
          <Row label="Model" help={p.kind === "openrouter" ? "Test key lists the models it can reach" : "Blank uses the agent's own default"}>
            {models.length ? (
              <Picker
                label="Model"
                value={p.model || ""}
                items={[
                  { id: "", label: "The agent's own default" },
                  ...(p.model && !models.includes(p.model) ? [{ id: p.model, label: p.model + " (saved)" }] : []),
                  ...models.map((x) => ({ id: x, label: x })),
                ]}
                onChange={(v) => patch({ model: v }, document.getElementById(rowId))}
              />
            ) : (
              <ModelField value={p.model || ""} placeholder={p.kind === "openrouter" ? "anthropic/claude-sonnet-4.5" : "model id"} onSave={(v, el) => patch({ model: v }, el)} />
            )}
          </Row>
        </div>
      )}
    </>
  );
}

/** A new key: typed, saved on blur, then cleared (the saved one never shows). */
function NewKeyField({ saved, onSave }: { saved: boolean; onSave(v: string, el: Element | null): void }) {
  const [v, setV] = useState("");
  return (
    <Field
      type="password"
      autoComplete="off"
      placeholder={saved ? "Saved; paste a new one to replace it" : "Paste a key"}
      value={v}
      onChange={setV}
      onBlur={(e) => {
        const t = v.trim();
        setV("");
        if (t) onSave(t, e.currentTarget.closest(".ui-row"));
      }}
    />
  );
}

function ModelField({ value, placeholder, onSave }: { value: string; placeholder: string; onSave(v: string, el: Element | null): void }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return (
    <Field
      autoComplete="off"
      spellCheck={false}
      placeholder={placeholder}
      value={v}
      onChange={setV}
      onBlur={(e) => {
        if (v.trim() !== value) onSave(v.trim(), e.currentTarget.closest(".ui-row"));
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
      }}
    />
  );
}

export function ApiKeysCard({ profiles, defaultId, envPinned, intentProvider, save, onRemove, setError }: ApiKeysCardProps) {
  const keys = keyProfiles(profiles);
  const [adding, setAdding] = useState(!!intentProvider);
  const [agent, setAgent] = useState(intentProvider || "claude");
  const [source, setSource] = useState<string>("api_key");
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [editing, setEditing] = useState("");
  const [probes, setProbes] = useState<Record<string, OrProbe>>({});
  const [testing, setTesting] = useState("");

  const patch = (id: string, changes: Partial<AuthProfile>, from?: Element | null) =>
    void save(
      profiles.map((x) => (x.id === id ? { ...x, ...changes } : x)),
      undefined,
      undefined,
      from,
    );

  const test = async (p: AuthProfile) => {
    setTesting(p.id);
    try {
      const r = await api<OrProbe>("/api/settings/test/openrouter", {
        json: { profile_id: p.id, api_key: p.api_key, base_url: p.base_url },
      });
      setProbes((m) => ({ ...m, [p.id]: r }));
      if (r?.models?.length) setEditing(p.id);
    } catch (err) {
      setProbes((m) => ({ ...m, [p.id]: { ok: false, error: (err as Error).message } }));
    } finally {
      setTesting("");
    }
  };

  const add = () => {
    const label = name.trim() || (source === "openrouter" ? "OpenRouter" : agentName(agent) + " key");
    const id = accountId("", label);
    if (!ID_RE.test(id)) {
      setError("Use at least one letter or digit in the name.");
      return;
    }
    if (profiles.some((p) => p.id === id)) {
      setError("There is already one called " + label + ". Give this one another name.");
      return;
    }
    if (!key.trim()) {
      setError("Paste the key first.");
      return;
    }
    setError("");
    void save([...profiles, { id, label, kind: source, provider: agent, api_key: key.trim() }]);
    setName("");
    setKey("");
    setAdding(false);
  };

  const accountItems = [
    { id: "", label: "Each agent's own login" },
    ...profiles.map((p) => ({ id: p.id, label: p.label || p.id, detail: p.kind === "account" ? agentName(p.provider || "claude") : keyLine(p) })),
  ];

  return (
    <Card
      title="API keys"
      sub="Paid by use, for agents that run on a key"
      id="accounts-keys"
      more={{
        summary: "The account new sessions start on",
        count: 1,
        children: (
          <Row
            id="acct-default"
            label="Account new sessions start on"
            help={envPinned ? "Set by MINDFLOCK_AUTH_PROFILE on the server, which wins over this" : "When a session isn't given one"}
            chips={envPinned ? ["Set by environment"] : undefined}
          >
            <Picker
              label="Account new sessions start on"
              value={defaultId}
              items={accountItems}
              disabled={!!envPinned}
              onChange={(v) => void save(profiles, v, undefined, document.getElementById("acct-default"))}
            />
          </Row>
        ),
      }}
    >
      {keys.length === 0 && !adding && <p className="acct-one-line">No keys yet. Sessions use each agent's own login.</p>}
      {keys.map((p) => (
        <KeyRow
          key={p.id}
          p={p}
          probe={probes[p.id]}
          testing={testing === p.id}
          editing={editing === p.id}
          onEdit={() => setEditing((e) => (e === p.id ? "" : p.id))}
          onTest={() => void test(p)}
          onRemove={() => onRemove(p)}
          patch={(c, from) => patch(p.id, c, from)}
        />
      ))}
      {adding ? (
        <div className="acct-key-form" id="acct-add-form">
          <Row label="For" help="The agent that runs on this key">
            <Picker
              label="Agent"
              value={agent}
              items={KEY_AGENTS.map((a) => ({ id: a, label: agentName(a), logo: <AgentLogo agent={a} size={16} decorative /> }))}
              onChange={setAgent}
            />
          </Row>
          <Row label="Key from" help={source === "openrouter" ? "One key for many models, through OpenRouter" : "A key from the agent's maker, paid by use"}>
            <Segment value={source} options={KEY_SOURCES.map((s) => ({ value: s.value, label: s.label }))} onChange={setSource} />
          </Row>
          <Row label="Name" help="How it is listed here and in the New dialog">
            <Field autoComplete="off" placeholder={source === "openrouter" ? "OpenRouter" : agentName(agent) + " key"} value={name} onChange={setName} />
          </Row>
          <Row label="Key" help="Kept on this computer; never shown again">
            <Field type="password" autoComplete="off" placeholder={source === "openrouter" ? "sk-or-…" : "Paste the key"} value={key} onChange={setKey} />
          </Row>
          <div className="acct-key-actions">
            <Button variant="secondary" onClick={() => setAdding(false)}>
              Cancel
            </Button>
            <Button variant="primary" onClick={add}>
              Add key
            </Button>
          </div>
        </div>
      ) : (
        <button type="button" className="ui-card-more acct-add" id="acct-add" onClick={() => setAdding(true)}>
          <Icon name="plus" size={12} />
          <span className="ui-card-more-label">Add an API key</span>
        </button>
      )}
    </Card>
  );
}

