import CryptoKit
import Foundation

/// One HTTP exchange. A protocol so pairing is tested without a network.
protocol HTTPTransport {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse)
}

/// URLSession with nothing kept and nothing followed: no cookies, no cache, and
/// **no redirects**, so a request carrying a credential can never be bounced
/// to another host.
final class URLSessionTransport: NSObject, HTTPTransport, URLSessionTaskDelegate {
    static let shared = URLSessionTransport()

    private lazy var session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.httpCookieAcceptPolicy = .never
        c.httpShouldSetCookies = false
        c.httpCookieStorage = nil
        c.urlCache = nil
        c.requestCachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        c.timeoutIntervalForRequest = PairClient.timeout
        c.timeoutIntervalForResource = PairClient.timeout
        c.waitsForConnectivity = false
        return URLSession(configuration: c, delegate: self, delegateQueue: nil)
    }()

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
        return (data, http)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

/// The calls the app makes to a computer's own API outside the web view.
struct PairClient {
    static let timeout: TimeInterval = 15
    let transport: HTTPTransport

    /// Failures after which the request may have arrived.
    static let noReplyCodes: Set<URLError.Code> = [.timedOut, .networkConnectionLost, .badServerResponse,
                                                    .cannotParseResponse, .zeroByteResource]

    struct Answer {
        let status: Int
        let json: [String: Any]?
        /// The whole JSON answer, for one that is a list (`GET /api/instances`).
        var raw: Any? = nil
        /// The answer's headers, names lowercased.
        var headers: [String: String] = [:]
        var error: String? { json?["error"] as? String }

        /// The computer's relay switch as this answer reports it
        /// (relay/CONTRACT.md §6.4: every answer of the computer's API to a
        /// paired phone carries it): the `X-MindFlock-Push` header, `on` or
        /// `off`. No JSON field counts. nil when the header is missing or says
        /// anything else: not known, which is never "off".
        var relaySwitch: Bool? {
            switch headers[Self.pushHeader]?.trimmingCharacters(in: .whitespaces).lowercased() {
            case "on": return true
            case "off": return false
            default: return nil
            }
        }

        /// The header that carries the relay switch, lowercased.
        static let pushHeader = "x-mindflock-push"

        /// The computer signed this pairing out (§2.8).
        var signedOut: Bool { (json?["signed_out"] as? Bool) == true }
    }

    /// Hears every answer to a call made with a phone credential, so the app
    /// acts on the relay switch and on `signed_out` in each (§2.8, §6.4).
    nonisolated(unsafe) static var heard: ((URL, Answer) -> Void)?

    enum Failure: Error, Equatable {
        /// Nothing answered (asleep, off the network, Tailscale off).
        case unreachable
        /// No internet at all on this phone.
        case offline
        /// The phone refused plain http to this address (App Transport Security).
        case insecureBlocked
        /// The request may have reached the computer, but no answer came back
        /// (a timeout, a dropped connection). Thrown only when the caller asks
        /// (`sayNoReply`): an answer then must not be called sent or not sent.
        case noReply
    }

    func call(_ method: String, _ url: URL, json body: [String: Any]? = nil,
              bearer: String? = nil, timeout: TimeInterval = Self.timeout,
              sayNoReply: Bool = false) async throws -> Answer {
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData,
                             timeoutInterval: timeout)
        req.httpMethod = method
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        req.httpShouldHandleCookies = false
        if let body {
            req.httpBody = try JSONSerialization.data(withJSONObject: body)
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        if let bearer { req.setValue("Bearer " + bearer, forHTTPHeaderField: "Authorization") }
        do {
            let (data, http) = try await transport.send(req)
            let raw = try? JSONSerialization.jsonObject(with: data)
            var headers: [String: String] = [:]
            for (k, v) in http.allHeaderFields {
                if let k = k as? String, let v = v as? String { headers[k.lowercased()] = v }
            }
            let answer = Answer(status: http.statusCode, json: raw as? [String: Any], raw: raw, headers: headers)
            if bearer != nil { Self.heard?(url, answer) }
            return answer
        } catch let e as URLError {
            if sayNoReply, Self.noReplyCodes.contains(e.code) { throw Failure.noReply }
            switch e.code {
            case .appTransportSecurityRequiresSecureConnection: throw Failure.insecureBlocked
            case .notConnectedToInternet, .dataNotAllowed, .internationalRoamingOff: throw Failure.offline
            default: throw Failure.unreachable
            }
        } catch let f as Failure {
            throw f
        } catch {
            throw Failure.unreachable
        }
    }

