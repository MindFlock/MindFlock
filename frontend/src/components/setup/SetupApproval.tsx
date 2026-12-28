/** The session pane's note on secrets a project names that aren't set, and
 * the shared list of requests MindFlock holds back (GET /api/setup-trust;
 * backend/web/core/setup_trust.py).
 *
 * MindFlock holds back a repository's commands, a dependency install, an
 * agent or a command in a folder whose code may not be yours, and asks. The
 * question itself is a Needs you card the server builds (backend
 * core/decision_kinds `trust_card`): the pane's compact card, Needs you,
 * the corner card, the phone and the CLI all show that one card with the
 * same words, its exact text under "What would run". This file keeps the
 * list the cards and the pane re-read, and the secrets note.
 *
 * Approving is yours alone: the route refuses a relayed or guest request, and
 * no MCP tool reaches it. */

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "../../api/client";
import type { Instance, SetupApprovalRequest } from "../../api/types";
import { queryClient } from "../../state/queries";
import "./SetupApproval.css";

export const SETUP_TRUST_KEY = ["setup-trust"] as const;

interface TrustList {
  pending: SetupApprovalRequest[];
}

export function useSetupTrust() {
  return useQuery({
    queryKey: SETUP_TRUST_KEY,
    queryFn: () => api<TrustList>("/api/setup-trust"),
    staleTime: 10_000,
    refetchInterval: 30_000,
  });
}

export function refreshSetupTrust(): void {
  void queryClient.invalidateQueries({ queryKey: SETUP_TRUST_KEY });
}

export function SetupApproval({ inst }: { inst: Instance }) {
  // Re-read the shared list when the row says something new is waiting, so
  // Needs you and the pane's card catch up at once.
  const waiting = inst.setup?.state === "approval" || inst.check?.state === "approval" || !!inst.approval;
  useEffect(() => {
    if (waiting) refreshSetupTrust();
  }, [waiting]);
  const missing = inst.setup?.secrets_missing || [];
  if (!missing.length) return null;
  return (
    <div className="setup-approval" role="region" aria-label="Missing secrets">
      <div className="setup-approval-secrets" role="note">
        This project names {missing.length === 1 ? "a secret" : "secrets"} it needs that{" "}
        {missing.length === 1 ? "isn't" : "aren't"} set here (not in the environment, not in .env):{" "}
        <code>{missing.join(", ")}</code>
      </div>
    </div>
  );
}
