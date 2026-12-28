/** New's account chip and "next with room" (T-116, SPEC §13.2): the server
 * names, per agent, the account a person's start with no account picked runs
 * on (GET /api/settings/auth-profiles `next_with_room`); New preselects it. */
import { describe, expect, it } from "vitest";
import type { AuthProfile, AuthProfilesResponse } from "../api/types";
import { ACCOUNT_TITLE, accountFace, batchProfile, roomPickFor, roomWhy, shownProfile, type RoomPick } from "../lib/nextWithRoom";
import DIALOG from "../components/dialogs/NewSessionDialog.tsx?raw";
import SUBMIT from "../lib/newSessionSubmit.ts?raw";

const PROFS: AuthProfile[] = [
  { id: "personal", label: "Personal", kind: "account" },
  { id: "work", label: "Work", kind: "account" },
];
const WORK: RoomPick = { profile_id: "work", label: "Work", from: "Personal", why: "limit" };
const resp = (over: Partial<AuthProfilesResponse & { next_with_room: Record<string, RoomPick> }> = {}) => ({
  profiles: PROFS,
  default_profile: "personal",
  next_with_room: { claude: WORK },
  ...over,
});

describe("New's account chip: next with room", () => {
  it("preselects the server's pick: 'Work · has room', why in its tooltip", () => {
    const pick = roomPickFor(resp(), "claude");
    expect(pick).toEqual(WORK);
    const face = accountFace(PROFS, "personal", "", pick);
    // Was "Next with room (Work)", read twice by newcomer judge 5, then
    // "The account with room: Pers…", cut (judge 7): the name comes first.
    expect(face.label).toBe("Work · has room");
    expect(face.title).toBe(roomWhy(WORK));
    expect(face.title).toBe("Personal is at its limit, so it starts on Work.");
    expect(face.nowOn).toBe("Work");
    // The Model picker follows the account it will run as.
    expect(shownProfile("", pick)).toBe("work");
    // Each reason reads as words, never as the server's code.
    for (const why of ["", "early", "kept"]) expect(roomWhy({ ...WORK, why })).not.toMatch(/\b(early|kept)\b:/);
    expect(roomWhy({ ...WORK, why: "" })).toBe("Work has room, so it starts there.");
  });

  it("an account the person picked always wins", () => {
    const pick = roomPickFor(resp(), "claude");
    const mine = accountFace(PROFS, "personal", "personal", pick);
    expect(mine.label).toBe("@Personal");
    expect(mine.title).toBe(ACCOUNT_TITLE);
    expect(accountFace(PROFS, "personal", "default", pick).label).toBe("@CLI's own login");
    expect(shownProfile("personal", pick)).toBe("personal");
    expect(batchProfile("personal", "work")).toBe("personal");
    // The dialog marks the pick's row only while the person picked none.
    expect(DIALOG).toContain('!profileId && roomPick?.profile_id === id ? "next with room" : undefined');
  });

  it("one account, or no next_with_room, looks exactly as today", () => {
    const today = { label: "@Personal", title: ACCOUNT_TITLE, nowOn: "Personal" };
    // No pick for this agent, none at all, or an older server without the key.
    expect(roomPickFor(resp(), "codex")).toBeNull();
    expect(roomPickFor(resp({ next_with_room: {} }), "claude")).toBeNull();
    const { next_with_room: _gone, ...older } = resp();
    expect(roomPickFor(older, "claude")).toBeNull();
    expect(roomPickFor(null, "claude")).toBeNull();
    // One account: never a pick, even if one were named.
    expect(roomPickFor(resp({ profiles: [PROFS[0]] }), "claude")).toBeNull();
    expect(accountFace(PROFS, "personal", "", null)).toEqual(today);
    expect(accountFace(PROFS, undefined, "", null).label).toBe("@The account with room");
    expect(shownProfile("", null)).toBe("");
    expect(batchProfile("", "")).toBe("");
  });

  it("several sessions from several lines start on the pick one start gets", () => {
    // The server asks the second line onward as automatic starts, which may
    // walk past an account kept for sessions you start: send one start's pick.
    expect(batchProfile("", "work")).toBe("work");
    expect(batchProfile("", "default")).toBe("default");
    const many = SUBMIT.slice(SUBMIT.indexOf("const postMany"), SUBMIT.indexOf("const submit = async"));
    expect(many).toContain('batchProfile(String(body.profile_id || ""), ctx.roomProfileId || "")');
    expect(many).toContain("body.profile_id = account");
    // One start sends no account when none is picked: the server makes this
    // same pick itself (and says so when it moves the start).
    expect(SUBMIT).toContain("if (profileId) body.profile_id = profileId;");
    expect(DIALOG).toContain('roomProfileId: roomPick?.profile_id || ""');
    expect(DIALOG).toContain("roomPickFor(authProfiles, canonAgent(program))");
  });
});
