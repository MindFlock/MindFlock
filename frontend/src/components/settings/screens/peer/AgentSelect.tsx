/** Which agent runs my half of a shared folder: the installed agents that can
 * run in the sandbox here, the default first (the server orders them so). */

import { Picker } from "../../../ui/Picker";
import { agentPickerItem } from "../../../ui/AgentLogo";

export function AgentSelect(props: { agents: string[]; value: string; onChange(v: string): void; className?: string }) {
  const { agents, value, onChange, className } = props;
  return (
    <Picker
      className={className}
      label="Agent"
      value={value || agents[0] || ""}
      onChange={onChange}
      disabled={!agents.length}
      placeholder="no agent can run here"
      searchPlaceholder="Find an agent…"
      items={agents.map((a) => agentPickerItem(a))}
    />
  );
}
