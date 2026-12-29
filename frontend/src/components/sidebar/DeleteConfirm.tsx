/** The one Delete question (the row menu, the corner card's Delete…, the
 * bulk bar): what goes, and, when a branch holds commits that are nowhere
 * else, that it stays unless you tick "Also delete its branch (2 commits
 * are nowhere else)" (judge 10 daily 5; SPEC's command table). The server
 * keeps such a branch without the tick too (backend core/branch_keep). */

import { useEffect, useState, type ReactNode, type RefObject } from "react";
import { createRoot } from "react-dom/client";
import { Confirm } from "../ui/Confirm";
import { boxLabel, fetchDeleteCheck, type BranchRisk, type DeleteCheck } from "../../lib/deleteCheck";
import { deleteConfirmText, deleteManyConfirmText, setAskDelete } from "../../lib/sessionActions";

type Row = { title?: string; branch?: string; in_place?: boolean };

export interface DeleteConfirmProps {
  titles: readonly string[];
  rows: readonly Row[];
  title: ReactNode;
  verb: string;
  /** More under the words (the bulk bar's list of what else is lost). */
  extra?: ReactNode;
  initialFocus?: RefObject<HTMLElement | null>;
  onCancel(): void;
  /** `deleteBranch`: the box was ticked (only offered when a branch holds
   * commits that are nowhere else). `risks`: those branches. */
  onConfirm(deleteBranch: boolean, risks: BranchRisk[]): void;
}

export function DeleteConfirm({ titles, rows, title, verb, extra, initialFocus, onCancel, onConfirm }: DeleteConfirmProps) {
  const [check, setCheck] = useState<DeleteCheck | null | "checking">("checking");
  const [drop, setDrop] = useState(false);
  const key = titles.join("\n");
  useEffect(() => {
    let on = true;
    setCheck("checking");
    void fetchDeleteCheck(key.split("\n")).then((c) => on && setCheck(c));
    return () => {
      on = false;
    };
  }, [key]);
  const known = check !== "checking" && check !== null;
  const risks = known ? check.sessions : [];
  const many = titles.length > 1;
  const body = many ? deleteManyConfirmText(rows, known ? risks : "checking") : deleteConfirmText(rows[0], known ? risks[0] || null : "checking");
  return (
    <Confirm
      title={title}
      body={
        <>
          {body}
          {extra}
        </>
      }
      verb={verb}
      destructive
      initialFocus={initialFocus}
      onCancel={onCancel}
      onConfirm={() => onConfirm(drop && risks.length > 0, risks)}
    >
      {risks.length > 0 && (
        <label className="check mf-delete-branch">
          <input type="checkbox" checked={drop} onChange={(e) => setDrop(e.target.checked)} />
          <span>{boxLabel(risks, many)}</span>
        </label>
      )}
    </Confirm>
  );
}

/** Focus on "Keep it", never on the dialog (where Enter runs the verb). */
const KEEP_FOCUS = {
  get current() {
    if (typeof document === "undefined") return null;
    const all = document.querySelectorAll<HTMLElement>(".ui-confirm .ui-dlg-cancel");
    return all[all.length - 1] ?? null;
  },
} as RefObject<HTMLElement | null>;

/** Ask the Delete question in a root of its own (it stays up after the menu
 * that opened it has closed), for callers outside React. */
export function askDelete(titles: readonly string[], rows: readonly Row[], heading: string, verb: string, onYes: (deleteBranch: boolean, risks: BranchRisk[]) => void) {
  if (typeof document === "undefined") return;
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const done = () => {
    root.unmount();
    host.remove();
  };
  root.render(
    <DeleteConfirm
      titles={titles}
      rows={rows}
      title={heading}
      verb={verb}
      initialFocus={KEEP_FOCUS}
      onCancel={done}
      onConfirm={(drop, risks) => {
        done();
        onYes(drop, risks);
      }}
    />
  );
}

// The sidebar's Delete, the corner card's and the palette's ask this one
// question through lib/sessionActions.deleteSession.
setAskDelete(askDelete);
