/** Settings › Agents › Installed agents (key "providers"; was "Agent
 * providers", then "Custom agents", now merged here: SPEC §9.3), on ui/Card +
 * ui/Row.
 *
 * A row per agent on this computer, built in or custom: its logo (ui/AgentLogo,
 * a grey monogram when it has none), its name, where it runs from, its
 * sign-in state, Test, a ⌄ that opens its own settings, and a ⋯ (Edit ·
 * Delete for a custom agent · Copy key). Opened, a row shows the agent's card
 * (components/setup/AgentCard: the same status and single Install → Sign in →
 * Test action as Health, Settings › Agents and the Setup checklist), its own
 * extra flags (AgentFlagsField, CodingCli.tsx), its **program path** (this
 * device's `coding_cli.binary_paths[name]`, never synced: a path is about
 * this machine) and its resume flag. A custom TOML that failed to load is a
 * row with the file and the parse error, instead of an agent that silently
 * isn't there. The built-in agents that aren't on this computer sit in the
 * card's More options, each with its program path for a build MindFlock
 * doesn't find by itself.
 *
 * **Add a custom agent…** opens the form under the list; Edit reopens the
 * same fields, and an edit patches only the fields the form shows, so a
 * hand-written TOML keeps its other tables. Row shapes are derived in
 * lib/providerRows (unit-tested). */

import { useCallback, useContext, useEffect, useState } from "react";
import { api } from "../../../api/client";
import type { ConnectionRow, ProviderStatus, ProvidersStatusResponse } from "../../../api/types";
import { agentName } from "../../../lib/agentNames";
import { copyText } from "../../../lib/clipboard";
import { providerRows, splitProviderRows, type ProviderRow, type Row as ProvRow } from "../../../lib/providerRows";
import { toast } from "../../../lib/toast";
import { flashSaved } from "../savedCue";
import { refreshProviders } from "../../../state/queries";
import { AgentCard, loadAgentRows, agentRowFor } from "../../setup/AgentCard";
import { notifyConnectionsChanged, runTest } from "./Connections";
import { joinTokens, tokenize } from "../../dialogs/FlagChips";
import type { ScreenProps } from "../SettingsDialog";
import { Icon, type IconName } from "../../../icons";
import { InfoTip } from "../../InfoTip";
import { AgentLogo } from "../../ui/AgentLogo";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Confirm } from "../../ui/Confirm";
import { Field } from "../../ui/Field";
import { Menu, useMenuTrigger } from "../../ui/Menu";
import { Row } from "../../ui/Row";
import { AgentFlagsField, MANAGE_KEY } from "./CodingCli";
import { queryClient } from "../../../state/queries";
import { SettingsCtx } from "../useSettings";
import { defaultAgentName } from "./defaultAgent";
import "./agents.css";

interface ManagedProvider {
  name: string;
  source?: string;
  editable?: boolean;
  aliases?: string[];
  command?: string;
  binary_path?: string;
  resume_flag?: string;
  skip_perms_flag?: string;
  launch_args?: string[];
}

const FORM_KEYS = ["name", "program", "binary", "args", "resume", "skip"] as const;
type FormKey = (typeof FORM_KEYS)[number];
type Form = Record<FormKey, string>;

const EMPTY_FORM: Form = {
  name: "",
  program: "",
  binary: "",
  args: "",
  resume: "",
  skip: "",
};

/** What the form edits after a save answered with `warning` (saved, but it
 *  won't start as written): that provider, so fixing the field the warning
 *  names is "Save changes" — a PUT. Left on the Add form, the next click
 *  POSTed the same name again and died on "already exists". A clean save
 *  closes the form (null). */
export function editingAfterSave(name: string, warning: string): string | null {
  return warning ? name : null;
}

/** A provider's `source` as a badge: the registry's words ("builtin",
 *  "user") are code, not something a person reads. */
export function sourceBadge(source: string): string {
  if (source === "builtin") return "built in";
  if (source === "user") return "custom";
  return source;
}

