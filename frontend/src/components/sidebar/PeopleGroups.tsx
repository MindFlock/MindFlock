/** People in the sidebar and the bars (SPEC §5.2, ledger S16, S17, S20, S21,
 * D6): the people who share with you, each as a group of their own under
 * the computers, the ⋯ menu on a group's label, and the guest links you
 * have open.
 *
 * A group per person. Someone on a peer link shows up in two ways: the
 * sessions they share over the link (rows that come with the instance list,
 * lib/peerSessions, drawn by the Sidebar under a label named after them),
 * and the one session they share for you to watch (`their_share` on the
 * link: their screen, files and changes in PeerSessionViewer). 0.24 drew the
 * second as a "Shared with you" block at the top of the list; it now sits in
 * the person's own group, as a row like any other (PersonShareRow). A person
 * who shares only that session gets a group of their own (SharedPeople).
 *
 * The group label's ⋯ (GroupMenu) is the one ui/Menu for every group
 * label: a computer's (Note · Add to my devices… / Connect… · Disconnect…)
 * and a person's (Watch their session · People settings…).
 *
 * Guest links (GuestLinksItem): the bottom bar shows "2 guest links" only
 * while any is open (or the public address is up); its popover lists them
 * and has End all, which ends every link and closes the public address. A
 * guest's open terminal closes on its next frame. Never shown to a guest.
 * Polled every 10 s while the window is shown (a hidden one rests and
 * catches up on return); the same poll feeds where each guest is
 * (lib/guestFocus: the pill on the row they are looking at). */

import { Fragment, useEffect, useState } from "react";
import { api } from "../../api/client";
import type { GuestLink, GuestTunnel } from "../../api/types";
import type { PeerLink } from "../../lib/peer";
import { Icon } from "../../icons";
import { toast } from "../../lib/toast";
import { errorPop } from "../../lib/errorPop";
import { errMsg } from "../../lib/format";
import { openSettings } from "../../lib/openSettings";
import { feedGuestFocus, installGuestFocusEvents } from "../../lib/guestFocus";
import { useConfig, usePeerLinks } from "../../state/queries";
import { useUi } from "../../state/store";
import { pollWhileVisible } from "../grid/visiblePoll";
import { killedText } from "../settings/screens/peer/GuestLinks";
import { Menu, useMenuTrigger, type MenuEntry, type MenuHead } from "../ui/Menu";
import { Popover } from "../ui/Popover";
import { Button } from "../ui/Button";
import { Row } from "../ui/Row";
import { BarButton } from "../bars/BarItem";
import { registerBarItem } from "../bars/registry";

// ---- the group label's ⋯ --------------------------------------------------

/** The ⋯ at the end of a group label (a computer, a person). Its menu is the
 * app's one menu (ui/Menu): under the ⋯, keys and focus as everywhere. A
 * click on it never folds the group. Draws nothing without entries. */
export function GroupMenu(props: {
  /** The group's name: the menu's name and the ⋯'s ("More for mac-mini"). */
  label: string;
  entries: MenuEntry[];
  head?: MenuHead;
  /** A dot on the ⋯: something in it wants a click (Add to my devices…). */
  flagged?: boolean;
  /** The ⋯'s tooltip; default "More for <label>". */
  title?: string;
}) {
  const m = useMenuTrigger();
  if (!props.entries.length) return null;
  return (
    <>
      <button
        type="button"
        {...m.triggerProps}
        className={"dev-more" + (m.open ? " open" : "") + (props.flagged ? " has-action" : "")}
        title={props.title || "More for " + props.label}
        aria-label={"More for " + props.label}
        onClick={(e) => {
          e.stopPropagation();
          m.triggerProps.onClick();
        }}
      >
        <Icon name="more" size={14} />
      </button>
      {m.open && <Menu {...m.menuProps} label={props.label} entries={props.entries} head={props.head} align="end" />}
    </>
  );
}

/** A computer's ⋯ (ledger S20): its note as the menu's head, then Add to my
 * devices… or Connect… (or, for a note with nothing to press, Your
 * devices…, where it is mended), then Disconnect… (asks first:
 * `onDisconnect` arms the strip under the label). This computer has none.
 * Exported for tests. */
