/** Settings › New work (SPEC §8.6, §9.3, T-071): where new work comes from
 * and how it starts, in one section.
 *
 *   Sources         summary rows (ticket sources, pull requests, issues),
 *                   edited in Incoming ("Edit in Incoming"); their finer
 *                   fields in the card's More options, each with its value.
 *   Ticket sessions the registry's rows, live (engine.*): what used to be
 *                   "Set in Incoming ›" pointers on Agents, Workspace and
 *                   Editor is a real control here now.
 *   Ideas           Start ideas by themselves when usage is low, then its
 *                   rule (5-hour window under, week under, at most at once).
 *                   Kept in ideas.json, as 0.24 kept it (PUT
 *                   /api/ideas/settings): the Ideas list's head line reads
 *                   the same query, so it moves the moment a number does.
 *   Sending tasks   Always ask before sending (router.json, POST
 *                   /api/router/settings, as 0.24's Router kept it): on, the
 *                   top box never picks Send to by itself (routes/work.py).
 *   Schedule        Skip a run when usage is over [80] % (the percent a
 *                   schedule's own "Skip when usage is over" turns on at),
 *                   and where a run that failed or did not start is told:
 *                   Needs you (0.24's way) or only the bell.
 *
 * Every row's id is its registry id, so search, Changed from default and a
 * `#<id>` link land on it. */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "../../../api/client";
import { IDEAS_KEY, IDEAS_PATH, type IdeaSettings, type IdeasListing } from "../../ideas/ideaWords";
import type { IntakeTabKey } from "../../intake/IntakeDialog";
import { loadSent, setAskFirst } from "../../omnibox/placer";
import { toast } from "../../../lib/toast";
import { useUi } from "../../../state/store";
import type { SettingDef, SettingsSchema } from "../../../lib/settingsSchema";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Field";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import { SettingChoiceRow } from "../rows";
import { cardDefs, ENV_CHIP, envHelp, RegistryCard, type SurfaceDoor } from "../SectionRows";
import type { ScreenProps } from "../SettingsDialog";
import { SCHEMA_KEY, useSettingsSchema } from "../SettingsNav";

const SECTION = "new-work";

/** Open Incoming on `tab`; then bring `selector` (inside the Incoming panel)
 * on screen, opening any fold around it. Gives up quietly after ~1 s. */
export function openIntakeAt(tab: IntakeTabKey, selector?: string): void {
  useUi.getState().openDialogFor("intake", tab);
  if (!selector || typeof document === "undefined") return;
  let tries = 0;
  const look = () => {
    const el = document.querySelector<HTMLElement>("#intake-panel " + selector);
    if (!el) {
      if (++tries < 30) setTimeout(look, 35);
      return;
    }
    for (let d = el.closest("details"); d; d = d.parentElement?.closest("details") ?? null) d.open = true;
    el.scrollIntoView?.({ block: "center" });
  };
  setTimeout(look, 0);
}

/** A ticket source's provider in words. */
const PROVIDER_WORDS: Readonly<Record<string, string>> = {
  shortcut: "Shortcut",
  jira: "Jira",
  linear: "Linear",
  asana: "Asana",
  github: "GitHub",
};

/** The Ticket sources row's value: "Shortcut, Linear", "None yet". Only a
 * source's own name or provider is read, never a token. */
export function sourcesWords(value: unknown): string {
  const list = Array.isArray(value) ? value : [];
  if (!list.length) return "None yet";
  const names = list.map((s) => {
    const o = (s && typeof s === "object" ? s : {}) as Record<string, unknown>;
    const label = typeof o.label === "string" ? o.label.trim() : "";
    const provider = typeof o.provider === "string" ? o.provider : "";
    return label || PROVIDER_WORDS[provider] || provider || "A source";
  });
  return names.slice(0, 3).join(", ") + (names.length > 3 ? " and " + (names.length - 3) + " more" : "");
}

/** Pull requests' or Issues' value: "On · 3 repos", "On · every repo", "Off". */
export function watchWords(on: unknown, repos: unknown): string {
  if (on !== true) return "Off";
  const n = Array.isArray(repos) ? repos.length : 0;
  return "On · " + (n ? n + (n === 1 ? " repo" : " repos") : "every repo");
}

function valueOf(schema: SettingsSchema, id: string): unknown {
  return schema.settings.find((d) => d.id === id)?.value;
}

/** The Schedule card's "When a scheduled run fails" words. */
export const FAILURE_CHOICES = [
  { value: "", label: "Needs you" },
  { value: "bell", label: "Only in the bell" },
];

/** A row whose value is kept in a store of its own (ideas.json,
 * router.json): its control, saved through `save`. Locked while `value` is
 * unknown (the store not read yet). */
