import Foundation
import UIKit

/// Reaching the computer: the honest Can't reach screen, the watch that
/// notices a computer going away, the last-seen view and held Dispatch text
/// (SPEC §11.1 item 4; research/round-5-iphone.md §4.6).
extension AppModel {
    /// Why `verifiedOrigin` found no address to use.
    struct Unreached: Error { let state: ReachState }

    // MARK: The Can't reach screen

    func showUnreachable(_ c: Computer, _ state: ReachState) {
        pageLoading = false
        if state == .signedOut { signedOutFromComputer(c); return }
        reach.state = state
        reach.alternative = nil
        screen = .unreachable(computerID: c.id)
        Task { await findAlternative(to: c) }
    }

    /// Another paired computer that proves itself now, for "Use mac-mini".
    func findAlternative(to c: Computer) async {
        for other in computers.reversed() where other.id != c.id {
            do {
                _ = try await verifiedOrigin(other)
                if case .unreachable(let id) = screen, id == c.id { reach.alternative = other }
                return
            } catch let u as Unreached {
                Log.app.info("another computer isn't usable either: \(String(describing: u.state), privacy: .public)")
            } catch {
                Log.app.info("another computer isn't usable either")
            }
        }
    }

    /// Try again: forgets what was proven (the network may have changed) and opens it.
    func tryAgain(_ c: Computer) async {
        guard !reach.trying else { return }
        reach.trying = true
        defer { reach.trying = false }
        forgetProof(c.id)
        reach.lastRetry = Date()
        if let origin = try? await verifiedOrigin(c), await resumeHeldPage(c, at: origin) { return }
        await open(c, path: takeHeldPath(for: c))
    }

    /// The computer answers again at `origin` after a stall: put the page the
    /// app still holds back on screen, with the person's open card and typed
    /// words, when `StallPolicy` says so, then apply a page asked for during
    /// the stall in place. False: the page has to be loaded.
    func resumeHeldPage(_ c: Computer, at origin: Origin) async -> Bool {
        let stalledFor = reach.stalledAt.map { Date().timeIntervalSince($0) }
        let same = shell.current == origin
        let alive = same && stalledFor != nil ? await shell.pageAnswers() : false
        guard StallPolicy.resumes(held: shell.current, answering: origin, stalledFor: stalledFor, pageAlive: alive),
              currentID == c.id, case .unreachable(let id) = screen, id == c.id
        else {
            Log.web.info("page: loading again after the stall (same address: \(same, privacy: .public), alive: \(alive, privacy: .public), \(Int(stalledFor ?? -1), privacy: .public) s)")
            return false
        }
        let now = Date()
        reach.stalledAt = nil
        reach.lastAnswer = now
        reach.lastPingFailed = false
        reach.lastReached.mark(c.id, at: now)
        pageLoading = false
        screen = .web
        Log.web.info("page: put back after a stall of \(Int(stalledFor ?? 0), privacy: .public) s")
        if let path = takeHeldPath(for: c), !shell.moveInPlace(to: path) {
            await open(c, path: path)
        }
        return true
    }

    /// The page asked for during the stall, for `c`, taken once.
    func takeHeldPath(for c: Computer) -> String? {
        defer { reach.heldPath = nil }
        guard let h = reach.heldPath, h.computer == c.id else { return nil }
        return h.path
    }

    func useAlternative() {
        guard let other = reach.alternative else { return }
        reach.alternative = nil
        Task { await open(other) }
    }

    /// The computer this iPhone was showing went quiet for ten seconds: the
    /// native screen takes over, with the reason the evidence gives.
    /// `silent`: the address that just stopped answering; it isn't asked again.
    func takeOver(_ c: Computer, silent: Origin? = nil) async {
        forgetProof(c.id)
        let state: ReachState
        do {
            _ = try await verifiedOrigin(c, silent: silent)
            return  // it answered after all: the page carries on
        } catch let u as Unreached {
            state = u.state
        } catch {
            state = .unsure
        }
        guard currentID == c.id, screen == .web else { return }
        Log.app.info("computer stopped answering; showing the native screen")
        // The page stays loaded underneath: put back if the computer answers
        // again soon (resumeHeldPage).
        reach.stalledAt = shell.current != nil ? Date() : nil
        // The hidden page's keyboard would cover the native screen; the
        // words stay in the page's box for when it comes back.
        shell.webView.endEditing(true)
        showUnreachable(c, state)
    }

    // MARK: The watch