export function deviceMenuEntries(o: {
  note?: string;
  action?: "add" | "connect" | null;
  canDisconnect: boolean;
  onAction(): void;
  onDisconnect(): void;
}): MenuEntry[] {
  const out: MenuEntry[] = [];
  if (o.action)
    out.push({
      id: "connect",
      label: o.action === "add" ? "Add to my computers…" : "Connect…",
      icon: o.action === "add" ? "plus" : "device",
      onSelect: o.onAction,
    });
  else if (o.note) out.push({ id: "devices", label: "Your computers…", icon: "device", onSelect: o.onAction });
  if (o.canDisconnect) out.push({ id: "disconnect", label: "Disconnect…", danger: true, onSelect: o.onDisconnect });
  return out;
}

// ---- people who share with you --------------------------------------------

/** A link whose other end shares a session for you to watch right now. */
export function sharesWithYou(l: Pick<PeerLink, "connected" | "their_share">): boolean {
  return !!l.connected && !!l.their_share?.shared;
}

/** The person's shared session as a row: "Erik's session" over "Running ·
 * their screen, files and changes". Exported for tests. */
export function shareRowWords(l: Pick<PeerLink, "peer_name" | "their_share">): {
  name: string;
  line: string;
  running: boolean;
  title: string;
} {
  const running = l.their_share?.agent === "running";
  return {
    name: l.peer_name + "’s session",
    line: (running ? "Running" : "Stopped") + " · their screen, files and changes",
    running,
    title: "Watch " + l.peer_name + "’s shared session — their screen, files and changes",
  };
}

/** A person's ⋯ (ledger S17, S21, D6). Exported for tests. */
export function personMenuEntries(l: Pick<PeerLink, "link_id" | "peer_name" | "connected" | "their_share">): MenuEntry[] {
  const out: MenuEntry[] = [];
  out.push({
    id: "watch",
    label: "Watch their session",
    icon: "terminal",
    disabled: sharesWithYou(l) ? undefined : l.connected ? "they share none now" : "not connected",
    onSelect: () => useUi.getState().openDialogFor("peer-session", l.link_id),
  });
  out.push({ id: "people", label: "People settings…", icon: "gear", onSelect: () => openSettings("peer") });
  return out;
}

/** The person's shared session, as a row of their group. A click (or Enter)
 * opens it: their screen, files and changes, and a message box (D6). */
export function PersonShareRow({ link }: { link: PeerLink }) {
  const w = shareRowWords(link);
  const open = () => useUi.getState().openDialogFor("peer-session", link.link_id);
  return (
    <li className="inst person-share" data-link={link.link_id}>
      <div
        className="inst-row"
        role="button"
        tabIndex={0}
        title={w.title}
        aria-label={w.name + ", " + w.line}
        onClick={open}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            open();
          }
        }}
      >
        <span className="idx" aria-hidden="true" />
        <span className="row-status" aria-hidden="true">
          <Icon name={w.running ? "st-working" : "st-idle"} size={18} />
        </span>
        <span className="meta">
          <span className="title">{w.name}</span>
        </span>
        <div className="row-l2">
          <span className="lineage">{w.line}</span>
        </div>
      </div>
    </li>
  );
}

/** Every peer link, by link id. */
export function usePeerLinkMap(): Map<string, PeerLink> {
  const links = usePeerLinks().data?.links || [];
  return new Map(links.map((l) => [l.link_id, l]));
}

/** The links that share a session with you, by link id. */
export function useSharesWithYou(): Map<string, PeerLink> {
  const links = usePeerLinks().data?.links || [];
  return new Map(links.filter(sharesWithYou).map((l) => [l.link_id, l]));
}

/** The groups of people who share a session with you and no rows over their
 * link (those are in a group the Sidebar draws, named after them, with this
 * row in it). Under the computers, at the foot of the list's groups. */
export function SharedPeople({ drawn }: { drawn: ReadonlySet<string> }) {
  const shares = useSharesWithYou();
  const collapsed = useUi((s) => s.collapsedDevices);
  const toggle = useUi((s) => s.toggleDeviceCollapsed);
  const people = [...shares.values()].filter((l) => !drawn.has(l.link_id));
  return (
    <>
      {people.map((l) => {
        const key = "person:" + l.link_id;
        const folded = collapsed.has(key);
        return (
          <Fragment key={key}>
            <li className="device-group person-group" data-device={key} title={"Shared by " + l.peer_name + " over a peer link"}>
              <button
                type="button"
                className="dev-toggle"
                aria-expanded={!folded}
                aria-label={l.peer_name + ", 1 session"}
                onClick={() => toggle(key)}
              >
                <span className="dev-caret" aria-hidden="true">
                  <Icon name={folded ? "chev-r" : "chev-d"} size={12} />
                </span>
                <span className="dev-peer-dot" aria-hidden="true" />
                <span className="dev-name">{l.peer_name}</span>
                <span className="dev-counts" aria-hidden="true">
                  <span className="dev-count">1</span>
                </span>
              </button>
              <GroupMenu label={l.peer_name} entries={personMenuEntries(l)} />
            </li>
            {!folded && <PersonShareRow link={l} />}
          </Fragment>
        );
      })}
    </>
  );
}

