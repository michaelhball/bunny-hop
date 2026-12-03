import XCTest

final class DeckUITests: XCTestCase {
    func testCreateLivePageRelaunchAndEditFromPage() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launch()
        let suffix = String(UUID().uuidString.prefix(5))
        let initial = "Live " + suffix

        app.buttons["add-page"].tap()
        let name = app.textFields["Page name"]
        XCTAssertTrue(name.waitForExistence(timeout: 5))
        name.tap()
        name.typeText(initial)
        app.switches["Live tmux windows"].tap()
        app.buttons["Add"].tap()
        XCTAssertTrue(app.buttons[initial].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["add-button"].exists)

        app.terminate()
        app.launch()
        let page = app.buttons[initial]
        XCTAssertTrue(page.waitForExistence(timeout: 5))
        page.press(forDuration: 1)
        app.buttons["Rename page"].tap()
        let field = app.textFields["Name"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        field.tap()
        field.typeText(" Work")
        let renamed = try XCTUnwrap(field.value as? String)
        XCTAssertNotEqual(initial, renamed)
        app.buttons["Save"].tap()
        let saved = app.buttons[renamed]
        XCTAssertTrue(saved.waitForExistence(timeout: 5))
        saved.press(forDuration: 1)
        app.buttons["Delete page"].tap()
        app.alerts.buttons["Delete"].tap()
        XCTAssertFalse(saved.exists)
    }
}
