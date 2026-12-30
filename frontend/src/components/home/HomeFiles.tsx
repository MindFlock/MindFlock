/** A picture or file sent from Home's field travels as its Shared files code
 * in the words (`file:k7m2`). The thread draws it where the code stands as
 * the field does: a chip with its small picture and its name, which opens
 * it. The server names it too (the entry's `files`, with `code`), so a chip
 * still has a name when Shared files can't be read here. */

import { Fragment, type ReactNode } from "react";
import { findByRef, hasThumb, rawUrl, remoteItems, useHub, useHubDevices, type HubItem } from "../../lib/hub";
import { useConfig } from "../../state/queries";
import type { HomeFile } from "./homeApi";

/** A code in words: not glued to a word or path before it (the server's
 * core.hub HANDLE_RE), either prefix, a device part kept. */
const CODE_RE = /(?<![A-Za-z0-9_./:@-])(?:file|hub)(?:@([A-Za-z0-9][A-Za-z0-9-]{0,62}))?:([A-Za-z0-9]{4,8})(?![A-Za-z0-9_])/gi;
/** The letters a code is made of (core.hub ALPHABET): "file:line" is words. */
const CODE_CHARS = /^[a-hjkmnp-z2-9]{4,8}$/i;

export interface CodePart {
  /** Words, or a code as `file:<id>` / `file@<device>:<id>`. */
  text: string;
  code?: string;
}

/** The words cut at each code, in order. Pure. */
export function codeParts(text: string): CodePart[] {
  const out: CodePart[] = [];
  let at = 0;
  for (const m of (text || "").matchAll(CODE_RE)) {
    if (!/^hub/i.test(m[0]) && !CODE_CHARS.test(m[2])) continue;
    const i = m.index ?? 0;
    if (i > at) out.push({ text: text.slice(at, i) });
    out.push({ text: m[0], code: (m[1] ? "file@" + m[1].toLowerCase() + ":" : "file:") + m[2].toLowerCase() });
    at = i + m[0].length;
  }
  if (at < (text || "").length) out.push({ text: text.slice(at) });
  return out;
}

/** The words, each code drawn as its chip. Plain words when there is none
 * (and then nothing is fetched). */
export function TextWithFiles({ text, files }: { text: string; files?: HomeFile[] | null }) {
  const parts = codeParts(text);
  if (!parts.some((p) => p.code)) return <>{text}</>;
  return <CodedText parts={parts} files={files || []} />;
}

function CodedText({ parts, files }: { parts: CodePart[]; files: HomeFile[] }) {
  const guest = !!useConfig().data?.guest;
  const hub = useHub(!guest);
  const devs = useHubDevices(!guest && parts.some((p) => p.code?.startsWith("file@")));
  const remote = remoteItems(devs.data);
  const out: ReactNode[] = [];
  parts.forEach((p, i) => {
    if (!p.code) {
      out.push(<Fragment key={i}>{p.text}</Fragment>);
      return;
    }
    const it = guest ? undefined : findByRef(p.code, hub.data?.items || [], remote);
    const named = files.find((f) => f.code === p.code);
    out.push(<FileChip key={i} code={p.code} item={it} name={it?.name || named?.name || ""} />);
  });
  return <>{out}</>;
}

/** One file's chip: its small picture (a picture's own), its name; it opens
 * the file. Not in Shared files (removed, expired): its code, said so. */
export function FileChip({ code, item, name }: { code: string; item?: HubItem; name: string }): ReactNode {
  if (!item && !name) {
    return (
      <span className="home-chip is-unknown" title={code + " is not in Shared files"}>
        <span className="home-chip-ext" aria-hidden="true">?</span>
        <span className="home-chip-name">{code} · not in Shared files</span>
      </span>
    );
  }
  const ext = (name.match(/\.([A-Za-z0-9]{1,4})$/) || [])[1] || "file";
  const inner = (
    <>
      {item && hasThumb(item) ? <img src={rawUrl(item)} alt="" className="home-chip-thumb" /> : <span className="home-chip-ext" aria-hidden="true">{ext}</span>}
      <span className="home-chip-name">{name}{item?.remote ? " · on " + item.remote.deviceName : ""}</span>
    </>
  );
  if (!item) return <span className="home-chip" title={name + " — " + code}>{inner}</span>;
  return (
    <a className="home-chip" href={rawUrl(item)} target="_blank" rel="noopener noreferrer" title={"Open " + name + " — " + code}>
      {inner}
    </a>
  );
}
