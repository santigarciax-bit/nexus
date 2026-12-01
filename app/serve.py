"""NexAi local server.
  - serves the web app
  - /api/*             -> proxy to local Ollama
  - POST /stt          -> offline speech-to-text (faster-whisper)
  - POST /tts?voice=.. -> offline natural voices (Piper)
  - GET  /nexus-key    -> your private key (this PC only)
  - POST /functions/nexusAsk  (header x-nexus-key, JSON {"q": "..."}) -> {"reply": "..."}
Run: python serve.py        (add --lan, or tick "Phone access" in the app, to let phones on your Wi-Fi connect)
"""
import base64, hashlib, http.server, io, json, shutil, socket, ssl, subprocess, time, urllib.error, os, secrets, sys, tempfile, threading, urllib.parse, urllib.request, wave, webbrowser

PORT = 8765
OLLAMA = "http://127.0.0.1:11434"
FROZEN = getattr(sys, "frozen", False)
ROOT = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(sys.argv[0]))
MODELS = os.path.join(ROOT, "models")
def user_data_dir():
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    new, old = os.path.join(base, "NexAi"), os.path.join(base, "Nexus")
    if os.path.isdir(old) and not os.path.exists(new):
        try:
            os.rename(old, new)
        except OSError:
            return old
    return new


DATA = user_data_dir() if FROZEN else ROOT
os.makedirs(DATA, exist_ok=True)
KEY_FILE = os.path.join(DATA, "nexus-key.txt")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
VOICES = {"gb-m": "en_GB-alan-medium", "gb-f": "en_GB-jenny_dioco-medium",
          "us-m": "en_US-ryan-medium", "us-f": "en_US-amy-medium"}
LAN_FLAG = os.path.join(DATA, "phone-access.flag")
LAN = "--lan" in sys.argv or os.path.exists(LAN_FLAG)
TLS_PORT = 8766
REMOTE_GET = {"/", "/index.html", "/manifest.webmanifest", "/sw.js", "/icon-192.png", "/icon-512.png", "/api/tags"}
REMOTE_POST = {"/api/chat", "/stt", "/tts"}
SYSTEM = "You are NexAi, a helpful, concise and friendly personal AI assistant. Answers are read aloud, so keep them short and plain."

if os.path.exists(KEY_FILE):
    KEY = open(KEY_FILE).read().strip()
else:
    KEY = secrets.token_hex(32)
    open(KEY_FILE, "w").write(KEY)

_lock = threading.Lock()
_whisper = None
_piper = {}


def whisper():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        flat = os.path.join(MODELS, "whisper-base.en")   # plain folder of model files (no symlinks)
        if os.path.isdir(flat):
            _whisper = WhisperModel(flat, device="cpu", compute_type="int8")
        else:
            _whisper = WhisperModel("base.en", device="cpu", compute_type="int8",
                                    download_root=os.path.join(MODELS, "whisper"))
    return _whisper


def piper(vid):
    if vid not in _piper:
        from piper import PiperVoice
        _piper[vid] = PiperVoice.load(os.path.join(MODELS, VOICES[vid] + ".onnx"))
    return _piper[vid]


def transcribe(raw):
    import numpy as np
    with wave.open(io.BytesIO(raw)) as w:  # 16-bit PCM WAV (the web app sends 16 kHz mono)
        ch, rate = w.getnchannels(), w.getframerate()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1)
    if rate != 16000 and len(pcm):
        pcm = np.interp(np.arange(0, len(pcm), rate / 16000), np.arange(len(pcm)), pcm).astype(np.float32)
    with _lock:
        segs, _ = whisper().transcribe(pcm, language="en", vad_filter=True, beam_size=1)
        return " ".join(s.text.strip() for s in segs).strip()


def synth(text, vid):
    buf = io.BytesIO()
    with _lock, wave.open(buf, "wb") as w:
        piper(vid).synthesize_wav(text, w)
    return buf.getvalue()


def ask(q):
    body = json.dumps({"model": pick_model(), "stream": False,
                       "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": q}]}).encode()
    r = urllib.request.urlopen(urllib.request.Request(OLLAMA + "/api/chat", body, {"Content-Type": "application/json"}), timeout=600)
    return json.load(r)["message"]["content"]


def pick_model():
    names = [m["name"] for m in json.load(urllib.request.urlopen(OLLAMA + "/api/tags", timeout=5))["models"]]
    return next((n for n in names if "qwen2.5:1.5b" in n), names[0])



