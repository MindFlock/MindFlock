# UI rules: for anyone changing MindFlock's screens

A short list for people and coding agents who change the UI: the desktop
app, the browser UI, the phone page at `/m`, voice lines, toasts, notification
text and CLI messages a person reads. Read it before a UI change; read the
linked pages only when your change touches their topic.

- The words: [vocabulary.md](vocabulary.md). It wins over anything here.
- How each screen works today: [web-ui.md](web-ui.md) (search it for the
  screen you are changing).
- Seeing your change: `scripts/preview.py` boots a sealed scratch MindFlock
  and screenshots it ([development.md](development.md), "Seeing a UI change").

## 1. Use the house words

Every label, tooltip, toast, empty state, notification, voice line and error
uses the words in [vocabulary.md](vocabulary.md): **session**, **agent**,
**route**, **stop**, **Needs you**, **Goes as far as**, **workers**,
**Incoming work**. Rename copy, never code: ids, API paths and store keys keep
their names. Many tests pin copy; grep `frontend/src/__tests__` and
`tests/unit` for a string before you change it, and update the pins on
purpose.

## 2. Copy says what happened, not what we hope happened

- A result word — *Merged*, *Pushed*, *Deleted*, *Verified*, *Sent*,
  *Copied* — appears only after the server or the system says so, and carries
  the evidence when there is any: *Moved sc-41 to Left over › Put away
  (212 files, 38 MB)*, not *Cleaned up*.
- When something could not be checked, say that: *couldn't check*, *not
  confirmed yet*, *still running*. Never round an unknown up to a success or
  down to a failure.
- A button names what it does to whom: *Merge and delete sc-41*, *Close (keep
  the branch)*. Not *OK*, *Continue* or *Apply* on an action that leaves the
  machine or deletes something.
- Don't promise what the code does not do. "Nothing is pushed until you press
  Push" is true only while it is; check the default before you write it.
- One sentence where one will do. A tooltip says what the thing is, not how
  it is built.

## 3. Feedback matches how long the action takes

Pick the row by the slowest case you expect, not the usual one.

| Takes | Show |
|---|---|
| under 0.1 s | nothing: the result is the feedback |
| 0.1 – 1 s | disable the control at once (no double submit); no spinner |
| 1 – 3 s | the button's label changes to the verb in progress (*Pushing…*), in space reserved for it so nothing jumps |
| over 3 s | what stage it is at, or a count (*3 of 5 steps done*) |
| minutes, or unknown | let the person leave; the outcome comes back as a toast, a chip, or in the 🔔 bell |

Disable at once, but wait about 200 ms before showing a busy state, so fast
local actions never flicker and slow remote ones still get feedback. A thing
that waits on a person goes to the bell's **Needs you**, never only into a
toast that disappears.

## 4. The way back is quiet; the way out is deliberate

- **Cancel, Close, Keep, Back** are plain secondary buttons: no colour, no
  shortcut chip, never styled as the main action. Leaving should always be
  easy and never feel like a decision.
- An **outward verb** (Commit, Push, Open PR, Merge, Close, Delete) is never
  the `Enter` default, and outward git verbs sit behind `Ctrl+K` chords
  ([web-ui.md](web-ui.md#keyboard-shortcuts)).
- **Reversible** actions (close, hide) act at once and offer **Undo** in the
  toast. **Irreversible** or outward ones confirm in the page: the
  `InlineConfirm` component, or a button that arms on the first press and
  acts on the second (*Merge and delete sc-41* → *Confirm — delete sc-41*).
- Never `window.confirm`, `window.alert` or `window.prompt`: the desktop app
  has none of them, so they silently do nothing there.

## 5. Colour is for state

- Colour says what state something is in (working, needs you, failed,
  merged). Don't add a colour for "selected" or for decoration.
- Text on an accent fill uses `var(--accent-ink)` (and `--red-ink` /
  `--green-ink` on those fills), never a fixed `#fff`.
  `frontend/src/__tests__/themeContrast.test.ts` checks every theme; a new
  colour pair must pass it in all of them, light and dark.
- A person's own action is never painted as a problem: *Paused by you* is
  calm; *Paused before Merge* is amber because it waits on them.

## 6. Every surface, every input

- Check the desktop app, a browser tab, and the phone page at `/m` at about
  390 px wide. If the change is on one surface only, say why in the PR.
- Every action is reachable from the keyboard, and focus lands somewhere
  sensible when a dialog closes.
- Anything a person may want to do by voice uses the same words on screen
  and in the voice line.
- A drop-down or menu in the web UI is `ui/Picker` or `ui/Menu`, not a native
  `<select>` or a hand-made list (the older selects still left are listed in
  `docs/qa/1.0-ux-sweep.md`); while a dialog is open the view under it is
  `inert` (`components/ui/inert.ts`). The hand-written phone page at
  `/m` keeps native selects: on a phone the system's own list is the one
  people know.

## 7. Review rubric

Use this when you review a screen, yours or someone else's. Answer in this
shape, in this order, briefly:

```
Screen:      <name> · themes checked: <light/dark, which> · widths: <desktop, 390 px>
Top 3 fixes: 1. <most harmful first: what, where, why it hurts>
             2. …
             3. …
Words:       anything off vocabulary.md; any result word without evidence
Feedback:    each action's duration row (section 3) and whether the screen matches it
Way back:    Cancel quiet? outward verb not the Enter default? irreversible step confirmed in the page?
Keyboard:    every action reachable; where focus goes after close
Phone:       /m at 390 px: what breaks or crowds
Proof:       the screenshot(s) you looked at (scripts/preview.py shot …)
Verdict:     ship · ship after the top fix · rework
```

Say what you did not check. A review that looked at one theme says so.
