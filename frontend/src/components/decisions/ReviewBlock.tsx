/** The review on a check card (SPEC §6.1.1, T-177): what changed, the
 * checks, the overlap. Read from the server's card (`review`, backend
 * decisions `_review_card`), the same one the phone and the CLI read.
 *
 *   What changed   each file with +/−; a file (or D on the card) opens its
 *                  diff here, in the card, at most 190px high: the view
 *                  never changes
 *   Checks         "all 2 passed" · "1 of 2 failed" · "1 still running"; a
 *                  failed or running check is always listed, never folded
 *   Overlap        "billing-export changed src/api/users.ts too" ·
 *                  Decide the order (the overlap card, on top) */

import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import { parseUnifiedDiff, splitDiffByFile } from "../../lib/diff";
import { openNeedsYouAt } from "../../lib/desktopNotify";
import { ONE_LIST_KEY, type OneList, type ServerCheck, type ServerReview } from "../../lib/oneList";
import { queryClient } from "../../state/queries";
import { windowName } from "../../lib/windowName";
import { firstChanged, changedLines, openInEditor } from "../../lib/fileView";
import { toast } from "../../lib/toast";
import { useUi } from "../../state/store";

/** How many files are listed before "and N more". */
export const FILES_SHOWN = 6;
/** The most diff lines drawn for one file in the card. */
export const DIFF_LINES_MAX = 300;

/** The checks' head, as the server said it, else counted here. Pure. */
export function checksHead(review: Pick<ServerReview, "checks" | "checks_head">): string {
  if (review.checks_head) return review.checks_head;
  // As the server counts (backend decisions `checks_head`): a claim nobody
  // checked is not a check that ran; a running one is always said.
  const cs = review.checks || [];
  const ran = cs.filter((c) => c.passed === true || c.passed === false);
  const failed = ran.filter((c) => c.passed === false).length;
  const running = cs.filter((c) => c.running).length;
  const parts: string[] = [];
  if (failed) parts.push(failed + " of " + ran.length + " failed");
  else if (ran.length) parts.push(ran.length === 1 ? "passed" : "all " + ran.length + " passed");
  if (running) parts.push(running + " still running");
  return parts.join(" · ");
}

/** The stack's key of the "two sessions change one file" card that holds
 * `title` (`card:<id>`, components/decisions/kinds/extra `overlapCards`), or
 * "" when there is none. Pure. */
export function overlapCardKey(list: Pick<OneList, "cards"> | null | undefined, title: string): string {
  for (const c of list?.cards || []) {
    const ov = (c as { overlap?: { sessions?: string[] } }).overlap;
    if (c.kind === "overlap" && c.id && (ov?.sessions || []).includes(title)) return "card:" + c.id;
  }
  return "";
}

/** One file's part of the session's diff, as lines. Pure. */
export function fileDiff(content: string, path: string) {
  const seg = splitDiffByFile(content).find((s) => s.file === path);
  return seg ? parseUnifiedDiff(seg.lines.join("\n")).slice(0, DIFF_LINES_MAX) : [];
}

/** One file's part of the whole diff text, as text. Pure. */
function oneFile(content: string, path: string): string {
  const seg = splitDiffByFile(content).find((s) => s.file === path);
  return seg ? seg.lines.join("\n") : "";
}

/** Under a file's diff in the card: the whole file in the file view, or the
 * person's own editor, both at the file's first change. */
function FileLinks({ title, path, line }: { title: string; path: string; line: number }) {
  return (
    <p className="dcr-file-links">
      <button type="button" className="linklike dcr-open-file" onClick={() => useUi.getState().openFile(title, path, line)}>
        Open the file
      </button>
      <span className="dc-muted"> · </span>
      <button
        type="button"
        className="linklike dcr-open-editor"
        onClick={() => openInEditor(title, path, line).catch((err) => toast((err as Error).message, { error: true }))}
      >
        Open in my editor
      </button>
    </p>
  );
}

function CheckLine({ c }: { c: ServerCheck }) {
  const state = c.passed === true ? "pass" : c.passed === false ? "fail" : c.running ? "running" : "unchecked";
  return (
    <li className="dcr-check" data-result={state}>
      <Icon
        name={state === "pass" ? "check" : state === "fail" ? "st-failed" : state === "running" ? "st-working" : "dot"}
        size={14}
        label={state === "pass" ? "Passed" : state === "fail" ? "This check failed" : state === "running" ? "Still running" : "Not checked"}
      />
      <span className="dcr-check-name">{c.name}</span>
      {c.detail && <span className="dcr-check-detail">{c.detail}</span>}
    </li>
  );
}

