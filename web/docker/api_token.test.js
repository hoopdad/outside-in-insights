import { afterEach, beforeEach, expect, it, vi } from "vitest";
import apiToken from "./api_token.js";

const NOW = 1_800_000_000;
let cache;
let fetchMock;

async function call() {
  const request = { headersOut: {}, status: 0, error: vi.fn(), return: (status) => { request.status = status; } };
  await apiToken.authorize(request);
  return request;
}

function identityReply(token, lifetimeSeconds) {
  return { ok: true, status: 200, json: async () => ({ access_token: token, expires_on: String(NOW + lifetimeSeconds) }) };
}

function cacheToken(value, lifetimeSeconds) {
  cache.set("current", JSON.stringify({ value, expiresOn: NOW + lifetimeSeconds }));
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(NOW * 1000);
  cache = new Map();
  fetchMock = vi.fn();
  vi.stubGlobal("ngx", { fetch: fetchMock, shared: { api_token: cache } });
  vi.stubEnv("IDENTITY_ENDPOINT", "http://localhost:12356/msi/token");
  vi.stubEnv("IDENTITY_HEADER", "identity-header");
  vi.stubEnv("API_AUTH_RESOURCE", "api://api-app");
  vi.stubEnv("API_AUTH_CLIENT_ID", "web-client");
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it("requests a token for the API as the web identity, then reuses it", async () => {
  fetchMock.mockResolvedValue(identityReply("first", 3600));

  expect((await call()).headersOut["X-Api-Authorization"]).toBe("Bearer first");
  expect((await call()).headersOut["X-Api-Authorization"]).toBe("Bearer first");

  expect(fetchMock).toHaveBeenCalledTimes(1);
  const [url, options] = fetchMock.mock.calls[0];
  expect(url).toBe("http://127.0.0.1:12356/msi/token?api-version=2019-08-01&resource=api%3A%2F%2Fapi-app&client_id=web-client");
  expect(options.headers["X-IDENTITY-HEADER"]).toBe("identity-header");
});

it("renews a token that is close to expiry", async () => {
  cacheToken("old", 299);
  fetchMock.mockResolvedValue(identityReply("new", 3600));
  expect((await call()).headersOut["X-Api-Authorization"]).toBe("Bearer new");
});

it("keeps using a still-valid token when renewal fails", async () => {
  cacheToken("old", 120);
  fetchMock.mockResolvedValue({ ok: false, status: 500 });
  const request = await call();
  expect(request.status).toBe(204);
  expect(request.headersOut["X-Api-Authorization"]).toBe("Bearer old");
});

it.each([["no token", null], ["an expired token", 10]])("fails closed with %s when the identity endpoint is down", async (_name, lifetime) => {
  if (lifetime) cacheToken("old", lifetime);
  fetchMock.mockRejectedValue(new Error("connect failed"));
  const request = await call();
  expect(request.status).toBe(503);
  expect(request.headersOut["X-Api-Authorization"]).toBeUndefined();
});

it("sends no token when API auth is not configured", async () => {
  vi.stubEnv("API_AUTH_RESOURCE", "");
  const request = await call();
  expect(request.status).toBe(204);
  expect(request.headersOut["X-Api-Authorization"]).toBeUndefined();
  expect(fetchMock).not.toHaveBeenCalled();
});
