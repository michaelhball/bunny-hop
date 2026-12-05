import CoreText
import XCTest
@testable import BunnyHop

/// UIFont falls back to the system font without an error when a bundled font is missing, so these
/// tests check that each lookup returns the bundled font.
final class HopFontTests: XCTestCase {
    private func weight(_ font: UIFont) -> Double? {
        let tag = NSNumber(value: "wght".unicodeScalars.reduce(0) { $0 << 8 | Int($1.value) })
        return ((CTFontCopyVariation(font as CTFont) as NSDictionary?)?[tag] as? NSNumber)?.doubleValue
    }

    func testNameUsesBundledFredokaAtSemiboldWeight() {
        let font = HopFont.name(size: 34)
        XCTAssertEqual(font.familyName, "Fredoka")
        XCTAssertEqual(weight(font), 600)
    }

    func testTextUsesBundledDMSansAtEachWeight() {
        for style in [HopFont.Weight.regular, .medium, .semibold, .bold] {
            let font = HopFont.uiText(.body, style)
            XCTAssertEqual(font.familyName, "DM Sans")
            XCTAssertEqual(font.fontName, style.rawValue)
        }
    }
}
