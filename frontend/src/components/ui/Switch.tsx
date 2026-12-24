/** ui/Switch — on or off (SPEC §4.7). On is a strong neutral, the text
 * colour, never the accent and never green (SPEC §4.3.1, round 4); off is
 * a faint track with a muted knob.
 *
 * A `role="switch"` button: Space or Enter flips it. Named by `label`, or
 * by the Row it sits in (the row's label and help).
 *
 *   <Row label="Sleep idle sessions"><Switch checked={on} onChange={setOn} /></Row> */

import { controlNaming, useRowLabels } from "./Row";
import "./form.css";

export type SwitchProps = {
  checked: boolean;
  onChange(next: boolean): void;
  /** Its name for a screen reader, when no Row names it. */
  label?: string;
  disabled?: boolean;
  id?: string;
  className?: string;
};

export function Switch({ checked, onChange, label, disabled, id, className }: SwitchProps) {
  const row = useRowLabels();
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      className={"ui-switch" + (className ? " " + className : "")}
      onClick={() => onChange(!checked)}
      {...controlNaming({ label }, row)}
    >
      <span className="ui-switch-knob" aria-hidden="true" />
    </button>
  );
}
