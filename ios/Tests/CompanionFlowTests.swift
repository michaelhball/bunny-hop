import Foundation
import XCTest
@testable import BunnyHop

final class CompanionFlowTests: XCTestCase {
    @MainActor
    func testPinnedPairingAndOrderedCrossSessionHop() async throws {
        #if targetEnvironment(simulator)
        guard let link = ProcessInfo.processInfo.environment["BUNNYHOP_FIXTURE_INVITE"] else {
            throw XCTSkip("Run ios/test_simulator.py with a disposable iPhone simulator to exercise the TLS companion.")
        }
        guard try MacConnection.saved() == nil else {
            XCTFail("The simulator already has a pairing. Use an unpaired test simulator.")
            return
        }
        let invite = try PairingInvite.parse(link)
        let mismatched = (invite.fingerprint.first == "0" ? "1" : "0") + invite.fingerprint.dropFirst()
        let wrong = PairingInvite(host: invite.host, port: invite.port, fingerprint: String(mismatched), invite: invite.invite)
        defer { try? MacConnection.forget() }
        var rejected = false
        do { _ = try await MacConnection.pair(wrong) }
        catch { rejected = true }
        XCTAssertTrue(rejected, "An incorrect certificate pin must fail before the invite is sent.")
        XCTAssertNil(try MacConnection.saved())

        let suite = "bunny-hop-fixture-" + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let store = DeckStore(defaults: defaults)
        try await store.pair(invite)
        do {
            _ = try await MacConnection.pair(invite)
            XCTFail("The Mac accepted an already redeemed pairing invite.")
        } catch let error as MacHTTPError {
            XCTAssertEqual(error.status, 401)
        }
        let keychainMac = try XCTUnwrap(MacConnection.saved())
        XCTAssertEqual(keychainMac.identityFingerprint, invite.fingerprint)
        let entries = try await store.entries("/tabs", key: "tabs")
        let work = try XCTUnwrap(entries.first { $0.sessionName == "Work" }?.source)
        let other = try XCTUnwrap(entries.first { $0.sessionName == "Personal" }?.source)
        XCTAssertNotEqual(work, other)
        let available = try await store.loadWindows(other)
        let target = try XCTUnwrap(available.windows.first?.pinRoute)
        let pin = DeckPin(name: "Other window", kind: "tmux window", route: target, source: other)

        store.addPage("Work deck", live: true)
        let page = try XCTUnwrap(store.page?.id)
        store.setSource(page, work)
        store.addPin(pin, to: page)
        let chat = DeckPin(name: "Design review", kind: "Codex chat", route: "/chat/codex/CAFECAFE-1111-4111-8111-0123456789AB")
        store.addPin(chat, to: page)
        // A fresh store uses both the Keychain credentials and the saved mixed page.
        let reopened = DeckStore(defaults: defaults)
        XCTAssertEqual(reopened.page?.source, work)
        XCTAssertEqual(reopened.page?.pins.first, pin)
        reopened.setActive(true)
        defer { reopened.setActive(false) }
        try await waitUntil { reopened.connected && reopened.snapshot.sessionKey == work.session }
        XCTAssertEqual(reopened.snapshot.windows.map(\.name), ["Work window"])
        XCTAssertEqual(reopened.activity(for: pin), "waiting")
        XCTAssertEqual(reopened.activity(for: chat), "busy")
        XCTAssertEqual(chat.appID, "com.openai.codex")
        reopened.tap(pin.route, source: pin.source)
        reopened.tap("/mic")
        try await waitUntil { reopened.snapshot.notice == "Fixture hop then dictate complete." }
        XCTAssertTrue(reopened.actionNotice.isEmpty)
        XCTAssertEqual(reopened.activity(for: chat), "idle")
        #else
        throw XCTSkip("This test uses an isolated simulator Keychain.")
        #endif
    }

    @MainActor private func waitUntil(_ condition: () -> Bool) async throws {
        let deadline = Date().addingTimeInterval(18)
        while !condition() {
            guard Date() < deadline else { throw DeckFailure("Timed out waiting for the fixture's verified state.") }
            try await Task.sleep(nanoseconds: 80_000_000)
        }
    }
}
