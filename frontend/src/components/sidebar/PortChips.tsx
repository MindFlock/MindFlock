/** The rail row's detected-port mark (lib/sessionPorts): ":5173" for a port
 * a process in the session's panes listens on, click to open it. Several
 * ports are ONE mark, not one chip each: the first port, and "+8" for the
 * rest, whose menu lists every port with Open and Copy address — nine port
 * chips used to fill a row's line (rail-row layout, 2026-12-15). While
 * mounted, the row tells the server it is on screen — the only sessions the
 * server scans. Nothing renders when nothing listens, on another device's
 * row, or on a system the server can't read (macOS, Windows). */

import { useEffect, useId, useRef, useState } from "react";
import type { Instance, ListeningPort } from "../../api/types";
import { copyText } from "../../lib/clipboard";
import { portHref, portTitle, rowPorts, watchSessionPorts } from "../../lib/sessionPorts";
import { toast } from "../../lib/toast";
import { RowMenu, type RowMenuOpen } from "./RowMenu";

const pageHost = () => (typeof location !== "undefined" ? location.hostname : "");

export function PortChips({ inst }: { inst: Instance }) {
  const own = !inst.device;
  useEffect(() => (own ? watchSessionPorts(inst.title) : undefined), [own, inst.title]);
  return <PortChipsView ports={rowPorts(inst)} host={pageHost()} />;
}

/** What the "+N" of a port mark says: every other port, one per line. */
export function portsMoreTitle(rest: ListeningPort[]): string {
  return rest.length + " more port" + (rest.length === 1 ? "" : "s") + ": " + rest.map((p) => ":" + p.port + (p.proc ? " (" + p.proc + ")" : "")).join(", ") + " — click to list them";
}

/** The mark from a port list — pure, so it renders in tests. */
export function PortChipsView({ ports, host }: { ports: ListeningPort[]; host: string }) {
  const [menuAt, setMenuAt] = useState<RowMenuOpen | null>(null);
  const moreRef = useRef<HTMLButtonElement | null>(null);
  const menuId = useId();
  if (!ports.length) return null;
  const [first, ...rest] = ports;
  return (
    <span className={"portchips" + (rest.length ? " has-more" : "")} data-ports={ports.map((p) => p.port).join(",")}>
      <a
        className={"stagechip portchip" + (first.loopback ? " port-local" : "")}
        href={portHref(first, host)}
        target="_blank"
        rel="noreferrer noopener"
        title={portTitle(first, host)}
        aria-label={"Open port " + first.port + (first.proc ? " (" + first.proc + ")" : "")}
        onClick={(e) => {
          // The row selects on click; the chip only opens its port.
          e.stopPropagation();
        }}
        onDoubleClick={(e) => e.stopPropagation()}
      >
        :{first.port}
      </a>
      {rest.length > 0 && (
        <button
          type="button"
          ref={moreRef}
          className="stagechip portchip port-more"
          title={portsMoreTitle(rest)}
          aria-label={"All " + ports.length + " ports"}
          aria-haspopup="menu"
          aria-expanded={!!menuAt}
          aria-controls={menuAt ? menuId : undefined}
          onClick={(e) => {
            e.stopPropagation();
            if (menuAt) return setMenuAt(null);
            // Folded into the row's "+N", it has no box: hang under the "+N".
            const own = moreRef.current?.getBoundingClientRect();
            const b =
              own && own.width > 0
                ? own
                : moreRef.current?.closest(".inst-row")?.querySelector(".row-more")?.getBoundingClientRect();
            if (b) setMenuAt({ x: b.left, y: b.bottom + 4, flipY: b.top - 4, align: "start", keyboard: e.detail === 0 });
          }}
          onDoubleClick={(e) => e.stopPropagation()}
        >
          +{rest.length}
        </button>
      )}
      {menuAt && (
        <RowMenu
          id={menuId}
          at={menuAt}
          label="Ports"
          opener={moreRef.current}
          onClose={(refocus) => {
            setMenuAt(null);
            if (refocus) moreRef.current?.focus();
          }}
        >
          <PortsMenu ports={ports} host={host} onDone={() => setMenuAt(null)} />
        </RowMenu>
      )}
    </span>
  );
}

/** Every port of a session, each with Open (a new tab, as its chip does)
 * and Copy address. Drawn with SessionMenu's look. */
export function PortsMenu({ ports, host, onDone }: { ports: ListeningPort[]; host: string; onDone(): void }) {
  return (
    <div className="session-menu ports-menu">
      <div className="sm-head">Listening on {ports.length === 1 ? "1 port" : ports.length + " ports"}</div>
      {ports.map((p) => (
        <div key={p.port} className="ports-menu-row" title={portTitle(p, host)}>
          <button
            type="button"
            role="menuitem"
            data-menu={"open-" + p.port}
            onClick={() => {
              onDone();
              window.open(portHref(p, host), "_blank", "noopener,noreferrer");
            }}
          >
            <span className="sm-verb">
              <span className="sm-label">Open :{p.port}</span>
            </span>
            {p.proc && <span className="end-sub">{p.proc}</span>}
          </button>
          <button
            type="button"
            role="menuitem"
            className="ports-menu-copy"
            data-menu={"copy-" + p.port}
            aria-label={"Copy the address of port " + p.port}
            onClick={() => {
              onDone();
              void copyText(portHref(p, host)).then((ok) => toast(ok ? "Copied " + portHref(p, host) : "Couldn't copy the address"));
            }}
          >
            Copy address
          </button>
        </div>
      ))}
    </div>
  );
}
