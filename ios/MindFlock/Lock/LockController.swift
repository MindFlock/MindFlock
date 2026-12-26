import Combine
import Foundation
import LocalAuthentication
import UIKit

/// When the app asks for Face ID (research/round-5-iphone.md §4.7: "Require
/// Face ID: When opening · After 5 minutes · Never"). On by default.
enum LockTiming: String, CaseIterable, Identifiable {
    case opening, after5, never
    var id: String { rawValue }

    var words: String {
        switch self {
        case .opening: return "When opening"
        case .after5: return "After 5 minutes"
        case .never: return "Never"
        }
    }
}

enum LockPolicy {
    static let awayLimit: TimeInterval = 300

    /// Whether coming back (or starting) needs an unlock. `away`: when the
    /// app last went to the background, nil when not known (a first start,
    /// or a start after the app was killed without one).
    static func needsUnlock(_ timing: LockTiming, away: Date?, now: Date) -> Bool {
        switch timing {
        case .never: return false
        case .opening: return true
        case .after5:
            guard let away else { return true }
            return now.timeIntervalSince(away) >= awayLimit || now < away
        }
    }

    /// Whether the app switcher picture is covered: whenever the lock is on.
    static func covers(_ timing: LockTiming) -> Bool { timing != .never }
}

/// What this iPhone can unlock with.
enum LockAvailability: Equatable {
    /// Face ID, Touch ID or Optic ID (by name), with the passcode as fallback.
    case biometrics(String)
    /// No biometrics enrolled: the passcode alone.
    case passcode
    /// No passcode is set, so iOS can't check who holds the phone.
    case none
}

/// Asks iOS who holds the phone. A protocol so tests decide the answer.
@MainActor protocol Authenticator {
    func availability() -> LockAvailability
    func authenticate(reason: String) async -> Bool
}

struct SystemAuthenticator: Authenticator {
    func availability() -> LockAvailability {
        let ctx = LAContext()
        var err: NSError?
        if ctx.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &err) {
            switch ctx.biometryType {
            case .touchID: return .biometrics("Touch ID")
            case .opticID: return .biometrics("Optic ID")
            default: return .biometrics("Face ID")
            }
        }
        return LAContext().canEvaluatePolicy(.deviceOwnerAuthentication, error: nil) ? .passcode : .none
    }

    func authenticate(reason: String) async -> Bool {
        let ctx = LAContext()
        ctx.localizedFallbackTitle = "Use Passcode"
        return (try? await ctx.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason)) ?? false
    }
}

/// The Face ID lock and the app switcher cover.
///
/// - Starting with a computer paired, and every return (per `timing`), the
///   app is locked: the lock screen shows only the logo and Unlock, and the
///   page isn't loaded until it is unlocked (`AppModel.start`).
/// - Leaving the app (the app switcher, the Home Screen) covers it with the
///   logo at once, in a window above every sheet and alert, so the switcher's
///   picture never shows a session.
/// - The demo and an iPhone with nothing paired are never locked: there is
///   nothing of anyone's to protect.
@MainActor final class LockController: ObservableObject {
    @Published private(set) var locked = false { didSet { if locked != oldValue { onChange?() } } }
    @Published private(set) var covered = false { didSet { if covered != oldValue { onChange?() } } }
    /// Called at once, on the main actor, after `locked` or `covered`
    /// changes: the cover must be up before iOS takes the switcher's picture.
    var onChange: (() -> Void)?
    /// A try to unlock is under way.
    @Published private(set) var asking = false
    @Published private(set) var failed = false

    private let defaults: UserDefaults
    private let auth: Authenticator
    private(set) var wentToBackground = false
    private var onUnlock: [() -> Void] = []
    /// Whether anything is paired (set by the app).
    var hasComputers: () -> Bool = { false }

    static let timingKey = "MindFlock.lock.timing"
    static let awayKey = "MindFlock.lock.away"

    init(defaults: UserDefaults = .standard, auth: Authenticator? = nil) {
        self.defaults = defaults
        self.auth = auth ?? SystemAuthenticator()
    }