    /// Runs for the life of the app. While the page shows: a liveness check
    /// every 5 s (`GET /api/remote/hello`: public, no sign-in sent), the
    /// last-seen view every 30 s. While the Can't reach screen shows: a new
    /// try every 10 s, so the page comes back by itself.
    func startWatch() {
        reach.network.onChange = { [weak self] in
            guard let self else { return }
            Task { await self.tick(networkChanged: true) }
        }
        Task { [weak self] in
            while true {
                let wait = (self?.reach.lastPingFailed ?? false) ? ReachModel.pingAgain : ReachModel.pingEvery
                try? await Task.sleep(nanoseconds: UInt64(wait * 1_000_000_000))
                guard let self else { return }
                await self.tick()
            }
        }
    }

    func tick(now: Date = Date(), networkChanged: Bool = false) async {
        guard sceneActive, !locked, let c = current else { return }
        switch screen {
        case .web:
            guard let origin = shell.current, !pageLoading else { return }
            let answered = await alive(origin)
            reach.lastPingFailed = !answered
            let now = Date()
            if answered {
                reach.lastAnswer = now
                reach.lastReached.mark(c.id, at: now)
                if reach.lastSnapshot.map({ now.timeIntervalSince($0) >= ReachModel.snapshotEvery }) ?? true {
                    await refreshSnapshot(c, origin)
                }
            } else if now.timeIntervalSince(reach.lastAnswer ?? now) >= ReachModel.takeoverAfter {
                reach.lastPingFailed = false
                await takeOver(c, silent: origin)
            } else if reach.lastAnswer == nil {
                reach.lastAnswer = now
            }
        case .unreachable(let id) where id == c.id:
            let due = reach.lastRetry.map { now.timeIntervalSince($0) >= ReachModel.retryEvery } ?? true
            guard (due || networkChanged), !reach.trying else { return }
            reach.trying = true
            defer { reach.trying = false }
            reach.lastRetry = now
            forgetProof(c.id)
            do {
                let origin = try await verifiedOrigin(c)
                guard case .unreachable(let still) = screen, still == c.id else { return }
                if await resumeHeldPage(c, at: origin) { return }
                await open(c, path: takeHeldPath(for: c))
            } catch let u as Unreached {
                guard case .unreachable(let still) = screen, still == c.id else { return }
                if u.state == .signedOut { signedOutFromComputer(c); return }
                reach.state = u.state
                if reach.alternative == nil { await findAlternative(to: c) }
            } catch {}
        default:
            break
        }
    }

    /// Whether anything answers at `origin` (any MindFlock answer counts).
    func alive(_ origin: Origin) async -> Bool {
        guard let url = origin.url(path: "/api/remote/hello"),
              let a = try? await client.call("GET", url, timeout: ReachModel.pingTimeout)
        else { return false }
        return a.status == 200
    }

    /// The `version` a MindFlock gives at `/api/remote/hello`, if it answers.
    func remoteVersion(_ origin: Origin) async -> String? {
        guard let url = origin.url(path: "/api/remote/hello"),
              let a = try? await client.call("GET", url, timeout: 5), a.status == 200,
              a.json?["app"] as? String == "mindflock"
        else { return nil }
        return a.json?["version"] as? String
    }

    // MARK: After a computer opens

    /// The computer answered and its page is loading: note the time, keep a
    /// fresh last-seen view, and send what was held for it.
    func opened(_ c: Computer, at origin: Origin) {
        let now = Date()
        reach.lastAnswer = now
        reach.lastReached.mark(c.id, at: now)
        Task {
            await refreshSnapshot(c, origin)
            await flushHeld(c, origin)
        }
    }

    /// `GET /api/instances` and `GET /api/decisions` with this phone's
    /// sign-in, over the proven address only, kept as the last-seen view.
    func refreshSnapshot(_ c: Computer, _ origin: Origin) async {
        guard let secrets = store.secrets(for: c.id),
              let iu = origin.url(path: "/api/instances"), let du = origin.url(path: "/api/decisions")
        else { return }
        reach.lastSnapshot = Date()
        guard let a = try? await client.call("GET", iu, bearer: secrets.credential) else { return }
        if a.status == 401 { webShellUnauthorized(); return }
        guard a.status == 200 else { return }
        let d = try? await client.call("GET", du, bearer: secrets.credential)
        if d?.status == 200, let cards = d?.json?["cards"] as? [[String: Any]] {
            // Notifications of cards that no longer wait go (§4.5).
            let waiting = Set(cards.compactMap { $0["id"] as? String })
            await NotificationHub.shared.prune(pairing: c.id, waiting: waiting)
        }
        await refreshSummary(c, origin)
        guard let snap = FlockSnapshot.from(instances: a.raw, decisions: d?.status == 200 ? d?.json : nil,
                                            computerID: c.id, computerName: c.name, at: Date())
        else { return }
        reach.snapshots.save(snap)
    }

