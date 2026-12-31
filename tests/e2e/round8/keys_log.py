"""Where the keys went: for a journey that types into one box.

A letter missing from the box says nothing about why: another handler took
it, the focus was elsewhere for a moment, or the box was put back to older
text. start() watches the box from the page's side and story() tells which,
for the assertion's message: a key that went elsewhere or was refused, an
input refused before it went in, a key that reached the box and put nothing
in, the focus moving, and any write to the box's value from code (React's
own put-back included: a person's typing is not a write) with the text
before and after it and who wrote it.
"""

_WATCH = """(sel) => {
  const box = document.querySelector(sel);
  const log = (window.__keysLog = []);
  const name = (e) => (e && e.tagName ? e.tagName + '#' + (e.id || '') + '.' + String(e.className || '').slice(0, 60) : String(e));
  const at = () => Math.round(performance.now());
  const who = () => String(new Error().stack).split('\\n').slice(3, 11).map((x) => x.trim().slice(0, 110)).join(' < ');
  const put = (...x) => { if (log.length < 80) log.push([at(), ...x]); };
  // Last in line for a key: who had it, and whether it was refused.
  window.addEventListener('keydown', (e) => {
    const el = e.target;
    setTimeout(() => {
      if (el !== box) put('key elsewhere', e.key, name(el));
      else if (e.defaultPrevented) put('key refused', e.key);
    }, 0);
  }, true);
  document.addEventListener('focusin', (e) => put('focus to', name(e.target), who()), true);
  document.addEventListener('focusout', (e) => { if (e.target === box) put('focus left', name(e.relatedTarget), who()); }, true);
  window.addEventListener('blur', (e) => { if (e.target === window) put('window blurred'); });
  window.addEventListener('error', (e) => put('error', String(e.message).slice(0, 200)));
  // Writes to the value from code: around whatever setter the box has now
  // (React's own tracker, which keeps working: every read and write still
  // goes through it). Typing changes the value without this setter.
  const own = Object.getOwnPropertyDescriptor(box, 'value') || Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value');
  Object.defineProperty(box, 'value', {
    configurable: true,
    enumerable: own.enumerable,
    get() { return own.get.call(this); },
    set(v) {
      const was = own.get.call(this);
      const now = String(v);
      if (now !== was && !now.startsWith(was)) put('set from code', JSON.stringify(was.slice(-20)), JSON.stringify(now.slice(-20)), who());
      own.set.call(this, v);
    },
  });
  const typed = (window.__keysTyped = { keys: 0, inputs: 0 });
  window.addEventListener('keydown', (e) => {
    if (e.target === box && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      typed.keys++;
      const before = typed.inputs;
      setTimeout(() => { if (typed.inputs === before && !e.defaultPrevented) put('key put nothing in', e.key); }, 0);
    }
  }, true);
  box.addEventListener('beforeinput', (e) => {
    setTimeout(() => { if (e.defaultPrevented) put('input refused', e.inputType, String(e.data)); }, 0);
  });
  box.addEventListener('input', () => {
    typed.inputs++;
    const v = box.value;
    setTimeout(() => {
      const now = document.querySelector(sel);
      if (now !== box) put('another box is drawn');
      else if (box.value.length < v.length) put('put back', v.slice(-15), box.value.slice(-15));
    }, 0);
  });
}"""


def start(page, selector: str) -> None:
    page.evaluate(_WATCH, selector)


def story(page) -> str:
    got = page.evaluate("() => [window.__keysLog || [], window.__keysTyped || {}]")
    return "\n".join(
        [
            "keys to the box %(keys)s, inputs %(inputs)s"
            % {"keys": got[1].get("keys"), "inputs": got[1].get("inputs")}
        ]
        + [str(x) for x in got[0]]
    )
