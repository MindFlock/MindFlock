/** Settings → Voice (screens/Voice.tsx; was Your phone → Voice): the pure
 * helpers — which engine fields a kind shows, the backend a block shows, the
 * readiness line, the Try-it buttons' state and their two requests — and the
 * screen's markup, rendered through react-dom/server inside a fake settings
 * model (the vitest environment is node; the requests go to a mocked apiRaw).
 *
 * What is pinned: the built-in engine is first and the default, and asks for
 * nothing but a voice (a picker of its voices, free text when it lists
 * none); a host unfolds URL / key / model and local models a model size and
 * a piper voice; a saved key shows Clear; the readiness line is the server's
 * verdict word for word, with the built-in engine's own sentence when it is
 * picked, and copes with a server that has no `system` key; the phone page's
 * phone | server choice is its own block; Try it is disabled with a reason
 * until the server has an engine ready; the privacy and iPhone sentences are
 * always there; Your phone keeps only a pointer. The local-models installer:
 * its recommendation line and button only under a basic built-in recognizer
 * or picked-but-missing local models, gone once they are ready or on a
 * server without the installer; the POST, the 2 s polling and the
 * done / failed / 409 / 403 texts; a non-owner's button disabled with why.
 * The layout: only the shared Settings pieces — the section titles in order,
 * every field a .set-row, the switch a .set-switch-row, the installer and the
 * Try-it buttons General's action rows — and none of the old one-off grid. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import mobileSrc from "../components/settings/screens/Mobile.tsx?raw";
import voiceSrc from "../components/settings/screens/Voice.tsx?raw";
import voiceCss from "../components/settings/screens/voice.css?raw";
import micSrc from "../components/TopBarMic.tsx?raw";
import src_micMenu from "../lib/micMenu.ts?raw";

// apiRaw records the call; `raw` answers it. (A vi.fn returning a rejected
// promise fails the test under vitest 5 even when the caller catches it.)
const apiRaw = vi.fn();
let raw: () => Promise<unknown> = async () => ({});
const answer = (r: unknown) => {
  raw = async () => r;
};
vi.mock("../api/client", () => ({
  api: vi.fn(),
  apiRaw: (...a: unknown[]) => {
    apiRaw(...a);
    return raw();
  },
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/clipboard", () => ({ copyText: vi.fn(async () => true) }));
vi.mock("../state/queries", () => ({
  useConfig: () => ({ data: undefined }),
  useSettingsDoc: () => ({ data: undefined }),
  fetchSettingsDoc: vi.fn(async () => ({})),
  putSettingsDoc: vi.fn(),
  refreshConfig: vi.fn(),
}));
vi.mock("../components/settings/useServerRestart", () => ({
  useServerRestart: () => ({ restarting: false, restart: vi.fn() }),
}));

const {
  VoiceSectionView,
  INSTALL_BASIC_LINE,
  INSTALL_DONE,
  INSTALL_LABEL,
  INSTALL_REFUSED,
  MOONSHINE_DONE,
  MOONSHINE_LABEL,
  MOONSHINE_NEXT,
  INSTALL_NEXT_NET,
  installNextDisk,
  installNextStep,
  hereDetail,
  MOONSHINE_WHY,
  liveWordsLine,
  ACCURATE_OFF_LINE,
  ACCURATE_ON_LABEL,
  accurateOff,
  moonshineOffer,
  moonshineView,
  basicRecognizer,
  installLocalModels,
  installOffer,
  installView,
  localModelsMissing,
  tryInstallFix,
  TRY_INSTALL_LINE,
  VOICE_BACKENDS,
  TTS_BACKENDS,
  readyWords,
  effectiveBackend,
  micErrorText,
  readinessLine,
  speakTest,
  systemVoiceOptions,
  transcribeTest,
  tryState,
  voiceFields,
  TEST_SENTENCE,
  FAST_WHY,
  FAST_LABEL,
  pickInstall,
} = await import("../components/settings/screens/Voice");
const { SECRET_MASK, SettingsCtx } = await import("../components/settings/useSettings");
const { resolveScreenKey } = await import("../components/settings/screenKeys");
type VoiceView = import("../components/settings/screens/Voice").VoiceView;
type InstallProps = import("../components/settings/screens/Voice").InstallProps;
type InstallStatus = import("../components/settings/screens/Voice").InstallStatus;
type Model = import("../components/settings/useSettings").SettingsModel;

function model(voice: Record<string, unknown>): Model {
  const settings = { voice } as Record<string, Record<string, unknown>>;
  return {
    settings,
    reload: async () => {},
    saveField: vi.fn(async () => true),
    saveGroup: vi.fn(async () => true),
    saveGroups: vi.fn(async () => true),
    get: (g, f) => settings[g]?.[f],
  };
}

function render(voice: Record<string, unknown>, view: VoiceView | null = null, install?: InstallProps, fast?: InstallProps): string {
  const m = model(voice);
  return renderToStaticMarkup(
    createElement(
      SettingsCtx.Provider,
      { value: m },
      createElement(VoiceSectionView, { model: m, view, onClearKey: () => {}, install, fast })
    )
  );
}

const SYSTEM = {
  available: true,
  platform: "wsl",
  detail: "Windows via WSL — recognizer en-US, voices David, Zira",
  voices: ["Microsoft David Desktop", "Microsoft Zira Desktop"],
  recognizers: ["en-US"],
};

/** A fresh install on WSL: both kinds on the built-in engine, both ready. */
const BUILTIN: VoiceView = {
  stt: "phone",
  tts: "phone",
  backends: { stt: ["system", "openai", "local"], tts: ["system", "openai", "local"] },
  server_ready: {
    stt: true,
    tts: true,
    stt_backend: "system",
    stt_detail: "Windows speech recognizer en-US",
    tts_backend: "system",
    tts_detail: "Windows voices",
  },
  system: SYSTEM,
};

const VIEW: VoiceView = {
  stt: "server",
  tts: "server",
  backends: { stt: ["openai", "local"], tts: ["openai", "local"] },
  server_ready: {
    stt: true,
    tts: false,
    stt_backend: "openai",
    stt_detail: "gpt-transcribe at api.openai.com",
    tts_backend: "",
    tts_detail: "local models not installed: uv sync --group voice",
    detail: "",
  },
};

const field = (html: string, name: string) => html.includes(`data-field="${name}"`);
/** The markup with every card's More options fold cut out: what shows
 * before anyone opens a fold (ui/Card renders the fold, hidden). */
function unfolded(html: string): string {
  let out = html;
  for (;;) {
    const at = out.indexOf('class="ui-card-fold"');
    if (at < 0) return out;
    const start = out.lastIndexOf("<div", at);
    let depth = 0;
    let i = start;
    const tags = /<div\b|<\/div>/g;
    tags.lastIndex = start;
    for (let m = tags.exec(out); m; m = tags.exec(out)) {
      depth += m[0] === "</div>" ? -1 : 1;
      if (depth === 0) {
        i = m.index + m[0].length;
        break;
      }
    }
    out = out.slice(0, start) + out.slice(i);
  }
}
/** Each card's rows before its fold, by the card's id. */
function rowsPerCard(html: string): Record<string, number> {
  const out: Record<string, number> = {};
  for (const m of html.matchAll(/<section id="([^"]+)" class="ui-card-wrap"/g)) {
    const rest = html.slice(m.index!);
    const end = rest.indexOf("</section>");
    const card = rest.slice(0, end < 0 ? undefined : end);
    const more = card.indexOf('class="ui-card-more"');
    out[m[1]] = (card.slice(0, more < 0 ? undefined : more).match(/data-ui-row=""/g) || []).length;
  }
  return out;
}
const tag = (html: string, id: string) => html.match(new RegExp(`<button[^>]*id="${id}"[^>]*>`))?.[0] || "";

