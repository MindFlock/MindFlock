import Foundation

/// A computer this iPhone is paired with. Holds nothing secret: the
/// credential and the push keys are separate Keychain items (`ComputerSecrets`).
struct Computer: Codable, Identifiable, Equatable {
    /// This app's own id for the pairing (a UUID), not the server's.
    let id: String
    var name: String
    /// The server's id for this phone (`phone_id`): what signing out names.
    let phoneID: String
    var phoneName: String
    /// Where the code was scanned. The pair call went here.
    let pairedOrigin: Origin
    /// The computer's https addresses (`addresses`). The credential goes only
    /// to these, and only after a hello signed by the computer's identity
    /// lists the one in use (`HelloCheck`).
    var httpsOrigins: [Origin]
    /// Its plain-http addresses (`plain_http`): known, never sent a credential.
    var plainOrigins: [Origin]
    /// The identity fingerprint the QR carried (32 hex), if any.
    let fingerprint: String?
    /// The identity's raw Ed25519 public key (base64), checked against the
    /// fingerprint at pairing. nil only when the computer had no identity.
    let identityKey: String?
    /// SHA-256 (hex) of the computer's P-256 phone TLS key, kept for the
    /// pinned connection of a later release.
    let tlsKeySHA256: String?
    /// The sign-in cookie's name (`mf_auth_<12 hex>`).
    let cookieName: String
    /// False for an answer-only phone (no typing, no reply field).
    var canType: Bool
    var push: PushState
    let pairedAt: Date

    enum PushState: Codable, Equatable {
        /// Keys agreed; T-157 registers with the relay.
        case ready
        /// No notifications from this pairing; the words say why.
        case off(String)
    }

    /// The origins the credential may be sent to, best first: https only. In
    /// the iOS Simulator, a loopback pairing (a computer on the same Mac) is
    /// also usable, because loopback never leaves the machine; on a phone,
    /// loopback is the phone itself and is never trusted.
    var usableOrigins: [Origin] {
        Self.usable(https: httpsOrigins, paired: pairedOrigin, allowLoopback: Self.loopbackAllowed)
    }

    static func usable(https: [Origin], paired: Origin, allowLoopback: Bool) -> [Origin] {
        var out: [Origin] = []
        for o in https where o.isHTTPS && !out.contains(o) { out.append(o) }
        if allowLoopback, paired.isLoopback, !out.contains(paired) { out.append(paired) }
        return out
    }

    static var loopbackAllowed: Bool {
        #if targetEnvironment(simulator)
        return true
        #else
        return false
        #endif
    }

    var displayHost: String { (usableOrigins.first ?? pairedOrigin).host }
}

/// What a pairing holds that must stay secret. Kept only in the Keychain,
/// this device only; its descriptions never show the values.
struct ComputerSecrets: Equatable, CustomStringConvertible, CustomDebugStringConvertible {
    var credential: String
    var push: PushKeys?

    var description: String { "ComputerSecrets(redacted)" }
    var debugDescription: String { description }
}
