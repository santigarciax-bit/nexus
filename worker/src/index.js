// Nexus Cloud: a small service that lets the Nexus apps use Google Gemini with no setup.
// It holds the Gemini key (a secret on Cloudflare, never in the apps), gives each device a signed token,
// limits how much each device and the whole service can use per day, and passes messages straight through.
// It does not store anything you send.

const enc = new TextEncoder();
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "content-type, authorization",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Max-Age": "86400",
};
const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...CORS } });
const num = (v, d) => (Number.isFinite(+v) && +v > 0 ? +v : d);
const GEMINI = (env) => (env.GEMINI_BASE || "https://generativelanguage.googleapis.com").replace(/\/$/, "");

const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const fromB64u = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (s.length % 4)) % 4)), (c) => c.charCodeAt(0));
function bytesToB64(bytes) { let s = ""; for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000)); return btoa(s); }

// ---------- per-device tokens (signed with a secret the service creates for itself) ----------
let signKey = null;
async function signingKey(env) {
  if (signKey) return signKey;
  const hex = await (await env.METER.get(env.METER.idFromName("config")).fetch("https://meter/secret")).text();
  signKey = await crypto.subtle.importKey("raw", enc.encode(hex), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
  return signKey;
}
async function newToken(env) {
  const id = b64u(crypto.getRandomValues(new Uint8Array(16)));
  return id + "." + b64u(await crypto.subtle.sign("HMAC", await signingKey(env), enc.encode(id)));
}
async function deviceId(env, req) {
  const h = req.headers.get("Authorization") || "";
  const [id, sig] = (h.startsWith("Bearer ") ? h.slice(7) : "").split(".");
  if (!id || !sig || id.length > 40 || sig.length > 60) return null;
  try { return (await crypto.subtle.verify("HMAC", await signingKey(env), fromB64u(sig), enc.encode(id))) ? id : null; } catch { return null; }
}

// ---------- usage limits (Durable Object counters) ----------
const today = () => new Date().toISOString().slice(0, 10);
const hour = () => new Date().toISOString().slice(0, 13);
async function meter(env, name, period, limit, peek = false) {
  const r = await env.METER.get(env.METER.idFromName(name)).fetch("https://meter/" + (peek ? "peek" : "hit"), { method: "POST", body: JSON.stringify({ period, limit }) });
  return r.json();
}
const LIMIT_MSG = "You've used today's free Nexus Cloud messages. Add your own free Gemini key in Settings → AI models for more, or come back tomorrow.";

// ---------- model choice: the newest Gemini Flash the key can use ----------
let modelCache = { name: "", t: 0 };
async function pickModel(env) {
  if (modelCache.name && Date.now() - modelCache.t < 3600e3) return modelCache.name;
  let name = env.PREFERRED_MODEL || "";
  try {
    const r = await fetch(GEMINI(env) + "/v1beta/models?pageSize=200", { headers: { "x-goog-api-key": env.GEMINI_API_KEY } });
    if (r.ok) {
      const bad = /embedding|tts|image|live|audio|robotics|computer-use|learnlm|aqa|imagen|veo|exp/i;
      const rank = (n) => (/flash/.test(n) ? (/lite/.test(n) ? 1 : 0) : 2);
      const ids = ((await r.json()).models || [])
        .filter((m) => (m.supportedGenerationMethods || []).includes("generateContent") && /^models\/gemini/.test(m.name) && !bad.test(m.name))
        .map((m) => m.name.replace("models/", "")).sort((a, b) => rank(a) - rank(b) || b.localeCompare(a));
      if (!(name && ids.includes(name))) name = ids[0] || name;
    }
  } catch { /* use the fallback below */ }
  name = name || "gemini-2.5-flash";
  modelCache = { name, t: Date.now() };
  return name;
}

// ---------- request cleaning: only well-formed chat content gets through ----------
const IMG = /^image\/(png|jpeg|webp|gif)$/;
function cleanContents(c) {
  if (!Array.isArray(c) || c.length < 1 || c.length > 60) return null;
  const out = [];
  for (const m of c) {
    if (!m || (m.role !== "user" && m.role !== "model") || !Array.isArray(m.parts) || m.parts.length < 1 || m.parts.length > 9) return null;
    const parts = [];
    for (const p of m.parts) {
      if (typeof p.text === "string") parts.push({ text: p.text.slice(0, 30000) });
      else if (p.inline_data && IMG.test(p.inline_data.mime_type || "") && typeof p.inline_data.data === "string" && p.inline_data.data.length < 5e6) parts.push({ inline_data: { mime_type: p.inline_data.mime_type, data: p.inline_data.data } });
      else return null;
    }
    out.push({ role: m.role, parts });
  }
  return out[out.length - 1].role === "user" ? out : null;
}

async function gate(env, req) {
  const id = await deviceId(env, req);
  if (!id) return { err: json({ error: "auth", message: "Please reopen Nexus and try again." }, 401) };
  const dev = await meter(env, "dev:" + id, today(), num(env.DAILY_PER_DEVICE, 40));
  if (!dev.ok) return { err: json({ error: "limit", message: LIMIT_MSG }, 429) };
  const all = await meter(env, "global", today(), num(env.DAILY_GLOBAL, 1500));
  if (!all.ok) return { err: json({ error: "busy", message: "Nexus Cloud is very busy today. Try again tomorrow, or add your own free Gemini key in Settings → AI models." }, 429) };
  return { id };
}

function upstreamError(status) {
  if (status === 429) return json({ error: "upstream_limit", message: "Nexus Cloud's free quota is used up for now. Try again in a little while, or add your own free Gemini key in Settings → AI models." }, 429);
  return json({ error: "upstream", message: "Nexus Cloud isn't available right now. Please try again in a moment." }, 502);
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
    try {
      if (url.pathname === "/" || url.pathname === "/v1/health") return json({ ok: true, service: "nexus-cloud" });

      if (url.pathname === "/v1/register" && req.method === "POST") {
        const ip = req.headers.get("CF-Connecting-IP") || "unknown";
        const r = await meter(env, "ip:" + ip, hour(), num(env.REGISTER_PER_IP_HOUR, 20));
        if (!r.ok) return json({ error: "limit", message: "Too many new devices from this network. Try again later." }, 429);
        return json({ token: await newToken(env) });
      }

      if (url.pathname === "/v1/status") {
        const id = await deviceId(env, req);
        if (!id) return json({ error: "auth" }, 401);
        const limit = num(env.DAILY_PER_DEVICE, 40);
        return json({ used: (await meter(env, "dev:" + id, today(), limit, true)).used, limit });
      }

      if (url.pathname === "/v1/chat" && req.method === "POST") {
        if ((+req.headers.get("content-length") || 0) > num(env.MAX_BODY_BYTES, 6e6)) return json({ error: "too_large", message: "That message is too large." }, 413);
        let body; try { body = await req.json(); } catch { return json({ error: "bad_request" }, 400); }
        const contents = cleanContents(body.contents);
        if (!contents) return json({ error: "bad_request", message: "That request wasn't understood." }, 400);
        const g = await gate(env, req); if (g.err) return g.err;
        const system = typeof body.system === "string" ? body.system.slice(0, 2000) : "";
        const model = await pickModel(env);
        const call = (web) => fetch(`${GEMINI(env)}/v1beta/models/${model}:streamGenerateContent?alt=sse`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY },
          body: JSON.stringify({ ...(system ? { systemInstruction: { parts: [{ text: system }] } } : {}), contents, ...(web ? { tools: [{ google_search: {} }] } : {}), generationConfig: { maxOutputTokens: 2048 } }),
        });
        // Assistants that look things up on the web ask for Google Search; fall back to a plain answer if it isn't available.
        let up = await call(body.web === true);
        if (!up.ok && body.web === true && [400, 403, 404].includes(up.status)) up = await call(false);
        if (!up.ok) return upstreamError(up.status);
        return new Response(up.body, { status: 200, headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-store", ...CORS } });
      }

      if (url.pathname === "/v1/stt" && req.method === "POST") {
        if ((+req.headers.get("content-length") || 0) > 3e6) return json({ error: "too_large", message: "That recording is too long." }, 413);
        const audio = new Uint8Array(await req.arrayBuffer());
        if (audio.length < 100 || audio.length > 3e6) return json({ error: "bad_request" }, 400);
        const g = await gate(env, req); if (g.err) return g.err;
        const model = await pickModel(env);
        const up = await fetch(`${GEMINI(env)}/v1beta/models/${model}:generateContent`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY },
          body: JSON.stringify({ contents: [{ role: "user", parts: [{ inline_data: { mime_type: "audio/wav", data: bytesToB64(audio) } }, { text: "Transcribe this audio exactly. Reply with only the words that were spoken, or nothing if there is no speech." }] }] }),
        });
        if (!up.ok) return upstreamError(up.status);
        const j = await up.json();
        return json({ text: ((j.candidates?.[0]?.content?.parts || []).map((p) => p.text || "").join("")).trim() });
      }

      return json({ error: "not_found" }, 404);
    } catch (e) {
      return json({ error: "server_error", message: "Nexus Cloud hit a problem. Please try again." }, 500);
    }
  },
};

