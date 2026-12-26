import CryptoKit
import Foundation

/// Everything that can stop a pairing, each with the words the person reads
/// (copy: SPEC §11.1, research/round-5-iphone.md §4.5, docs/vocabulary.md).
enum PairFailure: Error, Equatable {
    case notALink
    case sharedToken
    case badCode
    case unreachable(host: String, tailnet: Bool)
    case offline
    case insecureBlocked(host: String)
    case spent(String)
    case pairingOff(String)
    case tooMany
    case wrongComputer
    case pushKeyMismatch
    /// HTTP 403 `{"error": "pair_refused"}` (relay/CONTRACT.md §2.7, row 7).
    case pairRefused
    /// This iPhone's Keychain could not be read (before the first unlock).
    case keychainLocked
    case badAnswer
    case refused(String)

    var title: String {
        switch self {
        case .notALink, .badCode: return "That isn't a MindFlock pairing code"
        case .sharedToken: return "This code would share one sign-in between all your phones"
        case .unreachable(let host, true): return "This iPhone can't reach \(host) yet"
        case .unreachable(let host, false): return "Can't reach \(host)"
        case .offline: return "No internet connection"
        case .insecureBlocked: return "This code points at an address without https"
        case .spent: return "That code was already used, or it expired"
        case .pairingOff: return "This computer doesn't take phone sign-ins"
        case .tooMany: return "Too many tries from this iPhone"
        case .wrongComputer: return "This isn't the computer whose code you scanned"
        case .pushKeyMismatch: return "The pairing was changed on the way"
        case .pairRefused: return "Your computer refused the pairing"
        case .keychainLocked: return "Unlock this iPhone first"
        case .badAnswer: return "Your computer gave an answer this app doesn't understand"
        case .refused: return "Your computer said no"
        }
    }

    var body: String {
        switch self {
        case .notALink, .badCode:
            return "On your computer, open Settings, then Your phone, and scan the code there."
        case .sharedToken:
            return "On your computer, turn on Each phone signs in on its own in Settings, Your phone. Then scan the new code."
        case .unreachable(_, true):
            return "Your computer is reached through Tailscale. Install Tailscale on this iPhone, sign in with the same account, and turn it on."
        case .unreachable(_, false):
            return "It may be asleep, or this iPhone is off its network. Check both are on the same network, then try again."
        case .offline:
            return "Connect this iPhone to the internet, then try again."
        case .insecureBlocked:
            return "Turn on Make reachable on your computer (Settings, Your computers) so it serves https, then scan the new code."
        case .spent(let words), .pairingOff(let words), .refused(let words):
            return words
        case .tooMany:
            return "Wait a minute, then scan the code again."
        case .wrongComputer:
            return "The answer came from a different MindFlock, so nothing was saved. Scan the code again on your own network."
        case .pushKeyMismatch:
            return "Something between this iPhone and your computer altered the pairing, so nothing was saved. Scan the code again on your own network. If your computer lists this iPhone in Settings, Your phone, remove it there."
        case .pairRefused:
            return "The keys didn't match the code, so someone may be changing the connection. Nothing was paired. Scan the code again on your own network."
        case .keychainLocked:
            return "This iPhone keeps its sign-ins locked until you unlock it once after a restart. Unlock it, then scan the code again."
        case .badAnswer:
            return "Update MindFlock on your computer, then scan the code again."
        }
    }

    /// Whether the same code can be tried again (it was never spent).
    var canTryAgain: Bool {
        switch self {
        case .unreachable, .offline, .tooMany, .keychainLocked: return true
        default: return false
        }
    }

    static func from(_ f: PairLink.Failure) -> PairFailure {
        switch f {
        case .notALink: return .notALink
        case .sharedToken: return .sharedToken
        case .badCode: return .badCode
        }
    }
}

