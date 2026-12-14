/** A To-do group that folds: its name and count on one line, the rows under
 * it only when open. The rows stay mounted while folded (hidden), so the
 * embedded list keeps its state and its controls. */

import type { ReactNode } from "react";

export interface TodoFoldProps {
  id: string;
  label: string;
  count?: number;
  /** The count's look: the shared need-you fill, or a quiet number. */
  tone?: "need" | "quiet";
  open: boolean;
  onToggle(): void;
  children: ReactNode;
}

export function TodoFold({ id, label, count, tone = "quiet", open, onToggle, children }: TodoFoldProps) {
  return (
    <section className={"todo-fold" + (open ? " is-open" : "")} id={id}>
      <div className="todo-fold-line">
        <button
          type="button"
          className="todo-fold-head"
          aria-expanded={open}
          aria-controls={id + "-body"}
          onClick={onToggle}
        >
          <span className="todo-fold-chev" aria-hidden="true">
            {open ? "▾" : "▸"}
          </span>
          <span className="todo-fold-label">{label}</span>
          {count !== undefined && count > 0 && (
            <span className={"todo-count" + (tone === "need" ? " mf-count-need-you" : " is-quiet")}>{count}</span>
          )}
        </button>
      </div>
      <div className="todo-fold-body" id={id + "-body"} hidden={!open}>
        {children}
      </div>
    </section>
  );
}
