/** Settings › Experimental › Code tree (SPEC §9.7, OD-82).
 *
 * The Map's picture of the project's folders, as a pane tab. Off by default:
 * its two useful facts (who else changed a file, how many files import it)
 * are on the Diff tab (grid/DiffFacts.tsx) whether this is on or not. On, the
 * tile head gets its Map tab back (and the tab arrives by itself again when a
 * plan, a rule hit or merge trouble calls for it); the tree is built only
 * when the tab is opened, never at session start.
 *
 * The rules are NOT behind this switch: Keep out, Only here, fences, the push
 * gate and Plan first are enforced by the server either way, and every link
 * that lands on them (a refused push, a plan to approve, ⋯ › Code map,
 * Ctrl+K M) still opens the Map panel while you are on it.
 *
 * Per browser, in localStorage (`mf_code_tree`), like the record of when this
 * browser last looked at a Map (lib/codemapSeen, `mf_codemap_seen`), which is
 * what decides the first value: someone who opened a Map here in the last 30
 * days finds it on, marked "On: you used it before"; everyone else finds it
 * off. That first value is written down on the first read, so it never flips
 * later by itself as the 30 days run out. */

import { useSyncExternalStore } from "react";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";

import { codeTreeState, setCodeTree, subscribeCodeTree } from "../../../lib/codeTreeSwitch";
export {
  USED_WITHIN_S,
  codeTreeOn,
  codeTreeState,
  resetCodeTreeForTests,
  setCodeTree,
  subscribeCodeTree,
  usedRecently,
  type CodeTreeState,
} from "../../../lib/codeTreeSwitch";

const read = () => codeTreeState();

/** The switch, live: every pane and this card follow a flip at once (and
 * another tab of this browser, through the storage event). */
export function useCodeTree(): { on: boolean; used: boolean } {
  const s = useSyncExternalStore(subscribeCodeTree, read, read);
  return { on: s !== "off", used: s === "used" };
}

/** The row's help line (at most 80 characters, SPEC §9.1). */
export const CODE_TREE_HELP = "A tab with the project's folders and the files your sessions changed";

/** The Code tree row, in Experimental's "Sessions and routes" card
 * (screens/Experimental.tsx). */
export function CodeTreeRow() {
  const { on, used } = useCodeTree();
  return (
    <Row
      id="experimental-code-tree"
      label="Code tree"
      help={CODE_TREE_HELP}
      chips={["This browser", ...(on && used ? ["On: you used it before"] : [])]}
    >
      <Switch checked={on} onChange={setCodeTree} />
    </Row>
  );
}