describe("voiceFields", () => {
  it("shows nothing while speech runs on the phone", () => {
    expect(voiceFields("stt", "phone", "openai")).toEqual({ backend: false, url: false, key: false, model: false, voice: false });
    expect(voiceFields("tts", "", "")).toMatchObject({ backend: false, voice: false });
  });

  it("the built-in engine asks only for a voice", () => {
    expect(voiceFields("tts", "server", "system")).toEqual({ backend: true, url: false, key: false, model: false, voice: true });
    expect(voiceFields("stt", "server", "system")).toEqual({ backend: true, url: false, key: false, model: false, voice: false });
  });

  it("unfolds the host fields for a host", () => {
    expect(voiceFields("stt", "server", "openai")).toEqual({ backend: true, url: true, key: true, model: true, voice: false });
    expect(voiceFields("tts", "server", "openai")).toEqual({ backend: true, url: true, key: true, model: true, voice: true });
  });

  it("local models need no URL or key; only recognition has a model size", () => {
    expect(voiceFields("stt", "server", "local")).toEqual({ backend: true, url: false, key: false, model: true, voice: false });
    expect(voiceFields("tts", "server", "local")).toEqual({ backend: true, url: false, key: false, model: false, voice: true });
  });
});

describe("effectiveBackend", () => {
  it("the saved one wins; a blank one is what the server resolved it to, else the built-in engine", () => {
    expect(effectiveBackend("stt", "local", BUILTIN)).toBe("local");
    expect(effectiveBackend("stt", "", BUILTIN)).toBe("system");
    expect(effectiveBackend("stt", "", VIEW)).toBe("openai");
    expect(effectiveBackend("tts", "", VIEW)).toBe("system");
    expect(effectiveBackend("tts", "", null)).toBe("system");
  });
});

describe("readinessLine", () => {
  it("is empty while that kind runs on the phone, and waits for the server otherwise", () => {
    expect(readinessLine("stt", VIEW, "phone")).toEqual({ ok: false, text: "" });
    expect(readinessLine("stt", null, "server")).toEqual({ ok: false, text: "Checking the server…" });
  });

  it("repeats the server's verdict, backend and detail word for word", () => {
    expect(readinessLine("stt", VIEW, "server", "openai")).toEqual({
      ok: true,
      text: "Server recognition ready (openai): gpt-transcribe at api.openai.com.",
    });
    expect(readinessLine("tts", VIEW, "server", "local")).toEqual({
      ok: false,
      text: "Server voice not ready: local models not installed: uv sync --group voice.",
    });
  });

  it("the built-in engine: each kind's own detail, never the sentence about both", () => {
    expect(readinessLine("tts", BUILTIN, "server", "system").text).toBe("Server voice ready (system): Windows voices.");
    // A blank backend the server resolved to the built-in engine reads the same.
    expect(readinessLine("stt", BUILTIN, "server").text).toBe(
      "Server recognition ready (system): Windows speech recognizer en-US."
    );
    // The real server's sentence covers both kinds: neither line repeats it.
    const both: VoiceView = { ...BUILTIN, system: { ...SYSTEM, detail: "Recognition: Windows (from WSL) speech recognition (en-US). Voice: Windows (from WSL) voices: David, Zira." } };
    for (const kind of ["stt", "tts"] as const) expect(readinessLine(kind, both, "server", "system").text).not.toContain("Recognition: ");
    // No per-kind detail: the built-in engine's sentence is all there is.
    const bare: VoiceView = { server_ready: { tts: true, tts_backend: "system" }, system: SYSTEM };
    expect(readinessLine("tts", bare, "server", "system").text).toBe(
      "Server voice ready (system): Windows via WSL — recognizer en-US, voices David, Zira."
    );
    const linux: VoiceView = {
      server_ready: { stt: false, stt_detail: "nothing ready" },
      system: { available: false, platform: "none", detail: "Linux has no built-in speech engine: pick local models or a host." },
    };
    expect(readinessLine("stt", linux, "server", "system")).toEqual({
      ok: false,
      text: "Server recognition not ready: Linux has no built-in speech engine: pick local models or a host.",
    });
  });

  it("copes with a bare verdict and with a server that has no `system` key", () => {
    expect(readinessLine("tts", { server_ready: { tts: true } }, "server").text).toBe("Server voice ready (server).");
    expect(readinessLine("stt", {}, "server").text).toBe("Server recognition not ready.");
    expect(readinessLine("stt", { server_ready: { stt: false } }, "server", "system").text).toBe(
      "Server recognition not ready: this server has no built-in engine yet — update MindFlock."
    );
    // An older server that is ready on another backend keeps its own detail.
    expect(readinessLine("stt", VIEW, "server").text).toBe(
      "Server recognition ready (openai): gpt-transcribe at api.openai.com."
    );
  });
});

describe("tryState", () => {
  it("waits for the server, then follows its verdict per kind", () => {
    expect(tryState(null, true)).toEqual({
      say: { ok: false, why: "Checking the server…" },
      hear: { ok: false, why: "Checking the server…" },
    });
    expect(tryState(BUILTIN, true)).toEqual({ say: { ok: true, why: "" }, hear: { ok: true, why: "" } });
    const st = tryState(VIEW, true);
    expect(st.hear.ok).toBe(true);
    expect(st.say).toEqual({
      ok: false,
      why: "No voice is ready on the server: local models not installed: uv sync --group voice.",
    });
  });

  it("recognition also needs a browser that can record", () => {
    expect(tryState(BUILTIN, false).hear).toEqual({ ok: false, why: "This browser can't record from a microphone." });
    expect(tryState({ server_ready: {} }, true).hear).toEqual({ ok: false, why: "No recognition is ready on the server." });
  });
});

describe("Try it requests", () => {
  beforeEach(() => apiRaw.mockReset());

  function fakeCtx() {
    const src = { buffer: null as unknown, connect: vi.fn(), start: vi.fn() };
    return {
      src,
      ctx: {
        destination: {},
        decodeAudioData: vi.fn(async () => ({ duration: 1 })),
        createBufferSource: () => src,
      } as unknown as AudioContext,
    };
  }

  it("speaks the test sentence and plays the bytes", async () => {
    answer({ ok: true, arrayBuffer: async () => new ArrayBuffer(8) });
    const { ctx, src } = fakeCtx();
    let t = 1000;
    const r = await speakTest(ctx, "system", () => (t += 120));
    expect(apiRaw).toHaveBeenCalledWith("/api/voice/speak", expect.objectContaining({ method: "POST" }));
    expect(JSON.parse(apiRaw.mock.calls[0][1].body)).toEqual({ text: TEST_SENTENCE });
    expect(src.start).toHaveBeenCalled();
    expect(r).toEqual({ ok: true, text: "Spoke with system in 120 ms." });
  });

  it("says the server's error, or that there is no audio", async () => {
    answer({ ok: false, status: 502, json: async () => ({ error: "piper crashed" }) });
    expect(await speakTest(fakeCtx().ctx, "local")).toEqual({ ok: false, text: "Couldn't speak: piper crashed." });
    expect(await speakTest(null, "local")).toEqual({ ok: false, text: "This browser can't play audio from the server." });
  });

  it("sends the WAV to /transcribe and says what came back", async () => {
    answer({ ok: true, json: async () => ({ text: " hello there ", backend: "system", ms: 412.4 }) });
    const wav = new Blob([new Uint8Array(44)], { type: "audio/wav" });
    expect(await transcribeTest(wav, "en-US")).toEqual({ ok: true, text: "Heard: “hello there” (system, 412 ms)" });
    const [path, init] = apiRaw.mock.calls[0];
    expect(path).toBe("/api/voice/transcribe?lang=en-US");
    expect(init).toMatchObject({ method: "POST", headers: { "Content-Type": "audio/wav" }, body: wav });

    answer({ ok: true, json: async () => ({ text: "", backend: "system", ms: 90 }) });
    expect((await transcribeTest(wav, "en")).text).toBe("Heard nothing (system, 90 ms). Speak up, or try again.");
    answer({ ok: false, status: 409, json: async () => ({ error: "no recognizer" }) });
    expect(await transcribeTest(wav, "en")).toEqual({ ok: false, text: "Couldn't transcribe: no recognizer." });
    raw = async () => {
      throw new Error("Failed to fetch");
    };
    expect((await transcribeTest(wav, "en")).text).toBe("Couldn't reach the server: Failed to fetch.");
  });

  it("a refused microphone is a plain sentence", () => {
    expect(micErrorText({ name: "NotAllowedError" })).toMatch(/^MindFlock may not use the microphone\./);
    expect(micErrorText({ name: "NotFoundError" })).toBe("No microphone was found.");
  });
});

