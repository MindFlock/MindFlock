// Notify addon frontend: desktop notifications for session events.
//
// The reference implementation of the generic addon-module contract
// (docs/extensions.md): this file is the descriptor's `module` URL;
// core/slots.js imports it, then calls
// window.mindflockAddons[<addon id>].init(ctx) with:
//   ctx.descriptor — this addon's FrontendDescriptor (id, label, api_base…)
//   ctx.addon      — {id, label} of the owning addon
//   ctx.events     — window.mindflock.events (subscribe/lastSeq/connected)
//   ctx.sessions   — window.mindflock.sessions() snapshot accessor (optional)
//   ctx.toast      — window.mindflock.toast when the SPA provides one (optional)
//
// Behavior: an On/Off toggle in the addon's sidebar bar (state persisted in
// localStorage). Notification permission is requested lazily — only when the
// user first turns it on. The event → notification rules come from
// GET /api/notify/config; a shown notification carries the session title and
// clicking it focuses this tab and opens that session.

const STORE_KEY = "mindflock.notify.enabled";
// At most one notification per (session, RULE) per 5s — keyed by rule id, not
// by event name, matching _DEDUPE_SECONDS in backend/web/addons/notify.py.
// Three rules ride session.activity_changed (needs_input, usage_limit, and
// formerly session_idle); an event-keyed window let whichever matched first
// swallow the rest, and since the same key is the Notification `tag`, a later
// rule's popup also replaced a still-visible earlier one.
const DEDUPE_MS = 5000;
// The rules whose event has a card in Needs you: a click lands on the card
// (SPEC §6.6), not on the session.
const CARD_RULES = ["needs_input", "todo_review_ready", "session_offline"];
// The rules failed to load (the server still booting, a blip): try again on
// the next event, and on a timer this often, until they arrive.
const RULES_RETRY_MS = 30000;

function isEnabled() {
  try {
    return localStorage.getItem(STORE_KEY) === "1";
  } catch (e) {
    return false;
  }
}

function setEnabled(on) {
  try {
    localStorage.setItem(STORE_KEY, on ? "1" : "0");
  } catch (e) {
    /* private mode: the toggle just won't persist */
  }
}

// The rules, or null when they could not be read — so a failed fetch is told
// apart from a server with no rules, and never wipes rules already loaded.
async function fetchRules(apiBase) {
  try {
    const r = await fetch((apiBase || "/api/notify") + "/config");
    if (!r.ok) throw new Error(String(r.status));
    return (await r.json()).rules || [];
  } catch (e) {
    console.warn("notify addon: config fetch failed", e);
    return null;
  }
}

// A rule matches when the event name is equal and its old/new constraints
// (null = any value) hold against the envelope.
function ruleMatches(rule, env) {
  if (matchesOne(rule, env)) return true;
  // A rule may ALSO match other events (needs_input: session.question, a
  // question asked in plain words) — the server's _matches honours the same
  // list, exposed on GET /api/notify/config.
  const also = Array.isArray(rule.also) ? rule.also : [];
  return also.some((r) => matchesOne(r, env));
}

function matchesOne(rule, env) {
  if (!rule || rule.event !== env.event) return false;
  if (rule.old != null && rule.old !== env.old) return false;
  if (rule.new != null && rule.new !== env.new) return false;
  return true;
}

// The envelope carries the RAW session title; the user reads the name in the
// sidebar — which is the rename if there is one, and otherwise the pipeline
// label ("(tix) add-dark-mode/sc-12345"), NOT the machine slug the event
// carries. A notification naming a window nobody can find in the rail is the
// one mistake this channel cannot make, so it asks the app for the name rather
// than deriving a second opinion: window.mindflock.displayName is the sidebar's
// own resolver (frontend/src/lib/windowName.ts).
//
// Read at fill time, not cached, so a rename made after this page loaded still
// names the notification the way the tab does. The alias fallback below is what
// answers on a page where the bundle has not published the bridge (an older
// build, or an event arriving before first paint).
function sessionLabel(title) {
  let name = "";
  try {
    const named = window.mindflock && window.mindflock.displayName;
    if (typeof named === "function") {
      const shown = named(title);
      if (typeof shown === "string" && shown) name = shown;
    }
  } catch (e) {
    /* the bridge is optional by construction */
  }
  if (!name) {
    try {
      const aliases = JSON.parse(localStorage.getItem("mf_aliases") || "{}");
      const alias = aliases && aliases[title];
      if (typeof alias === "string" && alias) name = alias;
    } catch (e) {
      /* unreadable storage: fall back to the raw title */
    }
  }
  if (!name) name = title || "session";
  // Prefix the sidebar's slot number ("[3] name") so the notification points
  // at a row you can find at a glance — the same 1-9 the rail shows, resolved
  // by the app at fill time so drag reorders and filters are already applied.
  // Feature-detected like displayName: an older bundle simply has no slots.
  try {
    const slot = window.mindflock && window.mindflock.slotNumber;
    if (typeof slot === "function") {
      const n = slot(title);
      if (typeof n === "string" && n) return "[" + n + "] " + name;
    }
  } catch (e) {
    /* slots are a garnish, never the meal */
  }
  return name;
}