// ---- guest links in the bottom bar ----------------------------------------

export const GUESTS_ITEM_ID = "bottom.guests";
const POLL_MS = 10_000;

/** What the bottom bar says: "2 guest links", or the public address alone
 * while it is up with no link yet. Exported for tests. */
export function guestLinksText(links: number, tunnel: GuestTunnel | null): string {
  if (links > 0) return links === 1 ? "1 guest link" : links + " guest links";
  if (tunnel?.state === "up") return "Public link up";
  if (tunnel?.state === "starting") return "Public link starting…";
  return "";
}

/** The popover's status words beside its title. Exported for tests. */
export function tunnelWords(tunnel: GuestTunnel | null): string {
  if (tunnel?.state === "up") return "public link up";
  if (tunnel?.state === "starting") return "public link starting…";
  return "on your network";
}

/** One link's row: who opened it ("Not opened yet" before they do) and the
 * sessions it opens. Exported for tests. */
export function guestRowWords(g: Pick<GuestLink, "name" | "label" | "sessions">): { who: string; opens: string } {
  const who = g.name || (g.label ? g.label + " · not opened yet" : "Not opened yet");
  const opens = g.sessions.length ? "Opens " + g.sessions.join(", ") : "Opens no session";
  return { who, opens };
}

export function GuestLinksItem() {
  const { data: config } = useConfig();
  const [links, setLinks] = useState<GuestLink[]>([]);
  const [tunnel, setTunnel] = useState<GuestTunnel | null>(null);
  const [busy, setBusy] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const owner = !!config && !config.guest;

  useEffect(() => {
    if (!owner) return;
    let live = true;
    installGuestFocusEvents();
    const tick = () =>
      api<{ links: GuestLink[]; tunnel: GuestTunnel }>("/api/guests")
        .then((r) => {
          if (!live) return;
          setLinks(r.links || []);
          setTunnel(r.tunnel || null);
          feedGuestFocus(r.links || []);
        })
        .catch(() => {
          /* a 403 on a gate-off tailnet caller, a blip: nothing to show */
        });
    void tick();
    const stop = pollWhileVisible(() => void tick(), POLL_MS);
    return () => {
      live = false;
      stop();
    };
  }, [owner]);

  const text = owner ? guestLinksText(links.length, tunnel) : "";
  // The last link ended while its popover was open: close it.
  useEffect(() => {
    if (!text) setAnchor(null);
  }, [text]);
  if (!text) return null;

  const endAll = async () => {
    setBusy(true);
    try {
      const r = await api<{ revoked: number }>("/api/guests/tunnel", { method: "DELETE" });
      setLinks([]);
      setTunnel(null);
      setAnchor(null);
      toast(killedText(r.revoked || 0));
    } catch (e) {
      errorPop("End guest links failed", errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <BarButton
        label="Guest links: who can open your sessions from a link"
        icon="shared"
        active={!!anchor}
        className="mf-guests-item"
        onClick={(el) => setAnchor((a) => (a || !el ? null : el))}
      >
        {text}
      </BarButton>
      {anchor && (
        <Popover
          title="Guest links"
          status={tunnelWords(tunnel)}
          anchor={{ el: anchor }}
          side="top"
          align="end"
          width={320}
          footer={[{ id: "manage", label: "Make or manage links…", icon: "gear", onSelect: () => openSettings("peer") }]}
          onClose={() => setAnchor(null)}
        >
          <div className="mf-guests-pop" id="guest-links-pop">
            {links.map((g) => {
              const w = guestRowWords(g);
              return <Row key={g.id} label={w.who} help={w.opens} />;
            })}
            <Row label="End every link" help="Open guest pages close at once">
              <Button
                variant="danger"
                size="sm"
                id="guest-end-all"
                disabled={busy}
                title="End every guest link and close the public address — open guest terminals close at once"
                onClick={() => void endAll()}
              >
                End all
              </Button>
            </Row>
          </div>
        </Popover>
      )}
    </>
  );
}

registerBarItem({
  id: GUESTS_ITEM_ID,
  bar: "bottom",
  zone: "right",
  order: 60,
  label: "Guest links",
  render: GuestLinksItem,
});