describe("VoiceSectionView", () => {
  it("lists the three engines with the built-in one first", () => {
    expect(VOICE_BACKENDS.map((o) => o.value)).toEqual(["system", "openai", "local"]);
    expect(VOICE_BACKENDS[0].label).toBe("This computer (built in)");
  });

  it("fresh install: the built-in engine, its voices in a picker, ready lines and live Try-it buttons", () => {
    const html = render({}, BUILTIN);
    expect(html).toContain('id="voice-engines"');
    // The engine is a ui/Picker showing the choice, named by its row.
    // Named by the value it shows and then its row's label: the name starts
    // with the words on it (SPEC §15.1, label in name).
    expect(html).toMatch(/data-field="stt_backend"[^>]*><button type="button" class="ui-picker"[^>]*aria-labelledby="([^" ]+) [^" ]+-label"[^>]*><span id="\1" class="ui-picker-value">This computer \(built in\)<\/span>/);
    for (const f of ["stt_url", "stt_api_key", "stt_model", "tts_url", "tts_api_key", "tts_model"]) expect(field(html, f)).toBe(false);
    // The voice name is a ui/Picker of the system's voices showing the
    // default, named by its value and then its row (SPEC §15.1).
    expect(html).toMatch(
      /<span data-group="voice" data-field="tts_voice"><button type="button" class="ui-picker"[^>]*aria-labelledby="([^" ]+) [^"]+-label" aria-describedby="[^"]+-help"[^>]*><span id="\1" class="ui-picker-value">The system&#x27;s default<\/span>/
    );
    expect(html).toContain("Server voice ready (system): Windows voices.");
    expect(tag(html, "voice-try-say")).not.toContain("disabled");
    expect(html).toContain("Say a test sentence");
    expect(html).toContain("Try recognition");
  });

  it("the built-in voice name is free text when the system lists no voices", () => {
    const html = render({ tts_backend: "system" }, { ...BUILTIN, system: { ...SYSTEM, voices: [] } });
    expect(html).toMatch(/<input[^>]*data-field="tts_voice"[^>]*placeholder="the system&#x27;s default"/);
  });

  it("a saved voice this computer lacks stays in the list, said so", () => {
    expect(systemVoiceOptions(["Zira"], "alloy")).toEqual([
      { value: "", label: "The system's default" },
      { value: "Zira", label: "Zira" },
      { value: "alloy", label: "alloy (not on this computer)" },
    ]);
    expect(systemVoiceOptions(["Zira"], "Zira")).toHaveLength(2);
  });

  it("the phone page's choice is its own block; the intro says what runs where", () => {
    const html = render({}, BUILTIN);
    expect(html).toMatch(/id="voice-phone"[\s\S]*data-field="stt"[\s\S]*data-field="tts"/);
    expect(html).toMatch(/data-field="stt" data-phone-kind="stt"><div role="radiogroup" class="ui-seg"[^>]*><button type="button" role="radio" aria-checked="true"[^>]*>The phone<\/button>/);
    expect(html).toContain("The desktop app always uses this computer.");
    // No intro paragraph restating the screen's head (pass 2, M12).
    expect(html).not.toContain('id="voice-intro"');
    // Approve-by-voice defaults on (an unset field reads as on, like the server).
    expect(html).toMatch(/id="voice-approve" type="button" role="switch" aria-checked="true"/);
    expect(html).toContain("A spoken yes or no answers a permission dialog after it is read aloud");
    expect(html).toContain("keep your audio on this computer");
    expect(html).toContain("The phone&#x27;s own recognition sends audio to Google on Android and to Apple on iOS");
    expect(html).toContain("the home-screen icon cannot hear you.");
  });

  it("a host: URL, key, model, and Clear only once a key is saved", () => {
    const base = { stt_backend: "openai" };
    const html = render(base, VIEW);
    expect(field(html, "stt_url")).toBe(true);
    expect(html).toMatch(/data-field="stt_api_key"[^>]*type="password"/);
    expect(field(html, "stt_model")).toBe(true);
    expect(html).toContain('placeholder="gpt-transcribe"');
    expect(html).not.toContain('id="voice-clear-stt"');
    expect(html).toContain("Server recognition ready (openai): gpt-transcribe at api.openai.com.");
    const saved = render({ ...base, stt_api_key: SECRET_MASK }, VIEW);
    expect(saved).toContain('id="voice-clear-stt"');
    expect(saved).not.toContain('id="voice-clear-tts"');
  });

  it("local models: no URL or key, a whisper size for recognition, a piper voice for the voice", () => {
    const html = render({ stt_backend: "local", tts_backend: "local" }, VIEW);
    expect(field(html, "stt_url")).toBe(false);
    expect(field(html, "stt_api_key")).toBe(false);
    expect(field(html, "tts_url")).toBe(false);
    expect(html).toMatch(/data-field="stt_model"[^>]*placeholder="auto"/);
    expect(field(html, "tts_model")).toBe(false);
    expect(html).toMatch(/data-field="tts_voice"[^>]*placeholder="en_US-lessac-medium"/);
    // The verdict's ✗ is the Voice row's chip, before its ⓘ.
    expect(html).toMatch(/id="voice-engine-tts" class="ui-row" data-ui-row=""(?:(?!data-ui-row)[\s\S])*?data-icon="st-failed"(?:(?!data-ui-row)[\s\S])*?id="voice-ready-tts"/);
  });

  it("Try it is disabled with the reason until an engine is ready", () => {
    const waiting = render({}, null);
    expect(waiting).toContain("Checking the server…");
    expect(tag(waiting, "voice-try-say")).toContain("disabled");
    expect(tag(waiting, "voice-try-hear")).toContain("disabled");
    const html = render({ tts_backend: "local" }, VIEW);
    expect(tag(html, "voice-try-say")).toContain("disabled");
    expect(html).toContain("No voice is ready on the server: local models not installed: uv sync --group voice.");
  });

  it("the switch reflects the setting", () => {
    expect(render({ approve_dialogs: false }, BUILTIN)).toMatch(/id="voice-approve" type="button" role="switch" aria-checked="false"/);
  });
});

