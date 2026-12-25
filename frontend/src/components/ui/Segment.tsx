/** ui/Segment — pick one of 2–4 options, all in view (SPEC §4.7): a tinted
 * track with the chosen option raised on the panel colour. More than four
 * options is a Picker; on/off is a Switch.
 *
 * A radio group: ← → (and ↑ ↓) move AND choose, Home / End the ends; one
 * Tab stop. Named by `label`, or by the Row it sits in.
 *
 *   <Segment value={d} onChange={setD} options={[
 *     { value: "comfortable", label: "Comfortable" },
 *     { value: "compact", label: "Compact" },
 *   ]} /> */

import { useRef, type KeyboardEvent } from "react";
import { Icon, type IconName } from "../../icons";
import { controlNaming, useRowLabels } from "./Row";
import "./form.css";

export type SegmentOption<T extends string = string> = {
  value: T;
  label: string;
  /** The option button's id (a deep link or a test that points at it). */
  id?: string;
  icon?: IconName;
  /** Why it cannot be chosen now (dims it; read as its description). */
  disabled?: string;
};

export type SegmentProps<T extends string = string> = {
  options: SegmentOption<T>[];
  value: T;
  onChange(value: T): void;
  /** The group's name for a screen reader, when no Row names it. */
  label?: string;
  disabled?: boolean;
  className?: string;
};

/** The option an arrow key lands on: the next usable one, wrapping. */
export function segmentStep<T extends string>(options: SegmentOption<T>[], from: number, step: 1 | -1): number {
  const n = options.length;
  for (let k = 1; k <= n; k++) {
    const i = (((from + step * k) % n) + n) % n;
    if (!options[i].disabled) return i;
  }
  return from;
}

export function Segment<T extends string = string>({ options, value, onChange, label, disabled, className }: SegmentProps<T>) {
  const row = useRowLabels();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const current = Math.max(
    0,
    options.findIndex((o) => o.value === value),
  );

  const choose = (i: number) => {
    const o = options[i];
    if (!o || o.disabled || disabled) return;
    refs.current[i]?.focus();
    if (o.value !== value) onChange(o.value);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    let to = -1;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") to = segmentStep(options, current, 1);
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") to = segmentStep(options, current, -1);
    else if (e.key === "Home") to = segmentStep(options, -1, 1);
    else if (e.key === "End") to = segmentStep(options, options.length, -1);
    if (to < 0) return;
    e.preventDefault();
    choose(to);
  };

  return (
    <div
      role="radiogroup"
      className={"ui-seg" + (className ? " " + className : "")}
      aria-disabled={disabled || undefined}
      onKeyDown={onKeyDown}
      {...controlNaming({ label }, row)}
    >
      {options.map((o, i) => {
        const on = i === current;
        return (
          <button
            key={o.value}
            id={o.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            disabled={disabled || !!o.disabled}
            title={o.disabled}
            className={"ui-seg-opt" + (on ? " is-on" : "")}
            onClick={() => choose(i)}
          >
            {o.icon ? <Icon name={o.icon} size={14} /> : null}
            {o.label}
          </button>
        );
      })}
    </div>
  );
}
