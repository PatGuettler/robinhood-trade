// Receives one run of the bot from GitHub Actions and saves it with ingest() in a single transaction.
import { createRemoteJWKSet, jwtVerify } from "npm:jose@5";
import { verify } from "./verify.ts";

const MAX_BYTES = 5_000_000;
const keys = createRemoteJWKSet(new URL("https://token.actions.githubusercontent.com/.well-known/jwks"));
const reply = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

async function db(fn: string, payload: unknown) {
  // Supabase gives every function this key while it runs. It is never in the repo or in GitHub.
  const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
  const r = await fetch(`${Deno.env.get("SUPABASE_URL")}/rest/v1/rpc/${fn}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", apikey: key, Authorization: `Bearer ${key}` },
    body: JSON.stringify({ payload }),
  });
  if (!r.ok) throw new Error(`${fn}: ${r.status} ${await r.text()}`);
  return r.json();
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return reply(405, { error: "POST only" });
  try {
    await verify((req.headers.get("Authorization") ?? "").replace(/^Bearer /, ""), jwtVerify, keys);
  } catch {
    return reply(401, { error: "not allowed" });
  }
  if (Number(req.headers.get("Content-Length") ?? 0) > MAX_BYTES) return reply(413, { error: "too large" });
  const body = await req.text();
  if (body.length > MAX_BYTES) return reply(413, { error: "too large" });
  let payload;
  try {
    payload = JSON.parse(body);
  } catch {
    return reply(400, { error: "not JSON" });
  }
  try {
    const saved = await db("ingest", payload);
    return reply(200, { ...saved, watchlist: await db("save_watchlist", payload.watchlist ?? []) });
  } catch (e) {
    console.error(String(e));
    return reply(500, { error: "could not save; see the function's logs" });
  }
});