describe("the layout is Settings' cards and rows (T-061 kit, T-069)", () => {
  const titles = (html: string) => [...html.matchAll(/<h2 id="[^"]+" class="ui-card-title">([^<]*)/g)].map((m) => m[1].trim());
  const KOKORO: VoiceView = { ...BUILTIN, kokoro: { available: true, reason: "" } } as VoiceView;

  it("one card per concern, in SPEC §9.3's order, opening on the engines", () => {
    expect(titles(render({}, BUILTIN))).toEqual(["Engines", "This computer&#x27;s mic", "On the phone", "Approve by voice", "Try it"]);
    // With the assistant's voice on this server, its card follows Engines.
    expect(titles(render({}, KOKORO))).toEqual(["Engines", "Assistant", "This computer&#x27;s mic", "On the phone", "Approve by voice", "Try it"]);
    // The screen's name is the nav's: no title, no intro above the engines.
    expect(render({}, BUILTIN)).toMatch(/^<section id="voice-screen"><section id="voice-engines" class="ui-card-wrap"/);
    // The mic card says whose prefs these are.
    expect(render({}, BUILTIN)).toMatch(/class="ui-card-title">This computer&#x27;s mic <span class="ui-chip is-outline"><span class="ui-chip-label">This browser<\/span>/);
  });

  it("no card shows more than 6 rows before its More options (the ticket's acceptance)", () => {
    const KEYED = { stt_backend: "openai", tts_backend: "openai", stt_api_key: SECRET_MASK, tts_api_key: SECRET_MASK };
    const BASIC: VoiceView = { ...KOKORO, system: { ...SYSTEM, stt_quality: "basic" } };
    const inst: InstallProps = { supported: true, status: { state: "idle" }, touched: false, onInstall: () => {} };
    for (const html of [render({}, BUILTIN), render(KEYED, VIEW), render({}, BASIC, inst, inst), render({ stt_backend: "local", tts_backend: "local" }, VIEW, inst, inst)]) {
      const rows = rowsPerCard(html);
      expect(Object.keys(rows).length).toBeGreaterThanOrEqual(5);
      for (const [card, n] of Object.entries(rows)) expect(n, card).toBeLessThanOrEqual(6);
    }
  });

  it("the anchors Settings search and help point at are the cards", () => {
    const html = render({}, BUILTIN);
    for (const id of ["voice-engines", "voice-mic", "voice-phone", "voice-approve-card", "voice-try"])
      expect(html, id).toMatch(new RegExp(`<section id="${id}" class="ui-card-wrap"`));
  });

  it("no one-off grid is left, in the markup, the source or the stylesheet", () => {
    const old = ["voice-field-row", "voice-kind", "voice-sub", "voice-notes", "voice-try-buttons", "voice-install-row", "voice-ready"];
    const html = render({ stt_backend: "openai", tts_backend: "local", stt_api_key: SECRET_MASK }, VIEW);
    for (const c of old) {
      expect(html, c).not.toContain(c + '"');
      expect(html, c).not.toContain(c + " ");
      expect(voiceSrc, c).not.toMatch(new RegExp(`className="[^"]*\\b${c}\\b`));
      expect(voiceCss, c).not.toMatch(new RegExp(`\\.${c}\\b`));
    }
    expect(voiceCss).not.toContain("grid-template-columns");
    // Nor the old stacked rows: every field is a ui/Row.
    expect(html).not.toMatch(/class="set-row|class="set-section"/);
  });

  it("every field is a ui/Row: its label names the control, the hint under it", () => {
    const html = render({ stt_backend: "openai", tts_backend: "local", stt_api_key: SECRET_MASK }, VIEW);
    for (const f of ["stt_backend", "tts_backend", "stt", "tts"])
      expect(html, f).toMatch(new RegExp(`<div id="[^"]+" class="ui-row" data-ui-row=""><div class="ui-row-text"><div class="ui-row-head"><span id="([^"]+)-label" class="ui-row-label">[^<]+</span>(?:(?!data-ui-row)[\\s\\S])*?data-field="${f}"`));
    for (const f of ["stt_url", "stt_api_key", "stt_model", "tts_voice"])
      expect(html, f).toMatch(new RegExp(`class="ui-row-label">[^<]+</span>(?:(?!data-ui-row)[\\s\\S])*?<div class="ui-row-ctl">(?:(?!data-ui-row)[\\s\\S])*?data-field="${f}"`));
    // A saved key's Clear sits in the key's row, by the field.
    expect(html).toMatch(/data-field="stt_api_key"(?:(?!data-ui-row)[\s\S])*?id="voice-clear-stt"/);
    // The key stays a password field showing the mask, never the key.
    expect(html).toMatch(/data-field="stt_api_key"[^>]*type="password"/);
  });

  it("the switches are ui/Switch, named by their rows", () => {
    expect(render({}, BUILTIN)).toMatch(
      /<div id="voice-approve-row" class="ui-row" data-ui-row="" data-setting="voice.approve_dialogs"><div class="ui-row-text"><div class="ui-row-head"><span id="([^"]+)-label" class="ui-row-label">Approve dialogs by voice<\/span>[\s\S]*?<button id="voice-approve" type="button" role="switch" aria-checked="true" class="ui-switch" aria-labelledby="\1-label"/
    );
  });

  it("the installer and the Try-it buttons are rows, the status in the hint", () => {
    const BASIC: VoiceView = { ...BUILTIN, system: { ...SYSTEM, stt_quality: "basic" } };
    const html = render({}, BASIC, { supported: true, status: { state: "failed", error: "pip exited 1" }, touched: true, onInstall: () => {} });
    expect(html).toMatch(/<div id="voice-install" class="ui-row voice-install" data-ui-row=""><div class="ui-row-text"><div class="ui-row-head"><span id="[^"]+" class="ui-row-label">Local models<\/span><span class="ui-chips"><span class="mobile-row-glyph st-fail"[^>]*><svg[^>]*data-icon="st-failed"/);
    expect(html).toMatch(/class="ui-row-help" title="Couldn&#x27;t install: pip exited 1\.">Couldn&#x27;t install: pip exited 1\.</);
    expect(html).toMatch(/<span id="voice-install-status" class="voice-install-status" data-what="local" data-offer="basic" data-state="failed" role="status"/);
    expect(html).toMatch(/<button type="button" class="btn btn-secondary btn-sm" id="voice-install-btn">Try again<\/button>/);
    for (const k of ["say", "hear"])
      expect(html, k).toMatch(new RegExp(`<div id="voice-try-${k}-row" class="ui-row" data-ui-row="">[\\s\\S]*?class="ui-row-help"[^>]*>[^<]+</p></div><div class="ui-row-ctl"><button[^>]*id="voice-try-${k}"`));
    // The readiness verdict is plain words with its glyph; the server's sentence is its ⓘ.
    expect(html).toMatch(/<div id="voice-engine-stt" class="ui-row"[\s\S]*?<span class="mobile-row-glyph st-ok" role="img" aria-label="ready"><svg[^>]*data-icon="check"[\s\S]*?class="ui-row-help"[^>]*>Recognition is ready\.<\/p>[\s\S]*?<span id="voice-ready-stt" data-ready="ok"><button[^>]*id="voice-ready-stt-detail"/);
    expect(html).toMatch(/id="voice-ready-stt-detail-tip"[^>]*>Server recognition ready/);
  });
});

describe("the move off Your phone", () => {
  it("Your phone keeps one pointer line, still #mobile-voice", () => {
    expect(mobileSrc).toMatch(/id="mobile-voice"[\s\S]{0,200}Voice has its own page:[\s\S]{0,200}gotoScreen\("voice"\)/);
    expect(mobileSrc).not.toContain("VoiceSection");
    expect(mobileSrc).not.toContain("mobileVoice.css");
  });

  it("the old and feature names open the Voice screen", () => {
    const keys = ["mobile", "voice"];
    for (const k of ["voice", "mobile-voice", "speech", "microphone"]) expect(resolveScreenKey(k, keys), k).toBe("voice");
  });
});

describe("the local-models installer", () => {
  /** Windows' basic recognizer, on the built-in engine (the new server key). */
  const BASIC: VoiceView = {
    ...BUILTIN,
    server_ready: {
      ...BUILTIN.server_ready,
      stt_detail: "Windows speech recognizer en-US, basic accuracy — install local models for better recognition",
    },
    system: { ...SYSTEM, stt_quality: "basic" },
  };
  const MAC: VoiceView = { ...BUILTIN, system: { ...SYSTEM, platform: "mac", stt_quality: "good" } };
  /** Local models picked, not installed. */
  const LOCAL_MISSING: VoiceView = {
    ...BUILTIN,
    server_ready: { ...BUILTIN.server_ready, stt: false, stt_backend: "", stt_detail: "local models not installed: uv sync --group voice" },
  };
  const LOCAL_READY: VoiceView = {
    ...BUILTIN,
    server_ready: { ...BUILTIN.server_ready, stt: true, stt_backend: "local", stt_detail: "faster-whisper small" },
    system: { ...SYSTEM, stt_quality: "basic" },
  };
  const inst = (status: InstallStatus = { state: "idle" }, more: Partial<InstallProps> = {}): InstallProps => ({
    supported: true,
    status,
    touched: false,
    onInstall: () => {},
    ...more,
  });
  const esc = (t: string) => t.replace(/'/g, "&#x27;");

  it("a basic recognizer is the server's word, or the built-in engine's detail on a server between the two", () => {
    expect(basicRecognizer(BASIC)).toBe(true);
    expect(basicRecognizer({ ...BASIC, system: SYSTEM })).toBe(true);
    expect(basicRecognizer(MAC)).toBe(false);
    expect(basicRecognizer(BUILTIN)).toBe(false);
    expect(basicRecognizer(null)).toBe(false);
  });

  it("is offered for a basic built-in recognizer or missing local models, never once they recognise", () => {
    expect(installOffer("system", BASIC)).toBe("basic");
    expect(installOffer("system", MAC)).toBe(null);
    expect(installOffer("openai", BASIC)).toBe(null);
    expect(installOffer("local", LOCAL_MISSING)).toBe("local");
    expect(installOffer("local", LOCAL_READY)).toBe(null);
    expect(installOffer("system", LOCAL_READY)).toBe(null);
    expect(installOffer("system", null)).toBe(null);
  });

  it("basic: the recommendation and the button under Recognition", () => {
    const html = render({}, BASIC, inst());
    expect(html).toContain(esc(INSTALL_BASIC_LINE));
    // One installer row, under the two engine rows, offering because of the recognizer.
    expect(html).toMatch(/id="voice-engine-tts"[\s\S]*id="voice-install"[\s\S]*data-offer="basic"/);
    expect(html.indexOf('id="voice-install"')).toBeLessThan(html.indexOf('class="ui-card-more"'));
    expect(tag(html, "voice-install-btn")).not.toContain("disabled");
    expect(html).toContain(INSTALL_LABEL);
  });

  it("local models picked but missing: the button under the readiness lines, no recommendation, on any platform", () => {
    const html = render({ stt_backend: "local" }, { ...LOCAL_MISSING, system: { ...SYSTEM, platform: "mac", stt_quality: "good" } }, inst());
    expect(html).toMatch(/id="voice-ready-stt"[\s\S]*id="voice-install-btn"/);
    expect(html).toContain('data-offer="local"');
    expect(html).not.toContain(esc(INSTALL_BASIC_LINE));
  });

  it("hidden for a good recognizer, once local models are ready, and on a server without the installer", () => {
    for (const h of [
      render({}, MAC, inst()),
      render({}, BUILTIN, inst()),
      render({ stt_backend: "local" }, LOCAL_READY, inst()),
      render({}, BASIC, inst({ state: "idle" }, { supported: false })),
      render({}, BASIC),
    ])
      expect(h).not.toContain('id="voice-install');
  });

  it("a non-owner's button is disabled with the reason", () => {
    const html = render({}, { ...BASIC, configure_allowed: false }, inst());
    expect(tag(html, "voice-install-btn")).toContain("disabled");
    expect(html).toContain(esc(INSTALL_REFUSED));
  });

  it("running: busy button, progress, the step and the last log line; done: the sentence, no button", () => {
    const running = render({}, BASIC, inst({ state: "running", step: "Downloading the recognition model (small)", log: ["a", "", "Fetching model.bin 40%"] }, { touched: true }));
    expect(tag(running, "voice-install-btn")).toContain("disabled");
    expect(running).toContain("Installing…");
    expect(running).toContain("<progress");
    expect(running).toContain("Installing: Downloading the recognition model (small)");
    expect(running).toMatch(/id="voice-install-log"[^>]*>Fetching model.bin 40%</);
    // Done, and the server switched recognition to local models: still said.
    const done = render({ stt_backend: "local" }, LOCAL_READY, inst({ state: "done" }, { touched: true }));
    expect(done).toContain(INSTALL_DONE + ".");
    expect(done).not.toContain('id="voice-install-btn"');
  });

  it("failed: the error and Try again", () => {
    const html = render({}, BASIC, inst({ state: "failed", error: "pip exited 1." }, { touched: true }));
    expect(html).toContain("Couldn&#x27;t install: pip exited 1.");
    expect(tag(html, "voice-install-btn")).not.toContain("disabled");
    expect(html).toMatch(/id="voice-install-btn"[^>]*>Try again</);
  });

  it("installView: 409, 403 and idle", () => {
    expect(installView({ state: "running", already: true }, true)).toMatchObject({ button: "busy", text: "Already installing" });
    expect(installView({ state: "failed", refused: true, error: "only the owner" }, true)).toMatchObject({
      button: "install",
      disabled: true,
      text: "only the owner.",
    });
    expect(installView({ state: "idle" }, true)).toEqual({ button: "install", disabled: false, text: "", last: "" });
  });

  describe("installLocalModels", () => {
    const noWait = vi.fn(async () => {});
    beforeEach(() => noWait.mockClear());

    /** A fake `api`: the POST's answer, then the GETs in order. */
    function server(post: () => unknown, gets: InstallStatus[]) {
      const calls: Array<[string, RequestInit | undefined]> = [];
      const call = (async (path: string, opts?: RequestInit) => {
        calls.push([path, opts]);
        if (opts?.method === "POST") return post();
        const g = gets.shift();
        if (!g) throw new Error("no more answers");
        return g;
      }) as <T>(path: string, opts?: RequestInit) => Promise<T>;
      return { call, calls };
    }

    it("POSTs, polls every 2 s while running, ends on done", async () => {
      const { call, calls } = server(
        () => ({ state: "running" }),
        [
          { state: "running", step: "Installing packages", log: ["Collecting faster-whisper"] },
          { state: "running", step: "Downloading the recognition model (small)", log: ["x"] },
          { state: "done", step: "Done", log: [] },
        ]
      );
      const seen: InstallStatus[] = [];
      const end = await installLocalModels((s) => seen.push(s), { call, wait: noWait });
      expect(calls[0]).toEqual(["/api/voice/install-local", { method: "POST" }]);
      expect(calls.slice(1).map((c) => c[0])).toEqual(Array(3).fill("/api/voice/install-local"));
      expect(calls.slice(1).every((c) => !c[1]?.method)).toBe(true);
      expect(noWait).toHaveBeenCalledTimes(3);
      expect(noWait).toHaveBeenCalledWith(2000);
      expect(seen.map((s) => s.state)).toEqual(["running", "running", "running", "done"]);
      expect(seen[1].step).toBe("Installing packages");
      expect(end.state).toBe("done");
      expect(installView(end, true).text).toBe(INSTALL_DONE + ".");
    });

    it("a failed install ends with the server's error", async () => {
      const { call } = server(() => ({}), [{ state: "failed", error: "No space left on device", log: [] }]);
      const end = await installLocalModels(() => {}, { call, wait: noWait });
      expect(installView(end, true)).toMatchObject({
        button: "retry",
        text: "Couldn't install: No space left on device. " + installNextDisk("about 300 MB"),
      });
    });

    it("409: says it is already installing and follows that install", async () => {
      const { call } = server(
        () => {
          throw Object.assign(new Error("an install is already running"), { status: 409 });
        },
        [{ state: "running", step: "Downloading the piper voice" }, { state: "done" }]
      );
      const seen: InstallStatus[] = [];
      const end = await installLocalModels((s) => seen.push(s), { call, wait: noWait });
      expect(installView(seen[0], true).text).toBe("Already installing");
      expect(installView(seen[1], true).text).toBe("Already installing: Downloading the piper voice");
      expect(end.state).toBe("done");
    });

    it("403: the owner check's sentence, no polling", async () => {
      const { call, calls } = server(() => {
        throw Object.assign(new Error("make the change on that computer itself"), { status: 403 });
      }, []);
      const end = await installLocalModels(() => {}, { call, wait: noWait });
      expect(calls).toHaveLength(1);
      expect(end).toMatchObject({ state: "failed", refused: true });
      expect(installView(end, true)).toMatchObject({ disabled: true, text: "make the change on that computer itself." });
    });

    it("three unanswered polls in a row end it as failed; a closed screen stops polling", async () => {
      const { call } = server(() => ({}), []);
      const end = await installLocalModels(() => {}, { call, wait: noWait });
      expect(end.state).toBe("failed");
      expect(end.error).toMatch(/^lost track of the install/);
      expect(noWait).toHaveBeenCalledTimes(3);

      noWait.mockClear();
      const two = server(() => ({}), [{ state: "running" }, { state: "running" }]);
      const seen: InstallStatus[] = [];
      const stopped = await installLocalModels((s) => seen.push(s), { call: two.call, wait: noWait, alive: () => false });
      expect(stopped.state).toBe("running");
      expect(two.calls).toHaveLength(1);
    });
  });
});


describe("this computer's mic (the popover's prefs, in Settings too)", () => {
  it("has the Listen for “MindFlock” switch with its hint — off by default, on when the pref says so", async () => {
    const html = render({}, BUILTIN);
    const row = /<div id="voice-wake-row" class="ui-row" data-ui-row="">[\s\S]*?<\/button><\/div><\/div>/.exec(html)?.[0] || "";
    expect(row).toMatch(/<span id="([^"]+)-label" class="ui-row-label">Listen for “MindFlock”<\/span>/);
    expect(row).toContain("the browser&#x27;s mic light stays on");
    expect(row).toMatch(/<button id="voice-wake" type="button" role="switch" aria-checked="false" class="ui-switch" aria-labelledby="[^"]+-label"/);
    expect(html.indexOf('id="voice-ptt-row"')).toBeLessThan(html.indexOf('id="voice-wake-row"'));
    expect(html.indexOf('id="voice-wake-row"')).toBeLessThan(html.indexOf('id="voice-approve-card"'));
    const { VOICE_PREFS_KEY } = await import("../lib/voiceDesktop");
    vi.stubGlobal("localStorage", { getItem: (k: string) => (k === VOICE_PREFS_KEY ? '{"wake":true}' : null), setItem: () => {} });
    try {
      expect(render({}, BUILTIN)).toMatch(/<button id="voice-wake" type="button" role="switch" aria-checked="true"/);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("shows Read replies aloud (Off by default, three ways) and the push-to-talk choice before Approve by voice", async () => {
    const html = render({}, BUILTIN);
    expect(html).toMatch(/<section id="voice-mic" class="ui-card-wrap"[^>]*><header class="ui-card-head"><h2 id="[^"]+" class="ui-card-title">This computer&#x27;s mic /);
    expect(html.indexOf('id="voice-mic"')).toBeLessThan(html.indexOf('id="voice-approve-card"'));
    expect(html).toMatch(/<div id="voice-replies-row" class="ui-row" data-ui-row="" data-setting="browser.mic_replies"><div class="ui-row-text"><div class="ui-row-head"><span id="([^"]+)-label" class="ui-row-label">Read replies aloud<\/span>/);
    // A ui/Picker named by its row, showing Off by default; its three choices
    // are REPLIES_CHOICES, the popover's own.
    expect(html).toMatch(/<span id="voice-replies"><button type="button" class="ui-picker"[^>]*aria-labelledby="([^" ]+) [^" ]+-label"[^>]*><span id="\1" class="ui-picker-value">Off<\/span>/);
    expect(voiceSrc).toMatch(/items=\{REPLIES_CHOICES\.map\(\(c\) => \(\{ id: c\.value, label: c\.label \}\)\)\}/);
    const { REPLIES_CHOICES } = await import("../lib/voiceDesktop");
    expect(REPLIES_CHOICES.map((c) => c.value)).toEqual(["off", "mine", "all"]);
    expect(REPLIES_CHOICES.map((c) => c.label)).toEqual(expect.arrayContaining(["Replies to what I said by voice", "Everything, every session"]));
    expect(html).toContain('id="voice-ptt-row"');
    expect(html).toContain("Click to talk");
    expect(html).toContain("Hold to talk");
    // The popover and this screen read the same prefs module (and choices).
    expect(voiceSrc).toContain("loadVoicePrefs, onVoicePrefs, saveVoicePrefs, REPLIES_CHOICES");
    expect(micSrc).toContain("entries={micMenuEntries({");
    expect(src_micMenu).toMatch(/for \(const c of REPLIES_CHOICES\)[\s\S]*?checked: o\.prefs\.replies === c\.value/);
  });
});

describe("Try it → Recognition offers the install when missing local models are what stops it", () => {
  const MISSING: VoiceView = {
    ...BUILTIN,
    server_ready: {
      ...BUILTIN.server_ready,
      stt: false,
      stt_backend: "",
      stt_detail: "local models not installed: Settings → Voice installs them",
    },
  };
  const READY: VoiceView = {
    ...BUILTIN,
    server_ready: { ...BUILTIN.server_ready, stt: true, stt_backend: "local", stt_detail: "faster-whisper small" },
  };
  const inst = (status: InstallStatus = { state: "idle" }, more: Partial<InstallProps> = {}): InstallProps => ({
    supported: true,
    status,
    touched: false,
    onInstall: () => {},
    ...more,
  });
  const hearRow = (html: string) => {
    const at = html.indexOf('id="voice-try-hear-row"');
    return at < 0 ? "" : html.slice(at, html.indexOf("</section>", at));
  };
  /** The one installer row, in Engines. */
  const installRow = (html: string) => {
    const at = html.indexOf('id="voice-install"');
    return at < 0 ? "" : html.slice(at, html.indexOf('class="ui-card-more"', at));
  };
  const esc = (t: string) => t.replace(/'/g, "&#x27;");

  it("reads the server's verdict", () => {
    expect(localModelsMissing(MISSING)).toBe(true);
    expect(localModelsMissing(READY)).toBe(false);
    expect(localModelsMissing(BUILTIN)).toBe(false);
    expect(localModelsMissing(null)).toBe(false);
    expect(tryInstallFix(MISSING, inst())).toBe(true);
    expect(tryInstallFix(MISSING, inst({ state: "idle" }, { supported: false }))).toBe(false);
    expect(tryInstallFix(MISSING, undefined)).toBe(false);
    expect(tryInstallFix(READY, inst())).toBe(false);
    // Running (a click here, or the server putting the packages back after an update): shown wherever it is.
    expect(tryInstallFix(BUILTIN, inst({ state: "running", step: "x" }))).toBe(true);
    // A failure this page saw stays in the row with Try again; a stale one from before does not.
    expect(tryInstallFix({ ...BUILTIN, server_ready: { ...BUILTIN.server_ready, stt: false, stt_detail: "x" } }, inst({ state: "failed", error: "e" }, { touched: true }))).toBe(true);
    expect(tryInstallFix({ ...BUILTIN, server_ready: { ...BUILTIN.server_ready, stt: false, stt_detail: "x" } }, inst({ state: "failed", error: "e" }))).toBe(false);
  });

  it("the Recognition row points at the one installer, not at a terminal command", () => {
    const full = render({ stt_backend: "local" }, MISSING, inst());
    const html = hearRow(full);
    // One installer (SPEC §9.3): the button is Engines', the row says where.
    expect(html).not.toContain("voice-install-btn");
    expect(html).toContain(esc(TRY_INSTALL_LINE));
    expect(tag(html, "voice-try-hear")).toContain("disabled");
    expect(html).not.toContain("No recognition is ready on the server");
    expect(html).not.toContain("uv sync");
    expect(tag(installRow(full), "voice-install-btn")).not.toContain("disabled");
    expect(installRow(full)).toContain(esc(INSTALL_LABEL));
    expect(full.match(/id="voice-install-btn"/g)).toHaveLength(1);
  });

  it("without the installer (an older server) the plain disabled Try button and the server's sentence", () => {
    for (const html of [hearRow(render({ stt_backend: "local" }, MISSING)), hearRow(render({ stt_backend: "local" }, MISSING, inst({ state: "idle" }, { supported: false })))]) {
      expect(html).not.toContain(esc(TRY_INSTALL_LINE));
      expect(tag(html, "voice-try-hear")).toContain("disabled");
      // On Settings → Voice itself the server's "Settings → Voice installs them" points at the button.
      expect(html).toContain("No recognition is ready on the server: local models not installed — install them under Recognition.");
    }
  });

  it("running: the step, the progress bar, the last log line and the busy button in the installer; a non-owner's button disabled with why", () => {
    const full = render({ stt_backend: "local" }, MISSING, inst({ state: "running", step: "reinstalling the local models' packages after the update", log: ["Fetching…"] }, { touched: true }));
    const html = installRow(full);
    expect(tag(html, "voice-install-btn")).toContain("disabled");
    expect(html).toContain("Installing: reinstalling the local models");
    expect(html).toContain("voice-install-progress");
    expect(html).toMatch(/id="voice-install-log"[^>]*>Fetching…</);
    expect(hearRow(full)).toContain(esc(TRY_INSTALL_LINE));
    const other = installRow(render({ stt_backend: "local" }, { ...MISSING, configure_allowed: false }, inst()));
    expect(tag(other, "voice-install-btn")).toContain("disabled");
    expect(other).toContain(esc(INSTALL_REFUSED));
  });

  it("once local models are ready the Try button is back", () => {
    const html = hearRow(render({ stt_backend: "local" }, READY, inst({ state: "done" }, { touched: true })));
    expect(html).not.toContain(esc(TRY_INSTALL_LINE));
    expect(html).toContain('id="voice-try-hear"');
    // (Disabled here only because node has no microphone.)
    expect(tag(html, "voice-try-hear")).toContain("can&#x27;t record");
  });
});

describe("Live words: Moonshine or whisper, and the fast-recognition installer", () => {
  /** Local recognition streams on whisper; Moonshine is not installed. */
  const WHISPER: VoiceView = {
    ...BUILTIN,
    server_ready: { ...BUILTIN.server_ready, stt: true, stt_backend: "local", stt_detail: "faster-whisper small", stt_stream: true },
    stream_engine: "whisper",
    stream_model: "base.en",
    stream_label: "Whisper base.en",
    moonshine: { available: false, reason: "moonshine-voice is not installed" },
  };
  const MOON: VoiceView = {
    ...WHISPER,
    stream_engine: "moonshine",
    stream_model: "tiny-streaming",
    stream_label: "Moonshine",
    moonshine: { available: true, reason: "" },
  };
  const fast = (status: InstallStatus = { state: "idle" }, more: Partial<InstallProps> = {}): InstallProps => ({
    supported: true,
    status,
    touched: false,
    onInstall: () => {},
    ...more,
  });
  const esc = (t: string) => t.replace(/'/g, "&#x27;");

  it("liveWordsLine names the engine that types the words, nothing when recognition doesn't stream", () => {
    expect(liveWordsLine(MOON)).toBe("Live words: Moonshine");
    expect(liveWordsLine(WHISPER)).toBe("Live words: Whisper base.en");
    // A server with the engine but no label.
    expect(liveWordsLine({ ...MOON, stream_label: undefined })).toBe("Live words: Moonshine");
    expect(liveWordsLine({ ...WHISPER, stream_label: undefined })).toBe("Live words: Whisper base.en");
    expect(liveWordsLine(BUILTIN)).toBe("");
    expect(liveWordsLine(null)).toBe("");
  });

  it("moonshineOffer: local streaming without Moonshine, unless a whisper model was picked", () => {
    expect(moonshineOffer(WHISPER, "")).toBe(true);
    expect(moonshineOffer(WHISPER, undefined)).toBe(true);
    expect(moonshineOffer(WHISPER, "moonshine")).toBe(true);
    expect(moonshineOffer(WHISPER, "base.en")).toBe(false);
    expect(moonshineOffer(MOON, "")).toBe(false);
    expect(moonshineOffer({ ...WHISPER, moonshine: undefined }, "")).toBe(false); // an older server
    expect(moonshineOffer(BUILTIN, "")).toBe(false);
  });

  it("whisper live: the line and why in More options, the one-click install in the installer row", () => {
    const html = render({ stt_backend: "local" }, WHISPER, undefined, fast());
    // Engine names live in Engines' More options (pass 2, M12).
    expect(html).toMatch(/id="voice-engine-tts"[\s\S]*class="ui-card-fold"[\s\S]*id="voice-live-words"[\s\S]*?class="ui-row-label">Live words: Whisper base.en</);
    expect(html).toContain(esc(MOONSHINE_WHY));
    expect(html).toContain(esc(MOONSHINE_LABEL));
    // The installer row says it plainly.
    expect(html).toMatch(/id="voice-install"[\s\S]*?class="ui-row-label">Fast recognition<[\s\S]*?data-what="moonshine"/);
    expect(html).toContain(esc(FAST_WHY));
    expect(tag(html, "voice-install-btn")).not.toContain("disabled");
    expect(html).toMatch(new RegExp(`id="voice-install-btn">${FAST_LABEL.replace(/[()]/g, "\\$&")}<`));
  });

  it("accurateOff: Moonshine live with whisper's accurate pass off — the setting first, else the server's model", () => {
    expect(accurateOff(MOON, "off")).toBe(true);
    expect(accurateOff(MOON, " OFF ")).toBe(true);
    expect(accurateOff(MOON, "")).toBe(false);
    expect(accurateOff(MOON, "medium.en")).toBe(false);
    expect(accurateOff({ ...MOON, final_model: "" }, undefined)).toBe(true);
    expect(accurateOff({ ...MOON, final_model: "small.en" }, undefined)).toBe(false);
    expect(accurateOff(MOON, undefined)).toBe(false); // an older server: no word
    expect(accurateOff(WHISPER, "off")).toBe(false); // whisper's own fast words still type
    expect(accurateOff(null, "off")).toBe(false);
  });

  it("Moonshine live, the accurate pass off: the row says dictation types nothing, and turns it back on", () => {
    const html = render({ stt_backend: "local", stt_final: "off" }, MOON, undefined, fast());
    expect(html).toMatch(/id="voice-accurate-off"[\s\S]*?class="ui-row-label">Live words: Moonshine</);
    expect(html).toContain(esc(ACCURATE_OFF_LINE));
    expect(tag(html, "voice-accurate-on-btn")).not.toContain("disabled");
    expect(html).toContain(ACCURATE_ON_LABEL);
    const viewer = render({ stt_backend: "local", stt_final: "off" }, { ...MOON, configure_allowed: false }, undefined, fast());
    expect(tag(viewer, "voice-accurate-on-btn")).toContain("disabled");
    // The button saves voice.stt_final back to "" (the one-shot model).
    expect(voiceSrc).toMatch(/id="voice-accurate-on-btn"[\s\S]{0,120}model\.saveField\("voice", "stt_final", ""\)/);
    // On, or on whisper: no warning.
    expect(render({ stt_backend: "local" }, MOON, undefined, fast())).not.toContain("voice-accurate-off");
    expect(render({ stt_backend: "local", stt_final: "off" }, WHISPER, undefined, fast())).not.toContain("voice-accurate-off");
  });

  it("Moonshine live: only the line, no button", () => {
    const html = render({ stt_backend: "local" }, MOON, undefined, fast());
    expect(html).toMatch(/id="voice-live-words"[\s\S]*?class="ui-row-label">Live words: Moonshine</);
    expect(html).not.toContain('id="voice-install"');
  });

  it("an explicit whisper model shows the line without the offer", () => {
    const html = render({ stt_backend: "local", stt_stream_model: "small.en" }, { ...WHISPER, stream_label: "Whisper small.en" }, undefined, fast());
    expect(html).toContain("Live words: Whisper small.en");
    expect(html).not.toContain('id="voice-install"');
  });

  it("no line and no button when recognition doesn't stream", () => {
    const html = render({}, BUILTIN, undefined, fast());
    expect(html).not.toContain("voice-live-words");
    expect(html).not.toContain('id="voice-install"');
  });

  it("running, failed with a next step, done", () => {
    const running = render({ stt_backend: "local" }, WHISPER, undefined, fast({ state: "running", step: "downloading streaming model (moonshine tiny-streaming)" }, { touched: true }));
    expect(tag(running, "voice-install-btn")).toContain("disabled");
    expect(running).toContain("Installing: downloading streaming model (moonshine tiny-streaming)");
    const failed = render({ stt_backend: "local" }, WHISPER, undefined, fast({ state: "failed", error: "uv exited 1" }, { touched: true }));
    expect(failed).toContain(esc("Couldn't install: uv exited 1. " + MOONSHINE_NEXT));
    // Never sends you to doctor (whose fix is this very button).
    expect(failed).not.toContain("doctor");
    // A network failure says what to check, at Moonshine's size for a full disk.
    const net = render({ stt_backend: "local" }, WHISPER, undefined, fast({ state: "failed", error: "installing packages failed: dns error: failed to lookup address information" }, { touched: true }));
    expect(net).toContain(esc(INSTALL_NEXT_NET + " " + MOONSHINE_NEXT));
    expect(moonshineView({ state: "failed", error: "No space left on device" }, true).text).toContain(installNextDisk("about 200 MB"));
    expect(running).toContain('aria-label="Installing fast recognition"');
    expect(failed).toMatch(/id="voice-install-btn"[^>]*>Try again</);
    // Done: the verdict re-read says Moonshine is live; the outcome stays said.
    const done = render({ stt_backend: "local" }, MOON, undefined, fast({ state: "done" }, { touched: true }));
    expect(done).toContain(MOONSHINE_DONE + ".");
    expect(done).toContain("Live words: Moonshine");
    expect(done).not.toContain('id="voice-install-btn"');
  });

  it("a non-owner gets the refusal, not the next step", () => {
    expect(moonshineView({ state: "idle" }, false)).toMatchObject({ button: "install", disabled: true });
    expect(moonshineView({ state: "failed", error: "x" }, false).text).not.toContain(MOONSHINE_NEXT);
    const html = render({ stt_backend: "local" }, { ...WHISPER, configure_allowed: false }, undefined, fast());
    expect(tag(html, "voice-install-btn")).toContain("disabled");
  });

  it("installLocalModels({what: 'moonshine'}) posts what, the local install posts no body", async () => {
    const calls: Array<[string, unknown]> = [];
    const call = (async (path: string, opts?: unknown) => {
      calls.push([path, opts]);
      return (opts as RequestInit | undefined)?.method === "POST" ? {} : { state: "done", what: "moonshine" };
    }) as NonNullable<NonNullable<Parameters<typeof installLocalModels>[1]>["call"]>;
    const end = await installLocalModels(() => {}, { call, wait: async () => {}, what: "moonshine" });
    expect(calls[0]).toEqual(["/api/voice/install-local", { method: "POST", json: { what: "moonshine" } }]);
    expect(end.state).toBe("done");
    calls.length = 0;
    await installLocalModels(() => {}, { call, wait: async () => {} });
    expect(calls[0]).toEqual(["/api/voice/install-local", { method: "POST" }]);
  });
});

describe("one installer (SPEC §9.3, T-069): pickInstall", () => {
  const ok = (state: InstallStatus["state"] = "idle", touched = false): InstallProps => ({ supported: true, status: { state } as InstallStatus, touched, onInstall: () => {} });
  const get = (voice: Record<string, unknown>) => ({ get: (g: string, f: string) => (g === "voice" ? voice[f] : undefined) });
  const BASIC: VoiceView = { ...BUILTIN, system: { ...SYSTEM, stt_quality: "basic" } };
  const WHISPER: VoiceView = {
    ...BUILTIN,
    server_ready: { ...BUILTIN.server_ready, stt: true, stt_backend: "local", stt_detail: "faster-whisper small", stt_stream: true },
    stream_engine: "whisper",
    stream_model: "base.en",
    moonshine: { available: false, reason: "" },
  };
  const NO_VOICE = { ...BUILTIN, kokoro: { available: false, reason: "not installed" } } as VoiceView;

  it("offers what would go in now: local models first, then fast recognition, then the built-in voice", () => {
    const all = { local: ok(), moonshine: ok(), kokoro: ok() };
    expect(pickInstall(get({}), BASIC, all)).toMatchObject({ what: "local", offer: "basic" });
    expect(pickInstall(get({ stt_backend: "local" }), WHISPER, all)).toMatchObject({ what: "moonshine", offer: null });
    expect(pickInstall(get({}), NO_VOICE, all)).toMatchObject({ what: "kokoro" });
    expect(pickInstall(get({}), BUILTIN, all)).toBeNull();
    // Whisper's accurate pass off: Moonshine alone would type nothing, so no offer.
    expect(pickInstall(get({ stt_backend: "local", stt_final: "off" }), { ...WHISPER, stream_engine: "moonshine" }, all)).toBeNull();
  });

  it("the install running, or just run here, keeps the row whatever else would be offered", () => {
    expect(pickInstall(get({}), BASIC, { local: ok(), kokoro: ok("running") })).toMatchObject({ what: "kokoro" });
    expect(pickInstall(get({}), BUILTIN, { moonshine: ok("done", true) })).toMatchObject({ what: "moonshine" });
  });

  it("a server without an installer is never offered it", () => {
    const off: InstallProps = { ...ok(), supported: false };
    expect(pickInstall(get({}), BASIC, { local: off })).toBeNull();
    expect(pickInstall(get({}), BASIC, {})).toBeNull();
  });
});

describe("polish pass 5: what a failed install and a missing engine say next", () => {
  it("installNextStep reads the error: network, a full disk, or nothing to add", () => {
    expect(installNextStep("installing packages failed: dns error: failed to lookup address information", "x")).toBe(INSTALL_NEXT_NET);
    expect(installNextStep("downloading voice failed: error: Connection refused", "x")).toBe(INSTALL_NEXT_NET);
    expect(installNextStep("installing packages failed: OSError: [Errno 28] No space left on device", "about 300 MB")).toBe(
      installNextDisk("about 300 MB")
    );
    expect(installNextStep("uv exited 1", "x")).toBe("");
    expect(installNextStep(null, "x")).toBe("");
  });

  it("the server's 'Settings → Voice installs them' points at the button on this screen", () => {
    const d = "local models not installed: Settings → Voice installs them";
    expect(hereDetail("stt", d)).toBe("local models not installed — install them below");
    expect(hereDetail("tts", d)).toBe("local models not installed — install them under Recognition");
    expect(hereDetail("tts", "gpt-4o-mini-tts at api.openai.com")).toBe("gpt-4o-mini-tts at api.openai.com");
    const view: VoiceView = {
      server_ready: { stt: false, stt_backend: "local", stt_detail: d, tts: false, tts_backend: "local", tts_detail: d },
    };
    expect(readinessLine("tts", view, "server", "local").text).toBe(
      "Server voice not ready: local models not installed — install them under Recognition."
    );
    expect(tryState(view, true).say.why).not.toContain("Settings → Voice");
  });

  it("the voice alone on missing local models still gets the installer under Recognition", () => {
    const view: VoiceView = {
      ...BUILTIN,
      system: { ...SYSTEM, stt_quality: "good" },
      server_ready: { ...BUILTIN.server_ready, tts: false, tts_backend: "local", tts_detail: "local models not installed: Settings → Voice installs them" },
    };
    expect(installOffer("system", view)).toBe("local");
    expect(installOffer("system", { ...view, server_ready: { ...view.server_ready, tts: true } })).toBeNull();
  });
});

describe("plain words first, engine names under Advanced (pass 2, M12)", () => {
  const JARGON = /faster-whisper|piper|OpenAI|Kokoro|openedai|PyAV|ffmpeg|Moonshine|whisper|small\.en|base\.en/i;
  // What the screen shows with every More options fold shut, minus the ⓘ
  // tooltips (the server's own sentence is behind them on purpose).
  const shown = (html: string) =>
    unfolded(html)
      .replace(/<span[^>]*role="tooltip"[^>]*>[\s\S]*?<\/span>/g, "")
      .replace(/<[^>]+>/g, " ");
  const WHISPER: VoiceView = {
    ...BUILTIN,
    server_ready: { ...BUILTIN.server_ready, stt: true, stt_backend: "local", stt_detail: "faster-whisper small; ffmpeg is not on PATH: PyAV decodes", stt_stream: true },
    stream_engine: "whisper",
    stream_model: "base.en",
    stream_label: "Whisper base.en",
    moonshine: { available: false, reason: "moonshine-voice is not installed" },
  };
  const fast = (): InstallProps => ({ supported: true, status: { state: "idle" }, touched: false, onInstall: () => {} });

  it("the engine pickers name no project", () => {
    for (const o of [...VOICE_BACKENDS, ...TTS_BACKENDS]) expect(o.label, o.value).not.toMatch(JARGON);
    expect(VOICE_BACKENDS.map((o) => o.label)).toEqual(["This computer (built in)", "Your own model server", "Local models"]);
  });

  it("the readiness line is a verdict in words; the detail is its ⓘ", () => {
    expect(readyWords("stt", { ok: true, text: "Server recognition ready (local): faster-whisper small.en" }, true)).toBe("Recognition is ready.");
    expect(readyWords("tts", { ok: false, text: "Server voice not ready: piper missing" }, true)).toBe("The voice isn't ready yet.");
    // Before the server answers, the line still says it is checking.
    expect(readyWords("stt", { ok: false, text: "Checking the server…" }, false)).toBe("Checking the server…");
  });

  it("no intro, and nothing above the fold names an engine — even with a whisper live row and a basic recognizer", () => {
    const BASIC: VoiceView = { ...BUILTIN, system: { ...SYSTEM, stt_quality: "basic" } };
    const install = { supported: true, status: { state: "idle" }, touched: false, onInstall: () => {} } as unknown as InstallProps;
    for (const html of [render({}, BUILTIN), render({}, BASIC, install), render({ stt_backend: "local" }, WHISPER, install, fast())]) {
      expect(html).not.toContain('id="voice-intro"');
      expect(html).toContain('class="ui-card-fold"');
      const t = shown(html);
      const at = t.search(JARGON);
      expect(at < 0 ? null : t.slice(Math.max(0, at - 120), at + 60)).toBeNull();
    }
    // Engines' fold holds the live-words row and the model-server note.
    const fold = render({ stt_backend: "local" }, WHISPER, undefined, fast());
    const engines = fold.slice(0, fold.indexOf("</section>"));
    expect(engines.slice(engines.indexOf('class="ui-card-fold"'))).toMatch(/id="voice-live-words"[\s\S]*id="voice-own-models"/);
    // The fold is the card's More options (T-061: "Advanced" alone says
    // nothing about what is inside), its summary saying what is in it.
    expect(engines).toMatch(/<span class="ui-card-more-label">More options<\/span><span class="ui-card-more-sum">· Servers, keys and models, live words, your own model server<\/span>/);
  });
});
