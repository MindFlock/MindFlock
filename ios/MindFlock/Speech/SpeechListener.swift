import AVFoundation
import Foundation
import Speech

/// Dictation for the Dispatch mic (research/round-5-iphone.md §3 item 9): the
/// iPhone's own speech recognition, **on the device only**. Where the
/// language has no on-device recogniser, `speech.start` answers
/// `unsupported` and the page uses its own (the computer's) recogniser, so
/// no audio ever goes to Apple's servers from here. Words reach the page as
/// `speech` events (`{text, final}`); the page decides what to do with them.
@MainActor final class SpeechListener {
    /// Each piece of words heard: the text so far, and whether it is final.
    var onWords: ((String, Bool) -> Void)?

    private var recognizer: SFSpeechRecognizer?
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private let engine = AVAudioEngine()

    /// Whether this iPhone recognises its own language on the device (the
    /// bridge's `speech` cap).
    static var available: Bool {
        SFSpeechRecognizer(locale: Locale.current)?.supportsOnDeviceRecognition == true
    }

    /// `lang`: a BCP 47 tag the page asks for ("en-US"); the iPhone's own
    /// language when missing or unknown.
    static func recognizer(for lang: String?) -> SFSpeechRecognizer? {
        if let lang, !lang.isEmpty, let r = SFSpeechRecognizer(locale: Locale(identifier: lang)) { return r }
        return SFSpeechRecognizer(locale: Locale.current)
    }

    var listening: Bool { task != nil }

    func start(lang: String?) async -> [String: Any] {
        stop()
        guard let r = Self.recognizer(for: lang), r.supportsOnDeviceRecognition, r.isAvailable else {
            return ["ok": false, "error": "unsupported"]
        }
        guard await Self.allowed() else { return ["ok": false, "error": "denied"] }
        let req = SFSpeechAudioBufferRecognitionRequest()
        req.requiresOnDeviceRecognition = true
        req.shouldReportPartialResults = true
        req.addsPunctuation = true
        do {
            let session = AVAudioSession.sharedInstance()
            try session.setCategory(.record, mode: .measurement, options: .duckOthers)
            try session.setActive(true, options: .notifyOthersOnDeactivation)
            let input = engine.inputNode
            let format = input.outputFormat(forBus: 0)
            input.removeTap(onBus: 0)
            input.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in req.append(buffer) }
            engine.prepare()
            try engine.start()
        } catch {
            cleanUp()
            return ["ok": false, "error": "unsupported"]
        }
        recognizer = r
        request = req
        task = r.recognitionTask(with: req) { [weak self] result, error in
            let text = result?.bestTranscription.formattedString
            let final = result?.isFinal ?? false
            Task { @MainActor in
                guard let self else { return }
                if let text { self.onWords?(text, final) }
                if final || error != nil { self.stop() }
            }
        }
        return ["ok": true]
    }

    @discardableResult
    func stop() -> [String: Any] {
        request?.endAudio()
        task?.finish()
        cleanUp()
        return ["ok": true]
    }

    private func cleanUp() {
        if engine.isRunning { engine.stop() }
        engine.inputNode.removeTap(onBus: 0)
        task = nil
        request = nil
        recognizer = nil
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    /// Speech recognition and the microphone, each asked once by iOS.
    static func allowed() async -> Bool {
        let speech: Bool = await withCheckedContinuation { c in
            SFSpeechRecognizer.requestAuthorization { c.resume(returning: $0 == .authorized) }
        }
        guard speech else { return false }
        return await AVAudioApplication.requestRecordPermission()
    }
}
