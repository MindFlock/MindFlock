/** Changed from default (SPEC §9.1, T-063): every setting not at its
 * default, by section, each with what it is now and what its default is.
 *
 *   Changed from default · 3
 *   ┌ Notifications                                   [Reset all]
 *   │ Quiet hours   This computer       Now: On · Default: Off   Open  Reset  ⋯
 *
 * Open lands on the row itself (its fold opened, tinted, focused). Reset
 * puts back exactly the default (lib/settingsWrite, through the entry's own
 * store) and offers Undo, which puts back the value it had; Reset all does
 * a section at once, one Undo for all of it. A secret is listed ("Set") but
 * never reset from here, and its value is never shown or copied; a value an
 * environment variable sets is listed, locked, with its chip. The count in
 * the title is the nav's count is the rows on the page: one list
 * (`changedSettings` over the one schema query, this browser's own values
 * included). */

import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { agentName } from "../../../lib/agentNames";
import type { SettingDef, SettingsSchema } from "../../../lib/settingsSchema";
import { changedSettings } from "../../../lib/settingsSchema";
import { openSettingRow } from "../../../lib/settingsSearch";
import { canReset, writeSetting } from "../../../lib/settingsWrite";
import { toast } from "../../../lib/toast";
import { queryClient } from "../../../state/queries";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import type { SettingsScreen } from "../SettingsDialog";
import { SCHEMA_KEY } from "../SettingsNav";
import { optionLabel, valueWords } from "../SectionRows";
import { KeyMenu, rowChips } from "../kit/ScopeChip";
import { useSettings } from "../useSettings";

/** The page's title: "Changed from default · 3". */
export function changedTitle(n: number | null): string {
  return n === null ? "Changed from default" : "Changed from default · " + n;
}

/** The names a person saw for values saved as ids: the assistant's voices
 * as its picker lists them (GET /api/voice/voices). */
export interface ValueNames {
  voices?: Readonly<Record<string, string>>;
}

/** A built-in voice's name from its id, by the rule its list follows (the
 * first letter the accent, a US, b UK; the second f/m): "af_bella" →
 * "Bella (US, female)". Null for an id it doesn't follow. */
export function voiceName(id: string): string | null {
  const m = /^([ab])([fm])_([a-z]+)$/.exec(id);
  if (!m) return null;
  return m[3].charAt(0).toUpperCase() + m[3].slice(1) + " (" + (m[1] === "a" ? "US" : "UK") + ", " + (m[2] === "f" ? "female" : "male") + ")";
}

/** "1 shortcut", "3 shortcuts": the keys and chords changed in a saved
 * keymap ({keys, chords}; the Keyboard page's own count). */
export function shortcutsSaid(value: unknown): string {
  const v = (value && typeof value === "object" ? value : {}) as { keys?: object; chords?: object };
  const n = Object.keys(v.keys || {}).length + Object.keys(v.chords || {}).length;
  return n ? n + (n === 1 ? " shortcut" : " shortcuts") : "None";
}

const AGENT_SETTINGS = new Set(["coding_cli.default_provider", "coding_cli.assistant_provider"]);

/** A value saved as an id, by the name the person saw for it (judge 7 daily
 * 7: "Now: af_bella", "Now: 2 set" for one shortcut); null for the rest. */
export function namedValue(def: SettingDef, value: unknown, names: ValueNames = {}): string | null {
  if (def.id === "prefs.keymap") return shortcutsSaid(value);
  if (typeof value !== "string" || !value) return null;
  if (def.id === "voice.assistant_voice") return names.voices?.[value] || voiceName(value) || value;
  if (AGENT_SETTINGS.has(def.id)) return agentName(value);
  return null;
}

/** A value in a few words: a choice by its words (a blank one is the app
 * choosing: "Automatic"), an empty list or map "None", a secret only as
 * set, an id by the name the person saw (`namedValue`). */
export function said(def: SettingDef, value: unknown, names: ValueNames = {}): string {
  if (def.secret) return valueWords(def, value);
  const named = namedValue(def, value, names);
  if (named !== null) return named;
  if (def.control === "select" && typeof value === "string") return value ? optionLabel(value) : "Automatic";
  if (Array.isArray(value) && !value.length) return "None";
  if (value && typeof value === "object" && !Object.keys(value as object).length) return "None";
  return valueWords(def, value);
}

/** "Now: 60 % · Default: 80 %": a row's second line. A secret says only
 * that it is set. */
export function nowLine(def: SettingDef, names: ValueNames = {}): string {
  if (def.secret) return "Set · Default: not set";
  return "Now: " + said(def, def.value, names) + " · Default: " + said(def, def.default, names);
}

