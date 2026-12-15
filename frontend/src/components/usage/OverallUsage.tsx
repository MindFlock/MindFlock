/** Ports the overall usage summary: the top bar's agent-usage gauge (Gauge, in
 * TopGauges; it was the sidebar-header pill) from
 * renderUsagePill (092-sidebar-render.js, markup from partials/040-sidebar.html)
 * plus the expanded popover from renderOverall / _periodBar /
 * providerSummaryRow / periodRows / toggleOverallUsage (050-usage-cost.js).
 * /api/usage comes from useUsage() (60s poll, replacing ensureUsageWindows).
 *
 * While a session on another of your devices is focused, the pill and the
 * breakdown are THAT device's (lib/deviceGauges): its /api/usage through the
 * relay, its sessions' tokens, its name leading the pill. This machine's
 * poll pauses meanwhile; a device that can't answer reads "can't read
 * usage" — never this machine's numbers under its name. */

import { useEffect, useMemo, useRef, useState } from "react";
import { useNow } from "../../lib/useNow";
import { refreshUsage, useInstances, useUsage } from "../../state/queries";
import { useUi } from "../../state/store";
import { fmtUsd } from "../../lib/format";
import type { Instance } from "../../api/types";
import { UsagePopNote, UsagePopTable, UsagePopover } from "./UsagePopover";
import { Gauge, type GaugeView } from "./Gauge";
import { cantReadText, rowsOnDevice, useDeviceUsage, useGaugeDevice } from "../../lib/deviceGauges";
import {
  USAGE_NOTE,
  USAGE_NOTE_PLAN,
  USAGE_PERIODS,
  USAGE_WINDOW_NOTE,
  yearEstimateNote,
  ZERO_AGG,
  asUsageWindows,
  isPlanMode,
  isWeekly,
  planHeadLabel,
  staleLabel,
  windowGauge,
  windowPillText,
  loadUsagePeriod,
  loadUsageTab,
  periodRows,
  planStripRows,
  providerSummaryRow,
  saveUsagePeriod,
  saveUsageTab,
  usageProviders,
  type UsageAgg,
  type UsagePeriodKey,
  type UsageProviderEntry,
  type UsageRowData,
  type UsageWindows,
} from "./usageModel";

/** Live "session" aggregates summed from the current instances: the combined
 * total plus a per-provider map (feeds each provider tab's Session row). */
function aggregate(instances: Instance[]): {
  agg: UsageAgg;
  aggByProvider: Record<string, UsageAgg>;
} {
  const agg: UsageAgg = { cost: 0, in: 0, out: 0, cache_read: 0, cache_write: 0 };
  const aggByProvider: Record<string, UsageAgg> = {};
  instances.forEach((i) => {
    const k = i.provider || i.program || "generic";
    const a =
      aggByProvider[k] ||
      (aggByProvider[k] = { cost: 0, in: 0, out: 0, cache_read: 0, cache_write: 0 });
    const cost = i.tokens_cost || 0;
    const tin = i.tokens_in || 0;
    const tout = i.tokens || 0;
    const cr = i.tokens_cache_read || 0;
    const cw = i.tokens_cache_write || 0;
    a.cost += cost;
    a.in += tin;
    a.out += tout;
    a.cache_read += cr;
    a.cache_write += cw;
    agg.cost += cost;
    agg.in += tin;
    agg.out += tout;
    agg.cache_read += cr;
    agg.cache_write += cw;
  });
  return { agg, aggByProvider };
}

/** Collapsed pill text + tooltip (port of renderUsagePill's head/title logic).
 * Tracks the FOCUSED pane's provider, falling back to the default provider.
 * Always names what it measures — a bare "Claude: fresh window" read like a
 * button that opens a window:
 *   plan, active window  ->  "Codex usage: 94% left · resets 3h 15m"
 *   weekly-only plan     ->  "Claude usage: 65% left this week · resets Tue 9:00 AM"
 *   plan, idle window    ->  "Claude usage: none yet this window"
 *   metered              ->  "Aider ~$4.20"   (real marginal spend) */
