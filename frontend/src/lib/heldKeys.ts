/** Letters typed into a terminal in the moment before its first connection is
 * up (a click on a session, then typing at once). They used to be dropped,
 * with a notice; now they wait that moment and arrive in order.
 *
 * Only plain text waits. Enter, Escape, arrows and Ctrl keys act on what is
 * on screen, and nothing is on screen yet: they are refused as before. Only
 * on the first connection, too: after a lost one the agent may be asking
 * something else by the time it is back. */
export const HOLD_MS = 3000;
export const HOLD_CHARS = 500;

// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u001f\u007f]/;

export interface HeldKeys {
  /** Keep `data` for the connection; false when it must not wait. */
  hold(data: string): boolean;
  /** Whether letters wait: a key sent now would overtake them. */
  waiting(): boolean;
  /** What waited, once ("" for nothing, or when it waited too long). */
  take(): string;
  /** Forget it; true when something was lost. */
  drop(): boolean;
}

export function heldKeys(now: () => number = Date.now): HeldKeys {
  let text = "";
  let since = 0;
  const drop = () => {
    const had = !!text;
    text = "";
    return had;
  };
  return {
    hold(data) {
      if (!data || CONTROL.test(data)) return false;
      if (text && now() - since > HOLD_MS) return false;
      if (text.length + data.length > HOLD_CHARS) return false;
      if (!text) since = now();
      text += data;
      return true;
    },
    waiting: () => !!text,
    take() {
      const out = text && now() - since <= HOLD_MS ? text : "";
      text = "";
      return out;
    },
    drop,
  };
}
