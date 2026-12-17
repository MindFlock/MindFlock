/** Saved routes as a file (docs/flights.md "Sharing a route"): Export writes
 * the routes you pick into one `.mindflock-route.json`, Import adds the routes
 * of a file, or of an https link to one, as new saved routes. The server does
 * the work (`core/flight_share.py`: what is left out of a file, what changes
 * on the way in); this is the browser's half and the words. */

import { api } from "../api/client";
import type { FlightPlan } from "./flights";
import { refreshFlights } from "./flightsApi";

export const ROUTE_FILE_SUFFIX = ".mindflock-route.json";

export interface RouteFile {
  mindflock_routes: number;
  routes: Array<{ name?: string }>;
}

export interface ImportResult {
  plans: Array<FlightPlan & { notes?: string[] }>;
  errors: Array<{ name: string; error: string; field: string }>;
}

/** What the download is called: the route's name when the file holds one. */
export function routeFileName(doc: Pick<RouteFile, "routes">): string {
  const routes = doc.routes || [];
  if (routes.length !== 1) return "mindflock-routes" + ROUTE_FILE_SUFFIX;
  const slug = (routes[0].name || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
  return (slug || "route") + ROUTE_FILE_SUFFIX;
}

/** What an import did, as the lines to show: one per route added (with what
 * changed on the way in), then one per route that was skipped. */
export function importLines(res: ImportResult): Array<{ text: string; error?: boolean }> {
  return [
    ...res.plans.map((p) => ({ text: ["Added “" + p.name + "”.", ...(p.notes || [])].join(" ") })),
    ...res.errors.map((e) => ({ text: "Skipped “" + e.name + "”: " + e.error, error: true })),
  ];
}

/** Whether what was typed is a link the server will read. */
export const isRouteLink = (text: string): boolean => /^https:\/\/\S+$/i.test(text.trim());

export async function fetchRouteFile(ids: readonly string[]): Promise<RouteFile> {
  return api<RouteFile>("/api/flights/plans/export?ids=" + ids.map(encodeURIComponent).join(","));
}

/** Export: fetch the file and hand it to the browser as a download. Resolves
 * to the file's name. */
export async function downloadRoutes(ids: readonly string[]): Promise<string> {
  const doc = await fetchRouteFile(ids);
  const name = routeFileName(doc);
  const url = URL.createObjectURL(new Blob([JSON.stringify(doc, null, 2) + "\n"], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return name;
}

async function importBody(body: { file: unknown } | { url: string }): Promise<ImportResult> {
  const d = await api<ImportResult>("/api/flights/plans/import", { json: body });
  void refreshFlights();
  return { plans: d?.plans || [], errors: d?.errors || [] };
}

/** Import the routes of a file the person picked. */
export async function importRouteFile(file: Pick<File, "text" | "name">): Promise<ImportResult> {
  let doc: unknown;
  try {
    doc = JSON.parse(await file.text());
  } catch {
    throw new Error("“" + file.name + "” is not a MindFlock route file");
  }
  return importBody({ file: doc });
}

/** Import the routes behind an https link (the server reads it). */
export const importRouteLink = (url: string): Promise<ImportResult> => importBody({ url: url.trim() });
