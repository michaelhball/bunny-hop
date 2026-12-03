import XCTest
@testable import BunnyHop

final class DeckStoreTests: XCTestCase {
    @MainActor
    func testIndependentPagesAndPinSourcesSurviveRelaunch() throws {
        let suite = "bunny-hop-tests-" + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }

        let store = DeckStore(defaults: defaults)
        XCTAssertTrue(store.layout.pages.isEmpty)
        let work = TmuxSource(tab: UUID().uuidString, session: "42-100/$0")
        let personal = TmuxSource(tab: UUID().uuidString, session: "42-100/$1")
        store.addPage("Work", live: true)
        let workPage = try XCTUnwrap(store.page?.id)
        store.setSource(workPage, work)
        store.addPage("Personal", live: true)
        let otherPage = try XCTUnwrap(store.page?.id)
        store.setSource(otherPage, personal)

        let window = DeckPin(name: "Build", kind: "tmux window", route: "/tmux/42-100/$1:@2", source: personal)
        store.addPin(window, to: workPage)
        store.addPin(window, to: workPage)
        store.addPin(DeckPin(name: "Vara", kind: "Brave window", route: "/apps/com.brave.Browser/window/25"), to: workPage)
        store.select(workPage)
        store.renamePage(workPage, to: "Work 🐇")
        let restored = DeckStore(defaults: defaults)
        XCTAssertEqual(restored.page?.source, work)
        XCTAssertEqual(restored.page?.pins.count, 2)
        XCTAssertEqual(restored.page?.pins.first?.source, personal)
        XCTAssertEqual(restored.page?.pins.last?.appID, "com.brave.Browser")
        XCTAssertEqual(restored.layout, store.layout)
        restored.deletePage(workPage)
        XCTAssertEqual(DeckStore(defaults: defaults).page?.id, otherPage)
    }
}