export function pillText(
  usage: UsageWindows | null,
  provs: UsageProviderEntry[],
  instances: Instance[],
  focused: string | null,
  agg: UsageAgg,
  aggByProvider: Record<string, UsageAgg>,
): { head: string; title: string; gauge: Omit<GaugeView, "title"> } {
  let head = "Usage  ~" + fmtUsd(agg.cost);
  let title = "Total estimated cost & token usage across all sessions — click for the breakdown";
  // The top bar's gauge (Gauge): the provider's short name, the window's
  // share used and its number; the dollars where there is no window.
  let gauge: Omit<GaugeView, "title"> = { label: "Usage", share: null, value: "~" + fmtUsd(agg.cost), tone: "" };
  const focusedInst = instances.find((i) => i.title === focused);
  const focusedProv = focusedInst ? focusedInst.provider || focusedInst.program : null;
  // Prefer the focused pane's provider; else the default provider.
  let target = focusedProv ? provs.find((p) => p.name === focusedProv) || null : null;
  if (!target && usage && usage.default) {
    target = provs.find((p) => p.name === usage.default) || null;
  }
  if (target) {
    const tag = target.label + " usage: ";
    if (target.mode === "windowed") {
      const w = target.window;
      const text = windowPillText(w);
      if (w && text) {
        head = tag + text;
        gauge = { label: target.label, ...windowGauge(w) };
        const stale = staleLabel(w);
        // The pill truncates in a narrow sidebar: the tooltip repeats it whole.
        title =
          target.label +
          (isWeekly(w) ? " weekly limit: " : " plan window: ") +
          text +
          (focusedProv ? " (focused session)" : " (default)") +
          (stale ? " — " + stale : "") +
          " — click for the breakdown";
      } else {
        head = tag + "none yet this window";
        // Nothing used yet reads as a number (workspace sweep): a bare "—"
        // beside "CPU 64%" read as broken or missing.
        gauge = { label: target.label, share: 0, value: "0%", tone: "" };
        title =
          target.label +
          ": nothing used yet — no plan window is open; your next message starts one. Click for the breakdown";
      }
    } else {
      // Metered: this provider's dollars ARE real spend — show them.
      const c = (aggByProvider[target.name] || ZERO_AGG).cost || 0;
      head = target.label + " ~" + fmtUsd(c);
      gauge = { label: target.label, share: null, value: "~" + fmtUsd(c), tone: "" };
      title =
        target.label + " runs on your own API key — real marginal spend. Click for the breakdown";
    }
  }
  return { head, title, gauge };
}

