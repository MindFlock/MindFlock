/** The quick schedule (newcomer judge N1): Once by default, tonight or the
 * next whole hour; the task's words set the fields; one clock format, the
 * person's own, on the time box and on the button. */
import { afterEach, describe, expect, it } from "vitest";
import {
  clockOf,
  defaultSchedule,
  scheduleBody,
  scheduleFromText,
  scheduleProblem,
  scheduleWords,
  setClock12,
  withDays,
} from "../components/work/quickSchedule";
import { code } from "./sourceText";

// Saturday 26 December 2026, 15:20 local.
const NOW = new Date(2026, 11, 26, 15, 20);

afterEach(() => setClock12(null));

describe("the default is Once", () => {
  it("tonight at 21:00 while it is ahead, else the next whole hour", () => {
    expect(defaultSchedule(NOW)).toEqual({ days: "once", at: "21:00", date: "2026-12-26" });
    expect(defaultSchedule(new Date(2026, 11, 26, 21, 5))).toEqual({ days: "once", at: "22:00", date: "2026-12-26" });
    // Past 23:00 the next whole hour is tomorrow's midnight.
    expect(defaultSchedule(new Date(2026, 11, 26, 23, 40))).toEqual({ days: "once", at: "00:00", date: "2026-12-27" });
    expect(scheduleWords(defaultSchedule(NOW), { now: NOW, h12: true })).toBe("Once tonight at 9:00 PM");
  });

  it("switching How often keeps the time; Once gets the next day that time comes round", () => {
    const daily = withDays(defaultSchedule(NOW), "daily", NOW);
    expect(daily).toEqual({ days: "daily", at: "21:00" });
    expect(withDays({ days: "daily", at: "09:00" }, "once", NOW)).toEqual({ days: "once", at: "09:00", date: "2026-12-27" });
  });
});

describe("one clock: the person's own", () => {
  it("writes the time the way the browser's time box draws it", () => {
    expect(clockOf("23:00", true)).toBe("11:00 PM");
    expect(clockOf("00:30", true)).toBe("12:30 AM");
    expect(clockOf("23:00", false)).toBe("23:00");
    expect(clockOf("9:05", false)).toBe("09:05");
    setClock12(true);
    expect(scheduleWords({ days: "daily", at: "23:00" }, { now: NOW })).toBe("Every day at 11:00 PM");
    setClock12(false);
    expect(scheduleWords({ days: "daily", at: "23:00" }, { now: NOW })).toBe("Every day at 23:00");
  });

  it("the button and the row say the schedule through scheduleWords, never a clock of their own", () => {
    const win = code("components/work/NewWorkWindow.tsx");
    expect(win).toContain("{scheduleWords(sched)} <Kbd>↵</Kbd>");
    expect(code("components/work/WorkBox.tsx")).toContain("detail: scheduleWords(opts.schedule ?? defaultSchedule())");
  });
});

