// NexAi Cloud: the hosted service behind the NexAi apps.
//  - holds the Gemini key (a secret on Cloudflare, never in the apps)
//  - gives each device a signed token and a daily message limit
//  - one Cloudflare Agent per device: remembers facts and sets reminders (Agents SDK, tool calling)
//  - sends Gemini traffic through Cloudflare AI Gateway when AI_GATEWAY_URL is set (logs, caching, limits)
//  - falls back to Cloudflare Workers AI when Gemini is out of quota or down
// It does not store chat messages. It stores only what a device asks it to remember, and its reminders.
import { Agent, getAgentByName } from "agents";

const enc = new TextEncoder();
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "content-type, authorization",
  "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
  "Access-Control-Max-Age": "86400",
};
const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...CORS } });
const withCors = (res) => { const h = new Headers(res.headers); for (const [k, v] of Object.entries(CORS)) h.set(k, v); h.set("Cache-Control", "no-store"); return new Response(res.body, { status: res.status, headers: h }); };
const num = (v, d) => (Number.isFinite(+v) && +v > 0 ? +v : d);
// Gemini goes through Cloudflare AI Gateway when one is configured.
const GEMINI = (env) => env.AI_GATEWAY_URL ? env.AI_GATEWAY_URL.replace(/\/$/, "") + "/google-ai-studio" : (env.GEMINI_BASE || "https://generativelanguage.googleapis.com").replace(/\/$/, "");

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
const LIMIT_MSG = "You've used today's free NexAi Cloud messages. Add your own free Gemini key in Settings → AI models for more, or come back tomorrow.";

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
  if (!id) return { err: json({ error: "auth", message: "Please reopen NexAi and try again." }, 401) };
  const dev = await meter(env, "dev:" + id, today(), num(env.DAILY_PER_DEVICE, 40));
  if (!dev.ok) return { err: json({ error: "limit", message: LIMIT_MSG }, 429) };
  const all = await meter(env, "global", today(), num(env.DAILY_GLOBAL, 1500));
  if (!all.ok) return { err: json({ error: "busy", message: "NexAi Cloud is very busy today. Try again tomorrow, or add your own free Gemini key in Settings → AI models." }, 429) };
  return { id };
}

function upstreamError(status) {
  if (status === 429) return json({ error: "upstream_limit", message: "NexAi Cloud's free quota is used up for now. Try again in a little while, or add your own free Gemini key in Settings → AI models." }, 429);
  return json({ error: "upstream", message: "NexAi Cloud isn't available right now. Please try again in a moment." }, 502);
}

