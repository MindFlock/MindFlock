/** Settings › Agents › Local model (SPEC §9.3, a drill-in): run sessions
 * against a model served on this machine, on ui/Card + ui/Row.
 *
 * Removes the paid-subscription barrier and makes the privacy story absolute —
 * with this on, no prompt, diff or file leaves the box. The screen's job is to
 * make that verifiable rather than aspirational, so Test does three things at
 * once: confirms the server answers, lists the models it actually serves (so the
 * model field becomes a picker instead of "type the exact tag"), and names
 * which installed CLIs can be pointed at it. */

import { useEffect, useState } from "react";
import { api } from "../../../api/client";
import { toast } from "../../../lib/toast";
import { agentName } from "../../../lib/agentNames";
import { useSettings } from "../useSettings";
import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { Icon } from "../../../icons";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Field } from "../../ui/Field";
import { Picker } from "../../ui/Picker";
import { Row } from "../../ui/Row";
import { SettingChoiceRow, SettingSwitchRow, SettingTextRow } from "../rows";

interface ProbeResult {
  ok?: boolean;
  runtime?: string;
  base_url?: string;
  models?: string[];
  error?: string;
  supported_agents?: string[];
  default_base_urls?: Record<string, string>;
}

export const RUNTIMES: Array<{ id: string; label: string; hint: string }> = [
  { id: "ollama", label: "Ollama", hint: "ollama serve — the default at :11434" },
  { id: "lmstudio", label: "LM Studio", hint: "Developer → Start Server, at :1234" },
  {
    id: "custom",
    label: "Other",
    hint: "Any OpenAI-compatible server: llama.cpp, vLLM, a LiteLLM proxy",
  },
];

/** The agents that can talk to a local model natively. */
export const LOCAL_MODEL_AGENTS = ["codex", "aider", "goose"];

export function LocalModel(_: ScreenProps) {
  const s = useSettings();
  const group = (s.settings.local_model || {}) as Record<string, unknown>;
  const enabled = group.enabled === true;
  const runtime = String(group.runtime || "ollama");
  const baseUrl = String(group.base_url || "");
  const model = String(group.model || "");

  const [probe, setProbe] = useState<ProbeResult | null>(null);
  const [testing, setTesting] = useState(false);

  // Probe once on open when the feature is already on, so a server that died
  // since the last session shows as down without the user pressing anything.
  useEffect(() => {
    if (!enabled) return;
    (async () => {
      try {
        setProbe(await api<ProbeResult>("/api/settings/test/local-model", { json: {} }));
      } catch {
        /* the Test button reports it properly */
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const runTest = async (over?: Record<string, string>) => {
    setTesting(true);
    try {
      const r = await api<ProbeResult>("/api/settings/test/local-model", {
        json: { runtime, base_url: baseUrl, model, ...(over || {}) },
      });
      setProbe(r);
      toast(r?.ok ? "Local model server is up" : "Local model server unreachable");
    } catch (err) {
      setProbe({ ok: false, error: (err as Error).message });
    } finally {
      setTesting(false);
    }
  };

  const placeholder = probe?.default_base_urls?.[runtime] || "";
  const models = probe?.models || [];
  const supported = probe?.supported_agents || [];
  const works = LOCAL_MODEL_AGENTS.map(agentName);

  return (
    <Card
      title="Server and model"
      sub={`Works with ${works.slice(0, -1).join(", ")} and ${works[works.length - 1]}`}
      id="lm-card"
    >
      <SettingSwitchRow
        id="lm-enabled-row"
        group="local_model"
        field="enabled"
        label={
          <>
            Use a local model
            <InfoTip>
              No subscription and no API key, and nothing you type, no diff and no file ever leaves this computer.
              Those three agents support local models natively; Claude Code talks only to the Anthropic API, so a
              session on it keeps using that.
            </InfoTip>
          </>
        }
        help="Sessions talk to a model server on this computer"
      />
      <SettingChoiceRow
        id="lm-runtime"
        group="local_model"
        field="runtime"
        dflt="ollama"
        options={RUNTIMES.map((r) => ({ value: r.id, label: r.label }))}
        label="Model server"
        help={RUNTIMES.find((r) => r.id === runtime)?.hint || ""}
      />
      <SettingTextRow
        key={runtime /* re-seed the placeholder when the runtime's default changes */}
        id="lm-base-url"
        group="local_model"
        field="base_url"
        wide
        placeholder={placeholder || "this server's usual address"}
        label="Server address"
        help="Blank uses the usual one; another machine on your network works too"
      />
      <ModelRow model={model} models={models} onSave={(v) => void s.saveField("local_model", "model", v)} />
      <Row
        id="lm-test-row"
        label="Test connection"
        help={
          supported.length
            ? "Agents here that can use it: " + supported.map(agentName).join(", ")
            : "Also says which of your installed agents can use it"
        }
      >
        <span className={"test-result" + (probe ? (probe.ok ? " ok" : " bad") : "")} id="lm-test-result" role="status">
          {testing ? (
            "testing…"
          ) : probe ? (
            probe.ok ? (
              <>
                <Icon name="check" size={12} /> {`up at ${probe.base_url} · ${models.length} model(s)`}
              </>
            ) : (
              <>
                <Icon name="st-failed" size={12} /> {probe.error || "unreachable"}
              </>
            )
          ) : (
            ""
          )}
        </span>
        <Button id="lm-test" size="sm" variant="secondary" disabled={testing} onClick={() => void runTest()}>
          Test
        </Button>
      </Row>
    </Card>
  );
}

/** The model: a picker of what the server serves once Test listed them,
 * else the name typed as the server spells it. */
function ModelRow({ model, models, onSave }: { model: string; models: string[]; onSave(v: string): void }) {
  const [v, setV] = useState(model);
  useEffect(() => setV(model), [model]);
  return (
    <Row
      id="lm-model-row"
      setting="local_model.model"
      label="Model"
      help={models.length ? "Served by your local server right now" : "As your server names it; Test lists what it has"}
    >
      {models.length ? (
        <Picker
          id="lm-model"
          label="Model"
          placeholder="Pick a model…"
          value={models.includes(model) ? model : null}
          items={models.map((m) => ({ id: m, label: m }))}
          onChange={onSave}
        />
      ) : (
        <Field
          id="lm-model"
          className="set-text"
          value={v}
          placeholder="qwen2.5-coder:7b"
          autoComplete="off"
          spellCheck={false}
          onChange={setV}
          onBlur={() => {
            if (v !== model) onSave(v);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") (e.target as HTMLInputElement).blur();
          }}
        />
      )}
    </Row>
  );
}
