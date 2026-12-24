/** The one modal every extension's dialog surfaces share (store DialogName
 * "extension"; the target string "<ext>:<surface>[:<ref>]" rides in
 * dialogTarget). Standard modal anatomy — the shared <Modal> shell (Escape and
 * backdrop-press close), a panel, a .ws-head with a close button — around
 * a body the extension renders into a host-owned keep-alive container. The
 * body is adopted (appendChild) while THIS target stays open and disposed on
 * close: dialogs are transient, unlike panes. */

import { useEffect, useRef, useSyncExternalStore } from "react";
import { useUi } from "../state/store";
import { Modal } from "../components/Modal";
import {
  extDialogView,
  hostVersion,
  mountExtDialog,
  releaseDialogTarget,
  retryExtSurface,
  subscribeHost,
} from "./host";
import { ExtSurfaceError } from "./ExtPaneBody";
import { Icon } from "../icons";

export function ExtensionDialog() {
  const open = useUi((s) => s.openDialog === "extension");
  const target = useUi((s) => s.dialogTarget);
  const closeDialog = useUi((s) => s.closeDialog);
  // Re-render on host changes: activation finishing, setTitle, errors.
  useSyncExternalStore(subscribeHost, hostVersion);
  const bodyRef = useRef<HTMLDivElement | null>(null);

  // Adopt the keep-alive body for as long as this target stays open. The
  // cleanup detaches AND releases (disposes) the runtime — the one surface
  // kind where unmount and dispose coincide, because closing a dialog is the
  // explicit close. Extensions needing sticky dialog state keep it in module
  // state (the explorer tree cache pattern), not in the DOM.
  useEffect(() => {
    if (!open || !target) return;
    const el = bodyRef.current;
    const detach = el ? mountExtDialog(target, el) : undefined;
    return () => {
      detach?.();
      releaseDialogTarget(target);
    };
  }, [open, target]);

  if (!open || !target) return null;

  const view = extDialogView(target);
  return (
    <Modal id="ext-dialog" onClose={closeDialog}>
      <div id="ext-dialog-panel">
        <div className="ws-head">
          <h2>{view.title || view.label}</h2>
          <button type="button" id="ext-dialog-close" className="dlg-close" aria-label="Close" title="Close" onClick={closeDialog}>
            <Icon name="x" size={16} />
          </button>
        </div>
        <div id="ext-dialog-body">
          {view.status === "loading" && (
            <p className="ext-surface-status muted">Loading {view.label}…</p>
          )}
          {view.status === "error" && (
            <ExtSurfaceError
              label={view.label}
              error={view.error}
              onRetry={() => retryExtSurface(target, "dialog")}
            />
          )}
          {/* The adoption target keeps NO React children — the extension's DOM
              is appended imperatively, and React must never reconcile around
              nodes it does not own. */}
          <div className="ext-surface-mount" ref={bodyRef} />
        </div>
      </div>
    </Modal>
  );
}