    // MARK: Held Dispatch text

    /// Keeps text on this iPhone until the computer is back.
    func hold(_ text: String, for c: Computer) {
        reach.outbox.hold(text, for: c.id)
        reach.refreshHeld()
    }

    func discardHeld(_ id: UUID) {
        reach.outbox.discard(id)
        if reach.asking?.id == id { reach.asking = nil }
        reach.refreshHeld()
    }

    /// The 5-second Undo on a held text about to go: it stays on this iPhone,
    /// and the person sends or discards it.
    func undoCountdown() {
        guard let cd = reach.countdown else { return }
        reach.undone.insert(cd.item.id)
        reach.countdown = nil
    }

    /// Sends what was held for `c`, one text at a time. A lost answer is
    /// finished first (`DispatchSender.deliver`), a recent text goes after
    /// a 5-second Undo, and an old, unsure or refused one waits for the
    /// person (`asking`).
    func flushHeld(_ c: Computer, _ origin: Origin) async {
        guard !reach.flushing.contains(c.id), c.canType else { return }
        reach.flushing.insert(c.id)
        defer { reach.flushing.remove(c.id) }
        let sender = DispatchSender(client: client)
        for item in reach.outbox.items(for: c.id) {
            guard let secrets = store.secrets(for: c.id), shell.current == origin else { return }
            switch item.phase {
            case .sending, .sendingWithID:
                report(await sender.deliver(item, to: origin, credential: secrets.credential, store: reach.outbox), c)
            case .held where !item.isStale(now: Date()) && !reach.undone.contains(item.id):
                reach.countdown = .init(item: item, until: Date().addingTimeInterval(ReachModel.undoSeconds),
                                        computerName: c.name)
                let until = Date().addingTimeInterval(ReachModel.undoSeconds)
                while Date() < until, !reach.undone.contains(item.id) {
                    try? await Task.sleep(nanoseconds: 200_000_000)
                }
                if reach.countdown?.item.id == item.id { reach.countdown = nil }
                if reach.undone.contains(item.id) {
                    if reach.asking == nil { reach.asking = item }
                    continue
                }
                guard shell.current == origin else { return }
                report(await sender.deliver(item, to: origin, credential: secrets.credential, store: reach.outbox), c)
            default:
                if reach.asking == nil { reach.asking = item }
            }
            reach.refreshHeld()
        }
        reach.refreshHeld()
    }

    /// The person's Send on an old, unsure or refused held text.
    func sendHeldNow(_ item: HeldText) {
        reach.asking = nil
        reach.undone.remove(item.id)
        guard let c = computers.first(where: { $0.id == item.computerID }),
              let origin = shell.current, currentID == c.id, let secrets = store.secrets(for: c.id)
        else {
            reach.say("It goes when its computer is back.")
            return
        }
        Task {
            let out = await DispatchSender(client: client)
                .sendAgain(item, to: origin, credential: secrets.credential, store: reach.outbox)
            report(out, c)
            reach.refreshHeld()
            if let next = reach.outbox.items(for: c.id).first(where: { $0.phase != .held }) { reach.asking = next }
        }
    }

    private func report(_ outcome: DispatchSender.Outcome, _ c: Computer) {
        switch outcome {
        case .sent: reach.say("Sent your held message to \(c.name).")
        case .landedEarlier: reach.say("Your held message had already reached \(c.name). It was not sent again.")
        case .notSent: break
        case .unsure, .refused: if reach.asking == nil { reach.asking = reach.outbox.items(for: c.id).first { $0.phase != .held } }
        case .noDispatch: reach.say("\(c.name)'s MindFlock can't take Dispatch messages. Update it; your message stays on this iPhone.")
        }
    }

    // MARK: Signed out

    /// The computer said this iPhone was signed out: its sign-in is useless,
    /// so it and everything kept for that computer are deleted now.
    func signedOutFromComputer(_ c: Computer) {
        let name = c.name
        // The computer signed this pairing out and unregistered it itself:
        // its keys, token and anything owed go, with no call (§2.8).
        if relay.state(c.id) != RelayPairingState() || relay.token(c.id) != nil { relay.signedOut(c.id) }
        forget(c.id, moveOn: false)
        var buttons: [Message.Button] = [.init(label: "Scan a code", primary: true) { [weak self] in
            guard let self else { return }
            self.screen = .pair(adding: !self.computers.isEmpty)
        }]
        if !computers.isEmpty {
            buttons.append(.init(label: "Computers") { [weak self] in self?.showingComputers = true })
        }
        let words = ReachWords.of(.signedOut, name: name)
        screen = .message(Message(title: words.title, body: words.body, buttons: buttons))
    }
}
