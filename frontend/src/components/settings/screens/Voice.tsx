/** Settings → Voice (screen key "voice"): talking to sessions out loud, from
 * the desktop app's mic (top bar) and from the phone page (/m).
 *
 * What runs where: the phone uses its own engine by default; the desktop app
 * always uses the server's; the server's default is its built-in engine
 * (Windows' System.Speech — also from WSL — or macOS' Speech framework), so a
 * fresh install talks with no model download. Local models (faster-whisper /
 * piper) or an OpenAI-compatible host replace it only when someone picks one.
 *
 * In order: the intro; **Recognition** and **Voice** (the server's engine for
 * each, with the server's readiness line under it — `#voice-engines`, where
 * the mic and the phone page deep-link — and, under Recognition, the
 * one-click local-models installer when the built-in recognizer is basic or
 * local models are picked but missing; once local recognition streams, the
 * **Live words** row: which engine types the words — Moonshine or whisper —
 * and the one-click "Install fast recognition (Moonshine)" when it is
 * missing); **Assistant** (`#voice-assistant`, once the server reports its
 * built-in Kokoro voice: the talk level — `voice.assistant_talk` —, the
 * assistant's voice — `voice.assistant_voice`, from
 * GET /api/voice/voices?engine=kokoro, with ▶ to hear the picked one — and
 * its model, `voice.assistant_model`, plus the one-click "Install the
 * built-in voice" while Kokoro is missing); **On the phone page**, where the
 * phone page runs each (`voice.stt` / `voice.tts`, phone | server); **This
 * computer's mic** (per-browser prefs, and "Show me how" — the Voice tour);
 * **Voice words** (`voice.words`, ./VoiceWords.tsx); **Permission dialogs** (the approve-by-voice switch); **Try it** (speak a
 * sentence, hear three seconds back); **Privacy**.
 *
 * Built only from the shared Settings pieces, like every other screen: a
 * `.set-section` per concern under a `.set-section-title`, each field a
 * `.set-row` (label, control, hint), the switch a `.set-switch-row`, and the
 * installer and the Try-it buttons General's action rows (`.onboarding-action`:
 * label and hint left, button right), their progress and results in the hint.
 *
 * The fields save through the regular settings model (POST /api/settings
 * {voice}); GET /api/voice?warm=0 — the server's offline verdict on the saved
 * fields, plus what the built-in engine has (`system`, absent on an older
 * server) — is re-read after every save. This used to be the bottom of the
 * phone screen (Mobile.tsx keeps a one-line pointer, `#mobile-voice`). */

import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, apiRaw } from "../../../api/client";
import { toast } from "../../../lib/toast";
import { startWavRecording } from "../../../lib/wavRecorder";
import { dictHint, loadVoicePrefs, onVoicePrefs, saveVoicePrefs, REPLIES_CHOICES, voiceAudioCtx, type VoicePrefs } from "../../../lib/voiceDesktop";
import { DEFAULT_VOICE_CFG, localVoice } from "../../../lib/voiceDesktop";
import { micDiagnostics, talkHotkey } from "../../TopBarMic";
import { MIC_CONSTRAINTS } from "../../../lib/voiceMic";
import { onWakeStatus, wakeStatus, wakeSwitchHint, wakeSwitchLabel } from "../../../lib/wakeWord";
import { applyVoiceView, quoted } from "../../../lib/voiceWords";
import { useVoiceWords } from "../../../lib/useVoiceWords";
import { replayTour } from "../../onboarding/replayTour";
import { VoiceWordsBlock } from "./VoiceWords";
import { PronounceBlock } from "./Pronounce";
import type { ScreenProps } from "../SettingsDialog";
import { SECRET_MASK, SettingField, useSettings, type SettingsModel } from "../useSettings";
import { AdvancedFold } from "../settingsMode";
import { InfoTip } from "../../InfoTip";
import "./voice.css";
import { Icon } from "../../../icons";

/** GET /api/voice: where the phone page runs speech, the server's verdict on
 * the saved backend fields (core/speech.py describe()) and the built-in
 * engine's report. */
export interface VoiceView {
  stt?: string;
  tts?: string;
  approve_dialogs?: boolean;
  agent_words?: boolean;
  backends?: { stt?: string[]; tts?: string[] };
  server_ready?: {
    stt?: boolean;
    tts?: boolean;
    detail?: string;
    stt_backend?: string;
    stt_detail?: string;
    tts_backend?: string;
    tts_detail?: string;
    /** The ready recognition streams (POST /api/voice/stream: `local`). */
    stt_stream?: boolean;
  };
  /** The live transcript's engine for English while recognition streams
   * (core/speech.py describe(): "moonshine" | "whisper"; "" otherwise), its
   * model ("tiny-streaming", "base.en") and the label people read
   * ("Moonshine", "Whisper base.en"); absent on a server older than them. */
  stream_engine?: string;
  stream_model?: string;
  stream_label?: string;
  /** The accurate pass's model (whisper, `voice.stt_final`) while recognition
   * streams; "" when it is off. Absent on an older server. */
  final_model?: string;
  /** Whether the Moonshine streaming lane could run on the server, and why
   * not (`speech_moonshine.unavailable_reason`); absent on an older server. */
  moonshine?: { available?: boolean; reason?: string };
  /** The built-in Kokoro voice (core/speech.py `_kokoro_status`): whether it
   * can speak, why not, whether it is loaded and the assistant's voice;
   * absent on a server older than the voice assistant. */
  kokoro?: { available?: boolean; reason?: string; loaded?: boolean; voice?: string };
  /** The built-in engine; absent on a server older than it. */
  system?: {
    available?: boolean;
    platform?: "windows" | "wsl" | "mac" | "none" | string;
    detail?: string;
    voices?: string[];
    recognizers?: string[];
    /** How well its recognizer hears: "basic" (Windows' desktop SAPI one,
     * also from WSL) or "good" (macOS'); absent on an older server. */
    stt_quality?: "basic" | "good" | string;
  };
  /** The voice words in effect (the defaults overlaid) and the defaults
   * (lib/voiceWords); absent on a server older than them. */
  words?: Record<string, unknown>;
  words_default?: Record<string, unknown>;
  /** The person's own pronunciations (`voice.pronounce`, screens/Pronounce.tsx,
   * lib/spokenText); absent on a server older than them. */
  pronounce?: Array<{ say: string; as: string }>;
  /** Whether this viewer may change the server (auth.may_configure). Absent
   * means the server didn't say: assume yes — an owner-only POST answers a
   * refusal with its own 403 sentence anyway. */
  configure_allowed?: boolean;
}

export type VoiceKind = "stt" | "tts";

const KIND_WORD: Record<VoiceKind, string> = { stt: "recognition", tts: "voice" };

/** The backend picker, the built-in engine first. A saved "" means "the first
 * ready one" — the built-in engine wherever it exists (effectiveBackend). */
export const VOICE_BACKENDS = [
  { value: "system", label: "This computer (built in)" },
  { value: "openai", label: "Your own model server" },
  { value: "local", label: "Local models" },
];

/** The voice's picker: the same, plus the built-in Kokoro voice (a voice
 * only: core/speech_kokoro.py), just ahead of piper as the server lists it. */
export const TTS_BACKENDS = [
  VOICE_BACKENDS[0],
  VOICE_BACKENDS[1],
  { value: "kokoro", label: "Built-in natural voice" },
  VOICE_BACKENDS[2],
];

/** The backend picker's options for a kind. */
export function backendOptions(kind: VoiceKind): Array<{ value: string; label: string }> {
  return kind === "tts" ? TTS_BACKENDS : VOICE_BACKENDS;
}

/** The backend a kind's block shows: the saved one, else the one the server
 * says "" resolved to, else the built-in engine. */
export function effectiveBackend(kind: VoiceKind, saved: string, view: VoiceView | null | undefined): string {
  if (saved) return saved;
  const id = (kind === "stt" ? view?.server_ready?.stt_backend : view?.server_ready?.tts_backend) || "";
  return backendOptions(kind).some((o) => o.value === id) ? id : "system";
}

/** Which fields a kind's block shows. Nothing while that kind runs on the
 * phone (the engine blocks here always describe the server, so they pass
 * "server"). On the server: the picker always; URL and key only for a host;
 * the model name for recognition on a host or local models (a whisper size)
 * and for a host's voice; the voice name only for the voice. The built-in
 * engine has nothing to fill in but which of its voices. */
