/** Move to repo… (the session ⋯ menu; `dialogTarget` = the title): give a
 * session that started in the wrong place — a General one, a plain folder, a
 * guess that picked the wrong repo — a fresh worktree in another repo.
 *
 * The field is seeded with the repo MindFlock guesses for the session's task
 * (POST /api/repo-guess, lib/placeGuess), and the guess's other repos are
 * chips under it. Move asks the server (lib/sessionActions moveToRepoSession,
 * POST /move-to-repo); a 202 closes this and the row says "moving…" until
 * `session.moved` / `session.move_failed`. What happens to the chat is said
 * up front: an agent that can resume in another folder (Claude Code, Codex)
 * carries on in the same conversation, any other starts fresh on a summary of
 * it. No window.confirm/prompt (Electron has none). */

import { useEffect, useState } from "react";
import type { Instance } from "../../api/types";
import { api } from "../../api/client";
import { useUi } from "../../state/store";
import { useInstances } from "../../state/queries";
import { DialogHead, Modal } from "../Modal";
import { PathField } from "../PathField";
import { MOVE_MID_TURN, moveToRepoSession } from "../../lib/sessionActions";
import { windowName } from "../../lib/windowName";
import { placeChips, type PlaceGuess } from "../../lib/placeGuess";
import "./MoveSessionDialog.css";

/** Agents whose conversation survives the move (their provider's
 * `carries_conversation`); every other one starts fresh on a summary. */
const CARRIES = new Set(["claude", "codex"]);

/** What Move to repo… says will happen to the chat, for `provider`. */
export function moveRepoChatLine(provider: string): string {
  return CARRIES.has(provider)
    ? "The agent stops, gets a new branch in that repo, and carries on in the same conversation."
    : "The agent stops and starts again in a new branch of that repo, with a summary of the chat so far as its first prompt (this agent can’t resume a conversation in another folder).";
}

/** Why Move is greyed ("" = it can go). */
export function moveRepoBlockReason(repo: string): string {
  return repo.trim() ? "" : "Pick the repository to move it into";
}

export function MoveToRepoDialog() {
  const open = useUi((s) => s.openDialog === "move-repo");
  const target = useUi((s) => s.dialogTarget);
  const closeDialog = useUi((s) => s.closeDialog);
  const { data } = useInstances();
  if (!open || !target) return null;
  const inst = (data || []).find((i) => i.title === target);
  return <MoveRepoForm key={target} title={target} inst={inst} onClose={closeDialog} />;
}

function MoveRepoForm({ title, inst, onClose }: { title: string; inst: Instance | undefined; onClose(): void }) {
  const [repo, setRepo] = useState("");
  const [guess, setGuess] = useState<PlaceGuess | null>(null);
  const [force, setForce] = useState(false);
  const [midTurn, setMidTurn] = useState(false);
  const [busy, setBusy] = useState(false);
  const task = inst?.task || "";

  useEffect(() => {
    let live = true;
    const text = task || title.replace(/[-_]+/g, " ");
    api<PlaceGuess>("/api/repo-guess", { json: { prompt: text } })
      .then((g) => {
        if (!live) return;
        setGuess(g);
        // Seed the field with the guessed repo — never over what was typed.
        const first = placeChips(g).find((c) => c.kind === "repo");
        if (first) setRepo((cur) => cur || first.path);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [task, title]);

  const name = windowName(title);
  const why = moveRepoBlockReason(repo);
  const repos = placeChips(guess).filter((c) => c.kind === "repo");

  const submit = async () => {
    if (why || busy) return;
    setBusy(true);
    setMidTurn(false);
    const r = await moveToRepoSession(title, repo.trim(), force);
    setBusy(false);
    if (r.ok) onClose();
    else if (r.refusal === "working" && !force) setMidTurn(true);
  };

  return (
    <Modal id="move-repo-dialog" onClose={onClose}>
      <form
        id="move-form"
        className="move-repo-form"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <DialogHead title={"Move “" + name + "” to a repo"} onClose={onClose} closeId="move-repo-close" />
        <div className="move-now">
          <span className="move-now-label">Now in</span>
          <code className="move-now-path" title={inst?.path || ""}>
            {inst?.general ? "General (no repo)" : inst?.path || inst?.folder || "(folder unknown)"}
          </code>
        </div>
        <label>
          Repository
          <PathField
            id="move-repo-dest"
            value={repo}
            onChange={(v) => {
              setRepo(v);
              setMidTurn(false);
            }}
            pickerTitle="Pick the repository"
            placeholder="/path/to/repo"
            aria-invalid={midTurn}
          />
        </label>
        {repos.length > 0 && (
          <div className="move-repo-chips" id="move-repo-chips">
            {repos.map((c) => (
              <button
                key={c.path}
                type="button"
                className={"nt-chip" + (c.path === repo ? " active" : "")}
                title={c.path}
                onClick={() => setRepo(c.path)}
              >
                {c.label}
                {c.why && <span className="move-repo-why"> · {c.why}</span>}
              </button>
            ))}
          </div>
        )}
        <p className="move-says" id="move-repo-says">
          {moveRepoChatLine(inst?.provider || "")}
          {inst?.general ? " Files it saved stay in its General folder for a few days." : ""}
        </p>
        <label className="move-force">
          <input
            type="checkbox"
            id="move-repo-force"
            checked={force}
            onChange={(e) => {
              setForce(e.target.checked);
              setMidTurn(false);
            }}
          />
          Even if it is mid-turn
        </label>
        {midTurn && (
          <p className="move-midturn" role="alert">
            {MOVE_MID_TURN}
          </p>
        )}
        <div className="modal-actions">
          <button className="btn btn-secondary" type="button" id="move-repo-cancel" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" type="submit" id="move-repo-submit" disabled={!!why || busy} title={why || undefined}>
            {busy ? "Moving…" : "Move"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
