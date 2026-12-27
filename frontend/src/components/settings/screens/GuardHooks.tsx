/** Settings › Agent teams › Shared tools › More options › Guard hooks (backend core.user_guards,
 * routes/user_guards.py).
 *
 * The person's own scripts that run before a session is created, before an
 * agent is launched and before a prompt is sent, and allow, deny (the reason
 * goes to whoever asked) or rewrite the prompt. Kept in MindFlock's own
 * config (never a repository) and owner-only: the routes answer 403 to anyone
 * else, and this section then says so instead of listing anything.
 *
 * Each row: event, name, command, timeout, fail open/closed, on/off, its last
 * run, a Test button (runs it once on a sample event — nothing is created,
 * launched or sent) and Remove. Edits are local until Save: the one place
 * in Settings that keeps its own Save and Undo (SPEC §9.1). Rows on ui/Row,
 * inside the Shared tools card's More options. */

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../../api/client";
import { errMsg, relTime } from "../../../lib/format";
import { toast } from "../../../lib/toast";
import { InfoTip } from "../../InfoTip";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Field";
import { Picker } from "../../ui/Picker";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";

export type GuardEvent = "session.create" | "agent.launch" | "prompt.send";

export interface GuardRun {
  at: number;
  event: string;
  title?: string;
  result: "allow" | "deny" | "failed";
  effect: "allowed" | "denied" | "rewritten" | "failed-open" | "failed-closed";
  reason: string;
  ms: number;
  code: number | null;
  test?: boolean;
  hook?: string;
}

export interface GuardHook {
  id: string;
  name: string;
  event: GuardEvent;
  command: string;
  timeout: number;
  fail: "open" | "closed";
  enabled: boolean;
  last?: GuardRun | null;
}

export interface GuardListing {
  hooks: GuardHook[];
  events: GuardEvent[];
  recent: GuardRun[];
  defaults: { timeout: number; fail: "open" | "closed" };
}

export interface GuardTestResult {
  result: string;
  effect: GuardRun["effect"];
  reason: string;
  code: number | null;
  ms: number;
  stdout: string;
  stderr: string;
  prompt?: string;
}

export const EVENT_LABELS: Record<GuardEvent, string> = {
  "session.create": "Before a session is created",
  "agent.launch": "Before an agent is launched",
  "prompt.send": "Before a prompt is sent (may rewrite it)",
};

const EFFECT_WORDS: Record<GuardRun["effect"], string> = {
  allowed: "allowed",
  denied: "denied",
  rewritten: "rewrote the prompt",
  "failed-open": "failed — let through",
  "failed-closed": "failed — refused",
};

/** One line for a hook's last run (or a test result). */
export function runLine(r: Pick<GuardRun, "effect" | "reason" | "ms"> & { at?: number; test?: boolean }, now?: number): string {
  const bits = [EFFECT_WORDS[r.effect] || r.effect];
  if (r.reason) bits[0] += ": " + r.reason;
  bits.push(r.ms + " ms");
  if (r.at) bits.push(relTime(r.at, { now }));
  if (r.test) bits.push("test");
  return bits.join(" · ");
}

const blank = (d: GuardListing["defaults"] | undefined): GuardHook => ({
  id: "",
  name: "",
  event: "prompt.send",
  command: "",
  timeout: d?.timeout ?? 5,
  fail: d?.fail ?? "open",
  enabled: true,
});

const strip = (h: GuardHook) => ({
  id: h.id,
  name: h.name,
  event: h.event,
  command: h.command,
  timeout: h.timeout,
  fail: h.fail,
  enabled: h.enabled,
});

export function GuardHooks() {
  const [listing, setListing] = useState<GuardListing | null>(null);
  const [rows, setRows] = useState<GuardHook[]>([]);
  const [refused, setRefused] = useState("");
  const [failed, setFailed] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [tests, setTests] = useState<Record<number, GuardTestResult | string>>({});

  const take = (l: GuardListing) => {
    setListing(l);
    setRows(l.hooks.map((h) => ({ ...h })));
    setDirty(false);
  };
  const load = useCallback(() => {
    api<GuardListing>("/api/user-guards")
      .then((l) => {
        if (l) take(l);
        setFailed(false);
        setRefused("");
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 403) setRefused(e.message);
        else setFailed(true);
      });
  }, []);
  useEffect(load, [load]);

  const edit = (i: number, patch: Partial<GuardHook>) => {
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));
    setDirty(true);
  };
  const save = async () => {
    setSaving(true);
    try {
      const l = await api<GuardListing>("/api/user-guards", { method: "PUT", json: { hooks: rows.map(strip) } });
      if (l) take(l);
      setTests({});
      toast("Guard hooks saved");
    } catch (e) {
      toast(errMsg(e), { error: true });
    } finally {
      setSaving(false);
    }
  };
  const test = async (i: number) => {
    setTests((t) => ({ ...t, [i]: "Running…" }));
    try {
      const r = await api<GuardTestResult>("/api/user-guards/test", { json: { hook: strip(rows[i]) } });
      if (r) setTests((t) => ({ ...t, [i]: r }));
    } catch (e) {
      setTests((t) => ({ ...t, [i]: errMsg(e) }));
    }
  };

  return (
    <GuardHooksView
      listing={listing}
      rows={rows}
      refused={refused}
      failed={failed}
      dirty={dirty}
      saving={saving}
      tests={tests}
      onEdit={edit}
      onAdd={() => {
        setRows((rs) => [...rs, blank(listing?.defaults)]);
        setDirty(true);
      }}
      onRemove={(i) => {
        setRows((rs) => rs.filter((_, j) => j !== i));
        setTests({});
        setDirty(true);
      }}
      onSave={save}
      onRevert={load}
      onTest={test}
    />
  );
}

