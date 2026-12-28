/** The quick schedule (SPEC §8.2, §8.4.1; newcomer judge N1): the same
 * fields in the three places a task is typed — the top box's "Schedule it…",
 * New's "Schedule it instead…" and Incoming › Scheduled's "+ Schedule a
 * task" (which opens New on them).
 *
 *   How often   Once · Every weekday · Every day  (· Fridays, when the task
 *               says "every Friday")
 *   On          a date, for Once only
 *   At          a time of day
 *
 * Once is the default, tonight at 21:00 while that is still ahead, else the
 * next whole hour. Words in the task set the fields ("tonight", "tomorrow
 * morning", "at 9", "every Friday"), and the button says the result before
 * anything is saved. Times are written in the person's own clock, the one
 * their browser's time box shows ("9:00 PM" or "21:00"), on the box and on
 * the button alike.
 *
 * Pure: no fetch, no React. `scheduleBody` is what POST /api/templates
 * stores (`{once}`, `{at, days}` or `{cron}`). */

export type ScheduleDays = "once" | "weekdays" | "daily" | "weekly";

export type ScheduleFields = {
  days: ScheduleDays;
  /** Local "HH:MM". */
  at: string;
  /** Once only: local "YYYY-MM-DD". */
  date?: string;
  /** Weekly only: 0 = Sunday … 6 = Saturday. */
  weekday?: number;
};

/** What the template stores. */
export type ScheduleBody = { once: string } | { at: string; days: "daily" | "weekdays" } | { cron: string };

/** How a time is written: "9:00 PM" or "21:00". */
export type ClockOpts = { now?: Date; h12?: boolean };

const DAY_NAMES = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];

/** Tests pin one clock; the app asks the browser. */
let clockOverride: boolean | null = null;
export function setClock12(v: boolean | null): void {
  clockOverride = v;
}

/** Whether this person's clock is the 12-hour one: what the browser's own
 * time box shows (en-US "11:00 PM", en-GB "23:00"). */
export function personH12(): boolean {
  if (clockOverride !== null) return clockOverride;
  try {
    const o = new Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions() as Intl.ResolvedDateTimeFormatOptions & { hourCycle?: string };
    if (typeof o.hour12 === "boolean") return o.hour12;
    return o.hourCycle === "h11" || o.hourCycle === "h12";
  } catch {
    return false;
  }
}

const pad2 = (n: number) => String(n).padStart(2, "0");

/** "21:00" → "9:00 PM" (12-hour) or "21:00"; anything else as typed. */
export function clockOf(at: string, h12: boolean = personH12()): string {
  const m = /^(\d{1,2}):(\d{2})$/.exec(String(at || "").trim());
  if (!m || Number(m[1]) > 23) return String(at || "").trim();
  const h = Number(m[1]);
  if (!h12) return pad2(h) + ":" + m[2];
  return (h % 12 || 12) + ":" + m[2] + (h < 12 ? " AM" : " PM");
}

/** A Date's local day as "YYYY-MM-DD". */
export function dayOf(d: Date): string {
  return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
}

function addDays(d: Date, n: number): Date {
  const x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  x.setDate(x.getDate() + n);
  return x;
}

/** The minute a Once runs, as a local Date (null when a half is missing). */
export function onceAt(s: ScheduleFields): Date | null {
  const d = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s.date || "");
  const t = /^(\d{1,2}):(\d{2})$/.exec(s.at || "");
  if (!d || !t) return null;
  return new Date(Number(d[1]), Number(d[2]) - 1, Number(d[3]), Number(t[1]), Number(t[2]));
}

/** Once at the next `h:m`: today while it is ahead, else tomorrow. */
function nextAt(h: number, m: number, now: Date): ScheduleFields {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate(), h, m);
  const day = today.getTime() > now.getTime() ? now : addDays(now, 1);
  return { days: "once", at: pad2(h) + ":" + pad2(m), date: dayOf(day) };
}

/** The default: Once, tonight at 21:00 while that is still ahead, else the
 * next whole hour (tomorrow, past 23:00). */
export function defaultSchedule(now: Date = new Date()): ScheduleFields {
  if (now.getHours() < 21) return { days: "once", at: "21:00", date: dayOf(now) };
  const next = new Date(now.getFullYear(), now.getMonth(), now.getDate(), now.getHours() + 1, 0);
  return { days: "once", at: pad2(next.getHours()) + ":00", date: dayOf(next) };
}

/** Switching How often keeps the time; Once gets a date (the next time
 * that clock comes round), Fridays keeps its day. */