/** The voices' names, read only while the assistant's voice is listed. */
function useVoiceNames(on: boolean): ValueNames {
  const q = useQuery({
    queryKey: ["voice", "kokoro-voices"],
    queryFn: () => api<{ voices?: Array<{ id: string; label?: string }> }>("/api/voice/voices?engine=kokoro"),
    enabled: on,
    staleTime: 5 * 60_000,
  });
  const voices: Record<string, string> = {};
  for (const v of q.data?.voices || []) if (v.id && v.label) voices[v.id] = v.label;
  return { voices };
}

export interface ChangedGroup {
  section: string;
  label: string;
  rows: SettingDef[];
}

/** The changed settings by section, in the nav's order. Pure: the counts
 * of its groups add up to `changedSettings(schema).length`. */
export function changedGroups(schema: SettingsSchema): ChangedGroup[] {
  const list = changedSettings(schema);
  const out: ChangedGroup[] = [];
  for (const s of schema.sections) {
    const rows = list.filter((d) => d.section === s.id);
    if (rows.length) out.push({ section: s.id, label: s.label, rows });
  }
  const placed = new Set(out.map((g) => g.section));
  const rest = list.filter((d) => !placed.has(d.section));
  if (rest.length) out.push({ section: "", label: "Elsewhere", rows: rest });
  return out;
}

/** Write each of `defs` (null = its default), then read the page again. */
async function writeAll(defs: Array<[SettingDef, unknown]>, reload: () => Promise<void> | void): Promise<number> {
  let failed = 0;
  for (const [d, v] of defs) {
    try {
      await writeSetting(d, v);
    } catch {
      failed++;
    }
  }
  await queryClient.invalidateQueries({ queryKey: SCHEMA_KEY });
  await reload();
  return failed;
}

/** Reset `defs` to their defaults, with one Undo that puts each back. */
export async function resetWithUndo(defs: SettingDef[], what: string, reload: () => Promise<void> | void): Promise<void> {
  const todo = defs.filter(canReset);
  if (!todo.length) return;
  const before: Array<[SettingDef, unknown]> = todo.map((d) => [d, d.value]);
  const failed = await writeAll(
    todo.map((d) => [d, null]),
    reload,
  );
  if (failed) {
    toast(failed === todo.length ? "Couldn't reset " + what : "Couldn't reset " + failed + " of them", { error: true });
    return;
  }
  toast(what + (todo.length === 1 ? " is back to its default" : " are back to their defaults"), {
    action: {
      label: "Undo",
      onClick: () => {
        void writeAll(before, reload).then((n) => {
          if (n) toast("Couldn't put " + what + " back", { error: true });
        });
      },
    },
  });
}

function ChangedRow({ schema, def, open, reload, names }: { schema: SettingsSchema; def: SettingDef; open?: () => void; reload(): Promise<void> | void; names: ValueNames }) {
  const chips = rowChips(schema, def, { list: true });
  return (
    <Row id={"changed-" + def.id} label={def.label} help={nowLine(def, names)} chips={chips.length ? chips : undefined}>
      {open ? (
        <Button size="sm" variant="quiet" data-changed-open={def.id} onClick={open}>
          Open
        </Button>
      ) : null}
      {canReset(def) ? (
        <Button size="sm" variant="quiet" data-changed-reset={def.id} onClick={() => void resetWithUndo([def], def.label, reload)}>
          Reset
        </Button>
      ) : null}
      <KeyMenu id={def.id} />
    </Row>
  );
}

export function ChangedScreen({
  schema,
  sections,
}: {
  schema: SettingsSchema;
  /** The live sections: a row in one of them has Open. */
  sections: readonly { id: string }[];
}) {
  const s = useSettings();
  const reload = () => s.reload();
  const groups = changedGroups(schema);
  const names = useVoiceNames(groups.some((g) => g.rows.some((d) => d.id === "voice.assistant_voice")));
  if (!groups.length)
    return (
      <Card title="Settings">
        <Row label="Everything is at its default." />
      </Card>
    );
  return (
    <>
      {groups.map((g) => {
        const live = sections.some((x) => x.id === g.section);
        const resettable = g.rows.filter(canReset);
        return (
          <Card
            key={g.section || "elsewhere"}
            id={"changed-section-" + (g.section || "elsewhere")}
            title={g.label}
            sub={g.rows.length === 1 ? "1 setting" : g.rows.length + " settings"}
            action={
              resettable.length > 1 ? (
                <Button size="sm" variant="quiet" data-changed-reset-all={g.section} onClick={() => void resetWithUndo(resettable, resettable.length + " settings in " + g.label, reload)}>
                  Reset all
                </Button>
              ) : undefined
            }
          >
            {g.rows.map((d) => (
              <ChangedRow
                key={d.id}
                schema={schema}
                def={d}
                reload={reload}
                names={names}
                open={live ? () => openSettingRow(g.section as SettingsScreen, d.id) : undefined}
              />
            ))}
          </Card>
        );
      })}
    </>
  );
}