/// A finished pairing, not yet saved.
struct PairOutcome {
    let computer: Computer
    let secrets: ComputerSecrets
    /// The computer made a push key this phone will not use: the phone owes
    /// it a "no push" word, with this reason, kept until the computer has it
    /// (§2.7, row 5). nil: nothing to tell.
    var noPushReason: NoPushReason?
    /// One line for the person when pairing went ahead without notifications.
    var pushNote: String? {
        if case .off(let words) = computer.push { return words }
        return nil
    }
}

/// Trades a scanned code for this phone's own sign-in
/// (`POST /api/mobile/pair`), checks who answered, and agrees the push keys
/// (contract version 3). Saves nothing: the caller stores the outcome.
struct PairingFlow {
    let client: PairClient
    let deviceName: String
    /// This phone's id (`PhoneUID`), sent in every pair request (§2.9).
    let phoneUID: Data
    var makeID: () -> String = { UUID().uuidString }
    var now: () -> Date = Date.init

    static let spentLine = "This code was already used, or it expired. On your computer, open Settings, then Your phone, and scan the new code."
    /// Row 1: a pasted or opened link has no push secret.
    static let noPushFromLink = "Notifications are off for this computer because it was paired from a link. Scan the code on your computer to turn them on."
    /// A scanned code without the push part: the computer leaves it out
    /// unless the person is at it, on its own https address (§2.6.1).
    static let noPushNotInCode = "Notifications are off for this computer: its code didn't include them. Scan the code on the computer itself, on its https address, to get them."
    /// Rows 2 and 4: the computer answered "no push".
    static let noPushNotSetUp = "Notifications were not set up for this computer. Scan the code on the computer again to get them."

    /// Rows 5 and 6, and an answer with no push field at all: the version message.
    static func otherVersionNote(_ shown: String) -> String {
        "Notifications are off for this computer: this iPhone and the computer use different versions of MindFlock's notification code (this one 3, the computer \(shown)). Update the older one, then scan the code again."
    }

