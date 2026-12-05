import XCTest

final class DeckUITests: XCTestCase {
    func testFirstHopThenCreateLivePageRelaunchAndEditFromPage() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launch()
        let firstPage: String?
        if let invite = ProcessInfo.processInfo.environment["BUNNYHOP_UI_INVITE"] {
            firstPage = try exerciseFirstHop(app, invite: invite)
        } else {
            firstPage = nil
            if app.buttons["Set up later"].exists { app.buttons["Set up later"].tap() }
        }
        let suffix = String(UUID().uuidString.prefix(5))
        let initial = "Live " + suffix

        app.buttons["add-page"].tap()
        let name = app.textFields["Page name"]
        XCTAssertTrue(name.waitForExistence(timeout: 5))
        name.tap()
        name.typeText(initial)
        try enableSwitch(app.switches["Live tmux windows"])
        app.buttons["Add"].tap()
        XCTAssertTrue(app.buttons[initial].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["add-button"].exists)

        app.terminate()
        app.launch()
        let page = app.buttons[initial]
        XCTAssertTrue(page.waitForExistence(timeout: 5))
        if let firstPage {
            let first = app.buttons[firstPage]
            XCTAssertGreaterThan(page.frame.midX, first.frame.midX)
            page.press(forDuration: 0.7, thenDragTo: first)
            XCTAssertLessThan(page.frame.midX, first.frame.midX)
            app.terminate(); app.launch()
            XCTAssertTrue(page.waitForExistence(timeout: 5))
            XCTAssertLessThan(page.frame.midX, first.frame.midX)
        }
        page.press(forDuration: 0.7)
        let rename = app.buttons["Rename page"]
        XCTAssertTrue(rename.waitForExistence(timeout: 5))
        rename.tap()
        let field = app.textFields["Name"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        field.tap()
        field.typeText(" Work")
        let renamed = try XCTUnwrap(field.value as? String)
        XCTAssertNotEqual(initial, renamed)
        app.buttons["Save"].tap()
        let saved = app.buttons[renamed]
        XCTAssertTrue(saved.waitForExistence(timeout: 5))
        saved.press(forDuration: 0.7)
        app.buttons["Delete page"].tap()
        let confirm = app.alerts.buttons.matching(NSPredicate(format: "identifier == %@ OR label == %@", "confirm-delete", "Delete")).firstMatch
        XCTAssertTrue(confirm.waitForExistence(timeout: 5))
        confirm.tap()
        let removed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == false"), object: saved)
        XCTAssertEqual(XCTWaiter.wait(for: [removed], timeout: 8), .completed)
        app.terminate(); app.launch()
        XCTAssertFalse(saved.exists)
    }

