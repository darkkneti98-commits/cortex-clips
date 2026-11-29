// Cortex Clips relay: troca e renova tokens OAuth usando os segredos dos apps de desenvolvedor,
// que ficam só aqui (segredos do Cloudflare Worker) e nunca no instalador.
// Não guarda nada: cada pedido é repassado à rede e a resposta volta para o app no PC do usuário.
// Nunca registra (console.log) corpo de pedido ou resposta.

const VERSION = "1";
const PROVIDERS = ["tiktok", "youtube", "meta"];
const REDIRECT = /^http:\/\/(localhost|127\.0\.0\.1):\d{2,5}\/api\/integrations\/oauth\/callback\/(tiktok|youtube|facebook|instagram)$/;
const META_GRAPH = "https://graph.facebook.com/v21.0";
const MAX_BODY = 8192;

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

const fail = (status, error, message) => json({ error, message }, status);

export function configured(env) {
  return {
    tiktok: !!(env.TIKTOK_CLIENT_KEY && env.TIKTOK_CLIENT_SECRET),
    youtube: !!(env.GOOGLE_CLIENT_ID && env.GOOGLE_CLIENT_SECRET),
    meta: !!(env.META_APP_ID && env.META_APP_SECRET),
  };
}

export function publicConfig(env) {
  const ok = configured(env);
  const out = {};
  if (ok.tiktok) out.tiktok = { client_key: env.TIKTOK_CLIENT_KEY };
  if (ok.youtube) out.youtube = { client_id: env.GOOGLE_CLIENT_ID };
  if (ok.meta) {
    out.meta = { client_id: env.META_APP_ID };
    if (env.META_CONFIG_ID) out.meta.config_id = env.META_CONFIG_ID;
  }
  return out;
}

// Aceita só os campos esperados, com tamanho limitado; redirect_uri tem de ser o callback local do app.
export function validate(provider, body) {
  if (!body || typeof body !== "object" || Array.isArray(body)) return "corpo inválido";
  for (const [k, v] of Object.entries(body)) {
    if (typeof v !== "string" || v.length > 4096) return `campo inválido: ${k}`;
  }
  const grant = body.grant_type;
  if (grant !== "authorization_code" && grant !== "refresh_token") return "grant_type inválido";
  if (provider === "meta" && grant !== "authorization_code") return "a Meta só aceita authorization_code";
  if (grant === "authorization_code") {
    if (!body.code) return "faltou code";
    if (!REDIRECT.test(body.redirect_uri || "")) return "redirect_uri não permitido";
  } else if (!body.refresh_token) return "faltou refresh_token";
  return null;
}

const pick = (o, keys) => Object.fromEntries(keys.filter((k) => o[k]).map((k) => [k, o[k]]));

async function passthrough(res) {
  const text = await res.text();
  return new Response(text, {
    status: res.status,
    headers: { "content-type": res.headers.get("content-type") || "application/json", "cache-control": "no-store" },
  });
}

async function tiktok(env, body) {
  const form = new URLSearchParams({
    client_key: env.TIKTOK_CLIENT_KEY,
    client_secret: env.TIKTOK_CLIENT_SECRET,
    ...pick(body, ["grant_type", "code", "redirect_uri", "code_verifier", "refresh_token"]),
  });
  return passthrough(await fetch("https://open.tiktokapis.com/v2/oauth/token/", {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: form,
  }));
}

async function youtube(env, body) {
  const form = new URLSearchParams({
    client_id: env.GOOGLE_CLIENT_ID,
    client_secret: env.GOOGLE_CLIENT_SECRET,
    ...pick(body, ["grant_type", "code", "redirect_uri", "code_verifier", "refresh_token"]),
  });
  return passthrough(await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: form,
  }));
}

// Meta: troca o code pelo token curto e já devolve o token longo (60 dias), como o app espera.
async function meta(env, body) {
  const base = { client_id: env.META_APP_ID, client_secret: env.META_APP_SECRET };
  const r1 = await fetch(`${META_GRAPH}/oauth/access_token?` + new URLSearchParams({
    ...base, redirect_uri: body.redirect_uri, code: body.code,
  }));
  if (!r1.ok) return passthrough(r1);
  const short = (await r1.json()).access_token;
  const r2 = await fetch(`${META_GRAPH}/oauth/access_token?` + new URLSearchParams({
    ...base, grant_type: "fb_exchange_token", fb_exchange_token: short,
  }));
  return passthrough(r2);
}

const HANDLERS = { tiktok, youtube, meta };

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";

    if (request.method === "GET" && (path === "/" || path === "/v1/health")) {
      return json({ service: "cortex-clips-relay", version: VERSION, apps: configured(env) });
    }
    if (request.method === "GET" && path === "/v1/config") {
      return json(publicConfig(env));
    }

    const m = path.match(/^\/v1\/(tiktok|youtube|meta)\/token$/);
    if (!m) return fail(404, "not_found", "rota inexistente");
    if (request.method !== "POST") return fail(405, "method_not_allowed", "use POST");
    const provider = m[1];
    if (!configured(env)[provider]) return fail(503, "not_configured", `o app ${provider} ainda não foi configurado no servidor`);

    const raw = await request.text();
    if (raw.length > MAX_BODY) return fail(413, "too_large", "pedido grande demais");
    let body;
    try { body = JSON.parse(raw); } catch { return fail(400, "bad_json", "JSON inválido"); }
    const err = validate(provider, body);
    if (err) return fail(400, "invalid_request", err);

    try {
      return await HANDLERS[provider](env, body);
    } catch {
      return fail(502, "upstream_error", `não foi possível falar com ${provider}`);
    }
  },
};

export { PROVIDERS };