export interface ReviewBlockProps {
  review: ServerReview;
  /** The session whose diff is read (GET /api/instances/<title>/diff). */
  title: string;
  /** The file whose diff is open in the card ("" = none). The parent keeps
   * it so D on the card opens the first one. */
  open: string;
  onOpen(path: string): void;
  /** The overlap card's key in the stack (`card:<id>`); left out, it is
   * found in the list the server sent. */
  overlapKey?: string;
}

/** The review block (see the header). */
export function ReviewBlock({ review, title, open, onOpen, overlapKey }: ReviewBlockProps) {
  const orderKey = overlapKey ?? overlapCardKey(queryClient.getQueryData<OneList>(ONE_LIST_KEY), title);
  const files = review.files || [];
  const [diff, setDiff] = useState<{ text: string; error: string } | null>(null);
  useEffect(() => setDiff(null), [title]);
  useEffect(() => {
    if (!open || diff || !title) return;
    let live = true;
    api<{ content?: string; error?: string | null }>("/api/instances/" + encodeURIComponent(title) + "/diff").then(
      (r) => live && setDiff({ text: String(r?.content || ""), error: String(r?.error || "") }),
      (e) => live && setDiff({ text: "", error: String((e as Error)?.message || e) })
    );
    return () => {
      live = false;
    };
  }, [open, diff, title]);
  const lines = open && diff && !diff.error ? fileDiff(diff.text, open) : [];
  const checks = review.checks || [];
  const ov = review.overlap;
  const others = (ov?.sessions || []).filter((t) => t !== title);
  return (
    <section className="dcr" aria-label="The review">
      {files.length > 0 && (
        <div className="dcr-part">
          <div className="dcr-head">
            <span className="dc-label">What changed</span>
            {review.diff && (
              <span className="dcr-head-n">
                {review.diff.files} {review.diff.files === 1 ? "file" : "files"} <span className="dc-add">+{review.diff.added}</span>{" "}
                <span className="dc-del">−{review.diff.removed}</span>
              </span>
            )}
          </div>
          <ul className="dcr-files">
            {files.slice(0, FILES_SHOWN).map((f, i) => (
              <li key={f.path}>
                <button
                  type="button"
                  className={"dcr-file" + (open === f.path ? " is-open" : "")}
                  aria-expanded={open === f.path}
                  title={(open === f.path ? "Close the diff of " : "Show the diff of ") + f.path + (i === 0 ? " (D)" : "")}
                  onClick={() => onOpen(open === f.path ? "" : f.path)}
                >
                  <code className="dcr-path">{f.path}</code>
                  <span className="dc-add">+{f.added}</span>
                  <span className="dc-del">−{f.removed}</span>
                  {i === 0 && <kbd className="dcr-key">D</kbd>}
                </button>
                {open === f.path && (
                  <div className="dcr-diff" aria-label={"The diff of " + f.path}>
                    {!diff ? (
                      <p className="dc-muted">Reading the diff…</p>
                    ) : diff.error ? (
                      <p className="dc-muted">Couldn't read the diff: {diff.error}</p>
                    ) : lines.length ? (
                      <pre className="dc-diff dcr-diff-pre">
                        {lines.map((l, j) => (
                          <div key={j} className={"dc-dl dc-dl-" + l.kind}>
                            {l.text || " "}
                          </div>
                        ))}
                      </pre>
                    ) : (
                      <p className="dc-muted">No changes in this file now.</p>
                    )}
                    <FileLinks title={title} path={f.path} line={diff && !diff.error ? firstChanged(changedLines(oneFile(diff.text, f.path))) : 1} />
                  </div>
                )}
              </li>
            ))}
            {files.length > FILES_SHOWN && <li className="dc-muted dcr-more">and {files.length - FILES_SHOWN} more</li>}
          </ul>
        </div>
      )}
      {checks.length > 0 && (
        <div className="dcr-part">
          <div className="dcr-head">
            <span className="dc-label">Checks</span>
            <span className="dcr-head-n" data-failed={checks.some((c) => c.passed === false) ? "true" : undefined}>
              {checksHead(review)}
            </span>
          </div>
          <ul className="dcr-checks">
            {checks.map((c, i) => (
              <CheckLine key={i} c={c} />
            ))}
          </ul>
        </div>
      )}
      {ov && others.length > 0 && (
        <p className="dcr-overlap">
          <Icon name="merge" size={14} />
          <span>
            {others.map((t) => windowName(t)).join(", ")} changed <code>{ov.path}</code> too.
          </span>
          {orderKey && (
            <button type="button" className="linklike dcr-order" onClick={() => openNeedsYouAt(orderKey)}>
              Decide the order
            </button>
          )}
        </p>
      )}
    </section>
  );
}
