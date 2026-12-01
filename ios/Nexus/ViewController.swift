import UIKit
import WebKit

/// NexAi for iPhone and iPad.
/// Default: the full NexAi app, bundled inside this app and powered by Google Gemini (free key). No computer needed.
/// Optional: "Connect to my computer" shows your own NexAi (desktop app) over Wi-Fi instead.
final class ViewController: UIViewController, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    private let bg = UIColor(red: 8 / 255, green: 11 / 255, blue: 17 / 255, alpha: 1)
    private let teal = UIColor(red: 46 / 255, green: 230 / 255, blue: 200 / 255, alpha: 1)
    private let savedKey = "nexus.savedURL"

    private var web: WKWebView?
    private var setupView: UIView?
    private var trustedHost = ""
    private var standalone = true
    private var pendingToken: String?

    override var preferredStatusBarStyle: UIStatusBarStyle { .lightContent }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = bg
        // "-NexusURL <link>" on the command line (used by tests) wins over the saved link.
        let args = ProcessInfo.processInfo.arguments
        var url = UserDefaults.standard.string(forKey: savedKey) ?? ""
        if let i = args.firstIndex(of: "-NexusURL"), i + 1 < args.count { url = args[i + 1] }
        if url.isEmpty { showStandalone() } else { showRemote(url) }
    }

    /// nexus://connect?url=... (from a QR code or link) only pre-fills the setup screen; the user still taps Connect.
    func prefill(_ url: String) { showSetup(prefill: url, error: nil) }

    /// The browser finished Google / Apple sign-in and opened nexus://signin?token=...
    func signedIn(_ token: String) {
        pendingToken = token
        if web == nil || !standalone {
            UserDefaults.standard.removeObject(forKey: savedKey)
            showStandalone()
        } else {
            deliverToken()
        }
    }

    private func deliverToken() {
        guard let token = pendingToken, let w = web else { return }
        pendingToken = nil
        let data = (try? JSONSerialization.data(withJSONObject: [token], options: [])) ?? Data("[\"\"]".utf8)
        let arr = String(data: data, encoding: .utf8) ?? "[\"\"]"
        w.evaluateJavaScript("if(window.b44TokenSignIn)b44TokenSignIn(" + arr + "[0])", completionHandler: nil)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { deliverToken() }

    // MARK: the bundled app
    private func showStandalone() {
        standalone = true
        trustedHost = ""
        let w = makeWeb()
        // Lets the app's Settings page switch to "my computer".
        let js = "window.NexusApp={connectComputer:function(){window.webkit.messageHandlers.nexusApp.postMessage('connect')},signIn:function(p){window.webkit.messageHandlers.nexusApp.postMessage('signin:'+p)}};"
        w.configuration.userContentController.addUserScript(WKUserScript(source: js, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        w.configuration.userContentController.add(self, name: "nexusApp")
        if let page = Bundle.main.url(forResource: "index", withExtension: "html", subdirectory: "Web") {
            w.loadFileURL(page, allowingReadAccessTo: page.deletingLastPathComponent())
        }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "nexusApp", let body = message.body as? String else { return }
        if body.hasPrefix("signin:") {
            let provider = String(body.dropFirst(7)).filter { $0.isLetter }
            if let url = URL(string: "https://santigarciax-bit.github.io/nexus/app/signin.html?provider=" + provider + "&return=nexus") {
                UIApplication.shared.open(url)
            }
        } else {
            showSetup(prefill: nil, error: nil)
        }
    }

    // MARK: the user's own computer
    private func showRemote(_ urlString: String) {
        guard let url = URL(string: urlString), let host = url.host else {
            showSetup(prefill: urlString, error: "That doesn't look like a NexAi link.")
            return
        }
        standalone = false
        trustedHost = host
        let w = makeWeb()
        w.load(URLRequest(url: url))
    }

    private func makeWeb() -> WKWebView {
        setupView?.removeFromSuperview()
        setupView = nil
        if let old = web {
            old.configuration.userContentController.removeAllUserScripts()
            old.configuration.userContentController.removeScriptMessageHandler(forName: "nexusApp")
            old.removeFromSuperview()
        }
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
        return w
    }

    // MARK: "connect to my computer" screen
    private func showSetup(prefill: String?, error: String?) {
        web?.removeFromSuperview()
        web = nil
        setupView?.removeFromSuperview()

        let container = UIView()
        container.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(container)

        let title = label("N E X A I", size: 22, color: teal, mono: true)
        let heading = label("Connect to NexAi on your computer", size: 20, color: .white)
        let help = label("On your computer open NexAi \u{2192} Tutorial \u{2192} turn on phone access, then copy the private link shown there and paste it below. Your device and computer must be on the same Wi-Fi.",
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
        field.text = prefill ?? UserDefaults.standard.string(forKey: savedKey)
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
                self.showSetup(prefill: u, error: "That doesn't look like a NexAi link.")
                return
            }
            UserDefaults.standard.set(u, forKey: self.savedKey)
            self.showRemote(u)
        }, for: .touchUpInside)

        let back = UIButton(type: .system)
        back.setTitle("Use NexAi on this device instead", for: .normal)
        back.setTitleColor(.white, for: .normal)
        back.backgroundColor = UIColor(white: 0.14, alpha: 1)
        back.layer.cornerRadius = 8
        back.heightAnchor.constraint(equalToConstant: 46).isActive = true
        back.accessibilityIdentifier = "standaloneButton"
        back.addAction(UIAction { [weak self] _ in
            UserDefaults.standard.removeObject(forKey: self?.savedKey ?? "")
            self?.showStandalone()
        }, for: .touchUpInside)

        var items: [UIView] = [title, heading, help, field, line]
        if let error = error { items.append(label(error, size: 13, color: UIColor.systemRed)) }
        items.append(button)
        items.append(back)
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

    // MARK: web view delegates
    // NexAi on your computer makes its own certificate. Accept it only for the computer the user entered.
    func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge,
                 completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if !standalone, challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
           challenge.protectionSpace.host == trustedHost,
           let trust = challenge.protectionSpace.serverTrust {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.performDefaultHandling, nil)
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if !standalone {
            showSetup(prefill: UserDefaults.standard.string(forKey: savedKey),
                      error: "Couldn't reach NexAi. Is it running on your computer, with phone access on, on the same Wi-Fi?")
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let u = navigationAction.request.url, navigationAction.navigationType == .linkActivated,
           u.scheme == "http" || u.scheme == "https", u.host != trustedHost || standalone {
            UIApplication.shared.open(u)
            decisionHandler(.cancel)
        } else {
            decisionHandler(.allow)
        }
    }

    // Links that open in a new tab (target=_blank), such as Google AI Studio, open in Safari.
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = navigationAction.request.url { UIApplication.shared.open(u) }
        return nil
    }

    // The microphone: allowed only for NexAi itself (iOS also asks the user the first time).
    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(origin.host == trustedHost ? .grant : .deny)
    }
}
