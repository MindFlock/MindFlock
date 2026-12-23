/** Commit dialog — ports the commit-dialog part of 260-commit-overlays.js and
 * commitSession/submitCommit from 100-session-actions.js (markup from
 * partials/230-dialog-commit.html). Multiline message; Ctrl/Cmd+Enter commits;
 * remembers the last message per session title in-memory; switches the user to
 * watching the terminal before submitting. */

import { useEffect, useRef, useState } from "react";
import { instApi } from "../../api/client";
import { freshStage } from "../../lib/stageWatch";
import { useUi } from "../../state/store";
import { errMsg } from "../../lib/format";
import { commitLaneHint, commitNow, commitSession, redZoneBreaches, selectSession, type RedZoneBreachHit } from "../../lib/sessionActions";
import { errorPop } from "../../lib/errorPop";
import { breachFocus } from "../../lib/mapEntry";
import { pickFastTrack, type Lane } from "../../lib/laneActions";
import { FastTrackChoice } from "./FastTrackChoice";
import { Modal } from "../Modal";
import { onSessionRenamed, renameMapKey } from "../../lib/renameSession";

/** What "Then fast-track to" offers once this commit has landed: Commit itself
 * is what the press does, so the first choice is Off — commit and stop. */
const AFTER_COMMIT: readonly Lane[] = ["leave", "push", "pr", "merge"];

/** Last commit message per session (pre-fills the prompt on retry).
 * In-memory only, like the vanilla Map. */
const lastCommitMsg = new Map<string, string>();
onSessionRenamed((from, to) => renameMapKey(lastCommitMsg, from, to));

