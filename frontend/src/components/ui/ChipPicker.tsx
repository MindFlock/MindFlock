/** ui/ChipPicker — a row of chips for the starred items, then **More ▾**,
 * which opens a Picker list with the rest (SPEC §4.7, §7.3). One chip is
 * selected (the selection tint). The route picker and New's agent, project
 * and computer rows are this.
 *
 *   chips    the starred items, in their order; they carry digits 0, 1, 2…
 *            ("Just the agent" 0, then the starred routes 1, 2, 3…)
 *   more     the rest: the More list, with search, its own not-usable group
 *            and footer ("New route…")
 *   preview  one line under the chips (the route's stops and when it will
 *            need you)
 *
 * While the chip row has focus or the More list is open, digits pick (the
 * chips' digits on the row; the More list's own on the list). The chips are
 * a radio group: ← → move and choose, one Tab stop, then More.
 * A value from the More list shows as the More chip's words, selected
 * ("Fix a bug ▾"), so the choice is always in view.
 *
 *   <ChipPicker label="Route" value={route} onChange={setRoute}
 *     chips={[{ id: "none", label: "Just the agent" }, …starred]}
 *     more={rest} footer={{ label: "New route…", icon: "plus", onSelect: newRoute }}
 *     preview="5 stops · asks you once, at green CI" /> */

import { useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Icon } from "../../icons";
import { chipClass } from "./Chip";
import { PickerList, itemForDigit, type PickerFooter, type PickerItem, type PickerUnusable } from "./Picker";
import { controlNaming, useRowLabels } from "./Row";
import "./form.css";

export type ChipPickerProps = {
  /** What is picked ("Route"): the group's and the More list's name. */
  label: string;
  chips: PickerItem[];
  more?: PickerItem[];
  unusable?: PickerUnusable;
  footer?: PickerFooter;
  value: string | null;
  onChange(id: string): void;
  /** The More chip's words (default "More"). */
  moreLabel?: string;
  searchPlaceholder?: string;
  /** Number the chips 0, 1, 2… (default true; an item's own digit wins). */
  numbered?: boolean;
  /** One line under the chips. */
  preview?: ReactNode;
  disabled?: boolean;
  className?: string;
};

/** The chips' digits: their own, else 0, 1, 2… in order. */
export function chipDigits(chips: PickerItem[], numbered = true): Map<string, number> {
  const out = new Map<string, number>();
  if (!numbered) {
    for (const c of chips) if (c.digit !== undefined) out.set(c.id, c.digit);
    return out;
  }
  const taken = new Set(chips.filter((c) => c.digit !== undefined).map((c) => c.digit!));
  let next = 0;
  for (const c of chips) {
    if (c.digit !== undefined) {
      out.set(c.id, c.digit);
      continue;
    }
    while (taken.has(next)) next++;
    if (next > 9) break;
    out.set(c.id, next);
    taken.add(next);
  }
  return out;
}

export function ChipPicker(props: ChipPickerProps) {
  const { label, chips, more = [], unusable, footer, value, onChange, numbered = true, disabled } = props;
  const row = useRowLabels();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const moreRef = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const digits = useMemo(() => chipDigits(chips, numbered), [chips, numbered]);
  const current = chips.findIndex((c) => c.id === value);
  const fromMore = current < 0 ? (more.find((m) => m.id === value) ?? unusable?.items.find((m) => m.id === value)) : undefined;
  const hasMore = more.length > 0 || !!unusable?.items.length || !!footer;
  // The chip that holds the group's Tab stop: the chosen one, else the first.
  const stop = current >= 0 ? current : chips.findIndex((c) => !c.disabled);

  const choose = (i: number) => {
    const c = chips[i];
    if (!c || c.disabled || disabled) return;
    refs.current[i]?.focus();
    if (c.id !== value) onChange(c.id);
  };

  const step = (from: number, dir: 1 | -1) => {
    const n = chips.length;
    for (let k = 1; k <= n; k++) {
      const i = (((from + dir * k) % n) + n) % n;
      if (!chips[i].disabled) return i;
    }
    return from;
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (disabled || e.ctrlKey || e.metaKey || e.altKey) return;
    const at = refs.current.findIndex((el) => el === document.activeElement);
    let to = -1;
    if (at >= 0 && (e.key === "ArrowRight" || e.key === "ArrowDown")) to = step(at, 1);
    else if (at >= 0 && (e.key === "ArrowLeft" || e.key === "ArrowUp")) to = step(at, -1);
    else {
      const c = itemForDigit(chips, digits, e.key);
      if (c) to = chips.indexOf(c);
    }
    if (to < 0) return;
    e.preventDefault();
    choose(to);
  };

  const moreWords = fromMore ? fromMore.label : (props.moreLabel ?? "More");
  return (
    <div className={"ui-cpick" + (props.className ? " " + props.className : "")}>
      <div className="ui-cpick-chips" onKeyDown={onKeyDown}>
        <div role="radiogroup" className="ui-chips" aria-disabled={disabled || undefined} {...controlNaming({ label: row ? undefined : label }, row)}>
          {chips.map((c, i) => {
            const on = i === current;
            const d = digits.get(c.id);
            return (
              <button
                key={c.id}
                ref={(el) => {
                  refs.current[i] = el;
                }}
                type="button"
                role="radio"
                aria-checked={on}
                aria-keyshortcuts={d !== undefined ? String(d) : undefined}
                tabIndex={i === stop ? 0 : -1}
                disabled={disabled || !!c.disabled}
                title={c.disabled ?? ([c.detail, c.sub].filter(Boolean).join(" · ") || undefined)}
                className={chipClass({ selected: on })}
                onClick={() => choose(i)}
              >
                {c.logo ? <span className="ui-chip-lead">{c.logo}</span> : c.icon ? <Icon name={c.icon} size={12} /> : null}
                <span className="ui-chip-label">{c.label}</span>
                {d !== undefined ? (
                  <span className="ui-chip-n" aria-hidden="true">
                    {d}
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>
        {hasMore ? (
          <button
            ref={moreRef}
            type="button"
            className={chipClass({ selected: !!fromMore, outline: !fromMore })}
            aria-haspopup="listbox"
            aria-expanded={open}
            aria-label={fromMore ? `${label}: ${fromMore.label}. More` : `More ${label.toLowerCase()}s`}
            disabled={disabled}
            onClick={() => setOpen(!open)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setOpen(true);
              }
            }}
          >
            {fromMore?.logo ? <span className="ui-chip-lead">{fromMore.logo}</span> : fromMore?.icon ? <Icon name={fromMore.icon} size={12} /> : null}
            <span className="ui-chip-label">{moreWords}</span>
            <Icon name="chev-d" size={12} />
          </button>
        ) : null}
      </div>
      {props.preview ? <p className="ui-cpick-preview">{props.preview}</p> : null}
      {open ? (
        <PickerList
          label={label}
          items={more}
          unusable={unusable}
          footer={footer}
          value={value}
          numbered={more.some((m) => m.digit !== undefined)}
          searchPlaceholder={props.searchPlaceholder}
          anchor={{ ref: moreRef }}
          onPick={onChange}
          onClose={() => setOpen(false)}
        />
      ) : null}
    </div>
  );
}

