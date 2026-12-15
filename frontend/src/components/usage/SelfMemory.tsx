/** The Mem gauge popover's "MindFlock itself" section: every process
 * MindFlock started — its server, the shared MCP servers, the ticket
 * pipeline, tmux… — biggest first, each with its size, why it is flagged
 * (over its budget, growing with nothing running, holding memory idle) and a
 * Restart where one is safe (lib/selfMemory), then why the watch only
 * measures (an unreadable settings or record file, a tick that failed) and
 * any restart that keeps failing. Polls `GET /api/self/memory`
 * while the popover is open; a server without the route shows nothing. */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { btnClass } from "../ui/Button";
import { restartSelf, selfNotes, selfRows, selfTotalLine, type SelfMemory } from "../../lib/selfMemory";

export function SelfMemorySection({ open }: { open: boolean }) {
  const q = useQuery({
    queryKey: ["self-memory"],
    queryFn: () => api<SelfMemory>("/api/self/memory"),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
    enabled: open,
  });
  const [busy, setBusy] = useState("");
  const rows = selfRows(q.isError ? null : q.data);
  if (!rows.length) return null;
  const line = selfTotalLine(q.data);
  const notes = selfNotes(q.data);
  return (
    <>
      <div className="usage-pop-head mem-pop-sec">MindFlock itself</div>
      <ul className="mem-pop-list mem-self-list">
        {rows.map((r) => (
          <li key={r.key} className={r.tone ? "mem-self-" + r.tone : undefined}>
            <div className="mem-pop-row" title={r.sub}>
              <span className="mem-pop-name">
                <span className="mem-pop-label">{r.label}</span>
                <span className="mem-pop-sub">{r.sub}</span>
              </span>
              <span className="mem-pop-bar" aria-hidden="true">
                <span style={{ width: Math.max(2, Math.round(r.frac * 100)) + "%" }} />
              </span>
              <span className="mem-pop-num">{r.value}</span>
            </div>
            {r.restart && (
              <button
                type="button"
                className={btnClass("secondary", "sm") + " mem-self-restart"}
                title={r.restart.tip}
                disabled={busy === r.id}
                onClick={async (ev) => {
                  ev.stopPropagation();
                  setBusy(r.id);
                  await restartSelf(r);
                  setBusy("");
                  void q.refetch();
                }}
              >
                {r.restart.label}
              </button>
            )}
          </li>
        ))}
      </ul>
      {line && <div className="mem-self-total">{line}</div>}
      {notes.map((n) => (
        <div key={n} className="mem-self-note">
          {n}
        </div>
      ))}
    </>
  );
}
