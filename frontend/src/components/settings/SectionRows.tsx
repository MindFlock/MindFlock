/** A section drawn from the settings registry (backend settings_schema.py,
 * T-011): New work, Routes & checks and Keyboard have no screen of their own
 * yet, but the registry knows every one of their rows — its card, label,
 * help, control and where it is edited. So each card is drawn here, in
 * registry order, on ui/Card + ui/Row:
 *
 *   · a row kept in settings.json and edited in Settings gets its live
 *     control (switch, number, text, a choice of 2–4 words or a picker);
 *   · a row edited elsewhere (Incoming's sources, the route editor, the
 *     shortcut sheet) shows its value in words and "Edit in Incoming ›" etc.
 *
 * At most 6 rows open per card (SPEC §9.1); the rest, and every row the
 * registry folds, sit in the card's More options. Each row's id is its
 * registry id, so search, Changed from default and `#<id>` land on it. */

import { Fragment, type ReactNode } from "react";
import type { SettingDef, SettingsSchema } from "../../lib/settingsSchema";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Row } from "../ui/Row";
import { SettingChoiceRow, SettingNumberRow, SettingSwitchRow, SettingTextRow } from "./rows";
import { useSettingsSchema } from "./SettingsNav";

/** Rows a card shows before its More options (SPEC §9.1). */
export const CARD_ROWS = 6;

/** Where a row edited outside Settings is edited, in a button's words. */
export type SurfaceDoor = { label: string; open(): void };

/** `group.field` of a settings.json row, or null for any other kind. */
export function settingsKey(def: SettingDef): { group: string; field: string } | null {
  if (def.storage !== "settings.json") return null;
  const dot = def.id.indexOf(".");
  if (dot <= 0 || def.id.indexOf(".", dot + 1) >= 0) return null;
  return { group: def.id.slice(0, dot), field: def.id.slice(dot + 1) };
}

/** Whether a row gets a live control here. */
export function liveRow(def: SettingDef): boolean {
  if (def.editor_surface !== "settings" || def.secret || !settingsKey(def)) return false;
  if (def.control === "switch" || def.control === "number" || def.control === "text" || def.control === "path") return true;
  return def.control === "select" && !!def.options?.length;
}

const OPTION_WORDS: Readonly<Record<string, string>> = {
  pr: "Open a PR",
  off: "Off",
  auto: "Automatically",
  ask: "Ask me",
  on: "On",
};

/** An option's words: a known one, else the value with a capital. */
export function optionLabel(v: string): string {
  if (OPTION_WORDS[v]) return OPTION_WORDS[v];
  if (!v) return "Default";
  return v.charAt(0).toUpperCase() + v.slice(1).replace(/[_-]+/g, " ");
}

/** A value said in a few words, for a row edited elsewhere. */
export function valueWords(def: SettingDef, value: unknown): string {
  if (def.secret) return value ? "Set" : "Not set";
  if (Array.isArray(value)) return value.length ? value.length + " set" : "None yet";
  if (value && typeof value === "object") {
    const n = Object.keys(value as object).length;
    return n ? n + " set" : "None yet";
  }
  if (typeof value === "boolean") return value ? "On" : "Off";
  if (value === null || value === undefined || value === "") return "Not set";
  return String(value) + (def.unit ? " " + def.unit : "");
}

/** The registry's cards for `section`, in order: [card, open rows, folded
 * rows]. Pure, for the test. */
export function sectionCards(schema: SettingsSchema, section: string, max = CARD_ROWS): Array<{ card: string; rows: SettingDef[]; more: SettingDef[] }> {
  const cards: Array<{ card: string; rows: SettingDef[]; more: SettingDef[] }> = [];
  for (const d of schema.settings) {
    if (d.section !== section || d.file_only) continue;
    let c = cards.find((x) => x.card === d.card);
    if (!c) cards.push((c = { card: d.card, rows: [], more: [] }));
    if (!d.fold && c.rows.length < max) c.rows.push(d);
    else c.more.push(d);
  }
  return cards;
}

/** One registry row: its live control, or its value and a door. */
export function RegistryRow({ def, door }: { def: SettingDef; door?: SurfaceDoor }) {
  const key = settingsKey(def);
  const help = def.help.replace(/\s*·\s*Default:.*$/, "");
  const dflt = def.control === "number" && typeof def.default === "number" ? def.default : undefined;
  const chips = def.set_by_env ? ["Set by environment"] : undefined;
  if (key && liveRow(def)) {
    const common = { id: def.id, group: key.group, field: key.field, label: def.label, help, chips };
    if (def.control === "switch") return <SettingSwitchRow {...common} dflt={def.default === true} />;
    if (def.control === "number")
      return <SettingNumberRow {...common} unit={def.unit || undefined} min={def.min ?? 0} max={def.max ?? undefined} default={dflt} />;
    if (def.control === "select")
      return (
        <SettingChoiceRow
          {...common}
          dflt={String(def.default ?? "")}
          options={(def.options || []).map((v) => ({ value: v, label: optionLabel(v) }))}
        />
      );
    return <SettingTextRow {...common} wide={def.control === "path"} placeholder={def.default ? String(def.default) : undefined} />;
  }
  return (
    <Row id={def.id} label={def.label} help={help} default={dflt} chips={chips}>
      <span className="set-row-value">{valueWords(def, def.value)}</span>
      {door ? (
        <Button size="sm" variant="quiet" onClick={door.open}>
          {door.label}
        </Button>
      ) : null}
    </Row>
  );
}

/** Every registry card of `section`; `doors` names where a row edited outside
 * Settings opens; `lead` comes first (the section's own door card). */
export function SectionRows({
  section,
  doors,
  lead,
  custom = {},
}: {
  section: string;
  doors: Partial<Record<SettingDef["editor_surface"], SurfaceDoor>>;
  lead?: ReactNode;
  /** Rows that keep a control of their own (a route picker), by registry id. */
  custom?: Readonly<Record<string, () => ReactNode>>;
}) {
  const draw = (d: SettingDef) => (custom[d.id] ? <Fragment key={d.id}>{custom[d.id]()}</Fragment> : <RegistryRow key={d.id} def={d} door={doors[d.editor_surface]} />);
  const q = useSettingsSchema(true);
  const schema = q.data;
  return (
    <>
      {lead}
      {schema ? (
        sectionCards(schema, section).map((c) => (
          <Card
            key={c.card}
            title={c.card}
            more={
              c.more.length
                ? {
                    summary: c.more
                      .slice(0, 3)
                      .map((d) => d.label)
                      .join(", ") + (c.more.length > 3 ? ", …" : ""),
                    count: c.more.length,
                    children: c.more.map(draw),
                  }
                : undefined
            }
          >
            {c.rows.map(draw)}
          </Card>
        ))
      ) : q.isError ? (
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
      )}
    </>
  );
}