describe("words in the task set it", () => {
  const at = (t: string) => scheduleFromText(t, NOW);
  it("tonight, tomorrow morning, this evening, today at 3", () => {
    expect(at("Update the dependencies tonight")).toEqual({ kind: "once", fields: { days: "once", at: "21:00", date: "2026-12-26" }, prompt: "Update the dependencies" });
    expect(at("tonight at 11 rebuild the index")?.fields).toEqual({ days: "once", at: "23:00", date: "2026-12-26" });
    expect(at("Run the migrations tomorrow morning")).toEqual({ kind: "once", fields: { days: "once", at: "09:00", date: "2026-12-27" }, prompt: "Run the migrations" });
    expect(at("tomorrow at 7 pull main")?.fields).toEqual({ days: "once", at: "07:00", date: "2026-12-27" });
    expect(at("clean the logs this evening")?.fields).toEqual({ days: "once", at: "18:00", date: "2026-12-26" });
    expect(at("today at 4 tidy the readme")?.fields).toEqual({ days: "once", at: "16:00", date: "2026-12-26" });
  });

  it("\"tonight at 8\" said after 20:00 is tomorrow's 20:00, never a time behind the clock", () => {
    const late = new Date(2026, 11, 26, 21, 30);
    expect(scheduleFromText("tonight at 8 run the report", late)?.fields).toEqual({ days: "once", at: "20:00", date: "2026-12-27" });
  });

  it("at 9 alone sets the time of a Once, and only the time", () => {
    expect(at("bump the version at 9")).toEqual({ kind: "time", fields: { days: "once", at: "09:00", date: "2026-12-27" }, prompt: "Bump the version" });
    expect(at("send the digest at 5pm")?.fields).toEqual({ days: "once", at: "17:00", date: "2026-12-26" });
    expect(at("at 9:30 check the deploy")?.fields.at).toBe("09:30");
    // A number in the middle of a sentence is not a time.
    expect(at("look at 3 failing tests")).toBeNull();
    expect(at("fix the login")).toBeNull();
  });

  it("every Friday, every weekday at 8, every night, on Mondays", () => {
    expect(at("every Friday update the dependencies")).toEqual({ kind: "repeat", fields: { days: "weekly", at: "09:00", weekday: 5 }, prompt: "Update the dependencies" });
    expect(at("every weekday at 8 run the smoke tests")?.fields).toEqual({ days: "weekdays", at: "08:00" });
    expect(at("every night rebuild the index")?.fields).toEqual({ days: "daily", at: "21:00" });
    expect(at("on Mondays at 5pm send the report")?.fields).toEqual({ days: "weekly", at: "17:00", weekday: 1 });
    expect(at("every friday morning, update the dependencies")?.prompt).toBe("Update the dependencies");
    // "on Monday" is a date, not a schedule.
    expect(at("ship it on Monday")).toBeNull();
  });
});

describe("what is stored and what is refused", () => {
  it("each kind as the template keeps it", () => {
    expect(scheduleBody({ days: "once", at: "21:00", date: "2026-12-26" })).toEqual({ once: "2026-12-26T21:00" });
    expect(scheduleBody({ days: "weekdays", at: "09:00" })).toEqual({ at: "09:00", days: "weekdays" });
    expect(scheduleBody({ days: "daily", at: "9:30" })).toEqual({ at: "09:30", days: "daily" });
    expect(scheduleBody({ days: "weekly", at: "17:05", weekday: 5 })).toEqual({ cron: "5 17 * * 5" });
  });

  it("a Once behind the clock can't be saved, and says so", () => {
    expect(scheduleProblem({ days: "once", at: "09:00", date: "2026-12-26" }, NOW)).toBe("Pick a day and time that are still ahead.");
    expect(scheduleProblem({ days: "once", at: "21:00", date: "2026-12-26" }, NOW)).toBe("");
    expect(scheduleProblem({ days: "daily", at: "" }, NOW)).toBe("Pick a time.");
  });

  it("the words: tonight, today, tomorrow, a date", () => {
    const o = { now: NOW, h12: false };
    expect(scheduleWords({ days: "once", at: "14:00", date: "2026-12-26" }, o)).toBe("Once today at 14:00");
    expect(scheduleWords({ days: "once", at: "09:00", date: "2026-12-27" }, o)).toBe("Once tomorrow at 09:00");
    expect(scheduleWords({ days: "once", at: "09:00", date: "2026-12-29" }, o)).toBe("Once on Tue 29 Dec at 09:00");
    expect(scheduleWords({ days: "weekly", at: "09:00", weekday: 5 }, o)).toBe("Fridays at 09:00");
  });
});

describe("Schedule it is the only primary button while the schedule is open", () => {
  it("Start goes plain and Enter schedules", () => {
    const win = code("components/work/NewWorkWindow.tsx");
    expect(win).toContain('<Button variant={sched ? "secondary" : "primary"} id="new-describe-start"');
    expect(win).toContain("if (canSchedule) p.onSchedule(sched);");
    expect(win).toContain('{sched ? null : <Kbd>↵</Kbd>}');
  });
});
