/** Carries out the answers of the T-165 cards (./extra `ExtraOp`), each
 * through the endpoint the 0.24 button used. Kept apart from ./extra so
 * lib/decisions stays pure (it imports ./extra). */

import type { DecisionCard } from "../../../lib/decisions";
import { api, instApi } from "../../../api/client";
import { rebaseRemoteAndPush } from "../../../lib/sessionActions";
import { fixChecks } from "../../../lib/prChecks";
import { budgetSelf } from "../../../lib/selfMemory";
import { postCheck } from "../../todo/review/data";
import { raiseBudget, runAction, runPath } from "../../../lib/runsApi";
import { allowanceMb, type ExtraOp } from "./extra";
import { refreshAnswers } from "../../../lib/oneList";
import { askSignIn } from "../../setup/AgentBlocked";
import { copyText } from "../../../lib/clipboard";
import { defaultAnswer, productionSaid, saveProduction } from "../../../lib/workOpen";

/** Carry one out (lib/decisionsRun `runDecision`). `text`: the note's words. */
export async function runExtraOp(card: Pick<DecisionCard, "title"> & Partial<Pick<DecisionCard, "served">>, op: ExtraOp, text: string, onDone?: (d: { line?: string }) => void): Promise<boolean> {
  const title = card.title;
  switch (op.act) {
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
      // The server carries it out (and says no when the card is gone). A
      // card about held-back code names the hash of the text it showed
      // (backend routes/decisions `shown_text`): a changed text is refused.
      const json: Record<string, string> = text ? { note: text } : {};
      if (op.hash) json.hash = op.hash;
      // What happens now, and for Don't run how to be asked again: the
      // effect the button said, as the server carried it out.
      await api("/api/decisions/" + encodeURIComponent(op.id) + "/" + encodeURIComponent(op.answer), { json }).then((out) => saidNow(op.hash, out, onDone));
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
    case "go":
      // Opens a page here; nothing is answered and the card stays.
      window.location.hash = op.hash;
      return true;
    case "production": {
      // "It runs here..." goes with the form's answer; the card's form asks
      // for it first (DecisionCard), so none here is a press from nowhere.
      if (op.kind === "runs" && !op.answer) throw new Error("Say where it runs first");
      const answer = op.answer || defaultAnswer(op.slug, op.kind);
      await saveProduction(answer);
      refreshAnswers();
      // What was saved, with the project's name: never the button's words
      // ("It runs here...") again (judge 10, newcomer 11).
      onDone?.({ line: productionSaid(card.served?.production?.project || op.slug, answer) });
      return true;
    }
    case "helper_budget": {
      const mb = allowanceMb(text);
      if (!mb) return false;
      return await budgetSelf(op.id, op.label, mb);
    }
  }
}

/** After an answer, what it did when the server says so ("Skipped Push;
 * the route finished": its `said`), else for a card about held-back code
 * what happens now (and for Don't run how to be asked again): the server's
 * effect line. */
export function saidNow(hash: string | undefined, out: unknown, onDone?: (d: { line?: string }) => void): void {
  const { said, effect } = (out || {}) as { said?: unknown; effect?: unknown };
  if (typeof said === "string" && said.trim()) onDone?.({ line: said.trim() });
  else if (hash && typeof effect === "string" && effect) onDone?.({ line: effect });
}