export function withDays(s: ScheduleFields, days: ScheduleDays, now: Date = new Date()): ScheduleFields {
  if (days === "once") {
    const t = /^(\d{1,2}):(\d{2})$/.exec(s.at);
    return t ? nextAt(Number(t[1]), Number(t[2]), now) : defaultSchedule(now);
  }
  return { days, at: s.at, ...(days === "weekly" ? { weekday: s.weekday ?? 1 } : {}) };
}

function dayWord(date: string, at: string, now: Date): string {
  const today = dayOf(now);
  if (date === today) return Number(at.split(":")[0]) >= 17 ? "tonight" : "today";
  if (date === dayOf(addDays(now, 1))) return "tomorrow";
  const d = onceAt({ days: "once", date, at: "00:00" });
  if (!d) return "on " + date;
  const wd = d.toLocaleDateString("en-US", { weekday: "short" });
  const mon = d.toLocaleDateString("en-US", { month: "short" });
  return "on " + wd + " " + d.getDate() + " " + mon + (d.getFullYear() === now.getFullYear() ? "" : " " + d.getFullYear());
}

/** "Once tonight at 9:00 PM", "Every weekday at 9:00 AM", "Every day at
 * 21:30", "Fridays at 9:00 AM": the schedule as the button says it. */
export function scheduleWords(s: ScheduleFields, o: ClockOpts = {}): string {
  const now = o.now ?? new Date();
  const at = clockOf(s.at, o.h12 ?? personH12());
  if (s.days === "once") return "Once " + dayWord(s.date || dayOf(now), s.at, now) + " at " + at;
  if (s.days === "weekly") {
    const day = DAY_NAMES[s.weekday ?? 1] || "monday";
    return day[0].toUpperCase() + day.slice(1) + "s at " + at;
  }
  return (s.days === "daily" ? "Every day" : "Every weekday") + " at " + at;
}

/** The toast once it is saved (judge 7 newcomer 6): "Scheduled: tonight at
 * 9:00 PM", "Scheduled: every weekday at 21:00", in the person's clock. */
export function scheduledLine(s: ScheduleFields, o: ClockOpts = {}): string {
  const w = scheduleWords(s, o).replace(/^Once /, "");
  return "Scheduled: " + w[0].toLowerCase() + w.slice(1);
}

/** The label How often shows for a weekly schedule ("Every Friday"). */
export function weeklyLabel(weekday: number | undefined): string {
  const day = DAY_NAMES[weekday ?? 1] || "monday";
  return "Every " + day[0].toUpperCase() + day.slice(1);
}

/** What the template stores. */
export function scheduleBody(s: ScheduleFields): ScheduleBody {
  const [h, m] = (s.at || "0:0").split(":").map(Number);
  if (s.days === "once") return { once: (s.date || "") + "T" + pad2(h) + ":" + pad2(m) };
  if (s.days === "weekly") return { cron: `${m} ${h} * * ${s.weekday ?? 1}` };
  return { at: pad2(h) + ":" + pad2(m), days: s.days === "weekdays" ? "weekdays" : "daily" };
}

/** Why it can't be saved yet ("" when it can): a Once behind the clock,
 * a time that isn't one. */
export function scheduleProblem(s: ScheduleFields, now: Date = new Date()): string {
  if (!/^([01]?\d|2[0-3]):[0-5]\d$/.test(s.at || "")) return "Pick a time.";
  if (s.days !== "once") return "";
  const at = onceAt(s);
  if (!at) return "Pick a day.";
  return at.getTime() <= now.getTime() ? "Pick a day and time that are still ahead." : "";
}

// --------------------------------------------------------------------------- //
// Words in the task
// --------------------------------------------------------------------------- //

export type ScheduleCue = {
  /** repeat: "every Friday"; once: "tonight", "tomorrow morning"; time: only
   * "at 9" (it sets the time, never the place a task goes). */
  kind: "repeat" | "once" | "time";
  fields: ScheduleFields;
  /** The task without the words that said when. */
  prompt: string;
};

const DAYS_RE = DAY_NAMES.join("|");
const PART = "(?:\\s+(?:in\\s+the\\s+)?(morning|afternoon|evening|night))?";
const TIME_IN = "(?:\\s+at\\s+(\\d{1,2})(?::(\\d{2}))?\\s*(am|pm)?\\b)?";
const REPEAT_RE = new RegExp(`\\b(?:(?:every|each)\\s+(day|weekday|morning|evening|night|week|${DAYS_RE})s?|on\\s+(${DAYS_RE})s)\\b` + PART + TIME_IN, "i");
const ONCE_RE = new RegExp(`\\b(tonight|tomorrow|this\\s+(?:morning|afternoon|evening)|today(?=\\s+at\\s+\\d))\\b` + PART + TIME_IN, "i");
/** "at 9" at the end or before a day word; "at 9:30" and "5pm" anywhere. A
 * bare number elsewhere ("look at 3 failing tests") is not a time. */
