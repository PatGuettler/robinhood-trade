// Reads the bot's records from Supabase. The key in supabase.json is Supabase's "publishable" key: it is
// meant to be public and the database only lets it read (supabase/migrations).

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