export function voiceFields(
  kind: VoiceKind,
  where: string,
  backend: string
): { backend: boolean; url: boolean; key: boolean; model: boolean; voice: boolean } {
  if (where !== "server") return { backend: false, url: false, key: false, model: false, voice: false };
  if (backend === "system") return { backend: true, url: false, key: false, model: false, voice: kind === "tts" };
  // The built-in Kokoro voice: nothing but which of its voices.
  if (backend === "kokoro") return { backend: true, url: false, key: false, model: false, voice: kind === "tts" };
  const host = backend !== "local";
  return { backend: true, url: host, key: host, model: kind === "stt" || host, voice: kind === "tts" };
}

const noDot = (s: string) => s.replace(/\.\s*$/, "");

/** The server's pointer to this very screen (core/speech's "local models
 * not installed: Settings → Voice installs them", right for the mic and the
 * phone page), as this screen says it: the button under Recognition. */
const HERE_POINTER = /:\s*Settings → Voice installs them\b/;
export function hereDetail(kind: VoiceKind | "try", detail: string): string {
  if (!HERE_POINTER.test(detail)) return detail;
  return detail.replace(HERE_POINTER, kind === "stt" ? " — install them below" : " — install them under Recognition");
}

/** What the readiness line adds for a local voice host: it is not probed. */
export const VOICE_HOST_ON_USE = "starts when you use voice, stops when idle";

/** The line under a kind's fields: the server's verdict from GET /api/voice
 * (text "" while that kind runs on the phone — nothing to report). With the
 * built-in engine picked, its own sentence ("Windows via WSL — recognizer
 * en-US, voices David, Zira", the Linux one, macOS' permission one) is the
 * detail. */
export function readinessLine(
  kind: VoiceKind,
  view: VoiceView | null | undefined,
  where: string,
  backend = ""
): { ok: boolean; text: string } {
  if (where !== "server") return { ok: false, text: "" };
  const word = KIND_WORD[kind];
  if (!view) return { ok: false, text: "Checking the server…" };
  const sr = view.server_ready || {};
  const ok = !!(kind === "stt" ? sr.stt : sr.tts);
  const id = (kind === "stt" ? sr.stt_backend : sr.tts_backend) || "";
  let detail = (kind === "stt" ? sr.stt_detail : sr.tts_detail) || "";
  if (backend === "system" || (!backend && id === "system")) {
    // The built-in engine's sentence covers both kinds ("Recognition: … .
    // Voice: … ."): the kind's own detail says only this kind, so it wins
    // when the server gave one — except on Linux, where the system's "why
    // there is none" is the useful part.
    if (view.system?.detail) {
      if (!detail || view.system.platform === "none") detail = view.system.detail;
    } else if (!view.system && !ok) detail = detail || "this server has no built-in engine yet — update MindFlock";
  }
  detail = hereDetail(kind, noDot(detail));
  // A voice host on this machine or network (Voice Lab) is never asked from
  // here — it may be stopped while idle, and asking would start it: it
  // starts on its own with the first line said ("Say a test sentence" tries it).
  if (ok && kind === "tts" && id === "openai" && localVoice({ ...DEFAULT_VOICE_CFG, server_ready: sr }))
    detail += (detail ? " — " : "") + VOICE_HOST_ON_USE;
  if (ok) return { ok, text: `Server ${word} ready (${id || "server"})${detail ? ": " + detail : ""}.` };
  return { ok, text: `Server ${word} not ready${detail ? ": " + detail : ""}.` };
}

/** The readiness verdict in plain words — what the line under an engine
 * says; readinessLine's full sentence (the server's detail) is its ⓘ. */
export function readyWords(kind: VoiceKind, line: { ok: boolean; text: string }, loaded: boolean): string {
  if (!loaded) return line.text;
  const what = kind === "stt" ? "Recognition" : "The voice";
  return line.ok ? what + " is ready." : what + " isn't ready yet.";
}

/** Whether each Try-it button can run, and the reason it can't. */
export function tryState(
  view: VoiceView | null | undefined,
  canRecord: boolean
): { say: { ok: boolean; why: string }; hear: { ok: boolean; why: string } } {
  if (!view) {
    const why = "Checking the server…";
    return { say: { ok: false, why }, hear: { ok: false, why } };
  }
  const sr = view.server_ready || {};
  const say = sr.tts
    ? { ok: true, why: "" }
    : { ok: false, why: "No voice is ready on the server" + (sr.tts_detail ? ": " + hereDetail("try", noDot(sr.tts_detail)) : "") + "." };
  const hear = !sr.stt
    ? { ok: false, why: "No recognition is ready on the server" + (sr.stt_detail ? ": " + hereDetail("try", noDot(sr.stt_detail)) : "") + "." }
    : !canRecord
      ? { ok: false, why: "This browser can't record from a microphone." }
      : { ok: true, why: "" };
  return { say, hear };
}

export const TEST_SENTENCE = "This is MindFlock speaking.";
export const LISTEN_SECONDS = 3;

/** A Try-it outcome: the line shown under the buttons. */
export interface TryResult {
  ok: boolean;
  text: string;
}

async function errorOf(r: Response): Promise<string> {
  const j = (await r.json().catch(() => ({}))) as { error?: string; detail?: string };
  return j.error || j.detail || "HTTP " + r.status;
}

/** "Say a test sentence": POST /api/voice/speak, then play the bytes through
 * `ctx` (made inside the click — one made outside a gesture stays muted). */
export async function speakTest(ctx: AudioContext | null, backend: string, now = () => Date.now()): Promise<TryResult> {
  if (!ctx) return { ok: false, text: "This browser can't play audio from the server." };
  const t0 = now();
  try {
    const r = await apiRaw("/api/voice/speak", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: TEST_SENTENCE }),
    });
    if (!r.ok) return { ok: false, text: "Couldn't speak: " + (await errorOf(r)) + "." };
    const bytes = await r.arrayBuffer();
    const ms = now() - t0;
    const audio = await ctx.decodeAudioData(bytes);
    const src = ctx.createBufferSource();
    src.buffer = audio;
    src.connect(ctx.destination);
    src.start(0);
    return { ok: true, text: `Spoke with ${backend || "the server"} in ${ms} ms.` };
  } catch (err) {
    return { ok: false, text: "Couldn't speak: " + noDot(String((err as Error)?.message || err)) + "." };
  }
}

/** "Try recognition", after the recording: POST /api/voice/transcribe with
 * the WAV, and say what came back. */
export async function transcribeTest(wav: Blob, lang: string): Promise<TryResult> {
  try {
    const r = await apiRaw("/api/voice/transcribe?lang=" + encodeURIComponent(lang), {
      method: "POST",
      headers: { "Content-Type": "audio/wav" },
      body: wav,
    });
    if (!r.ok) return { ok: false, text: "Couldn't transcribe: " + (await errorOf(r)) + "." };
    const j = (await r.json().catch(() => ({}))) as { text?: string; backend?: string; ms?: number };
    const how = `(${j.backend || "server"}${typeof j.ms === "number" ? ", " + Math.round(j.ms) + " ms" : ""})`;
    const text = String(j.text || "").trim();
    return text ? { ok: true, text: `Heard: “${text}” ${how}` } : { ok: false, text: `Heard nothing ${how}. Speak up, or try again.` };
  } catch (err) {
    return { ok: false, text: "Couldn't reach the server: " + noDot(String((err as Error)?.message || err)) + "." };
  }
}

/** The sentence for a getUserMedia refusal. */
export function micErrorText(err: unknown): string {
  const name = (err as { name?: string })?.name || "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return "MindFlock may not use the microphone. Allow it for this page (and in your computer's privacy settings), then try again.";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "No microphone was found.";
  return "Couldn't open the microphone: " + noDot(String((err as Error)?.message || err)) + ".";
}

function newAudioCtx(): AudioContext | null {
  const AC =
    typeof window === "undefined"
      ? undefined
      : window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AC) return null;
  try {
    return new AC();
  } catch {
    return null;
  }
}

export function Voice(p: ScreenProps) {
  return <VoiceSection active={p.active} />;
}

/** The screen's live state: the settings document (every field saves on its
 * own, like the rest of Settings) and the server's verdict, re-read after
 * each save because it is about the saved fields. */
