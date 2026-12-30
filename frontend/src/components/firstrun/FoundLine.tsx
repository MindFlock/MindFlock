/** The line for a second computer (SPEC §10.1; T-145): "MindFlock is
 * already on mac-mini. · Join it", under Home's first-start line
 * (./StartLine), when exactly one other MindFlock this computer could join
 * answers on the network. "Join it" opens the Join card (./FirstRun). */

import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { FleetStatus } from "../../api/types";
import { joinable } from "../../lib/joinFlock";
import { queryClient } from "../../state/queries";

/** "MindFlock is already on mac-mini. · Join it" — when exactly one other
 * MindFlock this computer could join answers. */
export function FoundLine({ onJoin }: { onJoin(): void }) {
  const { data } = useQuery(
    { queryKey: ["fleet", "found"], queryFn: () => api<FleetStatus>("/api/fleet"), staleTime: 15_000 },
    queryClient
  );
  const hits = joinable(data?.candidates || []);
  if (hits.length !== 1) return null;
  return (
    <p className="fr-agent-note fr-join-found" id="fr-join-found">
      MindFlock is already on {hits[0].host || hits[0].device}.{" "}
      <button type="button" className="linklike" onClick={onJoin}>
        Join it
      </button>
    </p>
  );
}