export function CommitDialog() {
  const open = useUi((s) => s.openDialog === "commit");
  const target = useUi((s) => s.dialogTarget);
  const closeDialog = useUi((s) => s.closeDialog);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  // The ✨ button's in-flight latch. A generation is one CLI turn (~10s), long
  // enough that without a visible busy state the button reads as broken.
  const [writing, setWriting] = useState(false);
  // How far to fast-track the session after this commit: the same choice as
  // the ⏩ picker, in context. Off keeps the historical behaviour (commit and
  // stop). Deliberately NOT persisted and never seeded from anything shared:
  // the pick applies to THIS commit (a shared sticky value once re-targeted
  // every ⏩ on the machine with no way to see or undo it).
  const [lane, setLane] = useState<Lane>("leave");
  const [askFirst, setAskFirst] = useState(false);
  const msgRef = useRef<HTMLTextAreaElement | null>(null);

  // On open: clear the error, pre-fill from the per-title memory, focus.
  useEffect(() => {
    if (!open) return;
    setError("");
    setMsg((target && lastCommitMsg.get(target)) || "");
    // "Commit and push" (the uncommitted-files question before a push)
    // opens it on that rung, once; otherwise it starts at Commit.
    const hint = target ? commitLaneHint.get(target) : undefined;
    if (target) commitLaneHint.delete(target);
    setLane(hint || "leave");
    setAskFirst(false);
    setWriting(false);
    msgRef.current?.focus();
  }, [open, target]);

  // The Map above is per page load, so a reload — or the server restart that
  // prompts one — loses a message the hooks rejected. The worktree still holds
  // it (it is the file `git commit -F` read), so ask for it and adopt it when we
  // have nothing better. Late and unconditional-on-empty rather than awaited
  // before the first paint: the textarea stays focused and typeable throughout,
  // and anything already typed wins.
  useEffect(() => {
    if (!open || !target) return;
    if (lastCommitMsg.get(target)) return;
    let cancelled = false;
    void (async () => {
      try {
        const r = await instApi<{ message?: string }>(target, "/commit-message");
        const saved = (r?.message || "").trim();
        if (cancelled || !saved) return;
        // Only fill a still-empty box: the fetch may land after typing began.
        setMsg((cur) => (cur.trim() ? cur : saved));
      } catch {
        // Nothing pending, or the session has no worktree — an empty box is the
        // right answer either way, and this must never block committing.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [open, target]);

  if (!open) return null;

  /** Put the dialog away without committing: what is in the box is kept for
   * this session, so Escape, Cancel or a stray backdrop click never cost a
   * written message. */
  function dismiss() {
    if (target) rememberCommitMessage(target, msg);
    closeDialog();
  }

  // The button says what the press will actually do, so the chosen rung is never
  // a hidden setting.
  const submitLabel =
    {
      leave: "Commit",
      commit: "Commit",
      push: "Commit & push",
      pr: "Commit & open PR",
      merge: "Commit & merge",
    }[lane] || "Commit";

  /** ✨ — have the session's coding CLI read the diff and write the message.
   *
   * Whatever is in the box travels along as a hint and is then replaced by the
   * answer: the press means "write it", and a suggestion that appended itself to
   * a half-finished sentence would be worse than either alone. The old text is
   * still one Ctrl+Z away in the textarea's own undo stack.
   *
   * A failure leaves the box untouched and says why. The reason matters — "aider
   * has no headless mode", "claude is not installed", "nothing to describe" all
   * need different things from the user, and a bare "failed" would send them
   * looking in the wrong place.
   */
  async function writeMessage() {
    const title = target;
    if (!title || writing) return;
    setWriting(true);
    setError("");
    try {
      const r = await instApi<{ message?: string }>(title, "/commit-message/suggest", {
        json: { hint: msg.trim().slice(0, 500) },
      });
      const written = (r?.message || "").trim();
      if (!written) throw new Error("no message came back");
      setMsg(written);
      lastCommitMsg.set(title, written);
      const el = msgRef.current;
      if (el) {
        el.focus();
        el.setSelectionRange(written.length, written.length);
      }
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setWriting(false);
    }
  }

  async function submitCommit() {
    // ✨ is still writing: committing now would take the half-typed hint and
    // drop the message being written (Ctrl+Enter reaches here too).
    if (writing) return;
    const title = target;
    const m = msg.trim();
    if (!m) {
      setError("Commit message required");
      return;
    }
    if (!title) return;
    lastCommitMsg.set(title, m);
    const chosen = { lane, askFirst };
    closeDialog();
    // Watch the pre-commit hooks run (vanilla switchToTerminal: focus the
    // pane and show its shell tab).
    useUi.getState().setLastTab(title, "shell");
    selectSession(title);
    // COMMIT NOW, then arm the rest. The earlier version only armed for a deeper
    // rung and never POSTed /commit — but arming is arm-and-wait, so pressing
    // "Commit & push" did nothing for 30s and then committed whatever the agent
    // had written in the meantime, under the message typed before all of it. You
    // pressed Commit; the commit has to happen.
    const commit = async (proceed: boolean) => {
      await commitNow(title, m, proceed);
      // Then fast-track the rest — the ⏩ button flips at once and says so.
      if (chosen.lane !== "leave")
        await pickFastTrack(
          title,
          useUi.getState().aliases[title] || title,
          chosen.lane,
          chosen.askFirst,
          { message: m }
        );
    };
    try {
      await commit(false);
    } catch (err) {
      const rz = redZoneBreaches(err);
      if (rz) {
        // Your own window: zones WARN at the commit, they never block.
        warnZones(title, rz, () =>
          void commit(true).then(
            () => void freshStage(title),
            (e) => commitFailed(title, e)
          )
        );
      } else {
        commitFailed(title, err);
      }
    }
    // One fresh read so the pill flips to "pre-commit" the moment the hooks start
    // (the old 1s invalidate provably observed nothing — GET /api/instances serves
    // the tick snapshot for up to 10s — and it reset the 4s poll timer on the way
    // out, pushing the first useful poll ~1s later). The server's commit watcher
    // republishes again when the hooks finish, so "Push" needs no further poll.
    void freshStage(title);
  }

  return (
    // Backdrop press and Escape dismiss (the Modal shell): reaching for Cancel
    // to put away a dialog you're already looking away from is a wasted trip.
    <Modal id="commit-dialog" onClose={dismiss}>
      <form
        id="commit-form"
        onSubmit={(e) => {
          e.preventDefault();
          void submitCommit();
        }}
      >
        <h2>Commit</h2>
        {/* The label is deliberately NOT wrapping the textarea any more: the ✨
            button belongs on the field's own header row, and a <button> inside a
            <label> is invalid HTML (interactive content) — so the two are
            associated with htmlFor instead. */}
        <div id="commit-msg-field">
          <div className="cm-head">
            <label htmlFor="commit-msg">
              Message{" "}
              <span className="muted">
                (multiline — first line is the summary; Ctrl+Enter to commit)
              </span>
            </label>
            <button
              className="btn btn-secondary btn-sm"
              type="button"
              id="commit-write"
              onClick={() => void writeMessage()}
              disabled={writing}
              aria-busy={writing || undefined}
              title={
                "Read the diff and write the commit message, using this session's" +
                " coding CLI. Replaces what's in the box."
              }
            >
              {writing ? (
                <>
                  {/* The label alone read as a dead button on a slow CLI start
                      (the generator's budget is 120s) — the ring is what says
                      it is still running. */}
                  <span className="btn-spin" aria-hidden="true" /> Writing…
                </>
              ) : (
                "✨ Write it"
              )}
            </button>
          </div>
          <textarea
            id="commit-msg"
            ref={msgRef}
            rows={8}
            autoComplete="off"
            spellCheck={false}
            placeholder={"Short summary line\n\nOptional longer description…"}
            value={msg}
            onChange={(e) => setMsg(e.target.value)}
            // Ctrl/Cmd+Enter commits without reaching for the mouse (Enter
            // alone inserts a newline, since the message is multiline).
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                void submitCommit();
              }
            }}
          />
        </div>
        <div id="commit-ft-row">
          <span className="cm-ft-label">Then goes as far as</span>
          <div className="cm-ft-ctl">
            <FastTrackChoice
              id="commit-ft"
              label="Then goes as far as"
              value={lane}
              onChange={setLane}
              askFirst={askFirst}
              onAskFirst={setAskFirst}
              lanes={AFTER_COMMIT}
              laneTitle={{ leave: "Just this commit — MindFlock goes no further" }}
            />
          </div>
        </div>
        <div className="modal-actions">
          <button className="btn btn-secondary" type="button" id="commit-cancel" onClick={dismiss}>
            Cancel
          </button>
          <button
            className="btn btn-primary"
            type="submit"
            disabled={writing}
            title={writing ? "Wait for the message being written" : undefined}
          >
            {submitLabel}
          </button>
        </div>
        <p id="commit-error" className="error">
          {error}
        </p>
      </form>
    </Modal>
  );
}

/** Keep the box's text for this session (the next open pre-fills it). An
 * emptied box forgets, so the worktree's pending message can fill it again. */
export function rememberCommitMessage(title: string, text: string): void {
  if (text.trim()) lastCommitMsg.set(title, text);
  else lastCommitMsg.delete(title);
}

/** The text the Commit dialog will pre-fill for this session. */
export function rememberedCommitMessage(title: string): string {
  return lastCommitMsg.get(title) || "";
}

/** A failed commit: a card that stays (like Push, Open PR, Merge and Move),
 * never a toast that is gone before the hook output is read. The message was
 * kept on submit, so "Edit message" reopens Commit with it in the box. */
export function commitFailed(title: string, err: unknown): void {
  errorPop("Commit failed", errMsg(err), [
    {
      label: "Edit message",
      primary: true,
      title: "Open Commit again with your message",
      run: () => commitSession(title),
    },
  ]);
}

/** The commit warning a person's own window gets when the commit would take
 * files inside a red zone (or outside a green one) — the push gate's breach
 * card, worded as a warning, with "Commit anyway". Inline DOM card, never
 * a native dialog (the desktop app has none). */
export function warnZones(title: string, breaches: RedZoneBreachHit[], proceed: () => void): void {
  const n = breaches.length;
  const green = breaches.every((b) => b.kind === "green");
  const shown = breaches
    .slice(0, 5)
    .map((b) => b.path + (b.pattern && b.pattern !== b.path && !green ? " (" + b.pattern + ")" : ""))
    .join(" · ");
  errorPop(
    green ? "Commit — changes outside the green zone" : "Commit — red zone changed",
    `${n} file${n === 1 ? "" : "s"} ${green ? "outside the scope" : "in a keep-out zone"}: ${shown}` +
      (n > 5 ? ` · and ${n - 5} more` : "") +
      ". The zone is your team's rule for this repo; agents are stopped there. Commit anyway, or leave these out first.",
    [
      {
        label: "Open map",
        run: () => useUi.getState().openMap(title, breachFocus(breaches)),
      },
      { label: "Commit anyway", primary: true, title: "Commit these changes despite the zone", run: proceed },
    ]
  );
}
