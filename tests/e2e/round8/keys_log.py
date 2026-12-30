"""Where the keys went: for a journey that types into one box.

A letter missing from the box says nothing about why: another handler took
it, the focus was elsewhere for a moment, or the box was put back to older
text. start() watches the box from the page's side and story() tells which,
for the assertion's message.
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
  box.addEventListener('input', () => {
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
    return "\n".join(str(x) for x in page.evaluate("() => window.__keysLog || []"))