/** The settings.json key an agent's row copies (⋯ Copy key): where its own
 * flags are kept, `mindflock settings` names it the same. */
export function agentKey(name: string): string {
  return "coding_cli.default_launch_args." + name;
}

/** A row's state, in words, with its status icon (colour lives only there). */
export function agentStateWords(row: ProviderRow): { text: string; icon?: IconName } {
  if (!row.installed) return { text: "Not installed" };
  if (row.signIn === "signed-in") return { text: "Signed in", icon: "st-landed" };
  if (row.signIn === "not-signed-in") return { text: "Sign in", icon: "st-asks" };
  if (row.signIn === "none") return { text: "No sign-in needed" };
  return { text: "Installed" };
}

/** The saved provider, back in form shape — Edit reopens the same fields the
 *  Add form wrote, so a mistake is a correction instead of delete-and-retype. */
function toForm(p: ManagedProvider): Form {
  return {
    name: p.name,
    // `program` is what the CLI is called; the registry reports it as aliases.
    program: (p.aliases || []).join(" ") || p.command || "",
    binary: p.binary_path || "",
    args: joinTokens(p.launch_args || []),
    resume: p.resume_flag || "",
    skip: p.skip_perms_flag || "",
  };
}

/** This device's program path for one agent. Saves on blur / Enter when the
 *  value changed; an emptied field clears the override (PUT with ""). The
 *  server answers with the row's fresh status, so "installed" flips at once. */
function BinaryPathField({ row, onSaved }: { row: ProviderRow; onSaved(status: ProviderStatus): void }) {
  const [value, setValue] = useState(row.binaryPath);
  const [warning, setWarning] = useState("");
  // A reload (another window saved, the row re-rendered) resets the draft.
  useEffect(() => setValue(row.binaryPath), [row.binaryPath]);

  const save = async (el: Element) => {
    const path = value.trim();
    if (path === row.binaryPath) return;
    try {
      const r = await api<{ warning?: string; status?: ProviderStatus }>(
        "/api/providers/" + encodeURIComponent(row.name) + "/binary-path",
        { method: "PUT", json: { path } }
      );
      setWarning(r?.warning || "");
      // The inline "✓ Saved" by the field, as everywhere else in Settings; a
      // toast only when the field is no longer on screen.
      if (!flashSaved(el)) {
        toast((path ? "Program path saved for " : "Program path cleared for ") + agentName(row.name));
      }
      if (r?.status) onSaved(r.status);
      // A new path can flip installed / signed in: every agent card re-reads.
      notifyConnectionsChanged();
      window.reloadProviderPicker?.();
      void refreshProviders();
    } catch (err) {
      setWarning((err as Error).message || "save failed");
    }
  };

  return (
    <Row
      id={"path-" + row.name}
      className="prov-binary-row"
      label="Program path"
      chips={["This computer"]}
      help={
        warning ||
        (row.binaryPinnedBy
          ? `Pinned by ${row.binaryPinnedBy} in the server's environment, which wins`
          : "Empty uses the one on your PATH")
      }
    >
      <Field
        className="set-text-wide prov-binary-input"
        data-provider={row.name}
        autoComplete="off"
        spellCheck={false}
        placeholder={row.installed ? "on PATH" : "/full/path/to/" + row.name}
        value={value}
        onChange={setValue}
        onBlur={(e) => void save(e.target)}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        }}
      />
    </Row>
  );
}

/** The row's ⋯: Edit and Delete for a custom agent, Copy key for every one. */
function AgentMenu({ name, mgr, onEdit, onDelete }: { name: string; mgr?: ManagedProvider; onEdit(): void; onDelete(): void }) {
  const m = useMenuTrigger();
  return (
    <>
      <Button size="sm" variant="quiet" icon="more" aria-label={"More for " + agentName(name)} {...m.triggerProps} />
      {m.open ? (
        <Menu
          {...m.menuProps}
          label={agentName(name)}
          entries={[
            ...(mgr?.editable ? [{ label: "Edit", icon: "edit" as const, onSelect: onEdit }] : []),
            {
              label: "Copy key",
              icon: "copy" as const,
              detail: agentKey(name),
              onSelect: () => {
                void copyText(agentKey(name)).then((ok) => toast(ok ? "Copied " + agentKey(name) : "Couldn't copy"));
              },
            },
            ...(mgr?.editable ? [{ label: "Delete", icon: "trash" as const, danger: true, onSelect: onDelete }] : []),
          ]}
        />
      ) : null}
    </>
  );
}

