// Reads the bot's records from Supabase. The key in supabase.json is Supabase's "publishable" key: it is
// meant to be public and the database only lets it read (supabase/migrations).
import { readRepoFile, LOCAL_DATA } from "./core.js";

const PAGE = 1000; // Supabase returns at most this many rows at a time
let cfg = null;

async function get(path) {
  cfg ||= fetch("assets/supabase.json").then(r => r.json());
  const c = await cfg;
  const r = await fetch(`${c.url}/rest/v1/${path}`, { headers: { apikey: c.publishable_key }, cache: "no-store", signal: AbortSignal.timeout(8000) });
  if (!r.ok) throw new Error(`Supabase ${r.status}`);
  return r.json();
}

export async function rows(table, query, order) {
  const out = [];
  for (;;) {
    const got = await get(`${table}?${query ? `${query}&` : ""}order=${order}&limit=${PAGE}&offset=${out.length}`);
    out.push(...got);
    if (got.length < PAGE) return out;
  }
}

export async function doc(name) {
  return (await get(`documents?name=eq.${encodeURIComponent(name)}&select=data`))[0]?.data ?? null;
}

export const localFile = async (f) => { const r = await fetch(f); return r.ok ? r.text() : null; };
export const liveSignals = (f) => (LOCAL_DATA ? localFile(`${LOCAL_DATA}signals/${f}`) : readRepoFile(`signals/${f}`, "paper-data")).catch(() => null);

// The signals: Supabase first, the paper-data branch if that is missing or older, the copy saved with the site as a last resort.
export async function loadSignals() {
  const [cloud, branch] = await Promise.all([LOCAL_DATA ? null : doc("signals").catch(() => null), liveSignals("latest.json").then(t => t && JSON.parse(t))]);
  const db = !!cloud && (!branch || cloud.updated_at >= branch.updated_at), snapshot = !cloud && !branch;
  return { v: db ? cloud : branch || JSON.parse(await localFile("data/signals/latest.json")), db, snapshot };
}