    private func exerciseFirstHop(_ app: XCUIApplication, invite: String) throws -> String {
        XCTAssertTrue(app.staticTexts["Pair your Mac"].waitForExistence(timeout: 8))
        capture(app, "Pair your Mac")
        app.buttons["Set up later"].tap()
        app.terminate(); app.launch()
        app.buttons["Continue setup"].tap()
        app.buttons["Paste pairing link"].tap()
        let link = app.secureTextFields["Paste pairing link"]
        XCTAssertTrue(link.waitForExistence(timeout: 5))
        link.tap(); link.typeText(invite + "\n")
        app.buttons["Pair with this Mac"].tap()

        let choose = app.buttons["Notes"], create = app.buttons["Create page and button"]
        XCTAssertTrue(choose.waitForExistence(timeout: 20))
        XCTAssertFalse(app.buttons["Closed app"].exists)
        XCTAssertFalse(create.isEnabled)
        choose.tap()
        let name = app.textFields["Page name"]
        name.tap(); name.typeText(" deck\n")
        let pageName = try XCTUnwrap(name.value as? String)
        XCTAssertNotEqual(pageName, "My Mac")
        capture(app, "Make your first button")
        create.tap()
        XCTAssertTrue(app.staticTexts["Try your first hop"].waitForExistence(timeout: 5))
        app.terminate(); app.launch()
        XCTAssertTrue(app.buttons[pageName].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["Try your first hop"].exists)
        let online = XCTNSPredicateExpectation(predicate: NSPredicate(format: "enabled == true"), object: app.buttons["dictate"])
        XCTAssertEqual(XCTWaiter.wait(for: [online], timeout: 15), .completed)
        capture(app, "Try your first hop")
        let pin = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'pin-'")).firstMatch
        pin.tap()
        XCTAssertTrue(app.staticTexts["Open Notes on your Mac and try again."].waitForExistence(timeout: 10))
        XCTAssertTrue(app.staticTexts["Try your first hop"].exists)
        pin.tap()
        XCTAssertTrue(app.staticTexts["First hop complete. Use + to add another button."].waitForExistence(timeout: 10))
        app.terminate(); app.launch()
        XCTAssertTrue(pin.waitForExistence(timeout: 5))
        XCTAssertFalse(app.staticTexts["Try your first hop"].exists)
        XCTAssertFalse(app.buttons["Continue setup"].exists)
        pin.press(forDuration: 0.7)
        let rename = app.buttons["Rename button"]
        XCTAssertTrue(rename.waitForExistence(timeout: 5))
        rename.tap()
        let field = app.textFields["Name"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        XCTAssertEqual(field.value as? String, "Notes")
        field.tap(); field.typeText(" draft")
        XCUIDevice.shared.orientation = .landscapeLeft
        XCTAssertEqual(field.value as? String, "Notes draft")
        XCUIDevice.shared.orientation = .portrait
        app.buttons["Cancel"].tap()
        try exerciseChatAndDictation(app)
        app.buttons["setup"].tap()
        app.buttons["Disconnect"].tap()
        app.alerts.buttons["Disconnect"].tap()
        app.buttons["Done"].tap()
        return pageName
    }

    private func exerciseChatAndDictation(_ app: XCUIApplication) throws {
        app.buttons["add-button"].tap()
        app.buttons["Mac app or window"].tap()
        app.buttons["Refresh"].tap()
        app.buttons["Codex"].tap()
        app.buttons["Choose a Codex chat"].tap()
        let choice = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Design review")).firstMatch
        XCTAssertTrue(choice.waitForExistence(timeout: 8))
        choice.tap()
        let notes = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'pin-' AND label == 'Notes'")).firstMatch
        let chat = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'pin-' AND label CONTAINS 'Design review'")).firstMatch
        func waitLabel(_ element: XCUIElement, _ value: String) {
            let expectation = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label CONTAINS %@", value), object: element)
            XCTAssertEqual(XCTWaiter.wait(for: [expectation], timeout: 12), .completed, value)
        }
        waitLabel(chat, "Codex Working")
        chat.tap()
        waitLabel(chat, "Codex Ready")
        XCTAssertGreaterThan(chat.frame.midX, notes.frame.midX)
        chat.press(forDuration: 0.7, thenDragTo: notes)
        XCTAssertLessThan(chat.frame.midX, notes.frame.midX)
        app.terminate(); app.launch()
        XCTAssertTrue(chat.waitForExistence(timeout: 8))
        waitLabel(chat, "Codex Ready")
        XCTAssertLessThan(chat.frame.midX, notes.frame.midX)

        let mic = app.buttons["dictate"]
        mic.tap(); waitLabel(mic, "Finish dictation")
        mic.tap(); waitLabel(mic, "Dictate")
        app.buttons["setup"].tap()
        let mode = app.descendants(matching: .any).matching(identifier: "dictation-mode").firstMatch
        if !mode.isHittable { app.swipeUp() }
        mode.tap()
        app.buttons["Hold to dictate"].tap()
        let send = app.switches["dictation-return"]
        if !send.isHittable { app.swipeUp() }
        try enableSwitch(send)
        app.buttons["Done"].tap()
        waitLabel(mic, "Hold to dictate")
        mic.press(forDuration: 0.8)
        waitLabel(mic, "Hold to dictate")
    }

    private func enableSwitch(_ control: XCUIElement) throws {
        XCTAssertEqual(try XCTUnwrap(control.value as? String), "0")
        // SwiftUI exposes the whole form row. Tap the native switch at its trailing edge.
        control.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.5)).tap()
        XCTAssertEqual(try XCTUnwrap(control.value as? String), "1")
    }

    private func capture(_ app: XCUIApplication, _ name: String) {
        let image = XCTAttachment(screenshot: app.screenshot())
        image.name = name; image.lifetime = .keepAlways; add(image)
    }
}
