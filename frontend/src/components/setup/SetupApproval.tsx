/** The session pane's "waiting for your approval" card
 * (backend/web/core/setup_trust.py).
 *
 * A repository's `.mindflock.toml` names commands MindFlock runs by itself
 * (`setup_commands` in each new worktree, `check_command` before pushes), and a
 * provisioned workspace runs its `auto_fix_precommit_hook.py`. Those run only
 * once you approved their exact text; until then the worktree is made, nothing
 * of the repository's runs, and this card shows the text with Approve / Don't
 * run. One request shared by every pane (GET /api/setup-trust); a To-do item
 * says the same for the person who isn't looking at the pane.
 *
 * Approving is yours alone: the route refuses a relayed or guest request, and
 * no MCP tool reaches it. */

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { Instance, SetupApprovalRequest } from "../../api/types";
import { errMsg } from "../../lib/format";
import { toast } from "../../lib/toast";
import { queryClient } from "../../state/queries";
import "./SetupApproval.css";

export const SETUP_TRUST_KEY = ["setup-trust"] as const;

interface TrustList {
  pending: SetupApprovalRequest[];
}

const WHAT: Record<string, string> = {
  setup: "setup commands",
  check: "check command",
  script: "script",
};

/** What the card says the text is, and when it would run. */
export function approvalLead(r: Pick<SetupApprovalRequest, "kind" | "repo">): string {
  const what = WHAT[r.kind] || "commands";
  const when =
    r.kind === "setup"
      ? "Nothing of it has run; this session's queued prompts wait for your answer."
      : r.kind === "check"
        ? "It has not run; the push gate stays shut until it runs and passes."
        : "It has not run; the workspace was provisioned without it.";
  return (r.repo || "This repository") + " asks MindFlock to run new or changed " + what + ". " + when;
}

/** The requests `title` waits on: the shared list, plus the one its row's
 * setup/check status carries (so the card shows before the list refetches). */
export function requestsFor(
  title: string,
  pending: SetupApprovalRequest[] | undefined,
  inst?: Pick<Instance, "setup" | "check">
): SetupApprovalRequest[] {
  const out: SetupApprovalRequest[] = [];
  const seen = new Set<string>();
  const add = (r: SetupApprovalRequest | undefined) => {
    if (!r || !r.id || seen.has(r.id)) return;
    seen.add(r.id);
    out.push(r);
  };
  for (const r of pending || []) if ((r.sessions || []).includes(title)) add(r);
  if (inst?.setup?.state === "approval") add(inst.setup.approval);
  if (inst?.check?.state === "approval") add(inst.check.approval);
  return out;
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
  const q = useSetupTrust();
  const reqs = requestsFor(inst.title, q.data?.pending, inst);
  // Re-read the list when the row says something new is waiting.
  const waiting = inst.setup?.state === "approval" || inst.check?.state === "approval";
  useEffect(() => {
    if (waiting) refreshSetupTrust();
  }, [waiting]);
  const missing = inst.setup?.secrets_missing || [];
  if (!reqs.length && !missing.length) return null;
  return (
    <div className="setup-approval" role="region" aria-label="Waiting for your approval">
      {reqs.map((r) => (
        <ApprovalRow key={r.id} req={r} />
      ))}
      {missing.length > 0 && (
        <div className="setup-approval-secrets" role="note">
          This project names {missing.length === 1 ? "a secret" : "secrets"} it needs that{" "}
          {missing.length === 1 ? "isn't" : "aren't"} set here (not in the environment, not in .env):{" "}
          <code>{missing.join(", ")}</code>
        </div>
      )}
    </div>
  );
}

function ApprovalRow({ req }: { req: SetupApprovalRequest }) {
  const [busy, setBusy] = useState<"" | "approve" | "decline">("");
  const answer = async (how: "approve" | "decline") => {
    setBusy(how);
    try {
      await api("/api/setup-trust/" + how, { json: { id: req.id, hash: req.hash } });
      toast(
        how === "approve"
          ? "Approved — running it now. MindFlock remembers this text for " + (req.repo || "the repository") + "."
          : "Not run. The same text will ask again next time."
      );
    } catch (err) {
      toast((how === "approve" ? "Couldn't approve: " : "Couldn't decline: ") + errMsg(err));
    } finally {
      setBusy("");
      refreshSetupTrust();
    }
  };
  return (
    <div className="setup-approval-row">
      <div className="setup-approval-lead">
        <strong>Waiting for your approval.</strong> {approvalLead(req)}
      </div>
      <pre className="setup-approval-text" aria-label="The exact text that would run">
        {req.text}
      </pre>
      <div className="setup-approval-actions">
        <button type="button" className="btn btn-secondary" disabled={!!busy} onClick={() => void answer("decline")}>
          {busy === "decline" ? "…" : "Don't run"}
        </button>
        <button type="button" className="btn btn-primary" disabled={!!busy} onClick={() => void answer("approve")}>
          {busy === "approve" ? "Approving…" : "Approve and run"}
        </button>
        <span className="setup-approval-hash" title={"SHA-256 " + req.hash}>
          {req.hash.slice(0, 12)}
        </span>
      </div>
    </div>
  );
}