# ---------------- social sign-in (Google / Apple / GitHub) ----------------
AUTH_FILE = os.path.join(DATA, "auth.json")
PENDING = {}  # state / device_code -> data


# Built-in GitHub app ("NexAi Local"). A client ID is public by design and Device Flow needs no secret,
# so GitHub sign-in works out of the box. A different ID saved in auth.json overrides it.
DEFAULT_AUTH = {"github": {"client_id": "Ov23li4ANk0DxHSh7LQw"}}


def auth_cfg():
    try:
        saved = json.load(open(AUTH_FILE, encoding="utf-8"))
    except Exception:
        saved = {}
    return {p: {**DEFAULT_AUTH.get(p, {}), **saved.get(p, {})} for p in {*DEFAULT_AUTH, *saved}}


def auth_save(provider, values):
    cfg = auth_cfg()
    cfg[provider] = {k: str(v).strip() for k, v in values.items() if str(v).strip()}
    json.dump(cfg, open(AUTH_FILE, "w", encoding="utf-8"))


def providers():
    c = auth_cfg()
    return {"github": bool(c.get("github", {}).get("client_id")),
            "google": bool(c.get("google", {}).get("client_id")),
            "apple": all(c.get("apple", {}).get(k) for k in ("client_id", "team_id", "key_id", "private_key", "redirect_uri"))}


def web(url, data=None, headers=None):
    h = {"Accept": "application/json", "User-Agent": "NexAi"}
    h.update(headers or {})
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    try:
        return json.load(urllib.request.urlopen(urllib.request.Request(url, body, h), timeout=20))
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except Exception:
            return {"error": f"HTTP {e.code}"}


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwt_payload(tok):
    seg = tok.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(seg + "=" * (-len(seg) % 4)))


def redirect_uri(provider):
    if provider == "apple":
        return auth_cfg().get("apple", {}).get("redirect_uri", "")
    return f"http://127.0.0.1:{PORT}/auth/{provider}/callback"


