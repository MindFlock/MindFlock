/** The rail row's detected-port chips (lib/sessionPorts): ":5173" for each
 * port a process in the session's panes listens on, click to open it. While
 * mounted, the row tells the server it is on screen — the only sessions the
 * server scans. Nothing renders when nothing listens, on another device's
 * row, or on a system the server can't read (macOS, Windows). */

import { useEffect } from "react";
import type { Instance, ListeningPort } from "../../api/types";
import { portHref, portTitle, rowPorts, SHOWN, watchSessionPorts } from "../../lib/sessionPorts";

const pageHost = () => (typeof location !== "undefined" ? location.hostname : "");

export function PortChips({ inst }: { inst: Instance }) {
  const own = !inst.device;
  useEffect(() => (own ? watchSessionPorts(inst.title) : undefined), [own, inst.title]);
  return <PortChipsView ports={rowPorts(inst)} host={pageHost()} />;
}

/** The chips from a port list — pure, so it renders in tests. */
export function PortChipsView({ ports, host }: { ports: ListeningPort[]; host: string }) {
  if (!ports.length) return null;
  const shown = ports.slice(0, SHOWN);
  const rest = ports.slice(SHOWN);
  return (
    <span className="portchips" data-ports={ports.map((p) => p.port).join(",")}>
      {shown.map((p) => (
        <a
          key={p.port}
          className={"stagechip portchip" + (p.loopback ? " port-local" : "")}
          href={portHref(p, host)}
          target="_blank"
          rel="noreferrer noopener"
          title={portTitle(p, host)}
          aria-label={"Open port " + p.port + (p.proc ? " (" + p.proc + ")" : "")}
          onClick={(e) => {
            // The row selects on click; the chip only opens its port.
            e.stopPropagation();
          }}
          onDoubleClick={(e) => e.stopPropagation()}
        >
          :{p.port}
        </a>
      ))}
      {rest.length > 0 && (
        <span
          className="stagechip portchip port-more"
          title={rest.map((p) => portTitle(p, host).split("\n")[0]).join("\n")}
        >
          +{rest.length}
        </span>
      )}
    </span>
  );
}
