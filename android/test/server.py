"""Stand-in for a Nexus computer, used by the Android test: HTTPS with a self-signed certificate.
Serves a page that checks the secure context and microphone, and logs what the app's WebView reports."""
import http.server, ssl, sys

PAGE = b"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<body style="background:#080b11;color:#2ee6c8;font:26px sans-serif;padding:24px">
<h1 id=t>NEXUS-TEST-OK</h1><p id=m style="color:#eaf0f3">checking microphone...</p>
<script>
const r=m=>{document.getElementById('m').textContent=m;fetch('/report',{method:'POST',body:m})};
r('secure:'+isSecureContext);
navigator.mediaDevices.getUserMedia({audio:true})
 .then(s=>{r('MIC:granted');s.getTracks().forEach(t=>t.stop())})
 .catch(e=>r('MIC:'+e.name));
</script>"""


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        print("GET", self.path, "UA:", self.headers.get("User-Agent", "")[:60], flush=True)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        print("REPORT", self.rfile.read(n).decode(), flush=True)
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("0.0.0.0", 8766), H)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(sys.argv[1], sys.argv[2])
srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
print("test server on 8766", flush=True)
srv.serve_forever()