// One small database per counter (a device, a network address, or the whole service) and one for the signing secret.
export class Meter {
  constructor(ctx) {
    this.sql = ctx.storage.sql;
    this.sql.exec("CREATE TABLE IF NOT EXISTS c (k TEXT PRIMARY KEY, n INTEGER NOT NULL)");
    this.sql.exec("CREATE TABLE IF NOT EXISTS s (k TEXT PRIMARY KEY, v TEXT NOT NULL)");
  }
  async fetch(req) {
    const path = new URL(req.url).pathname;
    if (path === "/secret") {
      const row = [...this.sql.exec("SELECT v FROM s WHERE k='secret'")][0];
      if (row) return new Response(row.v);
      const v = [...crypto.getRandomValues(new Uint8Array(32))].map((b) => b.toString(16).padStart(2, "0")).join("");
      this.sql.exec("INSERT INTO s(k,v) VALUES('secret',?)", v);
      return new Response(v);
    }
    const { period, limit } = await req.json();
    const row = [...this.sql.exec("SELECT n FROM c WHERE k=?", period)][0];
    const n = row ? row.n : 0;
    const res = (o) => new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } });
    if (path === "/peek") return res({ used: n });
    if (n >= limit) return res({ ok: false, used: n });
    this.sql.exec("DELETE FROM c WHERE k<?", period);
    this.sql.exec("INSERT INTO c(k,n) VALUES(?,1) ON CONFLICT(k) DO UPDATE SET n=n+1", period);
    return res({ ok: true, used: n + 1 });
  }
}
