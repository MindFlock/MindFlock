/** The bottom bar's working counts (SPEC §5.5, fleetItemModel): `⟨flock⟩
 * 5 working · 1 queued · 1 held` at the right of the bar, on every view. It
 * opens "Your agents" upward: the counts by state, then "Waiting to start"
 * with each session's reason; a click on a session opens it. The Needs you
 * count is not here: it lives on its tab (SPEC §5.5, "Nothing appears in two
 * bars"). */

import { useInstances, useMemory } from "../../../../state/queries";
import { selectSession } from "../../../../lib/sessionActions";
import { Icon } from "../../../../icons";
import { BarButton } from "../../BarItem";
import { registerBarItem, type BarPopoverProps } from "../../registry";
import { fleetCounts, fleetItemText, fleetItemTitle, fleetStateRows, type FleetCounts } from "./fleetItemModel";
import { stateWord } from "../../../../words";
import "./fleet.css";

/** The head of the starts that wait: the table's word first. */
const WAITS_TO_START = stateWord("waiting") + " to start";

export const FLEET_ITEM_ID = "bottom.fleet";

function useFleetCounts(): FleetCounts {
  const rows = useInstances().data;
  const gate = useMemory().data?.gate?.queued;
  return fleetCounts(rows, gate);
}

export function FleetItem() {
  const c = useFleetCounts();
  const text = fleetItemText(c);
  if (!text) return null;
  return (
    <BarButton label={fleetItemTitle(c)} icon="flock" className="mf-fleet-item">
      {text}
    </BarButton>
  );
}

/** "Your agents": the counts by state, then what waits to start and why. */
export function FleetPopoverBody({ counts, close }: { counts: FleetCounts; close?: () => void }) {
  return (
    <div className="mf-agents-pop">
      <ul className="mf-agents-states" aria-label="By state">
        {fleetStateRows(counts).map((r) => (
          <li key={r.key} data-state={r.key}>
            <Icon name={r.icon} size={14} />
            <span>{r.text}</span>
          </li>
        ))}
      </ul>
      {counts.waiting.length > 0 && (
        <section className="mf-agents-wait" aria-label={WAITS_TO_START}>
          <div className="mf-agents-head">{WAITS_TO_START}</div>
          <ul>
            {counts.waiting.map((w) => (
              <li key={w.kind + ":" + (w.title || w.name)} data-kind={w.kind}>
                {w.title ? (
                  <button
                    type="button"
                    className="mf-agents-row"
                    title={"Open " + w.name}
                    onClick={() => {
                      selectSession(w.title, { open: true });
                      close?.();
                    }}
                  >
                    <span className="mf-agents-name">{w.name}</span>
                    <span className="mf-agents-why">{w.reason}</span>
                  </button>
                ) : (
                  <span className="mf-agents-row">
                    <span className="mf-agents-name">{w.name}</span>
                    <span className="mf-agents-why">{w.reason}</span>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function FleetPopover({ close }: BarPopoverProps) {
  return <FleetPopoverBody counts={useFleetCounts()} close={close} />;
}

registerBarItem({
  id: FLEET_ITEM_ID,
  bar: "bottom",
  zone: "right",
  order: 60,
  label: "Working counts",
  optional: true,
  render: FleetItem,
  popover: { title: "Your agents", body: FleetPopover, width: 320 },
});
