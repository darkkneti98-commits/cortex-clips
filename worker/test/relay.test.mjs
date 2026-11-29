// node --test test/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import worker, { validate, publicConfig } from "../src/index.js";

const ENV = {
  TIKTOK_CLIENT_KEY: "tk", TIKTOK_CLIENT_SECRET: "ts",
  GOOGLE_CLIENT_ID: "gid", GOOGLE_CLIENT_SECRET: "gs",
  META_APP_ID: "mid", META_APP_SECRET: "ms",
};
const CB = (p) => `http://localhost:8765/api/integrations/oauth/callback/${p}`;
const post = (path, body) => new Request("https://relay.test" + path, { method: "POST", body: JSON.stringify(body) });

function mockFetch(responder) {
  const calls = [];
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), init });
    return responder(String(url), init);
  };
  return calls;
}
const ok = (obj) => new Response(JSON.stringify(obj), { status: 200, headers: { "content-type": "application/json" } });

test("health e config não expõem segredos", async () => {
  const h = await (await worker.fetch(new Request("https://relay.test/v1/health"), ENV)).json();
  assert.deepEqual(h.apps, { tiktok: true, youtube: true, meta: true });
  const c = await (await worker.fetch(new Request("https://relay.test/v1/config"), ENV)).json();
  assert.equal(JSON.stringify(c).includes("ts"), false);
  assert.deepEqual(c.tiktok, { client_key: "tk" });
  assert.deepEqual(publicConfig({}), {});
});

test("validação", () => {
  assert.equal(validate("tiktok", { grant_type: "authorization_code", code: "c", redirect_uri: CB("tiktok") }), null);
  assert.equal(validate("youtube", { grant_type: "refresh_token", refresh_token: "r" }), null);
  assert.match(validate("tiktok", { grant_type: "authorization_code", code: "c", redirect_uri: "https://evil.com/cb" }), /redirect_uri/);
  assert.match(validate("tiktok", { grant_type: "client_credentials" }), /grant_type/);
  assert.match(validate("meta", { grant_type: "refresh_token", refresh_token: "r" }), /Meta/);
  assert.match(validate("youtube", { grant_type: "refresh_token", refresh_token: 5 }), /campo/);
});

test("tiktok: injeta client_key/secret e repassa a resposta", async () => {
  const calls = mockFetch(() => ok({ access_token: "A", refresh_token: "R", expires_in: 86400 }));
  const r = await worker.fetch(post("/v1/tiktok/token", { grant_type: "authorization_code", code: "c", redirect_uri: CB("tiktok"), code_verifier: "v", extra: "x" }), ENV);
  assert.equal(r.status, 200);
  assert.equal((await r.json()).access_token, "A");
  const sent = new URLSearchParams(calls[0].init.body);
  assert.equal(calls[0].url, "https://open.tiktokapis.com/v2/oauth/token/");
  assert.equal(sent.get("client_secret"), "ts");
  assert.equal(sent.get("code_verifier"), "v");
  assert.equal(sent.get("extra"), null);
});

test("youtube refresh", async () => {
  const calls = mockFetch(() => ok({ access_token: "G", expires_in: 3599 }));
  const r = await worker.fetch(post("/v1/youtube/token", { grant_type: "refresh_token", refresh_token: "r" }), ENV);
  assert.equal(r.status, 200);
  assert.equal(new URLSearchParams(calls[0].init.body).get("client_secret"), "gs");
});

test("meta: code -> token longo em duas chamadas", async () => {
  const calls = mockFetch((url) => ok(url.includes("fb_exchange_token") ? { access_token: "LONG", expires_in: 5184000 } : { access_token: "SHORT" }));
  const r = await worker.fetch(post("/v1/meta/token", { grant_type: "authorization_code", code: "c", redirect_uri: CB("facebook") }), ENV);
  assert.equal((await r.json()).access_token, "LONG");
  assert.equal(calls.length, 2);
  assert.ok(calls[1].url.includes("fb_exchange_token=SHORT"));
  assert.ok(calls[1].url.includes("client_secret=ms"));
});

test("erros da rede voltam com o mesmo status", async () => {
  mockFetch(() => new Response('{"error":"invalid_grant"}', { status: 400 }));
  const r = await worker.fetch(post("/v1/youtube/token", { grant_type: "refresh_token", refresh_token: "r" }), ENV);
  assert.equal(r.status, 400);
});

test("app não configurado, rota errada, método errado", async () => {
  assert.equal((await worker.fetch(post("/v1/tiktok/token", {}), {})).status, 503);
  assert.equal((await worker.fetch(post("/v1/x/token", {}), ENV)).status, 404);
  assert.equal((await worker.fetch(new Request("https://relay.test/v1/tiktok/token"), ENV)).status, 405);
  assert.equal((await worker.fetch(new Request("https://relay.test/v1/tiktok/token", { method: "POST", body: "{" }), ENV)).status, 400);
});