// {session} -> the window's display name; {detail} -> env.data.detail, the
// human sentence an emitter wrote for exactly this (the zone events:
// "blocked 3 edits to config.toml", "blocked an edit outside the green
// zone(s): src/x.py"), empty when absent. The twin of notify.py
// `_fill` — keep the two in step.
function fill(template, env) {
  const data = env && env.data && typeof env.data === "object" ? env.data : {};
  const detail = data.detail == null ? "" : String(data.detail);
  const title = data.title == null ? "" : String(data.title);
  return String(template || "")
    .replace(/\{session\}/g, () => sessionLabel(env.session))
    .replace(/\{title\}/g, () => title)
    .replace(/\{detail\}/g, () => detail);
}

window.mindflockAddons = window.mindflockAddons || {};
window.mindflockAddons.notify = {
  init(ctx) {
    // This module has no visible surface of its own anymore — the on/off toggle
    // lives in Settings → Notifications (app.js). Here we
    // just subscribe to the event bus and expose enable/disable/state so those
    // UIs drive the same flow, staying in sync via the "mf-notify-state" event.

    // When the Notification API is missing (most commonly a plain-http origin —
    // browsers gate it to secure contexts, and MindFlock's default serving mode
    // is http over tailscale/LAN) or the event bus never came up, expose an
    // "unsupported" state with the reason WHY, so the bell/Settings toggles can
    // render themselves disabled with an explanatory tooltip.
    const supported = "Notification" in window;
    const busOk = !!(ctx && ctx.events && typeof ctx.events.subscribe === "function");
    if (!supported || !busOk) {
      const why = !supported
        ? (window.isSecureContext
            ? "This browser has no desktop-notification support"
            : "Desktop notifications need a secure origin — open MindFlock via HTTPS or localhost")
        : "Live event stream unavailable — reload the page";
      console.warn("notify addon:", why);
      window.mindflockAddons.notify.supported = false;
      window.mindflockAddons.notify.unavailableReason = why;
      window.mindflockAddons.notify.state = () => "unsupported";
      return;
    }

    const DESKTOP_OWNED = new Set(["device.join_requested", "peer.link_added", "update.available", "session.question", "run.unattended_failed"]);
    // The desktop app owns a session's ask too: a dialog (activity → clarify)
    // and a question in a reply (lib/desktopNotify.ts, "[3] name needs you").
    // Only the clarify move of activity_changed — usage_limit rides it too.
    const desktopOwned = (env) =>
      DESKTOP_OWNED.has(env.event) || (env.event === "session.activity_changed" && env.new === "clarify");
    const lastShown = new Map(); // "session|event" -> ts of last notification
    let rules = [];
    let rulesLoaded = false;
    let rulesLoading = null;
    let retryTimer = null;
    let subscribed = false;

    // Load the rules once at a time. Until a fetch succeeds, keep trying every
    // RULES_RETRY_MS while notifications are on — start() used to keep the
    // empty list from a failed first fetch, so the toggle read On and nothing
    // ever popped until a reload.
    function loadRules() {
      if (!rulesLoading) {
        rulesLoading = fetchRules(ctx.descriptor && ctx.descriptor.api_base).then((got) => {
          rulesLoading = null;
          if (got) {
            rules = got;
            rulesLoaded = true;
          } else if (!retryTimer && isEnabled()) {
            retryTimer = setTimeout(() => {
              retryTimer = null;
              if (!rulesLoaded && isEnabled()) loadRules();
            }, RULES_RETRY_MS);
          }
          return rules;
        });
      }
      return rulesLoading;
    }

    function onEvent(env) {
      if (!isEnabled() || Notification.permission !== "granted") return;
      // /api/events replays a backlog (~100 envelopes) on every (re)connect —
      // page refresh or server restart. Skip those, or each reload re-pops a
      // desktop notification for stale clarify/PR/budget history. Mirrors the
      // in-app toast guard in app.js (feature-detected so an older core/events.js
      // that lacks isReplay can't break notifications entirely).
      if (ctx.events && typeof ctx.events.isReplay === "function" && ctx.events.isReplay(env)) return;
      // The desktop app raises its own OS notification for these
      // (frontend/src/lib/desktopNotify.ts) — don't pop a second one.
      if (window.mfnotify && desktopOwned(env)) return;
      // Looking at the app: the in-app toast says it, and an OS popup beside
      // it is a second copy (the desktop path skips the same way).
      if (typeof document !== "undefined" && typeof document.hasFocus === "function" && document.hasFocus()) return;
      // No rules yet: fetch them now and judge this event by them.
      if (!rulesLoaded) {
        loadRules().then(() => {
          if (rulesLoaded) show(env);
        });
        return;
      }
      show(env);
    }

    function show(env) {
      for (const rule of rules) {
        if (rule.enabled === false) continue;  // user muted this rule
        if (!ruleMatches(rule, env)) continue;
        // Another rule tells this one (a failed unattended run is told by
        // unattended_failed, not again as "a route finished") — the server's
        // _own_push twin.
        const covered = env.data && env.data.covered_by;
        if (covered && covered !== rule.id) continue;
        // A quiet item (schedules missed while this device was away) is
        // listed, never shown as a notification.
        if (env.data && env.data.quiet) continue;
        // One per RUN for unattended_failed: its items without a session
        // (a missed schedule, a ticket) would all share "|unattended_failed".
        const key = rule.id === "unattended_failed" && env.data && env.data.key
          ? "unattended:" + env.data.key + "|" + rule.id
          : env.session + "|" + rule.id;
        const now = Date.now();
        if (now - (lastShown.get(key) || 0) < DEDUPE_MS) continue;
        lastShown.set(key, now);
        try {
          const n = new Notification(fill(rule.title, env), {
            body: fill(rule.body, env),
            tag: key, // replaces a still-visible older one for the same key
            icon: "/logo.png", // static/ is mounted at "/" (see server.py)
          });
          n.onclick = () => {
            try {
              window.focus();
            } catch (e) {
              /* some platforms refuse programmatic focus */
            }
            // A rule about something that has a card opens Needs you on
            // that session's card; any other opens the session. Both go
            // through the app's own doors (window.mindflock.openNeedsYou and
            // openSession, lib/windowName.ts) — feature-detected: an older
            // bundle opens the session, or only focuses the tab.
            try {
              const mf = window.mindflock || {};
              const card = CARD_RULES.indexOf(rule.id) !== -1 && typeof mf.openNeedsYou === "function";
              const open = card ? mf.openNeedsYou : mf.openSession;
              if (typeof open === "function" && env.session) open(env.session);
            } catch (e) {
              /* the bridge is optional by construction */
            }
            n.close();
          };
        } catch (e) {
          console.warn("notify addon: Notification failed", e);
        }
      }
    }

    async function start() {
      if (!rulesLoaded) await loadRules();
      if (!subscribed) {
        ctx.events.subscribe("*", onEvent);
        subscribed = true;
      }
    }

    // Current tri-state for any UI showing the toggle (sidebar bar + Settings).
    function state() {
      if (Notification.permission === "denied") return "blocked";
      return isEnabled() ? "on" : "off";
    }
    // Broadcast so every mirror (bar button, Settings toggle) repaints together.
    function announce() {
      try {
        document.dispatchEvent(
          new CustomEvent("mf-notify-state", { detail: { state: state() } })
        );
      } catch (e) {
        /* CustomEvent unsupported — mirrors just won't auto-sync */
      }
    }
    // Turn on: request permission on first enable, subscribe, persist. Returns
    // the resulting state. Shared by the bar button and the Settings screen.
    async function enable() {
      const perm =
        Notification.permission === "granted"
          ? "granted"
          : await Notification.requestPermission();
      if (perm !== "granted") {
        if (typeof ctx.toast === "function") ctx.toast("Notifications are blocked by the browser", { error: true });
        announce();
        return state();
      }
      setEnabled(true);
      await start();
      announce();
      return state();
    }
    function disable() {
      setEnabled(false);
      announce();
      return state();
    }

    // Re-pull the rules (with their enabled/muted state) so a per-rule toggle
    // in Settings takes effect immediately, without a page reload.
    async function refreshRules() {
      const got = await fetchRules(ctx.descriptor && ctx.descriptor.api_base);
      if (got) {
        rules = got;
        rulesLoaded = true;
      }
    }

    // Public API so app.js (the bell dropdown + Settings → Notifications) can
    // drive the same flow.
    window.mindflockAddons.notify.enable = enable;
    window.mindflockAddons.notify.disable = disable;
    window.mindflockAddons.notify.refreshRules = refreshRules;
    window.mindflockAddons.notify.state = state;
    window.mindflockAddons.notify.supported = true;

    // Enabled on a previous visit: resume silently. (Permission was granted
    // back then; if it has been revoked since, onEvent's check keeps us quiet.)
    if (isEnabled()) start();
  },
};
