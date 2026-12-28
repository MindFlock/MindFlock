/** Carries out the answers of the T-165 cards (./extra `ExtraOp`), each
 * through the endpoint the 0.24 button used. Kept apart from ./extra so
 * lib/decisions stays pure (it imports ./extra). */

import type { DecisionCard } from "../../../lib/decisions";
import { api, instApi } from "../../../api/client";
import { sendAnswer } from "../../../lib/ask";
import { rebaseRemoteAndPush } from "../../../lib/sessionActions";
import { fixChecks } from "../../../lib/prChecks";
import { budgetSelf } from "../../../lib/selfMemory";
import { postCheck } from "../../todo/review/data";
import { raiseBudget, runAction, runPath } from "../../../lib/runsApi";
import { allowanceMb, type ExtraOp } from "./extra";
import { refreshAnswers } from "../../../lib/oneList";
import { askSignIn } from "../../setup/AgentBlocked";
import { copyText } from "../../../lib/clipboard";

/** Carry one out (lib/decisionsRun `runDecision`). `text`: the note's words. */
export async function runExtraOp(card: Pick<DecisionCard, "title">, op: ExtraOp, text: string): Promise<boolean> {
  const title = card.title;
  switch (op.act) {
    case "setup_approve":
      await api("/api/setup-trust/approve", { json: { id: op.id, hash: op.hash } });
      return true;
    case "setup_decline":
      await api("/api/setup-trust/decline", { json: { id: op.id } });
      if (text && title) await sendAnswer(title, text).catch(() => undefined);
      return true;
    case "raise":
      await instApi(title, "/budget/raise", { json: { limit: op.limit, hours: op.hours } });
      return true;
    case "allow_file":
      await instApi(title, "/red-zones/allow", { json: { path: op.path } });
      return true;
    case "rebase_push":
      // A rebase that stopped keeps the card: it is still a question.
      return await rebaseRemoteAndPush(title, "origin");
    case "fix_pr_checks":
      await fixChecks(title);
      return true;
    case "card": {
      // The server carries it out (and says no when the card is gone).
      await api("/api/decisions/" + encodeURIComponent(op.id) + "/" + encodeURIComponent(op.answer), { json: text ? { note: text } : {} });
      // Your answers takes the row the server just wrote down.
      refreshAnswers();
      return true;
    }
    case "raise_run":
      return op.usd > 0 ? await raiseBudget(op.id, op.usd, op.name) : await runAction("Resume", runPath(op.id, "/resume"), {}, (op.name || "The team run") + " resumed");
    case "agent_check":
      await postCheck(op.id);
      return true;
    case "sign_in":
      askSignIn(op.title, op.sessions, op.exited);
      return true;
    case "copy":
      return copyText(op.text);
    case "helper_budget": {
      const mb = allowanceMb(text);
      if (!mb) return false;
      return await budgetSelf(op.id, op.label, mb);
    }
  }
}

