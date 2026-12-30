/** Tell (PROJECTS-DESIGN §4): "What changed since you told Sam". Pick a
 * person (or type a name); the server lists what became true and what is
 * newly in the way since they were last told, theirs already ticked, and a
 * draft. The draft is the person's to edit. Copy puts it on the clipboard and
 * marks them told (with Undo): MindFlock never sends anything.
 *
 * A dialog on a wide window, a bottom sheet on the phone. */

import { useEffect, useMemo, useState } from "react";
import { Dialog } from "../ui/Dialog";
import { Sheet } from "../ui/Sheet";
import { Button, btnClass } from "../ui/Button";
import { useUi } from "../../state/store";
import { toast } from "../../lib/toast";
import { copyText } from "../../lib/clipboard";
import { closeTell, openTell } from "./address";
import { errorWords, markTold, notThere, proofText, undoTold, useTell, type ProjectPage, type TellItem } from "./projectsApi";

/** The draft rebuilt from the ticked items, for when the person changes the
 * ticks before touching the draft (the server's draft covers the ticked-by-
 * default ones). */
export function draftFrom(person: string, project: string, items: readonly TellItem[], on: readonly boolean[]): string {
  const lines = items.filter((_, i) => on[i]).map((it) => {
    const proof = proofText(it.proof);
    const line = it.text.replace(/[.\s]+$/, "");
    return line + (proof ? ` (${proof.replace(/[.\s]+$/, "")})` : "") + ".";
  });
  if (!lines.length) return "";
  return [`Hi ${person}, a short update on ${project}.`, "", ...lines].join("\n");
}

function PersonPick({ page, onPick }: { page: ProjectPage; onPick(name: string): void }) {
  const [name, setName] = useState("");
  return (
    <div className="pj-tell-pick">
      {page.people.length > 0 && (
        <div className="pj-tell-people" role="group" aria-label="Who to tell">
          {page.people.map((p) => (
            <button key={p.name} type="button" className={btnClass("secondary", "sm")} onClick={() => onPick(p.name)}>
              {p.name}
              {p.role && <span className="pj-quiet"> · {p.role}</span>}
            </button>
          ))}
        </div>
      )}
      <form
        className="pj-tell-name"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) onPick(name.trim());
        }}>
        <input className="ui-field-input" aria-label="A person's name" placeholder={page.people.length ? "or type a name" : "Type a name"} value={name} autoFocus onChange={(e) => setName(e.target.value)} />
        <button type="submit" className={btnClass("primary", "sm")} disabled={!name.trim()}>
          Show what changed
        </button>
      </form>
    </div>
  );
}

function TellBody({ page, person }: { page: ProjectPage; person: string }) {
  const t = useTell(page.id, person);
  const items = t.data?.items || [];
  const [on, setOn] = useState<boolean[]>([]);
  const [draft, setDraft] = useState("");
  const [typed, setTyped] = useState(false);
  useEffect(() => {
    if (!t.data) return;
    setOn(t.data.items.map((i) => i.on));
    setDraft(t.data.draft || "");
    setTyped(false);
  }, [t.data]);
  const toggle = (i: number) => {
    const next = on.map((v, j) => (j === i ? !v : v));
    setOn(next);
    if (!typed) setDraft(draftFrom(person, page.name, items, next));
  };
  if (t.loading) return <p className="pj-quiet">Reading what changed…</p>;
  if (t.error) {
    return notThere(t.error) ? (
      <p>
        <em className="pj-unknown">This computer's MindFlock can't list what changed for a person yet.</em>
      </p>
    ) : (
      <p className="pj-error">{errorWords(t.error, "Couldn't read what changed.")}</p>
    );
  }
  return (
    <>
      {items.length ? (
        <ul className="pj-tell-items">
          {items.map((it, i) => (
            <li key={i}>
              <label>
                <input type="checkbox" checked={!!on[i]} onChange={() => toggle(i)} />
                <span>
                  <span className="pj-tell-text">{it.text}</span>
                  {proofText(it.proof) && <span className="pj-quiet pj-tell-proof">{proofText(it.proof)}</span>}
                </span>
                {it.why && <span className="pj-quiet pj-tell-why">{it.why}</span>}
              </label>
            </li>
          ))}
        </ul>
      ) : (
        <p>
          <em className="pj-unknown">Nothing changed since {person} was last told.</em>
        </p>
      )}
      <textarea
        className="ui-field-input pj-tell-draft"
        aria-label={`The words for ${person}`}
        value={draft}
        rows={7}
        onChange={(e) => {
          setDraft(e.target.value);
          setTyped(true);
        }}
      />
      <CopyRow page={page} person={person} draft={draft} />
    </>
  );
}

function CopyRow({ page, person, draft }: { page: ProjectPage; person: string; draft: string }) {
  const [busy, setBusy] = useState(false);
  const copy = async () => {
    setBusy(true);
    try {
      if (!(await copyText(draft))) {
        toast("Couldn't copy: select the words instead.", { error: true });
        return;
      }
      try {
        const r = await markTold(page.id, person);
        toast(`Copied. ${person} is marked as told today.`, {
          action: {
            label: "Undo",
            onClick: () =>
              void undoTold(page.id, person, r.undo).then(
                () => toast(`${person} is back to not told.`),
                (e) => toast(errorWords(e, "Couldn't undo it."), { error: true })
              ),
          },
        });
      } catch (e) {
        toast(notThere(e) ? "Copied. This computer's MindFlock can't keep who was told yet." : errorWords(e, `Copied, but couldn't mark ${person} as told.`), notThere(e) ? undefined : { error: true });
      }
      closeTell();
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="pj-tell-foot">
      <span className="pj-quiet">MindFlock never sends this. Copying marks {person} as told (Undo).</span>
      <Button id="pj-tell-copy" disabled={busy || !draft.trim()} onClick={() => void copy()}>
        Copy
      </Button>
    </div>
  );
}

export function TellDialog({ page, person }: { page: ProjectPage; person: string }) {
  const narrow = useUi((s) => s.narrow);
  const known = page.people.find((p) => p.name === person);
  const title = person ? `What changed since you told ${person}` : "Tell someone";
  const purpose = useMemo(() => {
    if (!person) return `${page.name} · pick who asked, or type a name`;
    const bits = [page.name, known?.role ? `${person}, ${known.role}` : person];
    bits.push(known?.told_words ? `last told ${known.told_words}` : known?.told_at ? "told before" : "not told yet");
    return bits.join(" · ");
  }, [page.name, person, known]);
  const body = person ? <TellBody key={person} page={page} person={person} /> : <PersonPick page={page} onPick={(n) => openTell(n)} />;
  if (narrow)
    return (
      <Sheet title={title} onClose={closeTell} className="pj-tell is-sheet">
        <p className="pj-quiet pj-tell-purpose">{purpose}</p>
        {body}
      </Sheet>
    );
  return (
    <Dialog size="M" title={title} purpose={purpose} onCancel={closeTell} id="pj-tell-dialog" className="pj-tell" noCancel>
      {body}
    </Dialog>
  );
}
