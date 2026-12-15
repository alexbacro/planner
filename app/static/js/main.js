// Router + boot. Each page module exports default async (el, params) => void.
import { $, $$, api, closeDrawer, esc, route } from "./core.js";
import { initAsk, loadProposals, setRefresher } from "./ask.js";
import today from "./pages/today.js";
import week from "./pages/week.js";
import sleep from "./pages/sleep.js";
import fitness from "./pages/fitness.js";
import food from "./pages/food.js";
import activities from "./pages/activities.js";
import settings from "./pages/settings.js";

const pages = { today, week, sleep, fitness, food, activities, settings };
const alias = { likes: "activities" };
let current = { tab: "today" };

async function show() {
  let { tab, params } = route();
  tab = alias[tab] || tab;
  if (!pages[tab]) tab = "today";
  const changed = tab !== current.tab;
  current = { tab, params };
  $$("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  $$(".tab").forEach((s) => s.classList.toggle("on", s.id === "tab-" + tab));
  if (changed) closeDrawer();
  const el = $("#tab-" + tab);
  try {
    await pages[tab](el, params);
  } catch (e) {
    console.error(e);
    el.innerHTML = `<div class="empty warn">Couldn't load this page: ${esc(e.message)}</div>`;
  }
  if (changed) window.scrollTo({ top: 0 });
  sampleBanner();
}

// One quiet line on every page while made-up history is mixed in; the items themselves carry a striped SAMPLE tag.
async function sampleBanner() {
  const b = $("#sample-banner");
  try {
    const s = await api("/api/sample");
    b.hidden = !s.loaded;
    b.innerHTML = s.loaded ? `<span class="sample">sample</span> = made-up history so the charts have something to show · <a href="#settings">clear in Settings</a>` : "";
  } catch { b.hidden = true; }
}

$$("#tabs button[data-tab]").forEach((b) => (b.onclick = () => (location.hash = b.dataset.tab)));
$("#quit").onclick = async () => {
  if (!confirm("Quit Planner? This stops the server. Open the Planner app to start it again.")) return;
  try { await api("/api/quit", { method: "POST", body: {} }); } catch { /* already stopping */ }
  document.body.innerHTML = `<div class="stopped"><h2>Planner stopped</h2><p class="muted">Open the Planner app to start it again. You can close this tab.</p></div>`;
  window.close();  // works only if the browser allows it; otherwise the message stays
};
addEventListener("hashchange", show);
$("#drawer-close").onclick = closeDrawer;
$("#scrim").onclick = closeDrawer;
$("#date-label").textContent = new Date().toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" });
setRefresher(() => pages[current.tab]($("#tab-" + current.tab), {}));
initAsk();
loadProposals();
current.tab = null;
show();
