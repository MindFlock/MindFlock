/** One top-bar gauge (TopGauges): a short label, a small meter and a number
 * — "Claude 42%", "CPU 31%", "Mem 3.3/25 GB" — in the state colours when
 * the reading is not ok (amber `warn`, red `crit`, the tokens the rail's rows
 * used). The bar narrows it in steps (TopBar fitTopBar): the label goes first,
 * then the meter and number give way to a coloured dot; the tooltip always
 * says it whole.
 *
 * A click opens the gauge's own popover (UsagePopover, placed by placePop:
 * below the top bar). Without `onClick` it is a status, not a button. */

import type { MouseEvent, Ref } from "react";

export type GaugeTone = "" | "warn" | "crit";

export interface GaugeView {
  /** The short name: "Claude", "CPU", "Mem". */
  label: string;
  /** 0..1 for the meter; null draws none. */
  share: number | null;
  /** The number: "42%", "3.3/25 GB", "~$1.20", "—". */
  value: string;
  tone: GaugeTone;
  /** The whole reading, in words. */
  title: string;
}

/** A share as the meter's width ("0%"–"100%"). */
export function meterWidth(share: number): string {
  return Math.round(Math.max(0, Math.min(1, share)) * 100) + "%";
}

export function Gauge({
  id,
  view,
  className = "",
  device,
  btnRef,
  onClick,
}: {
  id: string;
  view: GaugeView;
  className?: string;
  device?: string;
  btnRef?: Ref<HTMLButtonElement>;
  onClick?: (ev: MouseEvent<HTMLButtonElement>) => void;
}) {
  const cls = "tb-gauge" + (view.tone ? " tg-" + view.tone : "") + (className ? " " + className : "");
  const inner = (
    <>
      <span className="tg-dot" aria-hidden="true" />
      <span className="tg-label">{view.label}</span>
      {view.share != null && (
        <span className="tg-meter" aria-hidden="true">
          <span style={{ width: meterWidth(view.share) }} />
        </span>
      )}
      <span className="tg-num">{view.value}</span>
    </>
  );
  if (!onClick)
    return (
      <span id={id} className={cls} data-device={device} title={view.title} role="status" aria-label={view.title}>
        {inner}
      </span>
    );
  return (
    <button
      id={id}
      ref={btnRef}
      type="button"
      className={cls}
      data-device={device}
      title={view.title}
      aria-label={view.title}
      onClick={onClick}
    >
      {inner}
    </button>
  );
}
