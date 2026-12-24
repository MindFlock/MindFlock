/** ui/Field — a 32 px text box (SPEC §4.2, §4.7; 28 px in Compact): an
 * optional leading icon, the input, and an optional end (a unit, a Kbd, a
 * small button). One hairline edge; the accent focus ring while you type;
 * a red edge when `invalid` (the message itself goes in the Row's help).
 *
 * Named by `label`, or by the Row it sits in. Every other input attribute
 * (type, min, inputMode, autoFocus…) passes through to the <input>.
 *
 *   <Row label="Branch prefix"><Field value={p} onChange={setP} placeholder="feat/" /></Row>
 *   <Field icon="search" value={q} onChange={setQ} label="Find" end={<Kbd>/</Kbd>} /> */

import type { InputHTMLAttributes, ReactNode, Ref } from "react";
import { Icon, type IconName } from "../../icons";
import { controlNaming, useRowLabels } from "./Row";
import "./form.css";

export type FieldProps = Omit<InputHTMLAttributes<HTMLInputElement>, "onChange" | "value" | "size"> & {
  value: string;
  onChange(value: string): void;
  icon?: IconName;
  /** After the input: a unit ("min"), a Kbd, a small quiet Button. */
  end?: ReactNode;
  /** Its name for a screen reader, when no Row names it. */
  label?: string;
  invalid?: boolean;
  inputRef?: Ref<HTMLInputElement>;
  /** Classes for the box (layout only: width, flex). */
  className?: string;
};

export function Field({ value, onChange, icon, end, label, invalid, inputRef, className, disabled, type = "text", ...rest }: FieldProps) {
  const row = useRowLabels();
  const naming = controlNaming({ label, labelledBy: rest["aria-labelledby"], describedBy: rest["aria-describedby"] }, row);
  return (
    <label className={"ui-field" + (invalid ? " is-invalid" : "") + (disabled ? " is-disabled" : "") + (className ? " " + className : "")}>
      {icon ? <Icon name={icon} size={14} /> : null}
      <input
        {...rest}
        ref={inputRef}
        type={type}
        className="ui-field-input"
        value={value}
        disabled={disabled}
        aria-invalid={invalid || undefined}
        onChange={(e) => onChange(e.target.value)}
        {...naming}
      />
      {end ? <span className="ui-field-end">{end}</span> : null}
    </label>
  );
}