export function VoiceSection({ active }: { active: boolean }) {
  const model = useSettings();
  const [view, setView] = useState<VoiceView | null>(null);
  // Bumped after an install finishes: re-read the verdict even when the
  // settings doc came back unchanged.
  const [reread, setReread] = useState(0);
  const doc = model.settings;
  useEffect(() => {
    if (!active) return;
    let live = true;
    // `warm=0`: reading the verdict never wakes the voice (a local host
    // such as Voice Lab starts only when a line is said).
    api<VoiceView>("/api/voice?warm=0")
      .then((v) => {
        // The words saved here work at once: the mic's matchers and hints.
        applyVoiceView(v);
        if (live) setView(v);
      })
      .catch((err: Error) => {
        if (!live) return;
        const why = "could not ask the server: " + (err.message || "no answer");
        setView({ server_ready: { stt: false, tts: false, stt_detail: why, tts_detail: why } });
      });
    return () => {
      live = false;
    };
    // `doc` changes identity on every save, which is exactly when the verdict
    // may change.
  }, [active, doc, reread]);

  const [installSupported, setInstallSupported] = useState(false);
  const [installStatus, setInstallStatus] = useState<InstallStatus>({ state: "idle" });
  const [installTouched, setInstallTouched] = useState(false);
  // Which install the status is about: the local models or Moonshine (one
  // runs at a time; each row shows only its own).
  const [installWhat, setInstallWhat] = useState<InstallWhat>("local");
  const following = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const alive = () => mounted.current;
  const settle = async (s: InstallStatus) => {
    following.current = false;
    // On success the server switched voice.stt_backend to "local" itself
    // (Moonshine's changes no setting, but the live engine changed): re-read
    // the settings and the verdict, the way a save does.
    if (s.state === "done" && mounted.current) {
      await model.reload();
      setReread((n) => n + 1);
    }
  };
  // What the installer is doing now (an older server has none: 404, no
  // button); one already running — reopened mid-install — is followed.
  useEffect(() => {
    if (!active) return;
    api<InstallStatus>("/api/voice/install-local")
      .then((s) => {
        if (!mounted.current) return;
        setInstallSupported(true);
        if (s?.what === "moonshine" || s?.what === "local" || s?.what === "kokoro") setInstallWhat(s.what);
        if (s?.state === "running" && !following.current) {
          following.current = true;
          setInstallTouched(true);
          setInstallStatus(s);
          void pollInstall(setInstallStatus, { alive }).then(settle);
        } else if (s?.state === "failed" && !following.current) setInstallStatus(s);
      })
      .catch(() => {});
    // `model` is read inside `settle` only; re-running on its identity would
    // re-ask the server on every save.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);
  const start = (what: InstallWhat) => {
    if (following.current) return;
    following.current = true;
    setInstallWhat(what);
    setInstallTouched(true);
    void installLocalModels(setInstallStatus, { alive, what }).then(settle);
  };
  const idle: InstallStatus = { state: "idle" };
  const install: InstallProps = {
    supported: installSupported,
    status: installWhat === "local" ? installStatus : idle,
    touched: installTouched && installWhat === "local",
    onInstall: () => start("local"),
  };
  const fast: InstallProps = {
    supported: installSupported,
    status: installWhat === "moonshine" ? installStatus : idle,
    touched: installTouched && installWhat === "moonshine",
    onInstall: () => start("moonshine"),
  };
  const voiceInstall: InstallProps = {
    supported: installSupported,
    status: installWhat === "kokoro" ? installStatus : idle,
    touched: installTouched && installWhat === "kokoro",
    onInstall: () => start("kokoro"),
  };

  const clearKey = async (kind: VoiceKind) => {
    // POST /api/settings keeps a secret sent blank (the app-wide convention),
    // so forgetting one is its own owner-only call.
    try {
      await api("/api/voice/clear-key", { json: { kind } });
      toast("Key removed");
      await model.reload();
    } catch (err) {
      toast((err as Error).message || "Couldn't remove the key");
    }
  };

  return (
    <VoiceSectionView
      model={model}
      view={view}
      onClearKey={clearKey}
      install={install}
      fast={fast}
      assistant={voiceInstall}
      tryRow={<TryRow view={view} install={install} />}
    />
  );
}

/** The screen's markup, given the model and the server's verdict (so a test
 * can render it without a dialog or a fetch). `tryRow` defaults to the
 * buttons with no live handlers' state. */
export function VoiceSectionView({
  model,
  view,
  onClearKey,
  install,
  fast,
  assistant,
  tryRow,
}: {
  model: SettingsModel;
  view: VoiceView | null;
  onClearKey(kind: VoiceKind): void;
  /** The local-models installer; none (a test, an older server) draws no button. */
  install?: InstallProps;
  /** The Moonshine installer (the Live words row's button); none draws no button. */
  fast?: InstallProps;
  /** The built-in voice's installer (the Assistant section's button); none draws no button. */
  assistant?: InstallProps;
  tryRow?: ReactNode;
}) {
  const approve = model.get("voice", "approve_dialogs") !== false;
  // Flat, like every screen: the section's titles and rows are its direct
  // children (screens.css spaces those), and a concern that needs an anchor
  // is a shared .set-section, which spaces its own the same way.
  return (
    <section id="voice-screen">
      {/* No intro: the screen's head already says what Voice is for, and the
          engines say the rest. Engine and model names (whisper sizes,
          Moonshine, model servers by their project names) are for whoever
          runs one: they sit in the Advanced fold under the engines, folded
          in basic mode too, so the screen opens on plain choices. */}
      <div className="set-section" id="voice-engines">
        <VoiceKindBlock kind="stt" title="Recognition" model={model} view={view} onClearKey={onClearKey} install={install} />
        <VoiceKindBlock kind="tts" title="Voice" model={model} view={view} onClearKey={onClearKey} />
        <AdvancedFold id="voice-advanced" summary="Advanced" basic defaultOpen={false}>
          <LiveWordsRow model={model} view={view} fast={fast} />
          <p className="set-hint set-block-hint" id="voice-own-models">
            <strong>Bring your own models.</strong> Any model server that speaks the OpenAI shape plugs in as
            <em> Your own model server</em> — your own cloned voices in Voice Lab, Kokoro-FastAPI or
            openedai-speech for the voice, a local whisper server for recognition, or a hosted service. Give it
            the server's URL; a server on this computer or your network needs no API key. Swap models any time
            by changing the Model and Voice name fields.
          </p>
        </AdvancedFold>
      </div>
      {view?.kokoro && <AssistantBlock model={model} view={view} install={assistant} />}
      <div className="set-section" id="voice-phone">
        <h3 className="set-section-title">On the phone page</h3>
        <p className="set-hint" id="voice-phone-hint">
          The phone's own engine needs nothing set up. The desktop app always uses this computer.
        </p>
        <PhoneWhere kind="stt" title="Recognition runs on" />
        <PhoneWhere kind="tts" title="The voice runs on" />
      </div>
      <MicPrefs />
      <VoiceWordsBlock model={model} view={view} />
      <PronounceBlock model={model} view={view} />
      <h3 className="set-section-title">Permission dialogs</h3>
      <div className="set-row set-switch-row" id="voice-approve-row">
        <span className="notif-rule-text">
          <span className="set-label" id="voice-approve-label">
            Approve dialogs by voice
          </span>
          <span className="set-hint notif-rule-desc">
            A spoken yes or no answers a permission dialog after its command is read aloud. 'Always' is
            only accepted when you say the word.
          </span>
        </span>
        {/* label wraps only the switch, so clicking the row text never flips it */}
        <label className="ca-switch">
          <input
            type="checkbox"
            id="voice-approve"
            aria-labelledby="voice-approve-label"
            checked={approve}
            onChange={(e) => {
              model.saveField("voice", "approve_dialogs", e.target.checked);
            }}
          />
          <span className="ca-slider" />
        </label>
      </div>
      {tryRow ?? <TryButtons view={view} install={install} />}
      <h3 className="set-section-title">Privacy</h3>
      {/* One stack of notes, at the in-field gap: they are one thought. */}
      <div className="set-row" id="voice-privacy-notes">
        <p className="set-hint" id="voice-privacy-local">
          The built-in engines (Windows' and Apple's on-device speech) and local models keep your audio on
          this computer. Your own model server, or a hosted one, receives what you send it.
        </p>
        <p className="set-hint" id="voice-privacy">
          The phone's own recognition sends audio to Google on Android and to Apple on iOS when no on-device
          model exists.
        </p>
        <p className="set-hint" id="voice-iphone">
          DuckDuckGo, Firefox and in-app browsers have no speech recognition of their own; recognition on this
          computer works in all of them. On iPhone, voice needs a Safari tab: the home-screen icon cannot hear you. Recognition on this
          computer fixes that.
        </p>
      </div>
    </section>
  );
}

/** This computer's mic, as the top-bar mic's popover sets it (the same
 * per-browser prefs, lib/voiceDesktop loadVoicePrefs): Read replies aloud —
 * Off (the desktop's default), replies to what you said by voice, or
 * everything every session says — and the push-to-talk mode. Both surfaces
 * follow each other through VOICE_PREFS_EVENT. */
export function MicPrefs() {
  const [prefs, setPrefs] = useState<VoicePrefs>(loadVoicePrefs);
  useEffect(() => onVoicePrefs(setPrefs), []);
  // Why standby stopped (the top-bar mic runs it: lib/wakeWord).
  const [wakeLine, setWakeLine] = useState(() => wakeStatus().line);
  useEffect(() => onWakeStatus((s) => setWakeLine(s.line)), []);
  const words = useVoiceWords();
  const save = (p: VoicePrefs) => {
    setPrefs(p);
    saveVoicePrefs(p);
  };
  return (
    <>
      <h3 className="set-section-title">This computer's mic</h3>
      <p className="set-hint" id="voice-mic-hint">
        The mic in the top bar; the same choices are in its popover. These are per browser.{" "}
        <button type="button" className="linklike" id="voice-tour-link" data-tour-id="voice" onClick={() => replayTour("voice")}>
          Show me how
        </button>
      </p>
      <div className="set-row" id="voice-replies-row">
        <span className="notif-rule-text">
          <span className="set-label" id="voice-replies-label">
            Read replies aloud
          </span>
          <span className="set-hint notif-rule-desc">
            Off by default here. A line from a session other than the one in front of you starts with its
            name; lines from several sessions play one at a time, never over each other. A question read
            out opens the mic for your answer.
          </span>
        </span>
        <div className="voice-ptt-choices" id="voice-replies" role="radiogroup" aria-labelledby="voice-replies-label">
          {REPLIES_CHOICES.map((c) => (
            <label className="voice-ptt-choice" key={c.value}>
              <input
                type="radio"
                name="voice-replies"
                value={c.value}
                checked={prefs.replies === c.value}
                onChange={() => save({ ...prefs, replies: c.value })}
              />
              <span>{c.label}</span>
            </label>
          ))}
        </div>
      </div>
      <div className="set-row" id="voice-ptt-row">
        <span className="set-label">Push to talk</span>
        <div className="voice-ptt-choices" role="radiogroup" aria-label="Push to talk">
          <label className="voice-ptt-choice">
            <input type="radio" name="voice-ptt" checked={prefs.ptt !== "hold"} onChange={() => save({ ...prefs, ptt: "toggle" })} />
            <span>Click to talk — press to start; it listens until you say {quoted(words.end[0])} or press again</span>
          </label>
          <label className="voice-ptt-choice">
            <input type="radio" name="voice-ptt" checked={prefs.ptt === "hold"} onChange={() => save({ ...prefs, ptt: "hold" })} />
            <span>Hold to talk — hold the mic or the Talk hotkey while you speak</span>
          </label>
        </div>
      </div>
      <div className="set-row set-switch-row" id="voice-wake-row">
        <span className="notif-rule-text">
          <span className="set-label" id="voice-wake-label">
            {wakeSwitchLabel(words)}
          </span>
          <span className="set-hint notif-rule-desc" id="voice-wake-hint">
            {wakeSwitchHint(words)}
          </span>
          {prefs.wake && wakeLine && (
            <span className="set-hint notif-rule-desc" id="voice-wake-line">
              {wakeLine}
            </span>
          )}
        </span>
        {/* label wraps only the switch, so clicking the row text never flips it */}
        <label className="ca-switch">
          <input
            type="checkbox"
            id="voice-wake"
            aria-labelledby="voice-wake-label"
            checked={!!prefs.wake}
            onChange={(e) => {
              // In the click: the audio engine starts here, so standby can.
              if (e.target.checked) voiceAudioCtx();
              save({ ...prefs, wake: e.target.checked });
            }}
          />
          <span className="ca-slider" />
        </label>
      </div>
      <div className="set-row set-switch-row" id="voice-confirm-row">
        <span className="notif-rule-text">
          <span className="set-label" id="voice-confirm-label">
            Spoken confirmations
          </span>
          <span className="set-hint notif-rule-desc" id="voice-confirm-hint">
            Say “Sent.” or “Cleared.” in the reply voice for what you did, even with Read replies aloud off. Off
            unless you want them: the chimes answer a start and a stop, and a switch says the session's name anyway.
          </span>
        </span>
        <label className="ca-switch">
          <input
            type="checkbox"
            id="voice-confirm"
            aria-labelledby="voice-confirm-label"
            checked={prefs.confirm !== false}
            onChange={(e) => {
              if (e.target.checked) voiceAudioCtx();
              save({ ...prefs, confirm: e.target.checked });
            }}
          />
          <span className="ca-slider" />
        </label>
      </div>
      <div className="set-row set-switch-row" id="voice-sounds-row">
        <span className="notif-rule-text">
          <span className="set-label" id="voice-sounds-label">
            Sounds
          </span>
          <span className="set-hint notif-rule-desc" id="voice-sounds-hint">
            A rising chime when the mic starts listening, a falling one when it stops.
          </span>
        </span>
        <label className="ca-switch">
          <input
            type="checkbox"
            id="voice-sounds"
            aria-labelledby="voice-sounds-label"
            checked={prefs.sounds !== false}
            onChange={(e) => {
              if (e.target.checked) voiceAudioCtx();
              save({ ...prefs, sounds: e.target.checked });
            }}
          />
          <span className="ca-slider" />
        </label>
      </div>
      {/* What the top-bar mic's options no longer explain (they are controls
          only): how dictation and hands-free answers work, and its diagnostics. */}
      <div className="set-row" id="voice-mic-howto">
        <p className="set-hint" id="voice-mic-typing">
          The words are typed into the session as you speak, and corrected when the accurate pass hears a
          phrase otherwise. {dictHint(words)}; Esc takes them back. A click keeps the mic on across messages until
          {" " + quoted(words.end[0])}. Say {quoted(words.stop.find((p) => p.includes(" ")) || words.stop[0])} to stop, “focus 3” or
          “next session” to switch, and “yes”, “no”, “always” or a number to answer a dialog. Hotkey:{" "}
          {talkHotkey() || "the Talk shortcut in Keyboard shortcuts"}.
        </p>
        <p className="set-hint" id="voice-mic-handsfree">
          With Read replies aloud on, a dialog on the focused session — or a question in a reply to what you
          sent — is read out and the mic listens 12 s for your answer.
        </p>
        <p className="set-hint" id="voice-mic-diag">
          {micDiagnostics()}
        </p>
      </div>
    </>
  );
}

/** The phone page's preference for one kind: its own engine, or this server
 * (unset reads as the phone, like the server's default). */
function PhoneWhere({ kind, title }: { kind: VoiceKind; title: string }) {
  const model = useSettings();
  const where = String(model.get("voice", kind) || "phone");
  return (
    <label className="set-row" data-phone-kind={kind}>
      <span className="set-label">{title}</span>
      <select data-group="voice" data-field={kind} value={where} onChange={(e) => model.saveField("voice", kind, e.target.value)}>
        <option value="phone">The phone</option>
        <option value="server">This computer</option>
      </select>
    </label>
  );
}

/** A check / failed status line in a hint (the readiness verdict, an install's end, a
 * Try-it result): the glyph in the colours the phone-setup checklist uses
 * (`.mobile-row-glyph`). */
function StatusText({ ok, text }: { ok: boolean; text: string }) {
  return (
    <>
      <span className={"mobile-row-glyph st-" + (ok ? "ok" : "fail")} aria-hidden="true">
        <Icon name={ok ? "check" : "st-failed"} size={12} />{" "}
      </span>
      {text}
    </>
  );
}

/** One kind — recognition or the voice: its title, the server's backend, the
 * fields that apply to it, then the server's verdict. Rendered flat into
 * `#voice-engines` (a .set-section), the title carrying `data-kind`. */
function VoiceKindBlock({
  kind,
  title,
  model,
  view,
  onClearKey,
  install,
}: {
  kind: VoiceKind;
  title: string;
  model: SettingsModel;
  view: VoiceView | null;
  onClearKey(kind: VoiceKind): void;
  install?: InstallProps;
}) {
  const saved = String(model.get("voice", kind + "_backend") || "");
  const backend = effectiveBackend(kind, saved, view);
  const f = voiceFields(kind, "server", backend);
  const line = readinessLine(kind, view, "server", backend);
  const keySaved = model.get("voice", kind + "_api_key") === SECRET_MASK;
  const local = backend === "local";
  const voices = view?.system?.voices || [];
  const offer = kind === "stt" ? installOffer(backend, view) : null;
  // Shown while it runs, and after this page ran it (its outcome), even once
  // local models are ready and the offer is gone.
  const showInstall =
    kind === "stt" && !!install?.supported && (!!offer || install.status.state === "running" || install.touched);
  return (
    <>
      <h3 className="set-section-title" data-kind={kind}>
        {title}
      </h3>
      {f.backend && (
        <label className="set-row">
          <span className="set-label">Engine</span>
          <select
            data-group="voice"
            data-field={kind + "_backend"}
            value={backend}
            onChange={(e) => model.saveField("voice", kind + "_backend", e.target.value)}
          >
            {backendOptions(kind).map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <span className="set-hint">
            {kind === "stt" ? "What turns your words into text." : "What reads the agent's words aloud."}
          </span>
        </label>
      )}
      {f.url && (
        <label className="set-row">
          <span className="set-label">URL</span>
          <SettingField group="voice" field={kind + "_url"} placeholder="https://api.openai.com/v1" />
          <span className="set-hint">
            The server's base URL. Your own server on this computer, e.g. http://127.0.0.1:8770/v1 for Voice
            Lab; blank means OpenAI; Groq: https://api.groq.com/openai/v1.
          </span>
        </label>
      )}
      {f.key && (
        // A <div>, not a <label>: Clear sits in the hint line, and a button
        // inside a label would also focus the field.
        <div className="set-row">
          <span className="set-label">API key</span>
          <SettingField group="voice" field={kind + "_api_key"} type="password" placeholder="none needed for a server on this computer" />
          {keySaved ? (
            <span className="test-row">
              <button
                type="button"
                className="test-btn"
                id={"voice-clear-" + kind}
                title="Forget the saved key"
                onClick={() => onClearKey(kind)}
              >
                Clear
              </button>
              <span className="set-hint">A key is saved. Leave blank to keep it.</span>
            </span>
          ) : (
            <span className="set-hint">
              Only for a hosted service. A server on this computer or your network needs none.
            </span>
          )}
        </div>
      )}
      {f.model && (
        <label className="set-row">
          <span className="set-label">Model</span>
          <SettingField
            group="voice"
            field={kind + "_model"}
            placeholder={local ? (kind === "stt" ? "auto" : "small") : kind === "stt" ? "gpt-transcribe" : "gpt-4o-mini-tts"}
          />
          <span className="set-hint">
            {local
              ? "Tiny, base, small or medium: bigger hears better and runs slower. Empty picks one for your language."
              : "The host's model name (Groq: whisper-large-v3-turbo)."}
          </span>
        </label>
      )}
      {f.voice && (
        <label className="set-row">
          <span className="set-label">Voice name</span>
          {backend === "system" && voices.length ? (
            <SettingField group="voice" field="tts_voice" options={systemVoiceOptions(voices, model.get("voice", "tts_voice"))} />
          ) : (
            <SettingField
              group="voice"
              field="tts_voice"
              placeholder={
                backend === "system"
                  ? "the system's default"
                  : backend === "kokoro"
                    ? "af_heart (blank: the assistant's voice)"
                    : local
                      ? "en_US-lessac-medium"
                      : "alloy"
              }
            />
          )}
        </label>
      )}
      {line.text && (
        // The verdict in plain words; the server's own sentence (engine
        // names, decoders, hosts) behind the ⓘ.
        <p className="set-hint" id={"voice-ready-" + kind}>
          <StatusText ok={line.ok} text={readyWords(kind, line, !!view)} />{" "}
          {view && (
            <InfoTip id={"voice-ready-" + kind + "-detail"} label="Details">
              {line.text}
            </InfoTip>
          )}
        </p>
      )}
      {showInstall && install && <InstallRow offer={offer} install={install} allowed={view?.configure_allowed !== false} />}
    </>
  );
}

/** The built-in voices as select options: the system default first, and a
 * saved name this computer doesn't have kept (said so) rather than silently
 * shown as another. */
export function systemVoiceOptions(voices: string[], saved: unknown): Array<{ value: string; label: string }> {
  const out = [{ value: "", label: "The system's default" }, ...voices.map((v) => ({ value: v, label: v }))];
  const s = saved == null ? "" : String(saved);
  if (s && !voices.includes(s)) out.push({ value: s, label: s + " (not on this computer)" });
  return out;
}

/** GET /api/voice/install-local: the one-click local-models install (the
 * packages into the server's own environment, then the whisper model and the
 * piper voice). `already` and `refused` are this page's own: the POST got a
 * 409 (someone else's install is running) or a 403 (not the owner). */
export interface InstallStatus {
  state: "idle" | "running" | "done" | "failed" | string;
  /** Which install (core/speech_install.py start's `what`); absent on an older server. */
  what?: InstallWhat | string;
  step?: string;
  log?: string[];
  started?: number | string | null;
  finished?: number | string | null;
  error?: string | null;
  already?: boolean;
  refused?: boolean;
}

/** The installer's live state, as the screen hands it to the markup:
 * `supported` once GET /api/voice/install-local answered (an older server has
 * no installer, so no button), `touched` once this page started or resumed
 * one (a "done" from before it opened says nothing about now). */
export interface InstallProps {
  supported: boolean;
  status: InstallStatus;
  touched: boolean;
  onInstall(): void;
}

export const INSTALL_LABEL = "Install local models (about 300 MB)";
export const INSTALL_BASIC_LINE =
  "Windows' built-in recognizer is basic. Local models recognise far better and stay on this computer.";
/** The Local models row's line before an install: what it gets you, not
 * which projects it downloads. */
export const LOCAL_MODELS_LINE = "Better recognition and a voice, both running on this computer.";
export const INSTALL_DONE = "Installed — recognition now uses local models";
export const INSTALL_REFUSED = "Only the owner can install models: do it on that computer itself.";
export const INSTALL_POLL_MS = 2000;

/** What the one installer puts in: the local models or Moonshine. */
export type InstallWhat = "local" | "moonshine" | "kokoro";
export const MOONSHINE_LABEL = "Install fast recognition (Moonshine, ~200 MB)";
export const MOONSHINE_WHY =
  "Moonshine types your words as you say them and has the text ready about 30 ms after you stop (whisper takes about a second). English only; long dictation is still polished by whisper.";
export const MOONSHINE_DONE = "Installed — live words now use Moonshine";
/** After a failed Moonshine install, past the reason and its next step:
 * nothing is lost (doctor would only send you back to this button). */
export const MOONSHINE_NEXT = "Live words keep using whisper meanwhile.";
/** A failed install's next step, by what its error says. */
export const INSTALL_NEXT_NET =
  "This computer couldn't reach the download servers: check that it is online (and any proxy or VPN), then try again.";
export const installNextDisk = (size: string) => `The disk is full: free ${size}, then try again.`;

/** The next step a failed install's error points at ("" when it names none:
 * the reason and Try again are all there is). `size` is the download's. */
export function installNextStep(error: string | null | undefined, size: string): string {
  const e = String(error || "");
  if (/no space left|disk (is )?full|ENOSPC|not enough space/i.test(e)) return installNextDisk(size);
  if (/dns error|lookup address|name resolution|could not resolve|failed to fetch|connection (refused|reset|error)|timed? ?out|network is unreachable|certificate|SSL|proxy/i.test(e))
    return INSTALL_NEXT_NET;
  return "";
}

/** The Live words row's first line: the engine that types the words while
 * recognition streams ("" when it does not, or an older server didn't say). */
export function liveWordsLine(view: VoiceView | null | undefined): string {
  if (!view?.server_ready?.stt_stream) return "";
  if (view.stream_label) return "Live words: " + view.stream_label;
  if (view.stream_engine === "moonshine") return "Live words: Moonshine";
  return view.stream_model ? "Live words: Whisper " + view.stream_model : "";
}

/** Moonshine types the live words but never a phrase's text — whisper's
 * accurate pass writes every word typed (owner rule 2026-11-08). With that
 * pass off (`voice.stt_final` "off") and Moonshine live, dictation types
 * nothing at all: the Live words row says so, with the way back. */
export const ACCURATE_OFF_LINE =
  "Dictation types nothing while whisper's accurate pass is off: Moonshine only hears the control words (“over”, “stop”, a switch) — whisper writes every word typed.";
export const ACCURATE_ON_LABEL = "Turn the accurate pass on";

/** Whether dictation would type nothing: Moonshine streams the live words
 * and the accurate pass is off — the setting says "off" (what this page is
 * about to save, read first) or, before it is read, the server names no
 * accurate model. */
export function accurateOff(view: VoiceView | null | undefined, finalSetting: unknown): boolean {
  if (view?.stream_engine !== "moonshine") return false;
  if (finalSetting !== undefined && finalSetting !== null) return String(finalSetting).trim().toLowerCase() === "off";
  return view.final_model === "";
}

/** Whether the Live words row offers the Moonshine install: local
 * recognition streams on whisper, the server says Moonshine can't run there
 * (an older server doesn't say: no offer), and `voice.stt_stream_model`
 * would use it (blank or "moonshine"; a whisper name is a choice). */
export function moonshineOffer(view: VoiceView | null | undefined, streamSetting: unknown): boolean {
  const sr = view?.server_ready;
  if (!sr?.stt_stream || sr.stt_backend !== "local") return false;
  if (!view?.moonshine || view.moonshine.available) return false;
  const s = String(streamSetting ?? "").trim().toLowerCase();
  return s === "" || s === "moonshine";
}

/** The Moonshine installer's button and line: `installView`'s, with its own
 * done line and a next step after a failure. */
export function moonshineView(st: InstallStatus, allowed: boolean): ReturnType<typeof installView> {
  const v = installView(st, allowed, "about 200 MB");
  if (st.state === "done") return { ...v, text: MOONSHINE_DONE + "." };
  if (st.state === "failed" && !st.refused && allowed) return { ...v, text: v.text + " " + MOONSHINE_NEXT };
  return v;
}

/** Whether the built-in recognizer is the basic one: the server says so in
 * `system.stt_quality`, or (a server between the two) in the built-in
 * engine's readiness detail. */
export function basicRecognizer(view: VoiceView | null | undefined): boolean {
  if (view?.system?.stt_quality) return view.system.stt_quality === "basic";
  const sr = view?.server_ready;
  return sr?.stt_backend === "system" && /basic accuracy/i.test(sr.stt_detail || "");
}

/** Why the installer shows under Recognition: "basic" (the built-in engine
 * is picked and hears poorly — with the recommendation line) or "local"
 * (local models are picked but not ready); null when local models already
 * recognise or there is nothing to recommend. */
export function installOffer(backend: string, view: VoiceView | null | undefined): "basic" | "local" | null {
  if (!view) return null;
  const sr = view.server_ready || {};
  // The voice on local models with them missing: the one installer is here
  // (the Voice block's line points at it), whatever recognition uses.
  if (!sr.tts && /local models not installed/i.test(sr.tts_detail || "")) return "local";
  if (sr.stt_backend === "local" && sr.stt) return null;
  if (backend === "local") return "local";
  if (backend === "system" && basicRecognizer(view)) return "basic";
  return null;
}

/** Recognition is not ready because the local models are not installed
 * (the server's own verdict, whichever engine the saved field names). */
export function localModelsMissing(view: VoiceView | null | undefined): boolean {
  const sr = view?.server_ready;
  return !!sr && !sr.stt && /local models not installed/i.test(sr.stt_detail || "");
}

/** Whether the Try-it Recognition row offers the install instead of its
 * disabled Try button: the installer exists, and either it is running (a
 * click here, or the server putting the packages back after an update) or
 * missing local models are what stops recognition — a terminal command in a
 * hint is no fix. Once the install is done the server reloads as ready and
 * the Try button is back. */
export function tryInstallFix(view: VoiceView | null | undefined, install: InstallProps | null | undefined): boolean {
  if (!install?.supported) return false;
  const st = install.status.state;
  if (st === "running") return true;
  if (view?.server_ready?.stt) return false;
  return localModelsMissing(view) || (st === "failed" && install.touched);
}

/** The Recognition row's line before the install is started from there. */
export const TRY_INSTALL_LINE = "Local models aren't installed on the server yet. Install them here; they run on this computer.";

/** The installer row's button and line for a status (`allowed` false: the
 * viewer may not change the server; `size`: the download's, for a failure's
 * next step). */
export function installView(
  st: InstallStatus,
  allowed: boolean,
  size = "about 300 MB"
): { button: "install" | "retry" | "busy" | null; disabled: boolean; text: string; last: string } {
  const last = st.state === "running" ? (st.log || []).filter(Boolean).slice(-1)[0] || "" : "";
  if (st.state === "running") {
    const head = st.already ? "Already installing" : "Installing";
    return { button: "busy", disabled: true, text: st.step ? `${head}: ${noDot(st.step)}` : head, last };
  }
  if (st.state === "done") return { button: null, disabled: true, text: INSTALL_DONE + ".", last };
  if (st.refused) return { button: "install", disabled: true, text: noDot(st.error || INSTALL_REFUSED) + ".", last };
  if (!allowed) return { button: "install", disabled: true, text: INSTALL_REFUSED, last };
  if (st.state === "failed") {
    const next = installNextStep(st.error, size);
    const text = "Couldn't install: " + noDot(st.error || "the server gave no reason") + "." + (next ? " " + next : "");
    return { button: "retry", disabled: false, text, last };
  }
  return { button: "install", disabled: false, text: "", last };
}

type Call = <T = unknown>(path: string, opts?: RequestInit & { json?: unknown }) => Promise<T>;
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** Follow a running install: GET every `every` ms until it isn't running,
 * reporting each read. Three failed reads in a row end it as failed. */
export async function pollInstall(
  onStatus: (s: InstallStatus) => void,
  {
    call = api as Call,
    wait = sleep,
    every = INSTALL_POLL_MS,
    alive = (): boolean => true,
    already = false,
  }: { call?: Call; wait?: (ms: number) => Promise<void>; every?: number; alive?: () => boolean; already?: boolean } = {}
): Promise<InstallStatus> {
  let misses = 0;
  for (;;) {
    await wait(every);
    if (!alive()) return { state: "running", already };
    let s: InstallStatus;
    try {
      s = { ...(await call<InstallStatus>("/api/voice/install-local")), already };
      misses = 0;
    } catch (err) {
      if (++misses < 3) continue;
      s = { state: "failed", error: "lost track of the install: " + ((err as Error)?.message || "no answer") };
    }
    if (!alive()) return s;
    onStatus(s);
    if (s.state !== "running") return s;
  }
}

/** The button: POST /api/voice/install-local (`what: "moonshine"`: the
 * fast streaming recognizer instead of the local models; `"kokoro"`: the
 * built-in voice alone), then follow it. A
 * 409 means an install is already running — follow that one; a 403 is the
 * owner check. */
export async function installLocalModels(
  onStatus: (s: InstallStatus) => void,
  opts: {
    call?: Call;
    wait?: (ms: number) => Promise<void>;
    every?: number;
    alive?: () => boolean;
    what?: InstallWhat;
  } = {}
): Promise<InstallStatus> {
  const call = opts.call || (api as Call);
  let already = false;
  try {
    await call(
      "/api/voice/install-local",
      opts.what && opts.what !== "local" ? { method: "POST", json: { what: opts.what } } : { method: "POST" }
    );
    onStatus({ state: "running", step: "Starting" });
  } catch (err) {
    const status = (err as { status?: number })?.status;
    const error = (err as Error)?.message || "no answer";
    if (status === 409) {
      already = true;
      onStatus({ state: "running", already });
    } else {
      const s: InstallStatus = { state: "failed", error, refused: status === 403 };
      onStatus(s);
      return s;
    }
  }
  return pollInstall(onStatus, { ...opts, call, already });
}

/** The installer row under Recognition, one of General's action rows: the
 * label and, in the hint position, the recommendation (for a basic
 * recognizer), the step with a progress bar and the install's last log line
 * while it runs, or how it ended; the button on the right. */
function InstallRow({ offer, install, allowed }: { offer: "basic" | "local" | null; install: InstallProps; allowed: boolean }) {
  const v = installView(install.status, allowed);
  return (
    <div className="set-row onboarding-action" id="voice-install" data-offer={offer || ""}>
      <div className="onboarding-action-text">
        <span className="set-label">Local models</span>
        {offer === "basic" && (
          <span className="set-hint" id="voice-install-why">
            {INSTALL_BASIC_LINE}
          </span>
        )}
        <InstallStatus
          v={v}
          state={install.status.state}
          idle={offer === "basic" ? "" : LOCAL_MODELS_LINE}
          idPrefix="voice-install"
        />
      </div>
      <InstallButton v={v} install={install} id="voice-install-btn" />
    </div>
  );
}

/** Under Recognition while it streams: which engine types the live words
 * (`liveWordsLine`), and — when Moonshine is missing and the setting would
 * use it — the one-click install, its progress and how it ended. A
 * Moonshine install this page ran stays shown with its outcome. */
function LiveWordsRow({ model, view, fast }: { model: SettingsModel; view: VoiceView | null; fast?: InstallProps }) {
  const line = liveWordsLine(view);
  if (!line) return null;
  if (accurateOff(view, model.get("voice", "stt_final"))) {
    return (
      <div className="set-row onboarding-action" id="voice-accurate-off">
        <div className="onboarding-action-text">
          <span className="set-label" id="voice-live-words">
            {line}
          </span>
          <p className="set-hint" id="voice-accurate-off-hint">
            {ACCURATE_OFF_LINE}
          </p>
        </div>
        <button
          type="button"
          className="test-btn"
          id="voice-accurate-on-btn"
          disabled={view?.configure_allowed === false}
          onClick={() => void model.saveField("voice", "stt_final", "")}
        >
          {ACCURATE_ON_LABEL}
        </button>
      </div>
    );
  }
  const offer = moonshineOffer(view, model.get("voice", "stt_stream_model"));
  const showInstall = !!fast?.supported && (offer || fast.status.state === "running" || fast.touched);
  if (!showInstall || !fast) {
    return (
      <p className="set-hint" id="voice-live-words">
        {line}
      </p>
    );
  }
  const v = moonshineView(fast.status, view?.configure_allowed !== false);
  return (
    <div className="set-row onboarding-action" id="voice-moonshine">
      <div className="onboarding-action-text">
        <span className="set-label" id="voice-live-words">
          {line}
        </span>
        <InstallStatus v={v} state={fast.status.state} idle={MOONSHINE_WHY} idPrefix="voice-moonshine" busyLabel="Installing fast recognition" />
      </div>
      <InstallButton v={v} install={fast} id="voice-moonshine-btn" label={MOONSHINE_LABEL} />
    </div>
  );
}

/** The assistant's defaults while its fields are blank (backend/config
 * VoiceSettings: `assistant_model`, `assistant_voice`). */
export const ASSISTANT_MODEL_DEFAULT = "claude-haiku-5-5";
export const ASSISTANT_VOICE_DEFAULT = "af_heart";
/** `voice.assistant_talk`: how much the assistant says out loud ("" = brief). */
export const TALK_CHOICES = [
  { value: "quiet", label: "Quiet", hint: "Captions only, unless it needs an answer from you." },
  { value: "brief", label: "Brief", hint: "Speaks answers and questions; never repeats what you just did." },
  { value: "chatty", label: "Chatty", hint: "Also says what it did." },
] as const;
export type TalkLevel = (typeof TALK_CHOICES)[number]["value"];
/** What ▶ says in the picked voice. */
export const ASSISTANT_SAMPLE = "Hi, I'm MindFlock. Your docs session is waiting on a permission prompt.";
export const KOKORO_LABEL = "Install the built-in voice (Kokoro, ~120 MB)";
export const KOKORO_WHY = "A natural voice that runs on this computer, with nothing to sign up for.";
export const KOKORO_DONE = "Installed — the assistant now speaks with its built-in voice";

/** One voice of GET /api/voice/voices?engine=kokoro. */
export interface KokoroVoice {
  id: string;
  label: string;
  lang?: string;
}
/** GET /api/voice/voices?engine=kokoro (routes/speech.py voice_voices). */
export interface VoicesView {
  voices?: KokoroVoice[];
  ready?: boolean;
  reason?: string;
  voice?: string;
}

/** The saved talk level, "" (or anything unknown) read as brief. */
export function talkLevel(saved: unknown): TalkLevel {
  const s = String(saved ?? "").trim().toLowerCase();
  return (TALK_CHOICES.find((c) => c.value === s)?.value ?? "brief") as TalkLevel;
}

/** The voice picker's options: the server's voices (just the default while
 * they load), and a saved id it doesn't list kept (said so) rather than shown
 * as another. */
export function assistantVoiceOptions(voices: KokoroVoice[] | null | undefined, saved: unknown): Array<{ value: string; label: string }> {
  const list = voices && voices.length ? voices : [{ id: ASSISTANT_VOICE_DEFAULT, label: "Heart (US, female)" }];
  const out = list.map((v) => ({ value: v.id, label: v.label || v.id }));
  const s = saved == null ? "" : String(saved);
  if (s && !list.some((v) => v.id === s)) out.push({ value: s, label: s + " (not a built-in voice)" });
  return out;
}

/** The built-in voice's installer button and line (`installView`'s, its own
 * done line). */
export function kokoroView(st: InstallStatus, allowed: boolean): ReturnType<typeof installView> {
  const v = installView(st, allowed, "about 120 MB");
  if (st.state === "done") return { ...v, text: KOKORO_DONE + "." };
  return v;
}

/** ▶: POST /api/voice/speak {text, as: "assistant", voice} — the voice is
 * sent explicitly, so a voice picked a moment ago plays even before its save
 * came back — then play the bytes through `ctx` (made inside the click). The
 * server says which voice spoke (`X-Voice-Assistant`: kokoro | fallback). */
export async function sampleVoice(ctx: AudioContext | null, voice: string, now = () => Date.now()): Promise<TryResult> {
  if (!ctx) return { ok: false, text: "This browser can't play audio from the server." };
  const t0 = now();
  try {
    const r = await apiRaw("/api/voice/speak", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: ASSISTANT_SAMPLE, as: "assistant", voice }),
    });
    if (!r.ok) return { ok: false, text: "Couldn't speak: " + (await errorOf(r)) + "." };
    const bytes = await r.arrayBuffer();
    const ms = now() - t0;
    const fallback = r.headers?.get?.("X-Voice-Assistant") === "fallback";
    const audio = await ctx.decodeAudioData(bytes);
    const src = ctx.createBufferSource();
    src.buffer = audio;
    src.connect(ctx.destination);
    src.start(0);
    return fallback
      ? { ok: false, text: `The built-in voice isn't ready, so that was the regular voice (${ms} ms).` }
      : { ok: true, text: `Spoke in ${ms} ms.` };
  } catch (err) {
    return { ok: false, text: "Couldn't speak: " + noDot(String((err as Error)?.message || err)) + "." };
  }
}

