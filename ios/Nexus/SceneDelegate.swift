import UIKit

final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?
    private let root = ViewController()

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
        guard let windowScene = scene as? UIWindowScene else { return }
        let window = UIWindow(windowScene: windowScene)
        window.rootViewController = root
        window.makeKeyAndVisible()
        self.window = window
        if let url = connectionOptions.urlContexts.first?.url { open(url) }
    }

    func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {
        if let url = URLContexts.first?.url { open(url) }
    }

    /// nexus://connect?url=... only pre-fills the "connect to my computer" screen.
    private func open(_ url: URL) {
        guard url.scheme == "nexus" else { return }
        let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        if url.host == "connect", let link = items.first(where: { $0.name == "url" })?.value {
            root.prefill(link)
        } else if url.host == "signin", let token = items.first(where: { $0.name == "token" })?.value {
            root.signedIn(token)
        }
    }
}
