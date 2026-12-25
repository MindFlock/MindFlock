/** The window buttons – □ ✕ (SPEC §5.1.1), drawn by the app at the right end
 * of the upper bar on Windows and Linux, and of a pop-out window's bar.
 *
 *   – Minimize   □ Maximize / ❐ Restore   ✕ Close
 *
 * Each 46 × 38 px (the bar's full height), a 10 px glyph in --text at 80%;
 * hover --hover; Close hovers the system's own close red with a white glyph.
 * Maximize turns into Restore (two squares) while the window is maximized,
 * as the shell reports it (`winctl.onMaximizedChanged`).
 *
 * macOS draws its own traffic lights (the bar keeps their 76 px free), and a
 * browser has no window to work: in both this draws nothing
 * (lib/platform `drawsWindowButtons`). The buttons press through the shell's
 * `window.winctl` bridge (electron/preload.js).
 *
 * The shell no longer lays its own buttons over the page. It still draws a
 * fallback set on pages that bring none (its own offline page, an older
 * engine's UI); WindowControls.css hides that set whenever these exist. */

import { useEffect, useState } from "react";
import { drawsWindowButtons } from "../lib/platform";
import { Tooltip } from "./ui/Tooltip";
import "./WindowControls.css";

type WinCtl = {
  minimize?: () => void;
  toggleMaximize?: () => void;
  close?: () => void;
  isMaximized?: () => Promise<boolean>;
  onMaximizedChanged?: (cb: (isMax: boolean) => void) => unknown;
};

function winctl(): WinCtl | undefined {
  if (typeof window === "undefined") return undefined;
  return (window as unknown as { winctl?: WinCtl }).winctl;
}

/** Whether the window is maximized, as the shell says: asked once (a window
 * that opens maximized sends no change), then followed. */
export function useMaximized(on: boolean): boolean {
  const [max, setMax] = useState(false);
  useEffect(() => {
    if (!on) return;
    const w = winctl();
    let live = true;
    // An older shell has no query: it starts as Maximize, and the first
    // change puts it right.
    void Promise.resolve(w?.isMaximized?.())
      .then((m) => {
        if (live && typeof m === "boolean") setMax(m);
      })
      .catch(() => {});
    const off = w?.onMaximizedChanged?.((m) => {
      if (live) setMax(!!m);
    });
    return () => {
      live = false;
      if (typeof off === "function") off();
    };
  }, [on]);
  return max;
}

/** The three glyphs, 10 × 10, one pixel lines in the button's colour. */
function Glyph({ name }: { name: "min" | "max" | "restore" | "close" }) {
  return (
    <svg className="mf-wb-glyph" viewBox="0 0 10 10" width="10" height="10" aria-hidden="true">
      {name === "min" && <path d="M0 5.5h10" />}
      {name === "max" && <rect x=".5" y=".5" width="9" height="9" />}
      {name === "restore" && (
        <>
          <path d="M2.5 2.5V.5h7v7h-2" />
          <rect x=".5" y="2.5" width="7" height="7" />
        </>
      )}
      {name === "close" && <path d="M.5.5l9 9M9.5.5l-9 9" />}
    </svg>
  );
}

/** `show` decides outright (a pop-out's bar passes what it measured);
 * left out, the platform decides. */
export function WindowControls({ show }: { show?: boolean }) {
  // Evaluated once: the shell can't change platform mid-run.
  const [drawn] = useState(() => show ?? drawsWindowButtons());
  const max = useMaximized(drawn);
  if (!drawn) return null;
  const press = (fn: keyof Pick<WinCtl, "minimize" | "toggleMaximize" | "close">) => () => {
    try {
      winctl()?.[fn]?.();
    } catch {
      /* the window is going away */
    }
  };
  const maxLabel = max ? "Restore" : "Maximize";
  return (
    <div className="mf-winctl-app" role="group" aria-label="Window">
      <Tooltip label="Minimize">
        <button type="button" className="mf-wb mf-wb-min" aria-label="Minimize" onClick={press("minimize")}>
          <Glyph name="min" />
        </button>
      </Tooltip>
      <Tooltip label={maxLabel}>
        <button type="button" className="mf-wb mf-wb-max" aria-label={maxLabel} onClick={press("toggleMaximize")}>
          <Glyph name={max ? "restore" : "max"} />
        </button>
      </Tooltip>
      <Tooltip label="Close">
        <button type="button" className="mf-wb mf-wb-close" aria-label="Close" onClick={press("close")}>
          <Glyph name="close" />
        </button>
      </Tooltip>
    </div>
  );
}
