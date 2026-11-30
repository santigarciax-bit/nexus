import UIKit
import WebKit

/// Nexus for iPhone and iPad: a thin app around the Nexus web app that runs on your own computer.
/// Paste the private link from Nexus (Tutorial page) once; the app remembers it.
final class ViewController: UIViewController, WKNavigationDelegate, WKUIDelegate {
    private let bg = UIColor(red: 8 / 255, green: 11 / 255, blue: 17 / 255, alpha: 1)
    private let teal = UIColor(red: 46 / 255, green: 230 / 255, blue: 200 / 255, alpha: 1)
    private let savedKey = "nexus.savedURL"

    private var web: WKWebView?
    private var setupView: UIView?
    private var trustedHost = ""

    override var preferredStatusBarStyle: UIStatusBarStyle { .lightContent }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = bg
        // "-NexusURL <link>" on the command line (used by tests) wins over the saved link.
        let args = ProcessInfo.processInfo.arguments
        var url = UserDefaults.standard.string(forKey: savedKey) ?? ""
        if let i = args.firstIndex(of: "-NexusURL"), i + 1 < args.count { url = args[i + 1] }
        if url.isEmpty { showSetup(error: nil) } else { showWeb(url) }
    }

    // MARK: first-run / change-server screen
    private func showSetup(error: String?) {
        web?.removeFromSuperview()
        web = nil
        setupView?.removeFromSuperview()

        let container = UIView()
        container.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(container)

        let title = label("N E X U S", size: 22, color: teal, mono: true)
        let heading = label("Connect to Nexus on your computer", size: 20, color: .white)
        let help = label("On your computer open Nexus \u{2192} Tutorial \u{2192} turn on phone access, then copy the private link shown there and paste it below. Your device and computer must be on the same Wi-Fi.",
                         size: 14, color: UIColor(white: 0.62, alpha: 1))

        let field = UITextField()
        field.attributedPlaceholder = NSAttributedString(string: "https://192.168.1.20:8766/?key=\u{2026}",
                                                         attributes: [.foregroundColor: UIColor(white: 0.4, alpha: 1)])
        field.textColor = .white
        field.tintColor = teal
        field.keyboardType = .URL
        field.autocapitalizationType = .none
        field.autocorrectionType = .no
        field.borderStyle = .none
        field.accessibilityIdentifier = "linkField"
        field.text = UserDefaults.standard.string(forKey: savedKey)
        field.heightAnchor.constraint(equalToConstant: 44).isActive = true
        let line = UIView()
        line.backgroundColor = UIColor(white: 0.4, alpha: 1)
        line.heightAnchor.constraint(equalToConstant: 1).isActive = true

        let button = UIButton(type: .system)
        button.setTitle("Connect", for: .normal)
        button.setTitleColor(UIColor(red: 7 / 255, green: 9 / 255, blue: 15 / 255, alpha: 1), for: .normal)
        button.titleLabel?.font = .boldSystemFont(ofSize: 17)
        button.backgroundColor = teal
        button.layer.cornerRadius = 8
        button.heightAnchor.constraint(equalToConstant: 50).isActive = true
        button.accessibilityIdentifier = "connectButton"
        button.addAction(UIAction { [weak self, weak field] _ in
            guard let self = self else { return }
            var u = (field?.text ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            if !u.hasPrefix("http") { u = "https://" + u }
            guard let parsed = URL(string: u), let host = parsed.host, !host.isEmpty else {
                self.showSetup(error: "That doesn't look like a Nexus link.")
                return
            }
            UserDefaults.standard.set(u, forKey: self.savedKey)
            self.showWeb(u)
        }, for: .touchUpInside)

        var items: [UIView] = [title, heading, help, field, line]
        if let error = error { items.append(label(error, size: 13, color: UIColor.systemRed)) }
        items.append(button)
        let stack = UIStackView(arrangedSubviews: items)
        stack.axis = .vertical
        stack.spacing = 16
        stack.translatesAutoresizingMaskIntoConstraints = false
        container.addSubview(stack)

        let guide = view.safeAreaLayoutGuide
        let width = stack.widthAnchor.constraint(equalTo: guide.widthAnchor, constant: -48)
        width.priority = .defaultHigh
        NSLayoutConstraint.activate([
            container.topAnchor.constraint(equalTo: view.topAnchor),
            container.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            container.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            container.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            stack.centerXAnchor.constraint(equalTo: container.centerXAnchor),
            stack.topAnchor.constraint(equalTo: guide.topAnchor, constant: 48),
            width,
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 520),
        ])
        setupView = container
    }

    private func label(_ text: String, size: CGFloat, color: UIColor, mono: Bool = false) -> UILabel {
        let l = UILabel()
        l.text = text
        l.textColor = color
        l.numberOfLines = 0
        l.textAlignment = .center
        l.font = mono ? UIFont.monospacedSystemFont(ofSize: size, weight: .bold) : UIFont.systemFont(ofSize: size)
        return l
    }

    // MARK: the Nexus web app
    private func showWeb(_ urlString: String) {
        guard let url = URL(string: urlString), let host = url.host else {
            showSetup(error: "That doesn't look like a Nexus link.")
            return
        }
        trustedHost = host
        setupView?.removeFromSuperview()
        setupView = nil
        web?.removeFromSuperview()

        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        let w = WKWebView(frame: .zero, configuration: config)
        w.navigationDelegate = self
        w.uiDelegate = self
        w.isOpaque = false
        w.backgroundColor = bg
        w.scrollView.backgroundColor = bg
        w.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(w)
        NSLayoutConstraint.activate([
            w.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            w.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            w.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            w.trailingAnchor.constraint(equalTo: view.trailingAnchor),
        ])
        web = w
        w.load(URLRequest(url: url))
    }

    // Nexus makes its own certificate. Accept it only for the computer the user entered.
    func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge,
                 completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
           challenge.protectionSpace.host == trustedHost,
           let trust = challenge.protectionSpace.serverTrust {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.performDefaultHandling, nil)
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        showSetup(error: "Couldn't reach Nexus. Is it running on your computer, with phone access on, on the same Wi-Fi?")
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if navigationAction.navigationType == .linkActivated, let u = navigationAction.request.url,
           u.host != trustedHost, u.scheme == "http" || u.scheme == "https" {
            UIApplication.shared.open(u)
            decisionHandler(.cancel)
        } else {
            decisionHandler(.allow)
        }
    }

    // The microphone: allowed only for the Nexus computer (iOS also asks the user the first time).
    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(origin.host == trustedHost ? .grant : .deny)
    }
}
