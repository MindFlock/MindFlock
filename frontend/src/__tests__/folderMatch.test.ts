/** Page 1's instant match: the ONE known folder a sentence names, with no
 * model turn (matchFolderInSentence), and how Start uses it — a git repo
 * starts now on a new branch, anything else opens the form on it, and no
 * match (or two) is the agent's read as before. */
import { describe, expect, it } from "vitest";
import DIALOG from "../components/dialogs/NewSessionDialog.tsx?raw";
import DESCRIBE from "../components/dialogs/newSession/DescribeSection.tsx?raw";
import SUBMIT from "../lib/newSessionSubmit.ts?raw";
import {
  GENERIC_FOLDER_WORDS,
  folderWords,
  matchFolderInSentence,
  type RepoSuggestion,
} from "../components/dialogs/NewSessionDialog";

const f = (path: string, name = "", is_git = true, source = "recent"): RepoSuggestion => ({
  path,
  name,
  is_git,
  source,
});

const ACME_API = f("/home/me/code/acme-api", "acme-api");
const ACME_API_V2 = f("/home/me/code/acme-api-v2", "acme-api-v2");
const ACME_WEB = f("/home/me/code/acme-web", "acme-web");
const INVOICE = f("/home/me/code/invoice_parser", "invoice_parser");
const MINDFLOCK = f("/home/me/MindFlock", "MindFlock");
const API = f("/home/me/api", "api");
const WEB = f("/home/me/web", "web", false);
const KNOWN = [ACME_API, ACME_API_V2, ACME_WEB, INVOICE, MINDFLOCK];

const match = (sentence: string, folders: RepoSuggestion[] = KNOWN) =>
  matchFolderInSentence(sentence, folders)?.path ?? null;

describe("folderWords", () => {
  it("splits on anything that is not a letter or a digit, lower-cased", () => {
    expect(folderWords("Acme-API_v2.next ~/code/x")).toEqual(["acme", "api", "v2", "next", "code", "x"]);
    expect(folderWords("")).toEqual([]);
  });
});

describe("matchFolderInSentence — the one folder a sentence names", () => {
  it("finds a folder by its whole name, any separator, any case", () => {
    expect(match("fix the login bug in acme-api")).toBe(ACME_API.path);
    expect(match("fix the login bug in Acme API")).toBe(ACME_API.path);
    expect(match("acme_api: add retries")).toBe(ACME_API.path);
    expect(match("ACME.API needs a health check")).toBe(ACME_API.path);
    expect(match("fix invoice parser rounding")).toBe(INVOICE.path);
    expect(match("tidy up MINDFLOCK's readme")).toBe(MINDFLOCK.path);
  });

  it("reads a path written into the sentence", () => {
    expect(match("in ~/code/acme-web, fix the footer")).toBe(ACME_WEB.path);
  });

  it("takes the longer name when one sits inside another (acme-api vs acme-api-v2)", () => {
    expect(match("bump deps in acme-api-v2")).toBe(ACME_API_V2.path);
    // ...and the shorter one alone is still the shorter one.
    expect(match("bump deps in acme-api")).toBe(ACME_API.path);
  });

  it("gives up on two folders, so the agent reads it", () => {
    expect(match("port acme-api to acme-api-v2")).toBeNull();
    expect(match("share the client between acme-api and acme-web")).toBeNull();
  });

  it("never matches on a word two folders merely share", () => {
    expect(match("fix the acme login")).toBeNull();
  });

  it("never finds a name inside a longer word", () => {
    expect(match("fix acmeapi")).toBeNull();
    expect(match("make the rapidapi client faster", [API])).toBeNull();
    expect(match("the webhooks drop events", [WEB])).toBeNull();
  });

  it("gives up when one name lives at two paths", () => {
    const other = f("/srv/acme-api", "acme-api");
    expect(match("fix acme-api", [ACME_API, other])).toBeNull();
    // The same folder listed twice is still one folder.
    expect(match("fix acme-api", [ACME_API, ACME_API])).toBe(ACME_API.path);
  });

  it("names nothing when there is nothing to read", () => {
    expect(match("")).toBeNull();
    expect(match("   ")).toBeNull();
    expect(match("fix acme-api", [])).toBeNull();
    expect(match("refactor the payment flow")).toBeNull();
  });

  it("falls back to the path's last part when the row has no name", () => {
    expect(match("fix acme-web", [f("/home/me/code/acme-web")])).toBe("/home/me/code/acme-web");
  });

  it("never matches a folder named only with stopwords", () => {
    expect(match("fix the bug in the app", [f("/home/me/the", "the")])).toBeNull();
  });
});