export function OverallUsage() {
  const { data: instancesData } = useInstances();
  const allRows = useMemo(() => instancesData ?? [], [instancesData]);
  const device = useGaugeDevice();
  const dk = device?.key ?? null;
  const { data: localUsage } = useUsage(allRows.length > 0 && !dk);
  const deviceQ = useDeviceUsage(dk);
  const usage = asUsageWindows(dk ? deviceQ.data : localUsage);
  const failed = !!dk && deviceQ.isError;
  // Another device: its own sessions' tokens, nobody else's.
  const instances = useMemo(() => (dk ? rowsOnDevice(allRows, dk) : allRows), [allRows, dk]);
  const focused = useUi((s) => s.focused);
  const btnRef = useRef<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  const [period, setPeriodState] = useState<UsagePeriodKey>(loadUsagePeriod);
  const [tab, setTabState] = useState<string>(loadUsageTab);

  // Vanilla repainted the pill every 4s poll so the reset countdown ticks even
  // when the payload itself is unchanged (query structural sharing would
  // otherwise freeze it). A 30s tick matches the label's minute granularity.
  useNow(30_000);

  useEffect(() => {
    if (!allRows.length) setOpen(false);
  }, [allRows.length]);
  // The breakdown closes when the focus moves to another device's numbers.
  const lastKey = useRef(dk);
  useEffect(() => {
    if (lastKey.current === dk) return;
    lastKey.current = dk;
    setOpen(false);
  }, [dk]);

  const { agg, aggByProvider } = useMemo(() => aggregate(instances), [instances]);
  const provs = usageProviders(usage);
  const pill = pillText(usage, provs, instances, focused, agg, aggByProvider);
  let { head, title } = pill;
  let gauge = pill.gauge;
  if (device && failed) {
    ({ head, title } = cantReadText(device.label, "usage"));
    gauge = { ...gauge, share: null, value: "—", tone: "" };
  } else if (device) {
    head = device.label + " · " + head;
    title = device.label + ": " + title + " (focus one of this machine's sessions for its own)";
  }

  const setPeriod = (key: UsagePeriodKey) => {
    saveUsagePeriod(key);
    setPeriodState(key);
  };
  const setTab = (key: string) => {
    saveUsageTab(key);
    setTabState(key);
  };

  // Resolve the active tab to a specific provider entry, or null = combined.
  let active: UsageProviderEntry | null = null;
  if (tab.indexOf("p:") === 0) {
    const nm = tab.slice(2);
    active = provs.find((p) => p.name === nm) || null;
  }

  // Whether ANY provider in play is on a subscription plan (combined caveat).
  const plan = isPlanMode(usage);
  // Part of the year can be an estimate (days an older ledger approximated).
  const activeYearNote = yearEstimateNote(period, active?.estimated_before);
  const combinedYearNote = yearEstimateNote(period, usage?.year_estimated_before);

  return (
    <>
      {allRows.length > 0 && (
        <Gauge
          id="overall-usage"
          btnRef={btnRef}
          className={failed ? "device-cant-read" : ""}
          device={dk ?? undefined}
          // The pill's full sentence ("Claude usage: 58% left · resets in
          // 2h") leads the tooltip: the gauge only shows its number.
          view={{ ...gauge, title: head + " — " + title }}
          onClick={(ev) => {
            ev.stopPropagation();
            if (failed) {
              // Nothing to break down: ask the device again instead.
              void deviceQ.refetch();
              return;
            }
            setOpen((o) => {
              // Opening the breakdown is the one moment the user is deliberately
              // reading these numbers, so it refetches rather than showing
              // whatever the last poll left behind.
              if (!o) {
                if (dk) void deviceQ.refetch();
                else refreshUsage();
              }
              return !o;
            });
          }}
        />
      )}
      {open && !failed && btnRef.current && (
        <UsagePopover anchor={btnRef.current} onClose={() => setOpen(false)}>
          {device && <div className="usage-pop-head usage-pop-device">{device.label}</div>}
          {/* Provider / Combined tab bar. Only shown once we know the
              providers (the pre-fetch first paint degrades to the plain
              view). */}
          {provs.length > 0 && (
            <div className="usage-tabs">
              <button
                type="button"
                className={"usage-tab" + (tab === "combined" ? " active" : "")}
                onClick={(ev) => {
                  ev.stopPropagation();
                  setTab("combined");
                }}
              >
                Combined
              </button>
              {provs.map((p) => (
                <button
                  key={p.name}
                  type="button"
                  className={"usage-tab" + (tab === "p:" + p.name ? " active" : "")}
                  onClick={(ev) => {
                    ev.stopPropagation();
                    setTab("p:" + p.name);
                  }}
                >
                  {p.label}
                </button>
              ))}
            </div>
          )}
          {/* The period toggle sits directly under the provider tabs in EVERY
              view, so the two button rows always read as one stacked menu. */}
          <div className="usage-periods">
            {USAGE_PERIODS.map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={"usage-period" + (key === period ? " active" : "")}
                onClick={(ev) => {
                  ev.stopPropagation();
                  setPeriod(key);
                }}
              >
                {label}
              </button>
            ))}
          </div>
          {active ? (
            // --- Single-provider view: plan window (if any) + THIS provider's
            // own Session/Day/Week/… token+cost breakdown.
            <>
              <div className="usage-pop-head">
                {active.label +
                  (active.mode === "windowed" ? " · " + planHeadLabel(active.window) : " · metered")}
              </div>
              {active.mode === "windowed" && (
                <UsagePopTable rows={planStripRows(active.window)} />
              )}
              <UsagePopTable
                rows={periodRows(
                  aggByProvider[active.name] || ZERO_AGG,
                  active.periods,
                  period,
                  active.mode === "windowed",
                )}
              />
              {activeYearNote && <UsagePopNote text={activeYearNote} />}
              {/* Per-account split (auth profiles). Session totals aren't
                  attributable per account, so the table shows only for the
                  rolling periods. */}
              {period !== "session" && (active.accounts?.length || 0) > 0 && (
                <>
                  <div className="usage-pop-head">By account</div>
                  <UsagePopTable
                    rows={(active.accounts || []).map((a) => {
                      const t = a.periods && a.periods[period];
                      return [
                        a.label || a.id,
                        t ? "~" + fmtUsd(t.cost || 0) : "—",
                      ] as UsageRowData;
                    })}
                  />
                  {/* These will not add up to the total above for a long
                      period, and saying so beats letting someone hunt for the
                      difference: days the durable ledger recorded before any
                      account existed carry no identity, so they count in the
                      total and in nobody's row. */}
                  <UsagePopNote text="Split from the day accounts were configured; earlier days count in the total only." />
                </>
              )}
              <UsagePopNote text={period === "session" ? USAGE_NOTE : USAGE_WINDOW_NOTE[period]} />
              {active.mode === "windowed" ? (
                <>
                  {active.window_note ? <UsagePopNote text={active.window_note} /> : null}
                  <UsagePopNote text={USAGE_NOTE_PLAN} />
                </>
              ) : (
                <UsagePopNote
                  text={
                    active.window_note ||
                    "Runs on your own API key — the model API's rate limits apply; " +
                      "no MindFlock-managed window."
                  }
                />
              )}
            </>
          ) : (
            // --- Combined view: per-provider remaining + combined totals.
            <>
              {provs.length > 0 ? (
                <UsagePopTable rows={provs.map(providerSummaryRow)} />
              ) : null}
              <UsagePopTable rows={periodRows(agg, usage, period, plan)} />
              {combinedYearNote && <UsagePopNote text={combinedYearNote} />}
              <UsagePopNote text={period === "session" ? USAGE_NOTE : USAGE_WINDOW_NOTE[period]} />
              {/* The combined dollars span every provider's sessions; note the
                  plan caveat whenever any provider is on a subscription plan. */}
              {plan && <UsagePopNote text={USAGE_NOTE_PLAN} />}
            </>
          )}
        </UsagePopover>
      )}
    </>
  );
}
