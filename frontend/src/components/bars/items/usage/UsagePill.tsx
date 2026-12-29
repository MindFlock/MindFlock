/** The bottom bar's usage item per pool (SPEC §5.5, §13.2; OD-50, T-119):
 *
 *   each agent     its own logo and the share of its 5-hour window that the
 *                  pool's account IN USE has spent (the one most of its open
 *                  sessions run on, else the one a new session starts on):
 *                  `[C] 42%`; no reading: `[C] –` (unknown, never 0%)
 *   all out        `[C] all waiting · 3:40 pm`
 *   just switched  `[⇄] Work` for 10 s, its tooltip "4 sessions continued on
 *                  Work · Personal back 3:40 pm". No toast: the bell keeps
 *                  the entry, the tile its `@Work` chip
 *
 * The flash comes from two places: the switch event as it happens
 * (`session.account_switched`, one per session, grouped by batch), and the
 * server's list of the last day's switches (`GET /api/usage` `switches`),
 * so a reload inside the 10 s still shows it. Replayed events (a reconnect's
 * backlog) are history and never flash. */

import { Fragment, useEffect, useState } from "react";
import { Icon } from "../../../../icons";
import { queryClient, type EventEnvelope } from "../../../../state/queries";
import { AgentLogo } from "../../../ui/AgentLogo";
import {
  FLASH_MS,
  agentItemText,
  flashTitle,
  flashWords,
  flashingBatch,
  switchesOf,
  type SwitchBatch,
  type UsageAnswer,
  type UsageItemModel,
} from "./usageItemModel";

/** The batch a live event belongs to, merged with what was seen of it. */
export function mergeSwitchEvent(prev: SwitchBatch | null, env: Pick<EventEnvelope, "session" | "data">, nowMs: number): SwitchBatch {
  const d = env.data || {};
  const str = (v: unknown) => (typeof v === "string" ? v : "");
  const batch = str(d.batch) || "live:" + str(d.to);
  const reset = typeof d.reset_at === "number" && Number.isFinite(d.reset_at) && d.reset_at > 0 ? d.reset_at : null;
  if (prev && prev.batch === batch && nowMs - prev.at * 1000 < FLASH_MS) {
    const titles = prev.titles.includes(env.session) ? prev.titles : [...prev.titles, env.session].sort();
    return { ...prev, titles, at: nowMs / 1000, reset_at: prev.reset_at ?? reset };
  }
  return {
    batch,
    agent: "",
    at: nowMs / 1000,
    from: str(d.from),
    from_label: str(d.from_label),
    to: str(d.to),
    to_label: str(d.to_label) || str(d.to),
    reset_at: reset,
    titles: env.session ? [env.session] : [],
  };
}

/** The switch flashing now (or null), from the live events and the server's
 * list; re-renders itself when the 10 s are over. */
export function useSwitchFlash(usage: UsageAnswer | null | undefined): SwitchBatch | null {
  const [live, setLive] = useState<SwitchBatch | null>(null);
  const [, setTick] = useState(0);
  useEffect(() => {
    const ev = window.mindflock?.events;
    if (!ev) return;
    return ev.subscribe("session.account_switched", (env: EventEnvelope) => {
      if (typeof ev.isReplay === "function" && ev.isReplay(env)) return;
      setLive((prev) => mergeSwitchEvent(prev, env, Date.now()));
      void queryClient.invalidateQueries({ queryKey: ["usage"] });
    });
  }, []);
  const now = Date.now();
  const server = switchesOf(usage);
  let b = flashingBatch(live ? [live] : [], now);
  const fromServer = flashingBatch(server, now);
  if (fromServer && (!b || fromServer.batch === b.batch || fromServer.at > b.at)) {
    b = b && fromServer.batch === b.batch ? { ...fromServer, titles: [...new Set([...fromServer.titles, ...b.titles])].sort() } : fromServer;
  }
  const endsIn = b ? Math.max(0, b.at * 1000 + FLASH_MS - now) : 0;
  useEffect(() => {
    if (!endsIn) return;
    const t = setTimeout(() => setTick((n) => n + 1), endsIn + 50);
    return () => clearTimeout(t);
  }, [endsIn, b?.batch]);
  return b;
}

/** What the item draws inside its button: the flash, or each agent. */
export function UsagePill({ m, flash, nowSec }: { m: UsageItemModel; flash: SwitchBatch | null; nowSec: number }) {
  if (flash) {
    return (
      <span className="mf-usage-one mf-usage-flash" data-flash="switch">
        <Icon name="swap" size={12} />
        <span>{flashWords(flash)}</span>
      </span>
    );
  }
  if (m.agents.length) {
    return (
      <>
        {m.agents.map((a, i) => (
          <Fragment key={a.key || a.agent}>
            {i > 0 && <span className="mf-usage-sep" aria-hidden="true" />}
            <span className="mf-usage-one" data-agent={a.agent} data-unknown={a.pct == null && !a.allOut ? "true" : undefined}>
              <AgentLogo agent={a.agent} size={12} decorative />
              <span>{agentItemText(a, nowSec)}</span>
              {a.where && <span className="mf-usage-where">{a.where}</span>}
            </span>
          </Fragment>
        ))}
      </>
    );
  }
  if (!m.cost) return null;
  return (
    <span className="mf-usage-one" data-agent={m.cost.agent}>
      <AgentLogo agent={m.cost.agent} size={12} decorative />
      <span>{m.cost.text}</span>
    </span>
  );
}

/** The item's tooltip: the flash's sentence while it flashes. */
export function pillTitle(m: UsageItemModel, flash: SwitchBatch | null, nowSec: number): string {
  return flash ? flashTitle(flash, nowSec) : m.title;
}