/** Settings → Voice → Assistant: how much the voice assistant says, its
 * voice (with ▶ to hear it) and its model, and — while the built-in Kokoro
 * voice is missing — its one-click install. Shown only once the server
 * reports `kokoro` (an older server has no assistant). */
function AssistantBlock({ model, view, install }: { model: SettingsModel; view: VoiceView; install?: InstallProps }) {
  const [voices, setVoices] = useState<VoicesView | null>(null);
  useEffect(() => {
    let live = true;
    api<VoicesView>("/api/voice/voices?engine=kokoro")
      .then((v) => {
        if (live) setVoices(v || {});
      })
      .catch(() => {
        if (live) setVoices({});
      });
    return () => {
      live = false;
    };
    // `view` is re-read after every save and every finished install: so is this.
  }, [view]);
  const [sample, setSample] = useState<TryResult | null>(null);
  const [playing, setPlaying] = useState(false);
  const ctx = useRef<AudioContext | null>(null);
  const ready = voices?.ready ?? !!view.kokoro?.available;
  const talk = talkLevel(model.get("voice", "assistant_talk"));
  const saved = String(model.get("voice", "assistant_voice") || "");
  const voice = saved || ASSISTANT_VOICE_DEFAULT;
  const play = async () => {
    if (playing) return;
    setPlaying(true);
    ctx.current = ctx.current || newAudioCtx();
    const got = await sampleVoice(ctx.current, voice);
    setSample(got);
    setPlaying(false);
  };
  const allowed = view.configure_allowed !== false;
  const showInstall = !!install?.supported && (!ready || install.status.state === "running" || install.touched);
  const v = install ? kokoroView(install.status, allowed) : null;
  return (
    <div className="set-section" id="voice-assistant">
      <h3 className="set-section-title">Assistant</h3>
      <p className="set-hint" id="voice-assistant-hint">
        Talk to MindFlock itself: start a phrase with “MindFlock, …” to switch views, open things, start a session or
        change a setting. It answers in its own voice, which runs on this computer.
      </p>
      <div className="set-row" id="voice-assistant-talk-row">
        <span className="notif-rule-text">
          <span className="set-label" id="voice-assistant-talk-label">
            How much it talks
          </span>
          <span className="set-hint notif-rule-desc" id="voice-assistant-talk-hint">
            {TALK_CHOICES.map((c) => (
              <span key={c.value} className="voice-talk-line" data-talk={c.value}>
                <strong>{c.label}:</strong> {c.hint}{" "}
              </span>
            ))}
          </span>
        </span>
        <div className="voice-ptt-choices" id="voice-assistant-talk" role="radiogroup" aria-labelledby="voice-assistant-talk-label">
          {TALK_CHOICES.map((c) => (
            <label className="voice-ptt-choice" key={c.value} title={c.hint}>
              <input
                type="radio"
                name="voice-assistant-talk"
                value={c.value}
                checked={talk === c.value}
                onChange={() => model.saveField("voice", "assistant_talk", c.value)}
              />
              <span>{c.label}</span>
            </label>
          ))}
        </div>
      </div>
      {/* A <div>, not a <label>: ▶ sits beside the select. */}
      <div className="set-row" id="voice-assistant-voice-row">
        <span className="set-label">Its voice</span>
        <span className="test-row">
          <SettingField group="voice" field="assistant_voice" options={assistantVoiceOptions(voices?.voices, saved)} />
          <button
            type="button"
            className="test-btn"
            id="voice-assistant-sample"
            disabled={playing || !ready}
            title={ready ? "Hear this voice" : "Install the built-in voice to hear it"}
            aria-label="Play a sample of this voice"
            onClick={() => void play()}
          >
            {playing ? "…" : <Icon name="play" size={12} />}
          </button>
        </span>
        {sample ? (
          <span className="set-hint" id="voice-assistant-sample-line" role="status">
            <StatusText ok={sample.ok} text={sample.text} />
          </span>
        ) : (
          <span className="set-hint">
            {ready ? "Built in, on this computer." : "The built-in voice isn't installed yet; until it is, the assistant uses the regular voice."}
          </span>
        )}
      </div>
      <label className="set-row" id="voice-assistant-model-row">
        <span className="set-label">Model</span>
        <SettingField group="voice" field="assistant_model" placeholder={ASSISTANT_MODEL_DEFAULT} />
        <span className="set-hint">The model that works out what you asked. Blank: {ASSISTANT_MODEL_DEFAULT}, the fast one.</span>
      </label>
      {showInstall && install && v && (
        <div className="set-row onboarding-action" id="voice-kokoro">
          <div className="onboarding-action-text">
            <span className="set-label">Built-in voice</span>
            <InstallStatus v={v} state={install.status.state} idle={KOKORO_WHY} idPrefix="voice-kokoro" busyLabel="Installing the built-in voice" />
          </div>
          <InstallButton v={v} install={install} id="voice-kokoro-btn" label={KOKORO_LABEL} />
        </div>
      )}
    </div>
  );
}

