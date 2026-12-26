import Foundation
import Network

/// This iPhone's own network, as evidence for `Diagnosis`: the system's path
/// (is there any network?) and whether a Tailscale address is on one of its
/// interfaces (is Tailscale on?). A protocol so tests set both.
@MainActor protocol NetworkProbe: AnyObject {
    var evidence: NetworkEvidence { get }
    /// Called on the main actor whenever the path changes.
    var onChange: (() -> Void)? { get set }
}

@MainActor final class NetworkWatch: NetworkProbe {
    private let monitor = NWPathMonitor()
    private var pathUp: Bool?
    var onChange: (() -> Void)?

    init() {
        monitor.pathUpdateHandler = { [weak self] path in
            let up = path.status == .satisfied
            Task { @MainActor in
                guard let self else { return }
                let changed = self.pathUp != up
                self.pathUp = up
                if changed { self.onChange?() }
            }
        }
        monitor.start(queue: DispatchQueue(label: "MindFlock.network"))
    }

    deinit { monitor.cancel() }

    var evidence: NetworkEvidence {
        NetworkEvidence(pathUp: pathUp, tailnetUp: Self.tailnetAddressPresent())
    }

    /// Whether any interface holds an IPv4 address in 100.64.0.0/10, the
    /// range Tailscale gives each device. nil when the list can't be read.
    /// (Another VPN using that range would read as Tailscale; rare, and the
    /// words then say "Can't reach", which is still true.)
    nonisolated static func tailnetAddressPresent() -> Bool? {
        var head: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&head) == 0, let first = head else { return nil }
        defer { freeifaddrs(head) }
        var found = false
        var cursor: UnsafeMutablePointer<ifaddrs>? = first
        while let ifa = cursor {
            defer { cursor = ifa.pointee.ifa_next }
            guard let sa = ifa.pointee.ifa_addr, sa.pointee.sa_family == UInt8(AF_INET),
                  (ifa.pointee.ifa_flags & UInt32(IFF_UP)) != 0
            else { continue }
            let addr = sa.withMemoryRebound(to: sockaddr_in.self, capacity: 1) { $0.pointee.sin_addr.s_addr }
            let bytes = withUnsafeBytes(of: addr) { Array($0) }  // network order
            if isTailnet(bytes) { found = true; break }
        }
        return found
    }

    /// 100.64.0.0/10, from the four bytes of an IPv4 address.
    nonisolated static func isTailnet(_ b: [UInt8]) -> Bool {
        b.count == 4 && b[0] == 100 && (64...127).contains(b[1])
    }
}