/** Test, from the row: the same probe the agent's card runs. */
async function testAgent(name: string): Promise<void> {
  let row: ConnectionRow | null = null;
  try {
    row = agentRowFor(await loadAgentRows(), name);
  } catch {
    /* said below */
  }
  if (!row?.test) {
    toast("Couldn't test " + agentName(name), { error: true });
    return;
  }
  const out = await runTest(row.test);
  toast(agentName(name) + ": " + out.text, { error: !out.ok });
  notifyConnectionsChanged();
}

/** The add / edit form, from its state — pure, so it renders in tests.
 * Every field is labelled: placeholders alone vanished as you typed, leaving
 * a column of unnamed values. Renaming would orphan sessions already pointing
 * at the old name, so the name is fixed once saved — delete and re-add to
 * rename. */
export function CustomAgentForm({
  form,
  editing,
  tomlDir,
  error,
  warning,
  onChange,
  onSave,
  onCancel,
}: {
  form: Form;
  /** null = adding; a name = editing that agent. */
  editing: string | null;
  tomlDir: string;
  error: string;
  warning: string;
  onChange(k: FormKey, v: string): void;
  onSave(): void;
  onCancel(): void;
}) {
  const formRow = (k: FormKey, id: string, label: string, help: string, placeholder: string, tip?: React.ReactNode) => (
    <Row
      id={"prov-row-" + k}
      label={
        <>
          {label}
          {tip ? <InfoTip>{tip}</InfoTip> : null}
        </>
      }
      help={help}
    >
      <Field
        id={id}
        className="set-text-wide"
        placeholder={placeholder}
        autoComplete="off"
        spellCheck={false}
        value={form[k]}
        onChange={(v) => onChange(k, v)}
        disabled={k === "name" && !!editing}
      />
    </Row>
  );
  return (
    <Card
      title={editing ? "Edit " + agentName(editing) : "Add a custom agent"}
      sub="Any agent program that runs in a terminal"
      id="prov-add"
      className="prov-form"
    >
      {formRow(
        "name",
        "prov-new-name",
        "Name",
        editing ? "Fixed once saved: delete it and add it again to rename" : "What you pick in New; also the command it runs",
        "mycli"
      )}
      {formRow(
        "binary",
        "prov-new-binary",
        "Program path",
        "Optional: needed when the name is a shell alias",
        "/home/me/bin/mycli",
        <>
          The executable to run. Needed when the name is a shell alias or function (<code>type mycli</code> says
          “aliased to”): sessions start in a plain shell that has none of those.
        </>
      )}
      {formRow("args", "prov-new-args", "Launch flags", "Optional: added every time it starts", "--model fast")}
      {formRow(
        "resume",
        "prov-new-resume",
        "Resume flag",
        "Optional: continues the last conversation after a restart",
        "--continue"
      )}
      {formRow(
        "skip",
        "prov-new-skip",
        "Skip-permissions flag",
        "Optional: added only when Ask before it acts is off",
        "--yolo"
      )}
      {formRow(
        "program",
        "prov-new-program",
        "Also matches",
        "Optional: other command names that mean this agent",
        "my-cli mycli-beta",
        <>Space-separated. It doesn't change what runs — that's the program path.</>
      )}
      <Row
        id="prov-toml-hint"
        label="More than this form"
        help={"Each custom agent is a TOML file in " + (tomlDir || "~/.mindflock-assistant/providers/")}
      >
        <InfoTip>
          Edit the file for what this form doesn't cover — busy and idle screen patterns, trust prompts, effort
          levels, sign-in — as docs/providers.md describes; saving here keeps those keys.
          {tomlDir ? "" : " The folder can be moved with $MINDFLOCK_PROVIDERS_DIR."}
        </InfoTip>
      </Row>
      <div className="prov-form-actions">
        <p id="prov-error" className="error" role="alert">
          {error}
        </p>
        {/* Saved, but it won't start as written — the fix is one field up. */}
        {warning && (
          <p id="prov-warning" className="prov-launch-hint">
            {warning}
          </p>
        )}
        <Button id="prov-cancel-btn" variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
        <Button id="prov-add-btn" variant="primary" onClick={onSave}>
          {editing ? "Save changes" : "Add agent"}
        </Button>
      </div>
    </Card>
  );
}