/** The installer's lines in a row's hint position: how it ended (✓ / ✗),
 * the step while it runs (with the progress bar and the last log line), or
 * `idle` before it was started ("" draws nothing). */
function InstallStatus({
  v,
  state,
  idle,
  idPrefix,
  busyLabel = "Installing local models",
}: {
  v: ReturnType<typeof installView>;
  state: InstallStatus["state"];
  idle: string;
  idPrefix: string;
  /** The progress bar's name for a screen reader. */
  busyLabel?: string;
}) {
  return (
    <>
      {v.text ? (
        <span className="set-hint" id={idPrefix + "-status"} role="status">
          {state === "done" || state === "failed" ? <StatusText ok={state === "done"} text={v.text} /> : v.text}
        </span>
      ) : (
        idle && <span className="set-hint">{idle}</span>
      )}
      {v.button === "busy" && <progress className="voice-install-progress" aria-label={busyLabel} />}
      {v.last && (
        <span className="set-hint voice-install-log" id={idPrefix + "-log"} title={v.last}>
          {v.last}
        </span>
      )}
    </>
  );
}

/** The installer's button for a status (none once it is done). */
function InstallButton({
  v,
  install,
  id,
  label = INSTALL_LABEL,
}: {
  v: ReturnType<typeof installView>;
  install: InstallProps;
  id: string;
  label?: string;
}) {
  if (!v.button) return null;
  return (
    <button
      type="button"
      className="test-btn"
      id={id}
      disabled={v.disabled}
      title={v.disabled && v.button === "install" ? v.text : undefined}
      onClick={install.onInstall}
    >
      {v.button === "retry" ? "Try again" : v.button === "busy" ? "Installing…" : label}
    </button>
  );
}