// ---------- Cloudflare Workers AI: the free fallback when Gemini can't answer ----------
const sseChunk = (text) => "data: " + JSON.stringify({ candidates: [{ content: { role: "model", parts: [{ text }] } }] }) + "\r\n\r\n";
const sseText = (text) => new Response(sseChunk(text), { status: 200, headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-store", ...CORS } });
async function fallbackStream(env, system, contents) {
  if (!env.AI) return null;
  const used = await meter(env, "fallback", today(), num(env.DAILY_FALLBACK, 300));
  if (!used.ok) return null;
  const messages = [
    ...(system ? [{ role: "system", content: system }] : []),
    ...contents.map((m) => ({ role: m.role === "model" ? "assistant" : "user", content: m.parts.map((p) => p.text || "").join(" ").trim() || "(picture)" })),
  ];
  try {
    const stream = await env.AI.run(env.FALLBACK_MODEL || "@cf/zai-org/glm-4.7-flash", { messages, stream: true, max_tokens: 1024 });
    let buf = "";
    const tf = new TransformStream({
      transform(chunk, ctrl) {
        buf += new TextDecoder().decode(chunk, { stream: true });
        const parts = buf.split(/\r?\n\r?\n/); buf = parts.pop();
        for (const p of parts) {
          const line = p.split(/\r?\n/).find((l) => l.startsWith("data:")); if (!line) continue;
          const d = line.slice(5).trim(); if (d === "[DONE]") continue;
          try {   // Workers AI models stream either {response} or OpenAI-style {choices:[{delta:{content}}]}
            const j = JSON.parse(d), t = j.response ?? j.choices?.[0]?.delta?.content ?? j.choices?.[0]?.text;
            if (t) ctrl.enqueue(enc.encode(sseChunk(t)));
          } catch { /* skip */ }
        }
      },
    });
    return new Response(stream.pipeThrough(tf), { status: 200, headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-store", "x-nexus-fallback": "workers-ai", ...CORS } });
  } catch { return null; }
}

const geminiCall = (env, model, method, body) => fetch(`${GEMINI(env)}/v1beta/models/${model}:${method}`, {
  method: "POST", headers: { "Content-Type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY }, body: JSON.stringify(body),
});

// ---------- the Worker ----------
export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
    try {
      if (url.pathname === "/" || url.pathname === "/v1/health") return json({ ok: true, service: "nexai-cloud", agents: true, fallback: !!env.AI, gateway: !!env.AI_GATEWAY_URL });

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

      // Memory and reminders live in this device's own Agent.
      if (url.pathname.startsWith("/v1/agent/")) {
        const id = await deviceId(env, req);
        if (!id) return json({ error: "auth" }, 401);
        const agent = await getAgentByName(env.NEXUS_AGENT, id);
        const init = { method: req.method };
        if (req.method === "POST") init.body = await req.text();
        return withCors(await agent.fetch(new Request("https://agent" + url.pathname.slice("/v1/agent".length) + url.search, init)));
      }

      if (url.pathname === "/v1/chat" && req.method === "POST") {
        if ((+req.headers.get("content-length") || 0) > num(env.MAX_BODY_BYTES, 6e6)) return json({ error: "too_large", message: "That message is too large." }, 413);
        let body; try { body = await req.json(); } catch { return json({ error: "bad_request" }, 400); }
        const contents = cleanContents(body.contents);
        if (!contents) return json({ error: "bad_request", message: "That request wasn't understood." }, 400);
        const g = await gate(env, req); if (g.err) return g.err;
        const system = typeof body.system === "string" ? body.system.slice(0, 2000) : "";
        // No Gemini key yet (or it was removed): answer with the free Workers AI model instead.
        if (!env.GEMINI_API_KEY) return (await fallbackStream(env, system, contents)) || upstreamError(503);
        const model = await pickModel(env);

        // The general assistant is a real agent: it can remember things and set reminders.
        if (body.agent === true) {
          const agent = await getAgentByName(env.NEXUS_AGENT, g.id);
          const res = await agent.fetch(new Request("https://agent/run", { method: "POST", body: JSON.stringify({ system, contents, model }) }));
          if (res.ok) return withCors(res);
          const fb = [429, 500, 502, 503, 504].includes(res.status) ? await fallbackStream(env, system, contents) : null;
          return fb || upstreamError(res.status);
        }

        const call = (web) => geminiCall(env, model, "streamGenerateContent?alt=sse", {
          ...(system ? { systemInstruction: { parts: [{ text: system }] } } : {}), contents, ...(web ? { tools: [{ google_search: {} }] } : {}), generationConfig: { maxOutputTokens: 2048 },
        });
        // Assistants that look things up on the web ask for Google Search; fall back to a plain answer if it isn't available.
        let up = await call(body.web === true);
        if (!up.ok && body.web === true && [400, 403, 404].includes(up.status)) up = await call(false);
        if (!up.ok) {
          const fb = [429, 500, 502, 503, 504].includes(up.status) ? await fallbackStream(env, system, contents) : null;
          return fb || upstreamError(up.status);
        }
        return new Response(up.body, { status: 200, headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-store", ...CORS } });
      }

      if (url.pathname === "/v1/stt" && req.method === "POST") {
        if ((+req.headers.get("content-length") || 0) > 3e6) return json({ error: "too_large", message: "That recording is too long." }, 413);
        const audio = new Uint8Array(await req.arrayBuffer());
        if (audio.length < 100 || audio.length > 3e6) return json({ error: "bad_request" }, 400);
        const g = await gate(env, req); if (g.err) return g.err;
        const model = await pickModel(env);
        const up = await geminiCall(env, model, "generateContent", { contents: [{ role: "user", parts: [{ inline_data: { mime_type: "audio/wav", data: bytesToB64(audio) } }, { text: "Transcribe this audio exactly. Reply with only the words that were spoken, or nothing if there is no speech." }] }] });
        if (!up.ok) return upstreamError(up.status);
        const j = await up.json();
        return json({ text: ((j.candidates?.[0]?.content?.parts || []).map((p) => p.text || "").join("")).trim() });
      }

      return json({ error: "not_found" }, 404);
    } catch (e) {
      return json({ error: "server_error", message: "NexAi Cloud hit a problem. Please try again." }, 500);
    }
  },
};

// ---------- the Agent: one per device ----------
const TOOLS = [{ functionDeclarations: [
  { name: "remember", description: "Save a short fact about the user to remember in future chats (a preference, a name, a plan). Use it when the user asks you to remember something or shares a lasting preference.", parameters: { type: "OBJECT", properties: { fact: { type: "STRING", description: "The fact, as one short sentence." } }, required: ["fact"] } },
  { name: "forget", description: "Forget a saved fact. Give the fact's id from the remembered list.", parameters: { type: "OBJECT", properties: { id: { type: "INTEGER", description: "The id of the fact to forget." } }, required: ["id"] } },
  { name: "set_reminder", description: "Set a reminder that will show up in the user's app at the right time.", parameters: { type: "OBJECT", properties: { text: { type: "STRING", description: "What to remind the user about." }, minutes_from_now: { type: "NUMBER", description: "How many minutes from now (1 to 43200)." } }, required: ["text", "minutes_from_now"] } },
  { name: "list_reminders", description: "List the user's upcoming reminders.", parameters: { type: "OBJECT", properties: {} } },
  { name: "cancel_reminder", description: "Cancel a reminder by id.", parameters: { type: "OBJECT", properties: { id: { type: "INTEGER", description: "The reminder id." } }, required: ["id"] } },
] }];

export class NexusAgent extends Agent {
  async onStart() {
    this.sql`CREATE TABLE IF NOT EXISTS memory (id INTEGER PRIMARY KEY AUTOINCREMENT, fact TEXT NOT NULL, t INTEGER NOT NULL)`;
    this.sql`CREATE TABLE IF NOT EXISTS reminders (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, due INTEGER NOT NULL, fired INTEGER NOT NULL DEFAULT 0, acked INTEGER NOT NULL DEFAULT 0)`;
  }

  async onRequest(request) {
    const u = new URL(request.url);
    const json2 = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json" } });
    if (u.pathname === "/run" && request.method === "POST") return this.run(await request.json());
    if (u.pathname === "/memory" && request.method === "GET") return json2({ memory: this.sql`SELECT id, fact FROM memory ORDER BY id DESC` });
    const m = u.pathname.match(/^\/memory\/(\d+)$/);
    if (m && request.method === "DELETE") { this.sql`DELETE FROM memory WHERE id = ${+m[1]}`; return json2({ ok: true }); }
    if (u.pathname === "/reminders" && request.method === "GET") {
      const now = Date.now();
      this.sql`UPDATE reminders SET fired = 1 WHERE fired = 0 AND due <= ${now}`;   // belt and braces next to the scheduled callback
      const rows = u.searchParams.get("due") ? this.sql`SELECT id, text, due FROM reminders WHERE fired = 1 AND acked = 0 ORDER BY due` : this.sql`SELECT id, text, due, fired, acked FROM reminders WHERE acked = 0 ORDER BY due`;
      return json2({ reminders: rows, now });
    }
    if (u.pathname === "/reminders/ack" && request.method === "POST") {
      const { ids } = await request.json();
      for (const id of (Array.isArray(ids) ? ids : []).slice(0, 50)) this.sql`UPDATE reminders SET acked = 1, fired = 1 WHERE id = ${+id}`;
      return json2({ ok: true });
    }
    return json2({ error: "not_found" }, 404);
  }

  // Runs when a scheduled reminder comes due.
  async onReminder(payload) { this.sql`UPDATE reminders SET fired = 1 WHERE id = ${payload.id}`; }

  async tool(name, a) {
    a = a || {};
    switch (name) {
      case "remember": {
        const fact = String(a.fact || "").trim().slice(0, 300);
        if (!fact) return { ok: false, error: "nothing to remember" };
        if (this.sql`SELECT COUNT(*) AS n FROM memory`[0].n >= 100) return { ok: false, error: "memory is full; ask the user what to forget" };
        this.sql`INSERT INTO memory (fact, t) VALUES (${fact}, ${Date.now()})`;
        return { ok: true };
      }
      case "forget": this.sql`DELETE FROM memory WHERE id = ${+a.id || 0}`; return { ok: true };
      case "set_reminder": {
        const text = String(a.text || "").trim().slice(0, 200), mins = Math.min(43200, Math.max(1, +a.minutes_from_now || 0));
        if (!text || !mins) return { ok: false, error: "needs text and minutes_from_now" };
        const due = Date.now() + mins * 60000;
        this.sql`INSERT INTO reminders (text, due) VALUES (${text}, ${due})`;
        const id = this.sql`SELECT last_insert_rowid() AS id`[0].id;
        await this.schedule(new Date(due), "onReminder", { id });
        return { ok: true, id, due_in_minutes: mins };
      }
      case "list_reminders": return { reminders: this.sql`SELECT id, text, due FROM reminders WHERE acked = 0 AND fired = 0 ORDER BY due` };
      case "cancel_reminder": this.sql`UPDATE reminders SET acked = 1, fired = 1 WHERE id = ${+a.id || 0}`; return { ok: true };
      default: return { ok: false, error: "unknown tool" };
    }
  }

  // The agent loop: let Gemini call tools until it has an answer.
  async run({ system, contents, model }) {
    const env = this.env;
    const facts = this.sql`SELECT id, fact FROM memory ORDER BY id DESC LIMIT 40`;
    const sys = (system || "") + (facts.length ? "\nWhat you remember about this user (use it naturally, don't recite it):\n" + facts.map((f) => `- [${f.id}] ${f.fact}`).join("\n") : "")
      + "\nYou have tools: remember (save lasting facts), forget, set_reminder, list_reminders, cancel_reminder. Use them when asked, then confirm briefly in your answer.";
    const convo = contents.slice();
    for (let i = 0; i < 4; i++) {
      const r = await geminiCall(env, model, "generateContent", { systemInstruction: { parts: [{ text: sys }] }, contents: convo, tools: TOOLS, generationConfig: { maxOutputTokens: 2048 } });
      if (!r.ok) return new Response(JSON.stringify({ error: "upstream" }), { status: r.status, headers: { "Content-Type": "application/json" } });
      const parts = (await r.json()).candidates?.[0]?.content?.parts || [];
      const calls = parts.filter((p) => p.functionCall);
      if (!calls.length) return sseText(parts.map((p) => p.text || "").join("") || "…");
      convo.push({ role: "model", parts });   // keep the model's own parts (including any thought signatures)
      const results = [];
      for (const c of calls) results.push({ functionResponse: { name: c.functionCall.name, response: await this.tool(c.functionCall.name, c.functionCall.args) } });
      convo.push({ role: "user", parts: results });
    }
    return sseText("I got stuck while using my tools. Could you try asking again?");
  }
}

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
