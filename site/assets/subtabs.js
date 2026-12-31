// The sections of the Shmita page. The address keeps the open one (shmita.html#signs), so a link can point straight to it.
const tabs = [...document.querySelectorAll(".subtabs [role=tab]")], name = (t) => t.id.slice(4);

function open(want, focus) {
  const on = tabs.find(t => name(t) === want) || tabs[0];
  for (const t of tabs) {
    t.setAttribute("aria-selected", String(t === on));
    t.tabIndex = t === on ? 0 : -1;
    document.getElementById(`part-${name(t)}`).classList.toggle("on", t === on);
  }
  if (focus) on.focus();
}

const go = (t, focus) => { history.replaceState(null, "", `#${name(t)}`); open(name(t), focus); };
tabs.forEach((t, i) => {
  t.addEventListener("click", () => go(t));
  t.addEventListener("keydown", (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (step) go(tabs[(i + step + tabs.length) % tabs.length], true);
  });
});
window.addEventListener("hashchange", () => open(location.hash.slice(1)));
open(location.hash.slice(1));