    // MARK: The calls

    /// `POST /api/mobile/pair` (backend/web/core/mobile_pair.py `pair`).
    func pair(origin: Origin, body: [String: Any]) async throws -> Answer {
        guard let url = origin.url(path: "/api/mobile/pair") else { throw Failure.unreachable }
        return try await call("POST", url, json: body)
    }

    /// `GET /api/mobile/hello?nonce=…`: public, carries no credential.
    func hello(origin: Origin, nonce: String, timeout: TimeInterval = Self.timeout) async throws -> Answer {
        guard let url = origin.url(path: "/api/mobile/hello?nonce=" + nonce) else { throw Failure.unreachable }
        return try await call("GET", url, timeout: timeout)
    }

    /// `POST /api/mobile/phones/<own id>/revoke` with the phone's own credential.
    func revoke(origin: Origin, phoneID: String, credential: String) async throws -> Answer {
        let id = phoneID.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed.subtracting(["/"])) ?? ""
        guard let url = origin.url(path: "/api/mobile/phones/\(id)/revoke") else { throw Failure.unreachable }
        return try await call("POST", url, json: [:], bearer: credential)
    }

    /// Whether the computer says this phone was signed out (401 with
    /// `signed_out: true`, docs/web-api.md).
    func signedOut(origin: Origin, credential: String) async throws -> Bool {
        guard let url = origin.url(path: "/api/mobile/pairing") else { return false }
        let a = try await call("GET", url, bearer: credential)
        return a.status == 401 && (a.json?["signed_out"] as? Bool) == true
    }
}

/// The identity challenge (`GET /api/mobile/hello`, version 2): before the
/// credential goes to an address, the computer proves with its identity key
/// that it is the one paired, and which https addresses are its own.
enum HelloCheck {
    static let context = Data("mfphone-hello-v2\n".utf8)

    /// The exact bytes the computer signs (mobile_pair.py `hello_message`).
    static func message(host: String, nonce: String, https: [String]) -> Data {
        var out = context + Data(host.utf8) + Data("\n".utf8) + Data(nonce.utf8)
        out += Data("\n\(https.count)".utf8)
        for origin in https {
            let raw = Data(origin.utf8)
            out += Data("\n\(raw.count):".utf8) + raw
        }
        return out
    }

    /// `sha256(pub)[:16]` in hex: what the QR carries.
    static func fingerprint(of publicKey: Data) -> String {
        String(Data(SHA256.hash(data: publicKey)).prefix(16).hex)
    }

    /// 32 URL-safe random characters.
    static func newNonce() -> String {
        var bytes = [UInt8](repeating: 0, count: 24)
        _ = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        return Data(bytes).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    /// The https origins the computer signed, or nil when the hello is not a
    /// valid v2 answer to this nonce, for this host, signed by `identityKey`.
    static func verify(_ json: [String: Any]?, expectedHost: String, nonce: String,
                       identityKey: Data) -> [Origin]? {
        guard let json, PushPairing.jsonInt(json["v"]) == 2,
              json["nonce"] as? String == nonce,
              let addresses = json["addresses"] as? [String],
              let sigText = json["sig"] as? String, let sig = Data(base64Encoded: sigText),
              let key = try? Curve25519.Signing.PublicKey(rawRepresentation: identityKey)
        else { return nil }
        let msg = message(host: expectedHost.lowercased(), nonce: nonce, https: addresses)
        guard key.isValidSignature(sig, for: msg) else { return nil }
        return addresses.compactMap { Origin($0) }.filter(\.isHTTPS)
    }
}
