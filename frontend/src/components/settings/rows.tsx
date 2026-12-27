/** The settings row kit (SPEC §9.1 "Row grammar"): ui/Row with the control a
 * setting needs, bound to the settings document (useSettings) where it is
 * kept there. One grammar for every screen: label · one line of help · the
 * control on the right · chips.
 *
 *   <SettingSwitchRow id="general.revive_on_start" group="general" field="revive_on_start" label=… help=… />
 *   <SettingNumberRow id="general.long_command_minutes" group="general" field="long_command_minutes" unit="min" default={10} … />
 *   <SettingChoiceRow id="cleanup.mode" group="cleanup" field="mode" options=[…] … />
 *
 * A row with an id of the screen's own still carries its registry id
 * (`setting`, from `group.field`), so search lands on it and it gets its
 * chips and ⋯ Copy key.
 *
 * A row's `id` is the registry id (`group.field`), so search, Changed from
 * default and a `#<id>` link land on it (ui/Card revealRow). */

import { useEffect, useState, type ReactNode } from "react";
import { Field } from "../ui/Field";
import { Picker } from "../ui/Picker";
import { Row } from "../ui/Row";
import { Segment } from "../ui/Segment";
import { Switch } from "../ui/Switch";
import { flashSaved } from "./savedCue";
import { numberFieldError, useSettings } from "./useSettings";

/** Stored truthiness for a switch whose unset value is `dflt`. */
export function storedOn(v: unknown, dflt: boolean): boolean {
  if (v === undefined || v === null || v === "") return dflt;
  return v !== false && v !== "false" && v !== "0" && v !== 0;
}

/** Mark the row `id` "✓ Saved" (savedCue), else nothing. */
export function savedAt(id?: string): boolean {
  if (!id || typeof document === "undefined") return false;
  return flashSaved(document.getElementById(id));
}

type Common = {
  id?: string;
  /** The registry id when `id` is the screen's own (ui/Row `setting`). */
  setting?: string;
  label: ReactNode;
  help?: string;
  chips?: (string | ReactNode)[];
  className?: string;
};

/** A plain switch row (the caller keeps the value). */
export function SwitchRow({ checked, onChange, disabled, ...row }: Common & { checked: boolean; onChange(on: boolean): void; disabled?: boolean }) {
  return (
    <Row {...row}>
      <Switch checked={checked} onChange={onChange} disabled={disabled} />
    </Row>
  );
}

/** A switch kept at `group.field` in the settings document. */
export function SettingSwitchRow({
  group,
  field,
  dflt = false,
  extra,
  ...row
}: Common & { group: string; field: string; dflt?: boolean; extra?: ReactNode }) {
  const s = useSettings();
  const on = storedOn(s.get(group, field), dflt);
  return (
    <Row id={row.id ?? group + "." + field} {...row} setting={row.setting ?? group + "." + field}>
      {extra}
      <Switch checked={on} onChange={(v) => void s.saveField(group, field, v)} />
    </Row>
  );
}

/** A number kept at `group.field`; blank is its default. Refuses a value
 * below `min` with the reason in place of the help. `locked`: the value
 * something outside the box rules (a server environment variable): the box
 * shows it and can't be edited (judge 2 N10). */
export function SettingNumberRow({
  group,
  field,
  unit,
  min = 0,
  max,
  step,
  placeholder,
  default: dflt,
  locked,
  ...row
}: Common & {
  group: string;
  field: string;
  unit?: string;
  min?: number;
  max?: number;
  step?: number;
  placeholder?: string;
  default?: string | number;
  locked?: string | number;
}) {
  const s = useSettings();
  const stored = s.get(group, field);
  const shown = stored == null ? "" : String(stored);
  const [v, setV] = useState(shown);
  const [err, setErr] = useState("");
  useEffect(() => setV(shown), [shown]);
  const commit = () => {
    const why = numberFieldError(v, min, placeholder || "");
    setErr(why);
    if (why || v.trim() === shown) return;
    // As SettingField: the raw text, which the server coerces (blank = default).
    void s.saveField(group, field, v.trim());
  };
  const id = row.id ?? group + "." + field;
  return (
    <Row {...row} id={id} setting={row.setting ?? group + "." + field} help={err || row.help} default={err ? undefined : dflt}>
      <Field
        className="set-num"
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        step={step}
        value={locked !== undefined ? String(locked) : v}
        disabled={locked !== undefined}
        placeholder={placeholder ?? (dflt !== undefined ? String(dflt) : undefined)}
        invalid={!!err}
        end={unit ? <span className="set-unit">{unit}</span> : undefined}
        data-group={group}
        data-field={field}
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

/** A line of text kept at `group.field`, saved on blur or Enter. */
export function SettingTextRow({ group, field, placeholder, wide, ...row }: Common & { group: string; field: string; placeholder?: string; wide?: boolean }) {
  const s = useSettings();
  const stored = s.get(group, field);
  const shown = stored == null ? "" : String(stored);
  const [v, setV] = useState(shown);
  useEffect(() => setV(shown), [shown]);
  return (
    <Row {...row} id={row.id ?? group + "." + field} setting={row.setting ?? group + "." + field}>
      <Field
        className={wide ? "set-text set-text-wide" : "set-text"}
        value={v}
        placeholder={placeholder}
        autoComplete="off"
        spellCheck={false}
        data-group={group}
        data-field={field}
        onChange={setV}
        onBlur={() => {
          if (v !== shown) void s.saveField(group, field, v);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        }}
      />
    </Row>
  );
}

export type Choice = { value: string; label: string };

/** One of a few words: a Segment for 2–4, a Picker past that. */
export function ChoiceControl({ value, options, onChange, label }: { value: string; options: readonly Choice[]; onChange(v: string): void; label?: string }) {
  if (options.length <= 4)
    return <Segment value={value} onChange={onChange} options={options.map((o) => ({ value: o.value, label: o.label }))} label={label} />;
  return <Picker value={value} onChange={onChange} items={options.map((o) => ({ id: o.value, label: o.label }))} label={label} />;
}

/** A choice kept at `group.field`; `dflt` is what unset means. */
export function SettingChoiceRow({ group, field, options, dflt = "", ...row }: Common & { group: string; field: string; options: readonly Choice[]; dflt?: string }) {
  const s = useSettings();
  const raw = s.get(group, field);
  const value = raw == null || raw === "" ? dflt : String(raw);
  return (
    <Row {...row} id={row.id ?? group + "." + field} setting={row.setting ?? group + "." + field}>
      <ChoiceControl value={value} options={options} onChange={(v) => void s.saveField(group, field, v)} />
    </Row>
  );
}
