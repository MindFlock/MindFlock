/** Notifications to the iPhone app (backend/web/addons/notify_app.py,
 * core/push_sender.py; docs/web-api.md, `GET /api/mobile/push`): what
 * Settings › Your phone and the Notifications matrix read. Never a key,
 * token or push address: the server sends none. */

import { api } from "./client";

/** One paired phone as the push status lists it. */
export interface PushPhone {
  phone_id: string;
  name: string;
  /** It has notification keys here (paired from the app with them). */
  push: boolean;
  /** Its notifications are held until the app opens on it again. */
  held: boolean;
  /** The phone and this computer speak different versions of the
   * notification code. */
  version_message: boolean;
  /** When a notification for it last went out (epoch seconds). */
  last_ok_at: number | null;
  /** One plain sentence, or "". */
  last_problem: string;
}

/** GET /api/mobile/push. */
export interface PushStatus {
  /** The setting `notifications.app_push`. */
  on: boolean;
  /** A usable relay address is known. */
  relay_set: boolean;
  /** One sentence when the address set is refused, else "". */
  relay_problem: string;
  /** One sentence while another MindFlock on this computer sends, else "". */
  elsewhere: string;
  phones: PushPhone[];
}

/** POST /api/mobile/push/test's answer. */
export interface PushTest {
  ok: boolean;
  result: string;
  problem: string;
}

export const getPushStatus = () => api<PushStatus>("/api/mobile/push");

export const sendPushTest = (phoneId: string) => api<PushTest>("/api/mobile/push/test", { json: { phone_id: phoneId } });

/** The words beside Send a test once it answered: the server's own sentence
 * when it failed, else that the notification is on its way. */
export function testResultWords(r: PushTest | null, err: string): string {
  if (err) return err;
  if (!r) return "";
  if (r.ok) return "Sent. Look at your phone.";
  return r.problem || "It didn't go.";
}

/** What the app's notifications are doing, in one plain line (Settings ›
 * Your phone). No address yet is the normal state of 1.0 (none ships), so
 * it is said calmly, never as an error. */
export function pushStateLine(s: PushStatus | null): string {
  if (!s) return "";
  if (!pushSetUp(s)) return "Notifications to the app aren't set up yet";
  if (!s.on) return "Off: nothing is sent to the app";
  if (!s.relay_set) return s.relay_problem;
  if (s.elsewhere) return s.elsewhere;
  return "On: the app gets notifications even when it is closed";
}

/** Whether an address was set at all (a refused one included): until then
 * nothing can be sent, and that is no one's problem. */
export function pushSetUp(s: PushStatus | null): boolean {
  return !!s && (s.relay_set || !!s.relay_problem);
}

/** The words for one phone: `help`, its row's one short line (when a
 * notification last went), and `note`, a whole sentence shown in full
 * under the row (the version message, or its last problem). `rel` turns
 * epoch seconds into "5 minutes ago". Before an address is set (`setUp`
 * false) only the version message: a phone's state means nothing while
 * nothing can be sent. */
export function phonePushWords(p: PushPhone, rel: (ts: number) => string, setUp = true): { help: string; note: string } {
  if (p.version_message) return { help: "Not getting notifications", note: VERSION_MESSAGE };
  if (!setUp) return { help: "", note: "" };
  const help = p.last_ok_at ? "Last notification sent " + rel(p.last_ok_at) : p.push ? "No notification sent yet" : "Not getting notifications";
  return { help, note: p.last_problem };
}

/** relay/mindflock_relay/e2e.py MSG_VERSION, the words CONTRACT §2.7 gives
 * the computer's end. */
export const VERSION_MESSAGE =
  "This phone and this computer use different versions of MindFlock's notification code. Update the older one, then pair again to get notifications.";

/** relay/mindflock_relay/disclosure.py, word for word (TITLE, then
 * WHAT_THE_RELAY_SEES). tests/unit/test_notify_app_screen.py fails when
 * either drifts. */
export const RELAY_SEES_TITLE = "What the push relay sees";

export const RELAY_SEES =
  "Apple delivers notifications to an iPhone app only from a server that holds the app maker's key, and your computer cannot hold it. So MindFlock runs one small push relay between your computer and Apple. When you pair your phone, your computer and your phone make a key that only the two of them have. Your computer locks each notification with that key; the relay hands the locked note to Apple, and only your phone and your computer can open it. The relay never sees a session name, a headline, code, or anything else you or your agents wrote. It keeps your phone's push addresses from Apple (with a random label for each Live Activity), whether the app is a test build, a check value that lets it recognise calls from your computer (your key cannot be worked out from it), and when these were registered and last used. For each notification it sees the kind of card (such as \"asks you\" or \"ready to review\"), the time, and the locked note's size, rounded up to one of four sizes; for a Live Activity, whether it starts, updates or ends, and the size of each locked part, rounded up to one of three sizes. Its log has one line for each call: which call it was, the kind of card, the result, how long it took and the time, with no internet address, push address, label or check value, so no line points to your phone; the relay deletes its log files after 14 days. Like any server, it sees the internet address your computer and phone call from: it uses it only to limit how often one address can call and how many of its calls run at once, and to notice a proxy that is set up wrong; it never writes it down, and forgets it about an hour after its last call, or about a day after a phone last registered from it. Apple sees what the relay sends it. Your answers go straight from your phone to your computer, never through the relay. A push address is deleted when Apple says it no longer works, and at the latest after 30 days without use. The relay's code is published, so you can read it or run your own.";