/** The rows from their state — pure, so they render in tests. */
export function GuardHooksView(p: {
  listing: GuardListing | null;
  rows: GuardHook[];
  refused: string;
  failed: boolean;
  dirty: boolean;
  saving: boolean;
  tests: Record<number, GuardTestResult | string>;
  now?: number;
  onEdit: (i: number, patch: Partial<GuardHook>) => void;
  onAdd: () => void;
  onRemove: (i: number) => void;
  onSave: () => void;
  onRevert: () => void;
  onTest: (i: number) => void;
}) {
  const events = p.listing?.events?.length ? p.listing.events : (Object.keys(EVENT_LABELS) as GuardEvent[]);
  const status = p.refused
    ? p.refused
    : p.failed
      ? "Couldn't read your guard hooks."
      : p.listing === null
        ? "Reading your guard hooks…"
        : p.rows.length === 0
          ? "No guard hooks: nothing runs before a create, launch or prompt."
          : "";
  return (
    <>
      <Row
        id="orch-guard-hooks"
        className={p.refused ? "guard-refused" : p.listing && p.rows.length === 0 ? "guard-empty" : undefined}
        label={
          <>
            Checks before a start or a prompt
            <InfoTip>
              Your own scripts, run before a session is created, an agent is launched or a prompt is sent — for every
              session, the ticket pipeline's included. A script reads one JSON document on stdin and answers with its
              exit code: 0 allows, 2 denies (the last line on stderr is the reason the asker sees). It may instead print{" "}
              {'{"decision": "deny", "reason": "…"}'}, or for a prompt {'{"prompt": "…"}'} to send it rewritten. A
              script that crashes or takes longer than its timeout lets the action through with a warning, unless it is
              set to fail closed. Kept in MindFlock's own config on this computer; never read from a repository, and
              agents can't change them.
            </InfoTip>
          </>
        }
        help={status || "Your own scripts that can stop a session starting or a prompt going out"}
      />
      {p.listing &&
        p.rows.map((h, i) => {
          const t = p.tests[i];
          return (
            <div className="guard-row set-agents-sub" key={i} data-guard-hook={h.id || "new"}>
              <div className="guard-fields">
                <Picker
                  label="When it runs"
                  value={h.event}
                  items={events.map((ev) => ({ id: ev, label: EVENT_LABELS[ev] || ev }))}
                  onChange={(v) => p.onEdit(i, { event: v as GuardEvent })}
                />
                <Field
                  className="guard-name"
                  label="Name"
                  placeholder="Name (shown with a denial)"
                  value={h.name}
                  maxLength={80}
                  onChange={(v) => p.onEdit(i, { name: v })}
                />
                <Field
                  className="guard-command"
                  label="Command"
                  placeholder="~/bin/check-prompt --strict"
                  value={h.command}
                  spellCheck={false}
                  onChange={(v) => p.onEdit(i, { command: v })}
                />
                <Field
                  className="guard-timeout set-num"
                  type="number"
                  label="Timeout in seconds"
                  min={0.5}
                  max={60}
                  step={0.5}
                  value={String(h.timeout)}
                  end={<span className="set-unit">s</span>}
                  onChange={(v) => p.onEdit(i, { timeout: Number(v) })}
                />
                <Picker
                  label="If the script fails"
                  value={h.fail}
                  items={[
                    { id: "open", label: "If it fails: let through" },
                    { id: "closed", label: "If it fails: refuse" },
                  ]}
                  onChange={(v) => p.onEdit(i, { fail: v as "open" | "closed" })}
                />
                <Switch label={"Run " + (h.name || "this hook")} checked={h.enabled} onChange={(v) => p.onEdit(i, { enabled: v })} />
                <Button size="sm" variant="secondary" className="guard-test" disabled={!h.command.trim()} onClick={() => p.onTest(i)}>
                  Test
                </Button>
                <Button size="sm" variant="ghost" className="btn-broken guard-remove" onClick={() => p.onRemove(i)}>
                  Remove
                </Button>
              </div>
              {h.last && <p className="set-hint guard-last">Last run: {runLine(h.last, p.now)}</p>}
              {typeof t === "string" && <p className="set-hint guard-test-out">{t}</p>}
              {t && typeof t === "object" && (
                <p className="set-hint guard-test-out">
                  Test: {runLine(t)}
                  {t.code !== null && " · exit " + t.code}
                  {t.prompt !== undefined && <> · would send “{t.prompt}”</>}
                  {t.stderr && <span className="guard-stderr"> · stderr: {t.stderr}</span>}
                </p>
              )}
            </div>
          );
        })}
      {p.listing && (
        <div className="guard-actions set-agents-actions">
          <Button size="sm" variant="quiet" icon="plus" className="guard-add" onClick={p.onAdd}>
            Add a hook
          </Button>
          {p.dirty && (
            <Button size="sm" variant="secondary" className="guard-revert" onClick={p.onRevert}>
              Undo changes
            </Button>
          )}
          <Button size="sm" variant="primary" className="guard-save" disabled={!p.dirty || p.saving} onClick={p.onSave}>
            {p.saving ? "Saving…" : "Save"}
          </Button>
        </div>
      )}
      {p.listing && p.listing.recent.length > 0 && (
        <div className="guard-recent set-agents-sub">
          <Row label="Recent denials and failures" help="The last ten, newest first" />
          <ul className="set-hint guard-recent-list">
            {p.listing.recent.slice(0, 10).map((r, i) => (
              <li key={i}>
                {r.hook ? r.hook + " — " : ""}
                {r.event}
                {r.title ? " on " + r.title : ""}: {runLine(r, p.now)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