export function Providers({ gotoScreen }: ScreenProps) {
  // Optional: the screen also renders on its own (a test, a sub-screen).
  const settings = useContext(SettingsCtx);
  const [statuses, setStatuses] = useState<ProviderStatus[]>([]);
  const [loadErrors, setLoadErrors] = useState<ProvidersStatusResponse["errors"]>([]);
  /** Where this server reads custom-agent TOMLs ("" = an older server). */
  const [tomlDir, setTomlDir] = useState("");
  const [managed, setManaged] = useState<Record<string, ManagedProvider>>({});
  const [form, setForm] = useState<Form>(EMPTY_FORM);
  /** null = the Add form; a name = editing that existing provider (PUT). */
  const [editing, setEditing] = useState<string | null>(null);
  /** The form is open (Add a custom agent…, or Edit). */
  const [formOpen, setFormOpen] = useState(false);
  const [error, setError] = useState("");
  const [warning, setWarning] = useState("");
  /** Neither list could be read: say so, instead of an empty screen. */
  const [loadFailed, setLoadFailed] = useState(false);
  /** The custom agent whose Delete is asking "are you sure?". */
  const [confirmDel, setConfirmDel] = useState<string | null>(null);
  const [delBusy, setDelBusy] = useState(false);
  /** The rows whose own settings are open (⌄). */
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [testing, setTesting] = useState("");

  const load = useCallback(async () => {
    // Fetch independently: the status endpoint is newer than /manage, so on a
    // server that predates it (not yet restarted) the manage list must still
    // render instead of the whole screen blanking to "add a provider".
    const [s, m] = await Promise.allSettled([
      api<ProvidersStatusResponse & { providers_dir?: string }>("/api/providers/status"),
      api<{ providers?: ManagedProvider[] }>("/api/providers/manage"),
    ]);
    setLoadFailed(s.status === "rejected" && m.status === "rejected");
    const statusList = s.status === "fulfilled" ? s.value?.providers || [] : [];
    setStatuses(statusList);
    setLoadErrors(s.status === "fulfilled" ? s.value?.errors || [] : []);
    setTomlDir(s.status === "fulfilled" ? s.value?.providers_dir || "" : "");
    const byName: Record<string, ManagedProvider> = {};
    if (m.status === "fulfilled") {
      for (const p of m.value?.providers || []) byName[p.name] = p;
      // Agents' "Ask before it acts" reads the same list.
      queryClient.setQueryData(MANAGE_KEY, m.value);
    }
    setManaged(byName);
    // Fall back to the manage list when the status endpoint isn't available yet,
    // so built-ins still show (without install/login detail) rather than nothing.
    if (statusList.length === 0 && Object.keys(byName).length > 0) {
      setStatuses(
        Object.values(byName).map((p) => ({
          name: p.name,
          installed: false,
          authenticated: false,
          auth_known: false,
        }))
      );
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const del = async (name: string) => {
    setDelBusy(true);
    try {
      await api("/api/providers/" + encodeURIComponent(name), { method: "DELETE" });
      toast("Deleted " + agentName(name));
      setConfirmDel(null);
      if (editing === name) cancelEdit();
      load();
      notifyConnectionsChanged();
      window.reloadProviderPicker?.();
      void refreshProviders();
    } catch (err) {
      toast("Couldn't delete " + agentName(name) + ": " + ((err as Error).message || "unknown error"));
    } finally {
      setDelBusy(false);
    }
  };

  const edit = (p: ManagedProvider) => {
    setError("");
    setWarning("");
    setEditing(p.name);
    setForm(toForm(p));
    setFormOpen(true);
    setTimeout(() => {
      document.getElementById("prov-add")?.scrollIntoView?.({ block: "start" });
      document.getElementById("prov-new-binary")?.focus();
    }, 0);
  };

  const cancelEdit = () => {
    setEditing(null);
    setForm(EMPTY_FORM);
    setError("");
    setWarning("");
    setFormOpen(false);
  };

  const save = async () => {
    setError("");
    setWarning("");
    const body = {
      name: form.name.trim(),
      program: form.program.trim(),
      binary_path: form.binary.trim(),
      launch_args: tokenize(form.args.trim()),
      resume_flag: form.resume.trim(),
      skip_perms_flag: form.skip.trim(),
    };
    if (!body.name) {
      setError("name is required");
      return;
    }
    try {
      // Editing PUTs to the existing name; the name field is locked there, so a
      // rename is a delete + add rather than a silent second provider.
      const res = await (editing
        ? api<{ warning?: string }>("/api/providers/" + encodeURIComponent(editing), {
            method: "PUT",
            json: body,
          })
        : api<{ warning?: string }>("/api/providers", { json: body }));
      toast((editing ? "Saved " : "Added ") + agentName(body.name));
      // Saved either way — a launch warning is advice, not a failed write.
      setWarning(res?.warning || "");
      const next = editingAfterSave(body.name, res?.warning || "");
      setEditing(next);
      if (!next) {
        setForm(EMPTY_FORM);
        setFormOpen(false);
      }
      load();
      // The new agent's card (and every other agent card) re-reads, instead of
      // staying blank until the shared rows go stale.
      notifyConnectionsChanged();
      window.reloadProviderPicker?.();
      void refreshProviders();
    } catch (err) {
      setError((err as Error).message || (editing ? "save failed" : "add failed"));
    }
  };

  /** One row's fresh status (after a program-path save), in place. */
  const replaceStatus = (fresh: ProviderStatus) =>
    setStatuses((list) => list.map((p) => (p.name === fresh.name ? fresh : p)));

  // The "Default" tag follows the setting the moment it is saved (the
  // Default agent tiles above save it), not the status read on open.
  const defaultName = defaultAgentName(settings?.get("coding_cli", "default_provider"), statuses);
  const rows: ProvRow[] = providerRows(statuses, loadErrors).map((r) =>
    r.kind === "provider" && defaultName ? { ...r, isDefault: r.name === defaultName } : r
  );

  const { shown, folded } = splitProviderRows(rows, (name) => !!managed[name]?.editable);
  const renderRow = (row: ProvRow) => {
    if (row.kind === "error") {
      // A TOML in the providers dir that didn't load: say which and why,
      // so the fix is a file edit rather than a hunt for a missing CLI.
      return (
        <div className="set-agent-item prov-conn-error" key={"error:" + row.file} data-error-file={row.file}>
          <Row
            label={
              <span className="set-agent-name">
                <Icon name="st-failed" size={14} />
                {row.file}
              </span>
            }
            chips={["custom", "Failed to load"]}
            help={row.error}
          />
        </div>
      );
    }
    const mgr = managed[row.name];
    const isOpen = !!open[row.name];
    const w = agentStateWords(row);
    const chips = [row.isDefault ? "Default" : "", mgr?.source === "user" ? sourceBadge(mgr.source) : ""].filter(Boolean);
    return (
      <div className="set-agent-item" key={row.name} data-provider={row.name}>
        <Row
          id={"agent-" + row.name}
          label={
            <span className="set-agent-name">
              <AgentLogo agent={row.name} size={22} decorative />
              {agentName(row.name)}
            </span>
          }
          chips={chips}
          // Where the CLI was found — the path the launcher will run.
          help={row.installed && row.installTitle ? "Runs " + row.installTitle : row.installTitle}
        >
          <span className="set-agent-state">
            {w.icon ? <Icon name={w.icon} size={12} /> : null}
            {w.text}
          </span>
          {row.installed ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={testing === row.name}
              onClick={() => {
                setTesting(row.name);
                void testAgent(row.name).finally(() => setTesting(""));
              }}
            >
              {testing === row.name ? "Testing…" : "Test"}
            </Button>
          ) : null}
          <Button
            size="sm"
            variant="quiet"
            icon={isOpen ? "chev-u" : "chev-d"}
            aria-expanded={isOpen}
            aria-label={(isOpen ? "Hide " : "Show ") + agentName(row.name) + "'s settings"}
            onClick={() => setOpen((o) => ({ ...o, [row.name]: !isOpen }))}
          />
          <AgentMenu name={row.name} mgr={mgr} onEdit={() => mgr && edit(mgr)} onDelete={() => setConfirmDel(row.name)} />
        </Row>
        {isOpen ? (
          <div className="set-agent-body">
            {/* Status and the one next action: the same card as everywhere. */}
            <div className="set-agent-card">
              <AgentCard provider={row.name} here="providers" gotoScreen={gotoScreen} onChanged={() => void load()} />
            </div>
            <AgentFlagsField provider={row.name} skip={mgr?.skip_perms_flag || ""} />
            <BinaryPathField row={row} onSaved={replaceStatus} />
            <Row
              id={"resume-" + row.name}
              label="Resume flag"
              help="The flag that continues the last conversation after a restart"
            >
              <code className="set-agent-flag">{mgr?.resume_flag || "none"}</code>
              {mgr?.editable ? (
                <Button size="sm" variant="quiet" onClick={() => edit(mgr)}>
                  Edit
                </Button>
              ) : null}
            </Row>
          </div>
        ) : null}
        {/* Delete removes the agent's TOML file: ask first, like every
            other removal in Settings. */}
        {mgr?.editable && confirmDel === row.name ? (
          <Confirm
            title={"Delete custom agent " + agentName(row.name) + "?"}
            body="Its file is removed."
            verb={delBusy ? "Deleting…" : "Delete"}
            destructive
            onConfirm={() => void del(row.name)}
            onCancel={() => setConfirmDel(null)}
          />
        ) : null}
      </div>
    );
  };

  return (
    <>
      {loadFailed && (
        <p className="set-hint" id="prov-load-state" role="alert">
          Couldn't load agents.{" "}
          <button type="button" className="linklike" onClick={() => void load()}>
            Try again
          </button>
        </p>
      )}

      <Card
        title="Installed agents"
        sub="Each agent on this computer, and how it starts"
        id="prov-list"
        more={
          folded.length
            ? {
                // The built-in agents that aren't on this computer: folded, so
                // the agents you have read first (search opens it).
                summary: `Not installed on this computer (${folded.length})`,
                count: folded.length,
                children: (
                  <div id="prov-not-installed" className="set-agents-list">
                    {folded.map(renderRow)}
                  </div>
                ),
              }
            : undefined
        }
      >
        {shown.map(renderRow)}
        <div className="set-agents-add">
          <Button
            size="sm"
            variant="quiet"
            icon="plus"
            id="prov-add-open"
            aria-expanded={formOpen}
            onClick={() => (formOpen ? cancelEdit() : setFormOpen(true))}
          >
            Add a custom agent…
          </Button>
        </div>
      </Card>

      {formOpen || editing ? (
        <CustomAgentForm
          form={form}
          editing={editing}
          tomlDir={tomlDir}
          error={error}
          warning={warning}
          onChange={(k, v) => setForm((f) => ({ ...f, [k]: v }))}
          onSave={() => void save()}
          onCancel={cancelEdit}
        />
      ) : null}
    </>
  );
}
