/** A dialog's views, as tabs under its title (T-025: moved here from the
 * old Modal.tsx, unchanged). One tab stop; the arrows move between them.
 * Styled by `.dlg-tabs` / `.dlg-tab` (styles/dialog-frame rules). */

import { useRef, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { NEED_YOU_COUNT_CLASS } from "../../lib/stateWords";

export interface DialogTab {
  key: string;
  label: ReactNode;
  /** A count beside the label (0 or absent: none). */
  count?: number;
  /** The count's tone: "attention" (something needs you — common.md's
   * yellow), "failed" (red), default the accent. */
  tone?: "attention" | "failed";
  /** The tab button's own id (default `${idPrefix}-tab-${key}`). */
  id?: string;
  /** The panel it shows (aria-controls). */
  controls?: string;
  title?: string;
  disabled?: boolean;
}

/** Which tab a key press moves to: ←/→ wrap, Home/End, -1 for any other
 * key. Exported for the test. */
export function tabKeyTarget(key: string, at: number, n: number): number {
  if (n <= 0) return -1;
  if (key === "ArrowRight") return (at + 1) % n;
  if (key === "ArrowLeft") return (at - 1 + n) % n;
  if (key === "Home") return 0;
  if (key === "End") return n - 1;
  return -1;
}

/** A dialog's views, as tabs under its title (Intake's look): one tab stop,
 * the arrows move between them. */
export function DialogTabs({
  tabs,
  value,
  onChange,
  label,
  idPrefix,
  id,
}: {
  tabs: readonly DialogTab[];
  value: string;
  onChange(key: string): void;
  /** The tablist's accessible name. */
  label: string;
  idPrefix: string;
  id?: string;
}) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const live = tabs.filter((t) => !t.disabled);
  const onKey = (e: ReactKeyboardEvent<HTMLButtonElement>, key: string) => {
    const to = tabKeyTarget(e.key, live.findIndex((t) => t.key === key), live.length);
    if (to < 0) return;
    e.preventDefault();
    onChange(live[to].key);
    refs.current[live[to].key]?.focus();
  };
  return (
    <div className="dlg-tabs" role="tablist" aria-label={label} id={id}>
      {tabs.map((t) => {
        const on = t.key === value;
        return (
          <button
            key={t.key}
            ref={(el) => {
              refs.current[t.key] = el;
            }}
            type="button"
            role="tab"
            id={t.id || idPrefix + "-tab-" + t.key}
            aria-selected={on}
            aria-controls={t.controls}
            tabIndex={on ? 0 : -1}
            disabled={t.disabled}
            title={t.title}
            className={"dlg-tab" + (on ? " active" : "")}
            data-tab={t.key}
            onClick={() => onChange(t.key)}
            onKeyDown={(e) => onKey(e, t.key)}
          >
            {t.label}
            {!!t.count && t.count > 0 && (
              <span className={"dlg-tab-count" + (t.tone ? " tone-" + t.tone : "") + (t.tone === "attention" ? " " + NEED_YOU_COUNT_CLASS : "")}>
                {t.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