    func run(_ link: PairLink) async throws -> PairOutcome {
        // The push secret goes once the answer is handled, in every row, and
        // when the pairing fails with no answer (§2.6.1, §2.7).
        defer { link.pushSecret?.erase() }
        let push = link.pushSecret.flatMap { PushPairing(pushSecret: $0, phoneUID: phoneUID) }
        var body: [String: Any] = ["ticket": link.ticket, "mode": "app", "name": deviceName,
                                   "phone_uid": phoneUID.hex]
        if let push { body.merge(push.requestFields) { _, new in new } }

        let answer: PairClient.Answer
        do {
            answer = try await client.pair(origin: link.origin, body: body)
        } catch PairClient.Failure.offline {
            throw PairFailure.offline
        } catch PairClient.Failure.insecureBlocked {
            throw PairFailure.insecureBlocked(host: link.origin.host)
        } catch {
            throw PairFailure.unreachable(host: link.origin.host, tailnet: link.origin.isTailnet)
        }

        // (0) The status, before any field (§2.7).
        if Self.isPairRefused(answer) { throw PairFailure.pairRefused }
        switch answer.status {
        case 200: break
        case 410: throw PairFailure.spent(answer.error ?? Self.spentLine)
        case 409: throw PairFailure.pairingOff(answer.error ?? PairFailure.pairingOff("").title)
        case 429: throw PairFailure.tooMany
        case 400, 413: throw PairFailure.badAnswer
        default: throw PairFailure.refused(answer.error ?? "It answered \(answer.status). Scan the code again.")
        }

        guard let json = answer.json, json["ok"] as? Bool == true,
              let credential = json["credential"] as? String, !credential.isEmpty,
              let phoneID = json["phone_id"] as? String, !phoneID.isEmpty
        else { throw PairFailure.badAnswer }

        // Anything wrong from here on: hand the new sign-in straight back.
        func refuse(_ failure: PairFailure) async -> PairFailure {
            _ = try? await client.revoke(origin: link.origin, phoneID: phoneID, credential: credential)
            return failure
        }

        // Who answered: the identity must be the one the QR names.
        let identity = json["identity"] as? [String: Any]
        let identityKey = (identity?["pub"] as? String).flatMap { Data(base64Encoded: $0) }
        if let expected = link.fingerprint {
            guard let key = identityKey, key.count == 32,
                  HelloCheck.fingerprint(of: key) == expected,
                  identity?["fingerprint"] as? String == expected
            else { throw await refuse(.wrongComputer) }
        } else if let key = identityKey, key.count != 32 {
            throw await refuse(.badAnswer)
        }

        // The push keys (CONTRACT.md §2.6, §2.7): (1) did this phone send
        // push fields? Without, every push field in the answer is ignored.
        var pushState: Computer.PushState
        var pushKeys: PushKeys?
        var noPushReason: NoPushReason?
        if let push {
            switch push.accept(json) {
            case .push(let keys):
                pushKeys = keys
                pushState = .ready
            case .noPush(.otherVersion(let shown), let tell):
                pushState = .off(Self.otherVersionNote(shown))
                noPushReason = tell ? .version : nil
            case .noPush(.notSetUp, let tell):
                pushState = .off(Self.noPushNotSetUp)
                noPushReason = tell ? .noKey : nil
            case .refuse:
                throw await refuse(.pushKeyMismatch)
            }
        } else {
            // A secret already erased: a second try of a code whose first try
            // failed (the secret goes when a pairing fails, §2.6.1).
            pushState = .off(link.pushSecret != nil ? Self.noPushNotSetUp
                : link.source == .scan ? Self.noPushNotInCode : Self.noPushFromLink)
        }

        let computerName = ((json["computer"] as? [String: Any])?["name"] as? String)
            .flatMap { $0.isEmpty ? nil : $0 } ?? link.origin.host
        let phone = json["phone"] as? [String: Any]
        let cookieName = Self.cookieName(json, credential: credential)
        let https = (json["addresses"] as? [String] ?? []).compactMap(Origin.init).filter(\.isHTTPS)
        let plain = (json["plain_http"] as? [[String: Any]] ?? [])
            .compactMap { ($0["origin"] as? String).flatMap(Origin.init) }
        let tls = (identity?["tls_key"] as? [String: Any])?["sha256"] as? String

        let computer = Computer(
            id: makeID(),
            name: computerName,
            phoneID: phoneID,
            phoneName: phone?["name"] as? String ?? deviceName,
            pairedOrigin: link.origin,
            httpsOrigins: https,
            plainOrigins: plain,
            fingerprint: link.fingerprint,
            identityKey: identityKey?.base64EncodedString(),
            tlsKeySHA256: tls.flatMap { PairLink.isHex($0, count: 64) ? $0 : nil },
            cookieName: cookieName,
            canType: json["can_type"] as? Bool ?? true,
            push: pushState,
            pairedAt: now()
        )
        return PairOutcome(computer: computer, secrets: ComputerSecrets(credential: credential, push: pushKeys),
                           noPushReason: noPushReason)
    }

    /// Row 7: exactly HTTP 403 with exactly `{"error": "pair_refused"}`.
    static func isPairRefused(_ a: PairClient.Answer) -> Bool {
        guard a.status == 403, let json = a.json, json.count == 1 else { return false }
        return json["error"] as? String == "pair_refused"
    }

    /// The server's per-credential cookie name, or the same rule computed here
    /// (`mf_auth_` + the first 12 hex of SHA-256 of the credential).
    static func cookieName(_ json: [String: Any], credential: String) -> String {
        if let name = (json["cookie"] as? [String: Any])?["name"] as? String,
           name.hasPrefix("mf_auth_"), PairLink.isHex(String(name.dropFirst(8)), count: 12) {
            return name
        }
        return "mf_auth_" + String(Data(SHA256.hash(data: Data(credential.utf8))).hex.prefix(12))
    }
}