function StoreRow({ def, value, save, help }: { def: SettingDef; value: unknown; save(v: unknown): Promise<unknown>; help?: string }) {
  const known = value !== undefined && value !== null;
  const dflt = def.control === "number" && typeof def.default === "number" ? def.default : undefined;
  if (def.control === "switch")
    return (
      <Row id={def.id} label={def.label} help={help ?? def.help}>
        <Switch checked={value === true} disabled={!known} onChange={(v) => void save(v)} />
      </Row>
    );
  return <StoreNumber def={def} value={known ? Number(value) : null} save={save} help={help ?? def.help} dflt={dflt} />;
}

function StoreNumber({ def, value, save, help, dflt }: { def: SettingDef; value: number | null; save(v: unknown): Promise<unknown>; help: string; dflt?: number }) {
  const shown = value === null ? "" : String(value);
  const [v, setV] = useState(shown);
  const [err, setErr] = useState("");
  useEffect(() => setV(shown), [shown]);
  const lo = def.min ?? 0;
  const hi = def.max ?? Number.MAX_SAFE_INTEGER;
  const commit = () => {
    const n = Math.round(Number(v));
    if (v.trim() === "" || !Number.isFinite(n) || n < lo || n > hi) {
      setErr("A whole number from " + lo + " to " + hi);
      return;
    }
    setErr("");
    if (String(n) !== shown) void save(n);
  };
  return (
    <Row id={def.id} label={def.label} help={err || help} default={err ? undefined : dflt}>
      <Field
        className="set-num"
        type="number"
        inputMode="numeric"
        min={lo}
        max={def.max ?? undefined}
        value={v}
        disabled={value === null}
        invalid={!!err}
        end={def.unit ? <span className="set-unit">{def.unit}</span> : undefined}
        onChange={(x) => {
          setV(x);
          if (err) setErr("");
        }}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        }}
      />
    </Row>
  );
}

/** The Ideas listing with the store's answer to a save: what the Ideas
 * list's head line (ideaWords autoLine) reads at once. */
export function withIdeaSettings(old: IdeasListing | undefined, next: Partial<IdeaSettings>): IdeasListing | undefined {
  return old ? { ...old, settings: { ...old.settings, ...next } } : old;
}

/** Ideas: the switch and its rule, on ideas.json through the Ideas list's
 * own query (IDEAS_KEY), so its head line follows at once. */
function IdeasCard({ schema }: { schema: SettingsSchema }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: IDEAS_KEY, queryFn: () => api<IdeasListing>(IDEAS_PATH), retry: false });
  const settings = q.data?.settings;
  const defs = cardDefs(schema, SECTION, "Ideas");
  const save = (field: keyof IdeaSettings) => async (v: unknown) => {
    try {
      const next = await api<IdeaSettings>(IDEAS_PATH + "/settings", { method: "PUT", json: { [field]: v } });
      qc.setQueryData<IdeasListing>(IDEAS_KEY, (old) => withIdeaSettings(old, next));
      toast("Saved");
    } catch (err) {
      toast("Couldn't save: " + ((err as Error).message || field));
    } finally {
      void qc.invalidateQueries({ queryKey: IDEAS_KEY });
      void qc.invalidateQueries({ queryKey: SCHEMA_KEY });
    }
  };
  const rows = defs.map((d) => {
    const field = (d.storage_field || d.id.split(".")[1]) as keyof IdeaSettings;
    const value = settings ? settings[field] : q.isError ? d.value : undefined;
    return <StoreRow key={d.id} def={d} value={value} save={save(field)} />;
  });
  return <RegistryCard title="Ideas" sub="The limits apply while the switch is on" defs={[]} lead={rows} />;
}

/** Sending tasks: Always ask before sending (router.json), and the saved
 * prompts (edited in Incoming) in More options. */
function SendingCard({ schema, door }: { schema: SettingsSchema; door: (d: SettingDef) => SurfaceDoor | undefined }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["router-state"], queryFn: loadSent, retry: false });
  const defs = cardDefs(schema, SECTION, "Sending tasks");
  const ask = defs.find((d) => d.id === "work.send_ask_first");
  const rest = defs.filter((d) => d !== ask).map((d) => ({ ...d, fold: true }));
  const save = async (v: unknown) => {
    try {
      const st = await setAskFirst(v === true);
      qc.setQueryData(["router-state"], st);
      toast(st.ask_first ? "The top box asks before it sends" : "The top box may pick Send to by itself");
    } catch (err) {
      toast("Couldn't save: " + ((err as Error).message || "Always ask before sending"));
    } finally {
      void qc.invalidateQueries({ queryKey: SCHEMA_KEY });
    }
  };
  const value = q.data ? q.data.ask_first : q.isError ? ask?.value : undefined;
  return (
    <RegistryCard
      title="Sending tasks"
      defs={rest}
      door={door}
      lead={ask ? [<StoreRow key={ask.id} def={ask} value={value} save={save} />] : []}
    />
  );
}

