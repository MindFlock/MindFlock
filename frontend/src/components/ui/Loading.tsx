/** ui/Loading — the one loading mark (SPEC §3.1, OD-48): one bird circling,
 * in flight, at 24 px, over an optional muted line. It replaces the
 * "Restoring sessions…" spinner. Never inside a row, a tab or a bar (§3.2):
 * there a state icon says it.
 *
 *   <Loading line="Restoring sessions…" />
 *   <Loading label="Loading the routes" />   // no line: the label is spoken */

import type { ReactNode } from "react";
import { Icon } from "../../icons";
import "./loading.css";

export type LoadingProps = {
  /** The muted line under the bird. */
  line?: ReactNode;
  /** What a screen reader says; defaults to the line when it is text, else
   * "Loading". */
  label?: string;
  className?: string;
};

export function Loading({ line, label, className }: LoadingProps) {
  const spoken = label ?? (typeof line === "string" ? line.replace(/…$/, "") : "Loading");
  return (
    <div className={"ui-loading" + (className ? " " + className : "")} role="status" aria-label={spoken}>
      <span className="ui-loading-sky" aria-hidden="true">
        <span className="ui-loading-bird">
          <Icon name="bird" size={24} />
        </span>
      </span>
      {line ? (
        <p className="ui-loading-line" aria-hidden="true">
          {line}
        </p>
      ) : null}
    </div>
  );
}