const TIME_RES = [
  /\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?=\s*$|\s*[.,;!?)]|\s+(?:tonight|today|tomorrow|this|every|each|on)\b)/i,
  /\bat\s+(\d{1,2}):(\d{2})\s*(am|pm)?\b/i,
  /\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b/i,
];

const PART_AT: Record<string, number> = { morning: 9, afternoon: 14, evening: 18, night: 21, tonight: 21 };

/** An hour said with a part of the day: "tonight at 9" is 21:00. */
function hourFor(h: number, ap: string, part: string): number {
  if (ap === "pm" && h < 12) return h + 12;
  if (ap === "am") return h === 12 ? 0 : h;
  if (h < 12 && (part === "evening" || part === "night" || part === "tonight" || (part === "afternoon" && h <= 7))) return h + 12;
  return h;
}

type Clock = { h: number; m: number } | null;

function clockFrom(hs: string | undefined, ms: string | undefined, ap: string | undefined, part: string): Clock {
  if (!hs) return null;
  const h = hourFor(Number(hs), (ap || "").toLowerCase(), part);
  const m = Number(ms || "0");
  return h <= 23 && m <= 59 ? { h, m } : null;
}

function tidy(s: string): string {
  const t = s
    .replace(/\s{2,}/g, " ")
    .replace(/\s+([.,;!?])/g, "$1")
    .replace(/^[\s,;:\u2014-]+|[\s,;:\u2014-]+$/g, "")
    .trim();
  return t ? t[0].toUpperCase() + t.slice(1) : t;
}

/** The schedule a task's words say, or null. "every Friday" repeats;
 * "tonight", "tomorrow morning", "this evening", "today at 3" run once;
 * "at 9" alone sets the time (Once at the next 9:00). The prompt is the task
 * without those words. */
export function scheduleFromText(text: string, now: Date = new Date()): ScheduleCue | null {
  let rest = String(text || "");
  if (!rest.trim()) return null;
  const cut = (m: RegExpExecArray) => {
    rest = rest.slice(0, m.index) + " " + rest.slice(m.index + m[0].length);
  };
  const timeAlone = (part: string): Clock => {
    for (const re of TIME_RES) {
      const t = re.exec(rest);
      if (t) {
        cut(t);
        return clockFrom(t[1], t[2], t[3], part);
      }
    }
    return null;
  };

  const r = REPEAT_RE.exec(rest);
  if (r) {
    const unit = (r[1] ?? r[2]).toLowerCase();
    const part = (r[3] || (unit in PART_AT ? unit : "")).toLowerCase();
    cut(r);
    const clock = clockFrom(r[4], r[5], r[6], part) ?? timeAlone(part) ?? { h: PART_AT[part] ?? 9, m: 0 };
    const at = pad2(clock.h) + ":" + pad2(clock.m);
    const day = DAY_NAMES.indexOf(unit);
    const fields: ScheduleFields =
      day >= 0 ? { days: "weekly", at, weekday: day } : unit === "week" ? { days: "weekly", at, weekday: 1 } : unit === "weekday" ? { days: "weekdays", at } : { days: "daily", at };
    return { kind: "repeat", fields, prompt: tidy(rest) || tidy(text) };
  }

  const o = ONCE_RE.exec(rest);
  if (o) {
    const word = o[1].toLowerCase().replace(/\s+/g, " ");
    // "today at 3" is the afternoon's 3, as "this afternoon at 3" is.
    const part = (o[2] || (word === "tonight" ? "tonight" : word.startsWith("this ") ? word.slice(5) : word === "today" ? "afternoon" : "")).toLowerCase();
    cut(o);
    const clock = clockFrom(o[3], o[4], o[5], part) ?? timeAlone(part) ?? { h: PART_AT[part] ?? 9, m: 0 };
    const tomorrow = word === "tomorrow";
    const day = tomorrow ? addDays(now, 1) : now;
    let fields: ScheduleFields = { days: "once", at: pad2(clock.h) + ":" + pad2(clock.m), date: dayOf(day) };
    // "tonight at 8" said at 21:00: the next 20:00, tomorrow.
    if (!tomorrow && (onceAt(fields)?.getTime() ?? 0) <= now.getTime()) fields = nextAt(clock.h, clock.m, now);
    return { kind: "once", fields, prompt: tidy(rest) || tidy(text) };
  }

  const t = timeAlone("");
  if (t) return { kind: "time", fields: nextAt(t.h, t.m, now), prompt: tidy(rest) || tidy(text) };
  return null;
}
