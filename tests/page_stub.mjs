// A tiny stand-in for the browser, so tests can run a page's real code without one.
import { mkdtemp, cp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

export const site = new URL("../site/", import.meta.url);
const RealDate = Date;

// Runs site/assets/<script> as if it were `now`, answering its downloads with fetchStub. Returns what it wrote, by element id.
export async function run(script, now, fetchStub, hostname = "localhost") {
  const nodes = {};
  const make = () => ({ innerHTML: "", textContent: "", hidden: false, value: "", options: [], clientWidth: 390, offsetWidth: 90, style: {}, dataset: {}, classList: { add() {}, remove() {}, toggle() {} },
    addEventListener(k, f) { this[`on${k}`] = f; }, setAttribute() {}, append() {}, appendChild() {}, click() {}, remove() {}, querySelector: make, querySelectorAll: () => [], getBoundingClientRect: () => ({ left: 0, width: 390 }) });
  globalThis.document = { hidden: false, documentElement: make(), body: make(), getElementById: (id) => (nodes[id] ??= Object.assign(make(), { value: { since: "1959", who: "all" }[id] || "" })), querySelector: make, querySelectorAll: () => [], createElement: make, addEventListener() {} };
  globalThis.window = globalThis;
  globalThis.location = { hostname, search: "", hash: "", href: `http://${hostname}/`, pathname: "/page.html" };
  globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
  globalThis.localStorage = globalThis.sessionStorage = { getItem: () => null, setItem() {} };
  globalThis.setInterval = () => 0;
  globalThis.fetch = fetchStub;
  globalThis.Date = class extends RealDate { constructor(...a) { a.length ? super(...a) : super(now); } static now() { return new RealDate(now).getTime(); } };
  const dir = await mkdtemp(join(tmpdir(), "page-"));              // a fresh copy, so the page code runs again
  await cp(new URL("assets/", site), dir, { recursive: true });
  await writeFile(join(dir, "package.json"), '{"type":"module"}');
  await import(pathToFileURL(join(dir, script)));
  await new Promise(r => setTimeout(r, 60));
  const html = (id) => nodes[id]?.innerHTML || nodes[id]?.textContent || "";
  return { nodes, html, all: () => Object.fromEntries(Object.keys(nodes).map(k => [k, html(k)])), done() { globalThis.Date = RealDate; } };
}
