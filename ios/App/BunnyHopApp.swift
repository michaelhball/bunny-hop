import SwiftUI

@main
struct BunnyHopApp: App {
    @StateObject private var store = DeckStore()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            DeckView(store: store)
                .preferredColorScheme(.dark)
                .tint(HopColor.pink)
                .onAppear { store.setActive(phase == .active) }
                .onChange(of: phase) { store.setActive($0 == .active) }
        }
    }
}