const canRecord = () => typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;

/** A Try-it result, and which button it answers. */
type TryOutcome = TryResult & { kind: "say" | "hear" };

/** Try it: one action row per button, the way General lists its tours — the
 * label and, in the hint position, the button's last result, else why it
 * can't run, else what it does (stateless: the live handlers and their state
 * come from TryRow). */
function TryButtons({
  view,
  install,
  busy = "",
  left = 0,
  result = null,
  onSay,
  onHear,
}: {
  view: VoiceView | null;
  /** The local-models installer: when missing local models are what stops
   * recognition, the Recognition row offers the install instead of a
   * disabled Try button and a terminal command. */
  install?: InstallProps;
  busy?: "" | "say" | "hear";
  left?: number;
  result?: TryOutcome | null;
  onSay?(): void;
  onHear?(): void;
}) {
  const st = tryState(view, canRecord());
  const fix = tryInstallFix(view, install);
  const fixV = fix && install ? installView(install.status, view?.configure_allowed !== false) : null;
  const hint = (kind: "say" | "hear", why: string, idle: string) =>
    result?.kind === kind ? (
      <span className="set-hint" id="voice-try-result" role="status">
        <StatusText ok={result.ok} text={result.text} />
      </span>
    ) : (
      <span className="set-hint" id={`voice-try-${kind}-hint`}>
        {why || idle}
      </span>
    );
  return (
    <div className="set-section" id="voice-try">
      <h3 className="set-section-title">Try it</h3>
      <div className="set-row onboarding-action" data-try="say">
        <div className="onboarding-action-text">
          <span className="set-label">The voice</span>
          {hint("say", st.say.why, `Speaks “${TEST_SENTENCE}” through this computer's speakers.`)}
        </div>
        <button
          type="button"
          className="test-btn"
          id="voice-try-say"
          disabled={!st.say.ok || !!busy}
          title={st.say.why || undefined}
          onClick={onSay}
        >
          {busy === "say" ? "Speaking…" : "Say a test sentence"}
        </button>
      </div>
      <div className="set-row onboarding-action" data-try="hear">
        <div className="onboarding-action-text">
          <span className="set-label">Recognition</span>
          {fixV && install ? (
            <InstallStatus v={fixV} state={install.status.state} idle={TRY_INSTALL_LINE} idPrefix="voice-try-install" />
          ) : (
            hint("hear", st.hear.why, `Listens for ${LISTEN_SECONDS} seconds: say a short sentence.`)
          )}
        </div>
        {fixV && install ? (
          <InstallButton v={fixV} install={install} id="voice-try-install-btn" />
        ) : (
          <button
            type="button"
            className="test-btn"
            id="voice-try-hear"
            disabled={!st.hear.ok || !!busy}
            title={st.hear.why || undefined}
            onClick={onHear}
          >
            {busy === "hear" ? (left > 0 ? `Listening… ${left}` : "Recognizing…") : "Try recognition"}
          </button>
        )}
      </div>
    </div>
  );
}