/** Sources: one summary row each, edited in Incoming. */
function SourcesCard({ schema, door }: { schema: SettingsSchema; door: (d: SettingDef) => SurfaceDoor | undefined }) {
  const SUMMARY = ["ticketing.sources", "github.enabled", "github.issues_enabled"];
  const defs = cardDefs(schema, SECTION, "Sources").filter((d) => !SUMMARY.includes(d.id)).map((d) => ({ ...d, fold: true }));
  const env = (id: string) => schema.settings.find((d) => d.id === id);
  const summary = (id: string, label: string, help: string, words: string, tab: IntakeTabKey): ReactNode => {
    const d = env(id);
    return (
      <Row key={id} id={id} label={label} help={d?.set_by_env ? envHelp(d) : help} chips={d?.set_by_env ? [ENV_CHIP] : undefined}>
        <span className="set-row-value">{words}</span>
        <Button size="sm" variant="quiet" data-open-intake={tab} onClick={() => openIntakeAt(tab)}>
          Edit in Incoming ›
        </Button>
      </Row>
    );
  };
  return (
    <RegistryCard
      title="Sources"
      sub="Where new work comes from"
      id="new-work-sources"
      action={
        <Button size="sm" id="door-incoming" data-door="incoming" onClick={() => openIntakeAt("tickets")}>
          Edit in Incoming
        </Button>
      }
      defs={defs}
      door={door}
      lead={[
        summary("ticketing.sources", "Ticket sources", "Trackers whose tickets come in", sourcesWords(valueOf(schema, "ticketing.sources")), "tickets"),
        summary(
          "github.enabled",
          "Pull requests",
          "Review comments on your PRs come in",
          watchWords(valueOf(schema, "github.enabled"), valueOf(schema, "github.repos")),
          "prs"
        ),
        summary(
          "github.issues_enabled",
          "Issues",
          "GitHub issues come in",
          watchWords(valueOf(schema, "github.issues_enabled"), valueOf(schema, "github.issue_repos")),
          "issues"
        ),
      ]}
    />
  );
}

/** Ticket sessions' copy mode in words (the registry's options are ""/clone). */
function CopyModeRow({ def }: { def: SettingDef }) {
  return (
    <SettingChoiceRow
      id={def.id}
      group="engine"
      field="mode"
      label={def.label}
      help="A worktree shares your repo's history; a full clone is separate"
      dflt=""
      options={[
        { value: "", label: "Worktree" },
        { value: "clone", label: "Full clone" },
      ]}
    />
  );
}

export function NewWork(_p: ScreenProps) {
  const q = useSettingsSchema(true);
  const schema = q.data;
  if (!schema)
    return q.isError ? (
      <p className="set-hint" role="alert">
        Couldn't read these settings.{" "}
        <button type="button" className="linklike" onClick={() => void q.refetch()}>
          Read them again
        </button>
      </p>
    ) : (
      <p className="set-hint" role="status">
        Reading settings…
      </p>
    );
  const incoming: SurfaceDoor = { label: "Edit in Incoming ›", open: () => openIntakeAt("autostart") };
  const door = (d: SettingDef) => (d.editor_surface === "incoming" ? incoming : undefined);
  const ticketDefs = cardDefs(schema, SECTION, "Ticket sessions");
  const mode = ticketDefs.find((d) => d.id === "engine.mode");
  return (
    <div className="set-new-work">
      <SourcesCard schema={schema} door={door} />
      <RegistryCard
        title="Ticket sessions"
        defs={ticketDefs}
        door={(d) => (d.editor_surface === "settings" ? incoming : door(d))}
        custom={mode && !mode.set_by_env ? { "engine.mode": () => <CopyModeRow def={mode} /> } : undefined}
      />
      <IdeasCard schema={schema} />
      <SendingCard schema={schema} door={door} />
      <RegistryCard
        title="Schedule"
        sub="Routes and setups that run on a timer"
        defs={cardDefs(schema, SECTION, "Schedule")}
        custom={{
          "flights.schedule_failures": () => (
            <SettingChoiceRow
              key="flights.schedule_failures"
              id="flights.schedule_failures"
              group="flights"
              field="schedule_failures"
              label="When a scheduled run fails"
              help="Or does not start; Incoming › Scheduled lists it either way"
              dflt=""
              options={FAILURE_CHOICES}
            />
          ),
        }}
      />
    </div>
  );
}
