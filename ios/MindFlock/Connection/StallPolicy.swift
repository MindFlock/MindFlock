import Foundation

/// After a stall (the computer went quiet, the native screen took over) the
/// computer answers again: is the page the app still holds put back, or is
/// the phone page loaded afresh? Put back keeps the person's open card and
/// the words they typed; the page reconnects by itself (w156).
enum StallPolicy {
    /// Longer than this, the held page is too old to trust: load it again.
    static let resumeWithin: TimeInterval = 120
    /// The held page must answer a tiny script within this (it is alive).
    static let pageAnswersWithin: TimeInterval = 1
    /// What the held page is asked: the phone page's own object.
    static let probe = "typeof window.MindFlockThread"

    /// Put the held page back when the address that answers is the one it
    /// came from, the stall was short, and the page answered the probe.
    static func resumes(held: Origin?, answering: Origin, stalledFor: TimeInterval?, pageAlive: Bool) -> Bool {
        guard let held, held == answering, let s = stalledFor, s >= 0, s <= resumeWithin else { return false }
        return pageAlive
    }

    /// The probe's answer: alive unless the page has no such object (another
    /// page, or none) or the script failed.
    static func alive(_ answer: Any?) -> Bool {
        guard let s = answer as? String else { return false }
        return s != "undefined"
    }
}
