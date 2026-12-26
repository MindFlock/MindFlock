/** The all-out banner (SPEC §13.2, OD-29, T-119): one calm, neutral line
 * above the sessions when every account of an agent is at its limit. A
 * muted clock (`st-waiting`), no blue, no amber fill:
 *
 *   ◷ Every Claude account is at its limit: Personal, Work and Spare.
 *     4 sessions wait and carry on by themselves at 3:40 pm, when Personal
 *     resets.                       [Move api-auth and flaky-ci to Codex…] [Details]
 *
 * Then the fixed reason that applies, muted. "Move … to Codex…" shows only
 * when the pool's "When every account is out" is Offer Codex and Codex has
 * room by the server's own reading; it opens a choice (which sessions), and
 * nothing moves by itself. A moved session starts again on Codex in its
 * folder from a summary of its conversation; the Claude session is paused
 * (Resume brings it back). The words are in ./allOutModel. */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, instApi } from "../../api/client";
import { Icon } from "../../icons";
import { refreshInstances, useInstances, useUsage } from "../../state/queries";
import { useNow } from "../../lib/useNow";
import { errMsg } from "../../lib/format";
import { openSettings } from "../../lib/openSettings";
import { agentName } from "../../lib/agentNames";
import { fetchHandoff, handoffCreateBody } from "../../lib/sessionSearch";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { allOutViews, type AllOutPoolConfig, type AllOutView } from "./allOutModel";
import type { UsageAnswer } from "../bars/items/usage/usageItemModel";
import "./allOutBanner.css";

/** The query the Accounts screen reads too (its POOLS_KEY). */
const POOLS_KEY = ["auth-pools"];

/** Move one waiting session to `to`: its conversation as a summary, the old
 * session paused, a new one started in its folder on the summary. */
export async function moveToAgent(title: string, to: string): Promise<void> {
  const h = await fetchHandoff({ title }, "focused");
  await instApi(title, "/pause", { method: "POST" });
  await api("/api/instances", { json: handoffCreateBody(h.source, to, h.prompt) });
}

export function AllOutBanner() {
  const usage = useUsage().data as UsageAnswer | undefined;
  const rows = useInstances().data;
  const pools = useQuery({
    queryKey: POOLS_KEY,
    queryFn: () => api<{ pools?: Record<string, AllOutPoolConfig> }>("/api/settings/auth-profiles/pools"),
    staleTime: 60_000,
    retry: false,
  });
  const now = useNow(60_000) / 1000;
  const views = allOutViews(usage, rows, pools.data?.pools, now);
  const [choosing, setChoosing] = useState<AllOutView | null>(null);
  if (!views.length) return null;
  return (
    <>
      {views.map((v) => (
        <section key={v.agent} className="all-out-banner" data-agent={v.agent} role="status" aria-label={v.head}>
          <Icon name="st-waiting" size={16} />
          <div className="all-out-text">
            <p className="all-out-line">
              {v.head} {v.line}
            </p>
            {v.reasons.map((r) => (
              <p key={r} className="all-out-reason">
                {r}
              </p>
            ))}
          </div>
          <div className="all-out-acts">
            {v.offer && (
              <Button size="sm" onClick={() => setChoosing(v)}>
                {v.offer}
              </Button>
            )}
            <Button size="sm" variant="quiet" onClick={() => openSettings("accounts")}>
              Details
            </Button>
          </div>
        </section>
      ))}
      {choosing && <MoveChoice view={choosing} onClose={() => setChoosing(null)} />}
    </>
  );
}

/** The choice pop-up: which waiting sessions move. */
function MoveChoice({ view, onClose }: { view: AllOutView; onClose(): void }) {
  const to = agentName(view.offerTo).replace(/\s+Code$/, "");
  const [picked, setPicked] = useState<Set<string>>(() => new Set(view.waiting));
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const run = async () => {
    setBusy(true);
    setSaid("");
    const failed: string[] = [];
    for (const t of view.waiting.filter((x) => picked.has(x))) {
      try {
        await moveToAgent(t, view.offerTo);
      } catch (e) {
        failed.push(t + ": " + errMsg(e));
      }
    }
    setBusy(false);
    void refreshInstances();
    if (failed.length) setSaid("Not moved: " + failed.join(" · "));
    else onClose();
  };
  return (
    <Dialog
      title={"Move sessions to " + to}
      purpose={"Each starts again on " + to + " in its own folder, from a summary of its conversation. The waiting session is paused; Resume brings it back."}
      onCancel={onClose}
      verb={{ label: "Move to " + to, onRun: () => void run(), disabled: busy || picked.size === 0 }}
    >
      <div className="all-out-choice">
        {view.waiting.map((t) => (
          <label key={t} className="all-out-pick">
            <input
              type="checkbox"
              checked={picked.has(t)}
              onChange={(e) =>
                setPicked((s) => {
                  const n = new Set(s);
                  if (e.target.checked) n.add(t);
                  else n.delete(t);
                  return n;
                })
              }
            />
            <span>{t}</span>
          </label>
        ))}
        {said && <p className="all-out-said">{said}</p>}
      </div>
    </Dialog>
  );
}
