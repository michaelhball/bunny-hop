import SwiftUI
import UIKit

/// Fredoka sets the name bunnyhop and nothing else. DM Sans sets every other line at the sizes of
/// Apple's text styles, so it scales with Dynamic Type like the system font does.
enum HopFont {
    /// PostScript names of the single-weight DM Sans files in design/fonts.
    enum Weight: String {
        case regular = "DMSans-14pt", medium = "DMSans-14ptMedium", semibold = "DMSans-14ptSemiBold", bold = "DMSans-14ptBold"
    }

    /// Fredoka's weight axis gives the name the brand's semibold.
    static func name(size: CGFloat) -> UIFont {
        let weight = "wght".unicodeScalars.reduce(0) { $0 << 8 | Int($1.value) }
        let variation = UIFontDescriptor.AttributeName(rawValue: kCTFontVariationAttribute as String)
        return UIFont(descriptor: UIFontDescriptor(fontAttributes: [.family: "Fredoka", variation: [weight: 600]]),
                      size: size)
    }

    static func text(_ style: Font.TextStyle, _ weight: Weight = .regular) -> Font {
        .custom(weight.rawValue, size: size(style), relativeTo: style)
    }

    /// UIKit controls and the navigation bar take a UIFont rather than a SwiftUI Font.
    static func uiText(_ style: UIFont.TextStyle, _ weight: Weight = .regular) -> UIFont {
        let base = UIFont.preferredFont(forTextStyle: style, compatibleWith: UITraitCollection(preferredContentSizeCategory: .large))
        guard let font = UIFont(name: weight.rawValue, size: base.pointSize) else { return base }
        return UIFontMetrics(forTextStyle: style).scaledFont(for: font)
    }

    /// Navigation bar titles are drawn by UIKit, outside SwiftUI's font environment.
    static func styleNavigationBars() {
        UINavigationBar.appearance().titleTextAttributes = [.font: uiText(.headline, .semibold)]
        UINavigationBar.appearance().largeTitleTextAttributes = [.font: uiText(.largeTitle, .bold)]
    }

    /// Point sizes of Apple's text styles at the default text size.
    private static func size(_ style: Font.TextStyle) -> CGFloat {
        switch style {
        case .largeTitle: return 34
        case .title: return 28
        case .title2: return 22
        case .title3: return 20
        case .headline, .body: return 17
        case .callout: return 16
        case .subheadline: return 15
        case .footnote: return 13
        case .caption: return 12
        case .caption2: return 11
        @unknown default: return 17
        }
    }
}