def oauth_start(provider):
    cfg = auth_cfg().get(provider, {})
    if not providers().get(provider):
        return {"error": "not configured"}
    if provider == "github":  # device flow: needs only a client id, works on localhost
        r = web("https://github.com/login/device/code", {"client_id": cfg["client_id"], "scope": "read:user user:email"})
        if "device_code" not in r:
            return {"error": r.get("error_description") or r.get("error") or "GitHub refused the request"}
        PENDING[r["device_code"]] = {"provider": "github"}
        return {"user_code": r["user_code"], "verification_uri": r["verification_uri"], "device_code": r["device_code"], "interval": r.get("interval", 5)}
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    PENDING[state] = {"provider": provider, "verifier": verifier, "user": None, "t": time.time()}
    if provider == "google":
        q = {"client_id": cfg["client_id"], "redirect_uri": redirect_uri("google"), "response_type": "code", "scope": "openid email profile",
             "state": state, "code_challenge": b64u(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256",
             "prompt": "select_account"}
        return {"url": "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(q), "state": state}
    q = {"client_id": cfg["client_id"], "redirect_uri": redirect_uri("apple"), "response_type": "code", "response_mode": "form_post",
         "scope": "name email", "state": state}
    return {"url": "https://appleid.apple.com/auth/authorize?" + urllib.parse.urlencode(q), "state": state}


def github_poll(device_code):
    cfg = auth_cfg().get("github", {})
    r = web("https://github.com/login/oauth/access_token", {"client_id": cfg.get("client_id", ""), "device_code": device_code,
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
    if "access_token" in r:
        h = {"Authorization": "Bearer " + r["access_token"]}
        u = web("https://api.github.com/user", headers=h)
        email = u.get("email")
        if not email:
            try:
                em = json.load(urllib.request.urlopen(urllib.request.Request("https://api.github.com/user/emails", headers={**h, "User-Agent": "NexAi"}), timeout=20))
                email = next((e["email"] for e in em if e.get("primary")), None)
            except Exception:
                pass
        PENDING.pop(device_code, None)
        return {"done": True, "user": {"email": email or u.get("login", "github-user"), "name": u.get("name") or u.get("login"), "provider": "github"}}
    err = r.get("error", "")
    if err in ("authorization_pending", "slow_down"):
        return {"done": False}
    return {"done": False, "error": r.get("error_description") or err or "failed"}


def apple_secret(cfg):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    now = int(time.time())
    head = b64u(json.dumps({"alg": "ES256", "kid": cfg["key_id"]}).encode())
    pay = b64u(json.dumps({"iss": cfg["team_id"], "iat": now, "exp": now + 600, "aud": "https://appleid.apple.com", "sub": cfg["client_id"]}).encode())
    key = serialization.load_pem_private_key(cfg["private_key"].replace("\\n", "\n").encode(), None)
    r, s_ = decode_dss_signature(key.sign(f"{head}.{pay}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"{head}.{pay}.{b64u(r.to_bytes(32, 'big') + s_.to_bytes(32, 'big'))}"


def oauth_callback(provider, params):
    """Exchange the authorization code for a profile. Returns an error string or None."""
    st = PENDING.get(params.get("state", ""))
    if not st or st["provider"] != provider:
        return "Unknown or expired sign-in. Please try again."
    if params.get("error"):
        return params["error"]
    cfg = auth_cfg().get(provider, {})
    try:
        if provider == "google":
            data = {"client_id": cfg["client_id"], "code": params["code"], "code_verifier": st["verifier"],
                    "grant_type": "authorization_code", "redirect_uri": redirect_uri("google")}
            if cfg.get("client_secret"):
                data["client_secret"] = cfg["client_secret"]
            t = web("https://oauth2.googleapis.com/token", data)
            if "access_token" not in t:
                return t.get("error_description") or t.get("error") or "Google rejected the sign-in"
            u = web("https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": "Bearer " + t["access_token"]})
            st["user"] = {"email": u.get("email"), "name": u.get("name"), "picture": u.get("picture"), "provider": "google"}
        else:
            t = web("https://appleid.apple.com/auth/token", {"client_id": cfg["client_id"], "client_secret": apple_secret(cfg), "code": params["code"],
                    "grant_type": "authorization_code", "redirect_uri": cfg["redirect_uri"]})
            if "id_token" not in t:
                return t.get("error_description") or t.get("error") or "Apple rejected the sign-in"
            claims = jwt_payload(t["id_token"])  # received straight from Apple over TLS
            name = ""
            try:
                n = json.loads(params.get("user", "{}")).get("name", {})
                name = (n.get("firstName", "") + " " + n.get("lastName", "")).strip()
            except Exception:
                pass
            st["user"] = {"email": claims.get("email"), "name": name or None, "provider": "apple"}
        return None
    except Exception as e:
        return str(e)


DONE_HTML = ("<!doctype html><meta charset=utf-8><title>NexAi</title><body style='background:#080b11;color:#eaf0f3;font:16px system-ui;"
             "display:grid;place-items:center;height:100vh;margin:0'><div style='text-align:center'><h2>%s</h2><p style='color:#8a96a6'>%s</p></div>")


def lan_ips():
    ips = []
    try:  # the UDP "connect" trick finds the active LAN address without sending anything
        sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sk.connect(("10.255.255.255", 1))
        ips.append(sk.getsockname()[0])
        sk.close()
    except Exception:
        pass
    try:
        ips += [a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except Exception:
        pass
    return [i for i in dict.fromkeys(ips) if not i.startswith("127.")]


def make_cert():
    """Self-signed certificate so phones can use the microphone (browsers require https for it)."""
    crt, key_path = os.path.join(DATA, "nexus-cert.pem"), os.path.join(DATA, "nexus-key.pem")
    if os.path.exists(crt) and os.path.exists(key_path):
        return crt, key_path
    import datetime, ipaddress
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(65537, 2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NexAi")])
    san = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))] + [x509.IPAddress(ipaddress.ip_address(i)) for i in lan_ips()]
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=800)).add_extension(x509.SubjectAlternativeName(san), False)
            .sign(key, hashes.SHA256()))
    open(crt, "wb").write(cert.public_bytes(serialization.Encoding.PEM))
    open(key_path, "wb").write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return crt, key_path


class H(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".webmanifest": "application/manifest+json", ".js": "text/javascript", ".png": "image/png"}

    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def local(self):
        return self.client_address[0] in ("127.0.0.1", "::1")

    def paired(self):
        """A phone is 'paired' once it opened the link with your private key (stored as a cookie)."""
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "nx_pair" and secrets.compare_digest(v, KEY):
                return True
        return False

    def same_origin(self):
        o = self.headers.get("Origin")
        return o is None or o in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}")

    def send_html(self, html, code=200):
        b = html.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        p = parsed.path
        k = urllib.parse.parse_qs(parsed.query).get("key", [""])[0]
        if k and secrets.compare_digest(k, KEY):  # pairing link: remember this device, then open the app
            self.send_response(302)
            self.send_header("Set-Cookie", f"nx_pair={KEY}; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000")
            self.send_header("Location", "/")
            self.end_headers()
            return
        if not self.local():
            if not (LAN and self.paired() and p in REMOTE_GET):
                return self.send_error(403)
            if p == "/api/tags":
                return self.proxy()
            return super().do_GET()
        if p == "/lan-info":
            return self.send_json({"lan": LAN, "ips": lan_ips(), "key": KEY, "port": PORT, "tlsPort": TLS_PORT})
        if p == "/nexus-key":
            return self.send_json({"key": KEY})
        if p == "/auth/providers":
            return self.send_json(providers())
        if p == "/auth/poll":
            st = PENDING.get(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("state", [""])[0])
            if st and st.get("user"):
                PENDING.pop(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)["state"][0], None)
                return self.send_json({"done": True, "user": st["user"]})
            return self.send_json({"done": False, "error": st.get("error") if st else "expired"})
        if p == "/auth/google/callback":
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
            err = oauth_callback("google", q)
            if err and q.get("state") in PENDING:
                PENDING[q["state"]]["error"] = err
            return self.send_html(DONE_HTML % (("Sign-in failed", err) if err else ("Signed in ✓", "You can close this tab and return to NexAi.")))
        if p.startswith("/api/"):
            return self.proxy()
        if p.startswith(("/models", "/nexus-key.txt", "/serve.py", "/auth.json")):
            return self.send_error(404)
        super().do_GET()

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        n = int(self.headers.get("Content-Length", 0) or 0)
        body = self.rfile.read(n)
        if u.path == "/functions/nexusAsk":
            if not secrets.compare_digest(self.headers.get("x-nexus-key", ""), KEY):
                return self.send_json({"error": "bad key"}, 401)
            try:
                q = json.loads(body)["q"]
                return self.send_json({"reply": ask(q)})
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)
        if not self.local():
            if not (LAN and self.paired() and u.path in REMOTE_POST):
                return self.send_error(403)
        elif u.path == "/lan-setting":
            if not self.same_origin():
                return self.send_error(403)
            if json.loads(body).get("enabled"):
                open(LAN_FLAG, "w").write("1")
            elif os.path.exists(LAN_FLAG):
                os.unlink(LAN_FLAG)
            return self.send_json({"enabled": os.path.exists(LAN_FLAG), "restart": True})
        if u.path == "/auth/apple/callback" and self.local():  # Apple posts the result back as a form (via your https redirect)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(body.decode()).items()}
            err = oauth_callback("apple", q)
            if err and q.get("state") in PENDING:
                PENDING[q["state"]]["error"] = err
            return self.send_html(DONE_HTML % (("Sign-in failed", err) if err else ("Signed in ✓", "You can close this tab and return to NexAi.")))
        if u.path.startswith("/auth/") and self.local():
            if not self.same_origin():
                return self.send_error(403)
            try:
                if u.path == "/auth/config":
                    d = json.loads(body)
                    if d.get("provider") in ("github", "google", "apple"):
                        auth_save(d["provider"], d.get("values", {}))
                    return self.send_json(providers())
                parts = u.path.split("/")  # ['', 'auth', provider, action]
                if len(parts) == 4 and parts[2] in ("github", "google", "apple") and parts[3] == "start":
                    return self.send_json(oauth_start(parts[2]))
                if u.path == "/auth/github/poll":
                    return self.send_json(github_poll(json.loads(body).get("device_code", "")))
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)
            return self.send_error(404)
        try:
            if u.path == "/stt":
                return self.send_json({"text": transcribe(body)})
            if u.path == "/tts":
                vid = urllib.parse.parse_qs(u.query).get("voice", ["gb-m"])[0]
                text = json.loads(body)["text"][:3000]
                data = synth(text, vid if vid in VOICES else "gb-m")
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
        except Exception as e:
            return self.send_json({"error": str(e)}, 500)
        if u.path.startswith("/api/"):
            return self.proxy(body)
        self.send_error(404)

    def proxy(self, body=None):
        req = urllib.request.Request(OLLAMA + self.path, data=body, method=self.command,
                                     headers={"Content-Type": "application/json"})
        try:
            r = urllib.request.urlopen(req, timeout=600)
        except Exception as e:
            return self.send_error(502, str(e))
        self.send_response(200)
        self.send_header("Content-Type", r.headers.get("Content-Type", "application/json"))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        while True:
            chunk = r.readline()
            if not chunk:
                break
            self.wfile.write(chunk)
            self.wfile.flush()

    def log_message(self, *a):
        pass