/** Try it, live: one AudioContext made inside the first click (one made
 * outside a gesture stays suspended), the mic opened per try and released. */
function TryRow({ view, install }: { view: VoiceView | null; install?: InstallProps }) {
  const ctxRef = useRef<AudioContext | null>(null);
  const [busy, setBusy] = useState<"" | "say" | "hear">("");
  const [left, setLeft] = useState(0);
  const [result, setResult] = useState<TryOutcome | null>(null);
  useEffect(
    () => () => {
      void ctxRef.current?.close().catch(() => {});
      ctxRef.current = null;
    },
    []
  );
  const ctx = () => {
    if (!ctxRef.current) ctxRef.current = newAudioCtx();
    const c = ctxRef.current;
    if (c && c.state === "suspended") void c.resume().catch(() => {});
    return c;
  };

  const onSay = async () => {
    const c = ctx();
    setBusy("say");
    setResult(null);
    setResult({ kind: "say", ...(await speakTest(c, view?.server_ready?.tts_backend || "")) });
    setBusy("");
  };

  const onHear = async () => {
    const c = ctx();
    setBusy("hear");
    setResult(null);
    const heard = (r: TryResult) => setResult({ kind: "hear", ...r });
    if (!c) {
      heard({ ok: false, text: "This browser can't record audio." });
      setBusy("");
      return;
    }
    let stream: MediaStream;
    try {
      // The same processing dictation asks for (echo cancellation, noise
      // suppression): the test hears what a dictation would.
      stream = await navigator.mediaDevices.getUserMedia({ audio: MIC_CONSTRAINTS });
    } catch (err) {
      heard({ ok: false, text: micErrorText(err) });
      setBusy("");
      return;
    }
    try {
      const rec = startWavRecording(stream, c);
      for (let s = LISTEN_SECONDS; s > 0; s--) {
        setLeft(s);
        await new Promise((r) => setTimeout(r, 1000));
      }
      setLeft(0);
      const wav = await rec.stop();
      stream.getTracks().forEach((t) => t.stop());
      const lang = String(navigator.language || "en").split(";")[0];
      heard(await transcribeTest(wav, lang));
    } catch (err) {
      stream.getTracks().forEach((t) => t.stop());
      heard({ ok: false, text: "Couldn't record: " + noDot(String((err as Error)?.message || err)) + "." });
    } finally {
      setLeft(0);
      setBusy("");
    }
  };

  return (
    <TryButtons
      view={view}
      install={install}
      busy={busy}
      left={left}
      result={result}
      onSay={() => void onSay()}
      onHear={() => void onHear()}
    />
  );
}