    var timing: LockTiming {
        get { defaults.string(forKey: Self.timingKey).flatMap(LockTiming.init(rawValue:)) ?? .opening }
        set {
            objectWillChange.send()
            defaults.set(newValue.rawValue, forKey: Self.timingKey)
        }
    }

    var availability: LockAvailability { auth.availability() }

    /// "Face ID", "Touch ID" or "Passcode", for the words on the screens.
    var methodName: String {
        if case .biometrics(let name) = availability { return name }
        return "Passcode"
    }

    private var observers: [NSObjectProtocol] = []

    /// Follows the scene from UIKit's own notifications, delivered at once
    /// on the main thread: the cover goes up inside `willDeactivate`, before
    /// iOS takes the app switcher's picture.
    func observeScenes(_ center: NotificationCenter = .default) {
        guard observers.isEmpty else { return }
        observers = [
            center.addObserver(forName: UIScene.willDeactivateNotification, object: nil, queue: nil) { [weak self] _ in
                MainActor.assumeIsolated { self?.resigned() }
            },
            center.addObserver(forName: UIScene.didEnterBackgroundNotification, object: nil, queue: nil) { [weak self] _ in
                MainActor.assumeIsolated { self?.enteredBackground() }
            },
            center.addObserver(forName: UIScene.didActivateNotification, object: nil, queue: nil) { [weak self] _ in
                MainActor.assumeIsolated { self?.becameActive() }
            },
        ]
    }

    private var away: Date? {
        let t = defaults.double(forKey: Self.awayKey)
        return t > 0 ? Date(timeIntervalSince1970: t) : nil
    }

    /// The app started. Locks it when a computer is paired and the timing
    /// says so; `then` runs once it is unlocked (at once when it isn't locked).
    func launched(now: Date = Date(), then: @escaping () -> Void) {
        if shouldLock(now: now) {
            Log.app.info("lock: locked at launch")
            locked = true
            onUnlock.append(then)
            Task { await unlock() }
        } else {
            then()
        }
    }

    /// Runs `then` once the app is unlocked: at once when it isn't locked.
    /// Nothing a link asks for is fetched or drawn behind the lock.
    func whenUnlocked(_ then: @escaping () -> Void) {
        if locked { onUnlock.append(then) } else { then() }
    }

    /// The app is leaving the front (app switcher, Control Center, a call):
    /// cover it before iOS takes the switcher's picture.
    func resigned() {
        if hasComputers() && LockPolicy.covers(timing) { covered = true }
    }

    func enteredBackground(now: Date = Date()) {
        Log.app.info("lock: app went to the background")
        wentToBackground = true
        defaults.set(now.timeIntervalSince1970, forKey: Self.awayKey)
        if hasComputers() && LockPolicy.covers(timing) {
            covered = true
            onChange?()  // already covered after resigning: the keyboard goes now
        }
    }

    /// Back in front. After the background, it locks when the timing says
    /// so; after a mere glance at Control Center it only uncovers.
    func becameActive(now: Date = Date()) {
        defer { wentToBackground = false }
        if wentToBackground, shouldLock(now: now) {
            Log.app.info("lock: locked on return")
            locked = true
            covered = false
            Task { await unlock() }
        } else if !locked {
            covered = false
        }
    }

    private func shouldLock(now: Date) -> Bool {
        guard hasComputers(), availability != .none else { return false }
        return LockPolicy.needsUnlock(timing, away: away, now: now)
    }

    /// Asks for Face ID (or the passcode). Unlocks on success; on a cancel the
    /// lock screen stays with its Unlock button.
    func unlock() async {
        guard locked, !asking else { return }
        if availability == .none {
            // No passcode on this iPhone: iOS can't check, so neither can the app.
            finishUnlock()
            return
        }
        asking = true
        failed = false
        let ok = await auth.authenticate(reason: "Unlock MindFlock")
        asking = false
        if ok { finishUnlock() } else { failed = true }
    }

    private func finishUnlock() {
        locked = false
        covered = false
        failed = false
        let waiting = onUnlock
        onUnlock = []
        waiting.forEach { $0() }
    }
}
