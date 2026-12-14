/** The long-command actions (backend core/long_commands.py): Stop it
 * (SIGTERM to the command and its children, SIGKILL after 5 s, the agent
 * told why) and Leave it (stop saying so). */

import { instApi } from "../api/client";
import { queryClient, refreshInstances } from "../state/queries";
import { displayName } from "../state/store";
import { errMsg } from "./format";
import { toast } from "./toast";

function refresh(): void {
  void refreshInstances();
  void queryClient.invalidateQueries({ queryKey: ["system-memory"] });
}

/** `POST /api/instances/{title}/long-commands/{pid}/stop`. */
export async function stopLongCommand(title: string, pid: number): Promise<boolean> {
  try {
    await instApi<{ stopped: boolean }>(title, "/long-commands/" + pid + "/stop", { method: "POST", json: { tell_agent: true } });
  } catch (e) {
    toast("Couldn't stop the command in " + displayName(title) + " — " + errMsg(e));
    return false;
  }
  toast("Stopped the long command in " + displayName(title) + "; the agent was told why");
  refresh();
  return true;
}

/** `POST /api/instances/{title}/long-commands/{pid}/leave`. */
export async function leaveLongCommand(title: string, pid: number): Promise<boolean> {
  try {
    await instApi<{ left: boolean }>(title, "/long-commands/" + pid + "/leave", { method: "POST" });
  } catch (e) {
    toast("Couldn't change that — " + errMsg(e));
    return false;
  }
  refresh();
  return true;
}