def ollama_up():
    try:
        urllib.request.urlopen(OLLAMA + "/api/tags", timeout=2).read()
        return True
    except Exception:
        return False


def start_ollama():
    if ollama_up():
        return
    cands = [shutil.which("ollama"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe"),
             "/Applications/Ollama.app/Contents/Resources/ollama", "/usr/local/bin/ollama", "/opt/homebrew/bin/ollama", "/usr/bin/ollama"]
    for exe in cands:
        if exe and os.path.exists(exe):
            try:
                kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {"start_new_session": True}
                subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
                break
            except Exception:
                continue
    for _ in range(20):
        if ollama_up():
            return
        time.sleep(0.5)


def window(url):
    """Tiny control window so the windowed EXE can be reopened and quit."""
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception:  # no Tk / no display: run headless, stop with Ctrl+C
        print("NexAi is running at " + url + "  (Ctrl+C to quit)")
        threading.Event().wait()
        return
    root.title("NexAi")
    try:
        root.iconphoto(True, tk.PhotoImage(file=os.path.join(ROOT, "logo.png")))
    except Exception:
        pass
    root.geometry("340x210")
    root.configure(bg="#080b11")
    root.resizable(False, False)
    tk.Label(root, text="✦ NEXAI", bg="#080b11", fg="#2ee6c8", font=("Consolas", 16, "bold")).pack(pady=(16, 2))
    tk.Label(root, text="Running on your PC  ·  " + url, bg="#080b11", fg="#8a96a6", font=("Segoe UI", 9)).pack()
    row = tk.Frame(root, bg="#080b11")
    row.pack(pady=16)
    tk.Button(row, text="Open NexAi", command=lambda: webbrowser.open(url), bg="#2ee6c8", fg="#07090f", bd=0,
              font=("Segoe UI", 10, "bold"), padx=14, pady=6, cursor="hand2").pack(side="left", padx=6)
    var = tk.BooleanVar(value=os.path.exists(LAN_FLAG))

    def toggle():
        (open(LAN_FLAG, "w").write("1") if var.get() else (os.path.exists(LAN_FLAG) and os.unlink(LAN_FLAG)))
        note.config(text="Restart NexAi to apply phone access change")

    tk.Checkbutton(root, text="Phone access (Wi-Fi)", variable=var, command=toggle, bg="#080b11", fg="#eaf0f3",
                   selectcolor="#1b2230", activebackground="#080b11", activeforeground="#eaf0f3").pack()
    note = tk.Label(root, text="", bg="#080b11", fg="#8a96a6", font=("Segoe UI", 8))
    note.pack()
    tk.Button(row, text="Quit", command=lambda: os._exit(0), bg="#1b2230", fg="#eaf0f3", bd=0,
              font=("Segoe UI", 10), padx=14, pady=6, cursor="hand2").pack(side="left", padx=6)
    root.protocol("WM_DELETE_WINDOW", lambda: os._exit(0))
    root.mainloop()


if __name__ == "__main__":
    srv = http.server.ThreadingHTTPServer(("0.0.0.0" if LAN else "127.0.0.1", PORT), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if LAN:
        try:
            crt, kp = make_cert()
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(crt, kp)
            tls = http.server.ThreadingHTTPServer(("0.0.0.0", TLS_PORT), H)
            tls.socket = ctx.wrap_socket(tls.socket, server_side=True)
            threading.Thread(target=tls.serve_forever, daemon=True).start()
        except Exception as e:
            print("Phone HTTPS server not started:", e)
    threading.Thread(target=start_ollama, daemon=True).start()
    def warm_up():  # load speech models in the background; on small computers (Raspberry Pi) load only what is used
        try:
            ram = next((int(l.split()[1]) / 1048576 for l in open("/proc/meminfo") if l.startswith("MemTotal")), 99)
        except Exception:
            ram = 99
        whisper()
        for v in (VOICES if ram >= 3 else ["gb-m"]):
            piper(v)
    threading.Thread(target=warm_up, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}/"
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    print(f"NexAi running at {url}" + ("  (LAN: only /functions/nexusAsk is reachable from other devices)" if LAN else ""))
    if FROZEN and not os.environ.get("NEXUS_HEADLESS"):
        window(url)
    else:
        threading.Event().wait()
