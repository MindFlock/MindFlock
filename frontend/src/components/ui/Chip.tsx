/** ui/Chip — a 22 px word (SPEC §4.7): radius 4, a faint fill, no box
 * border. Neutral by design: a chip never carries a state colour (state
 * lives in the status icons, SPEC §4.3).
 *
 *   look       when
 *   default    a fact or a pick-one option ("acme-api", "Ship it")
 *   selected   the chosen one of a chip row: the selection tint (--sel)
 *   outline    a scope that differs from its section's norm ("This
 *              browser", "Project: acme-api"), `changed`, `Beta`,
 *              `Recommended`, `Set by environment` (SPEC §9.1)
 *
 * With `onClick` it is a button (with `selected` set it reports
 * aria-pressed); without, a plain span. `onRemove` adds a small × of its own.
 * `n` is a muted number after the words: a count, or the digit that picks
 * it in a ChipPicker.
 *
 *   <Chip outline>This browser</Chip>
 *   <Chip selected={r === "ship"} onClick={() => setR("ship")} icon="route">Ship it</Chip> */

import type { MouseEvent, ReactNode } from "react";
import { Icon, type IconName } from "../../icons";
import "./form.css";

export type ChipProps = {
  children?: ReactNode;
  icon?: IconName;
  /** A logo or other node before the words (an `<AgentLogo size={14}>`). */
  lead?: ReactNode;
  /** A muted number after the words. */
  n?: number | string;
  selected?: boolean;
  outline?: boolean;
  /** A stronger outline (the `changed` chip: a --muted edge). */
  strong?: boolean;
  onClick?: (e: MouseEvent<HTMLButtonElement>) => void;
  onRemove?: () => void;
  /** The remove button's name ("Remove acme-api"). */
  removeLabel?: string;
  disabled?: boolean;
  title?: string;
  className?: string;
};

export function chipClass(o: { selected?: boolean; outline?: boolean; strong?: boolean } = {}): string {
  return "ui-chip" + (o.selected ? " is-sel" : "") + (o.outline ? " is-outline" : "") + (o.strong ? " is-strong" : "");
}

export function Chip(props: ChipProps) {
  const { children, icon, lead, n, selected, outline, strong, onClick, onRemove, removeLabel, disabled, title, className } = props;
  const cls = chipClass({ selected, outline, strong }) + (className ? " " + className : "");
  const inner = (
    <>
      {lead ? <span className="ui-chip-lead">{lead}</span> : icon ? <Icon name={icon} size={12} /> : null}
      {children !== undefined ? <span className="ui-chip-label">{children}</span> : null}
      {n !== undefined && n !== "" ? (
        <span className="ui-chip-n" aria-hidden="true">
          {n}
        </span>
      ) : null}
    </>
  );
  const remove = onRemove ? (
    <button type="button" className="ui-chip-x" aria-label={removeLabel ?? "Remove"} title={removeLabel ?? "Remove"} onClick={onRemove}>
      <Icon name="x" size={12} />
    </button>
  ) : null;
  if (onClick) {
    return (
      <>
        <button
          type="button"
          className={cls}
          aria-pressed={selected === undefined ? undefined : selected}
          disabled={disabled}
          title={title}
          onClick={onClick}
        >
          {inner}
        </button>
        {remove}
      </>
    );
  }
  return (
    <span className={cls} title={title}>
      {inner}
      {remove}
    </span>
  );
}
