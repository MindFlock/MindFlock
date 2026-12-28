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
import { Dialog } from "../ui/Dialog";
import { PathField } from "../PathField";
import { MOVE_MID_TURN, moveToRepoSession } from "../../lib/sessionActions";
import { windowName } from "../../lib/windowName";
import { placeChips, type PlaceChip, type PlaceGuess } from "../../lib/placeGuess";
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

/** The repos Move to repo suggests: the guess's, never the one the session
 * is in already (Enter would move it nowhere; newcomer judge 5, finding 8),
 * at most three. `here` is the row's `repo`: its repo's name (a path works
 * too). */
export function moveRepoChips(guess: PlaceGuess | null | undefined, here: string): PlaceChip[] {
  const norm = (p: string) => p.replace(/[\\/]+$/, "");
  const last = (p: string) => norm(p).split(/[\\/]/).pop() || "";
  const at = norm(here || "");
  const isHere = (c: PlaceChip) => !!at && (norm(c.path) === at || last(c.path) === last(at) || c.label === last(at));
  return placeChips(guess, 4)
    .filter((c) => c.kind === "repo" && !isHere(c))
    .slice(0, 3);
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
  // Typed into the field: a stray click on the scrim keeps the dialog.
  const [typed, setTyped] = useState(false);
  const task = inst?.task || "";
  // The repo it is in now, by name (a General session has none).
  const here = inst?.general ? "" : inst?.repo || "";

  useEffect(() => {
    let live = true;
    const text = task || title.replace(/[-_]+/g, " ");
    api<PlaceGuess>("/api/repo-guess", { json: { prompt: text } })
      .then((g) => {
        if (!live) return;
        setGuess(g);
        // Seed the field with the guessed repo — never over what was typed,
        // never the repo it is in.
        const first = moveRepoChips(g, here)[0];
        if (first) setRepo((cur) => cur || first.path);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [task, title, here]);

  const name = windowName(title);
  const why = moveRepoBlockReason(repo);
  const repos = moveRepoChips(guess, here);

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
    <Dialog
      size="M"
      id="move-repo-dialog"
      panelId="move-form"
      className="move-repo-form"
      title={"Move “" + name + "” to a repo"}
      purpose={
        <span id="move-repo-says">
          {moveRepoChatLine(inst?.provider || "")}
          {inst?.general ? " Files it saved stay in its General folder for a few days." : ""}
        </span>
      }
      onCancel={onClose}
      cancelId="move-repo-cancel"
      dirty={force || typed}
      verb={{ id: "move-repo-submit", label: busy ? "Moving…" : "Move", onRun: () => void submit(), disabled: !!why, busy, title: why || undefined }}
    >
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
            setTyped(true);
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
      <label className="check move-force">
        <input
          type="checkbox"
          id="move-repo-force"
          checked={force}
          onChange={(e) => {
            setForce(e.target.checked);
            setMidTurn(false);
          }}
        />
        Even if it is in the middle of a task
      </label>
      {midTurn && (
        <p className="move-midturn" role="alert">
          {MOVE_MID_TURN}
        </p>
      )}
    </Dialog>
  );
}
