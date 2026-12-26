/** Paired phones (backend/web/core/mobile_access.py, docs/web-api.md
 * "Paired phones"): the switch that makes each phone sign in on its own, and
 * the list of phones that did. */

import { api } from "./client";

/** GET/PUT /api/mobile/pairing. `enabled` is the person's switch
 * (`general.phone_pairing`, this device only); `live` is whether it is in
 * force — the switch AND the sign-in gate are on. */
export interface PairingState {
  enabled: boolean;
  live: boolean;
  auth_enabled: boolean;
  phones: number;
  ttl_s: number;
}

/** One row of GET /api/mobile/phones. Times are epoch seconds. */
export interface PairedPhone {
  id: string;
  name: string;
  created: number;
  last_seen: number;
  via: "ticket" | "old-link";
  /** "app": paired from the iPhone app; "browser": the phone page. */
  kind?: "app" | "browser";
  this?: boolean;
}

export interface PhonesList {
  pairing: boolean;
  phones: PairedPhone[];
  this: string | null;
  old_link: boolean;
}

export const getPairing = () => api<PairingState>("/api/mobile/pairing");

export const setPairing = (enabled: boolean) =>
  api<PairingState>("/api/mobile/pairing", { method: "PUT", json: { enabled } });

export const listPhones = () => api<PhonesList>("/api/mobile/phones");

export const renamePhone = (id: string, name: string) =>
  api<{ ok: boolean; phone: PairedPhone }>("/api/mobile/phones/" + encodeURIComponent(id) + "/rename", {
    json: { name },
  });

export const revokePhone = (id: string) =>
  api<{ ok: boolean }>("/api/mobile/phones/" + encodeURIComponent(id) + "/revoke", { method: "POST" });