describe("matchFolderInSentence — common words are weak", () => {
  it("lists the usual generic names", () => {
    for (const w of ["api", "app", "src", "test", "web"]) expect(GENERIC_FOLDER_WORDS.has(w)).toBe(true);
  });

  it("does not take a generic name used as an ordinary word", () => {
    expect(match("the api returns 500 on login", [API, ACME_WEB])).toBeNull();
    expect(match("fix the web app login", [WEB, ACME_WEB])).toBeNull();
    expect(match("add a test for the parser", [f("/home/me/test", "test")])).toBeNull();
  });

  it("takes it when the sentence points at it as a place and nothing else matched", () => {
    expect(match("add rate limiting in the api", [API, ACME_WEB])).toBe(API.path);
    expect(match("fix the footer inside web", [WEB])).toBe(WEB.path);
  });

  it("loses to a full name", () => {
    expect(match("add rate limiting in the api of acme-web", [API, ACME_WEB])).toBe(ACME_WEB.path);
  });

  it("two generic places are two folders", () => {
    expect(match("move the client in api to in web", [API, WEB])).toBeNull();
  });
});

describe("Start uses the match", () => {
  it("tries the instant match before the agent's read", () => {
    const start = DESCRIBE.slice(DESCRIBE.indexOf("const startReview = () => {"));
    const body = start.slice(0, start.indexOf("\n  };"));
    expect(body).toContain("matchFolderInSentence(text, suggestions)");
    expect(body).toContain("startFromMatch(hit, text);");
    expect(body.indexOf("startFromMatch(hit, text);")).toBeLessThan(body.indexOf("void runDescribe();"));
    // Reading against the target device's own list (dapi), so another
    // device's sentence matches that device's folders.
    expect(DIALOG).toContain('dapi<{ suggestions?: RepoSuggestion[] }>("/api/repos/suggest")');
  });

  it("starts a git repo now: new branch, sentence as task, auto name, Default model, and says where", () => {
    const fn = DIALOG.slice(DIALOG.indexOf("const startFromMatch = (f: RepoSuggestion, text: string) => {"));
    const body = fn.slice(0, fn.indexOf("\n  };"));
    expect(body).toContain('title: "",');
    expect(body).toContain("repoPath: f.path,");
    expect(body).toContain("prompt: text,");
    expect(body).toContain("inPlace: false,");
    expect(body).toContain("initRepo: false,");
    expect(body).toContain("provisioned: false,");
    expect(body).toContain("delete body.profile_model;");
    expect(body).toContain("void postCreate(body)");
    expect(body).toContain("toast(`Started in ${label} on a new branch`");
    // The folder and task go into the form first: a refused create reopens on it.
    expect(body.indexOf('folderDo({ t: "user-set", path: f.path });')).toBeLessThan(body.indexOf("postCreate("));
    expect(body).toContain("setPrompt(text);");
  });

  it("opens the form instead for a plain folder or an agent that isn't ready", () => {
    const fn = DIALOG.slice(DIALOG.indexOf("const startFromMatch = (f: RepoSuggestion, text: string) => {"));
    const body = fn.slice(0, fn.indexOf("\n  };"));
    const review = body.slice(body.indexOf("if (!f.is_git || agentMissing || agentSignedOut) {"));
    expect(review).toContain("setPage(2);");
    expect(review).toContain("submitArmAt.current = Date.now() + SUBMIT_ARM_MS;");
    expect(review.indexOf("return;")).toBeLessThan(review.indexOf("buildBody("));
  });

  it("the toast waits for the server to have made it", () => {
    expect(SUBMIT).toContain("const postCreate = async (body: Record<string, unknown>): Promise<boolean> => {");
    const post = SUBMIT.slice(SUBMIT.indexOf("const postCreate = async"));
    const fn = post.slice(0, post.indexOf("\n  };"));
    expect(fn).toContain("return true;");
    expect(fn).toContain("return false;");
    // Memory's Start anyway still guards it.
    expect(fn).toContain("withMemoryConfirm(");
  });
});
