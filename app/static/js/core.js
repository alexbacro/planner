// Shared helpers: DOM, API, formatting, navigation, drawer, tooltip.
export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined });
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = j.detail || j.error || msg; } catch { /* not json */ }
    throw new Error(msg);
  }
  return r.json();
}
export const post = (p, body = {}) => api(p, { method: "POST", body });
export const patch = (p, body = {}) => api(p, { method: "PATCH", body });
export const del = (p) => api(p, { method: "DELETE" });

// ---------------------------------------------------------------- formatting
export const t12 = (iso) => {
  if (!iso) return "";
  const d = new Date(iso.length <= 5 ? `2000-01-01T${iso}` : iso);
  let h = d.getHours(), m = d.getMinutes();
  const ap = h < 12 ? "am" : "pm";
  h = h % 12 || 12;
  return m ? `${h}:${String(m).padStart(2, "0")}${ap}` : `${h}${ap}`;
};
export const dayLbl = (iso) => new Date(iso.slice(0, 10) + "T12:00").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
export const shortDay = (iso) => new Date(iso.slice(0, 10) + "T12:00").toLocaleDateString([], { month: "short", day: "numeric" });
export const ago = (iso) => {
  if (!iso) return "never";
  const d = Math.round((new Date().setHours(12, 0, 0, 0) - new Date(iso.slice(0, 10) + "T12:00")) / 864e5);
  return d <= 0 ? "today" : d === 1 ? "yesterday" : d < 14 ? `${d}d ago` : d < 60 ? `${Math.round(d / 7)}w ago` : `${Math.round(d / 30)}mo ago`;
};
export const hrs = (h) => { if (h == null) return "—"; const m = Math.round(h * 60); return `${Math.floor(m / 60)}h${m % 60 ? " " + String(m % 60).padStart(2, "0") + "m" : ""}`; };
export const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : "");
export const todayIso = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };

// kind -> css class (colors live in style.css: --k-*)
export const KIND = { workout: "workout", activity: "activity", meal: "meal", task: "task", sleep: "sleep", event: "event" };
export const kindOf = (e) => (e.hard && e.kind === "event" ? "event" : KIND[e.kind] || "task");

// ---------------------------------------------------------------- navigation
const listeners = [];
export const onNav = (fn) => listeners.push(fn);
export function go(tab, params = {}) {
  const q = new URLSearchParams(params).toString();
  location.hash = tab + (q ? "?" + q : "");
}
export function route() {
  const [tab, q] = location.hash.slice(1).split("?");
  return { tab: tab || "today", params: Object.fromEntries(new URLSearchParams(q || "")) };
}

// ---------------------------------------------------------------- status line
let statusTimer;
export function status(html, { warn = false, sticky = false } = {}) {
  const el = $("#ask-status");
  el.innerHTML = html ? (warn ? `<span class="warn">${html}</span>` : html) : "";
  clearTimeout(statusTimer);
  if (html && !sticky) statusTimer = setTimeout(() => (el.innerHTML = ""), 6000);
}

// ---------------------------------------------------------------- drawer
let onClose = null;
export function drawer(html, { wide = false, close } = {}) {
  const d = $("#drawer");
  d.classList.toggle("wide", wide);
  $("#drawer-body").innerHTML = html;
  d.classList.add("open");
  $("#scrim").classList.add("on");
  onClose = close || null;
  $("#drawer-body").scrollTop = 0;
  return $("#drawer-body");
}
export function closeDrawer() {
  $("#drawer").classList.remove("open");
  $("#scrim").classList.remove("on");
  const fn = onClose; onClose = null;
  if (fn) fn();
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("#drawer").classList.contains("open")) closeDrawer(); });

// ---------------------------------------------------------------- tooltip (any element with data-tip)
const tip = () => $("#tip");
document.addEventListener("mouseover", (e) => {
  const t = e.target.closest("[data-tip]");
  if (!t) { tip().classList.remove("on"); return; }
  tip().innerHTML = t.dataset.tip;
  tip().classList.add("on");
});
document.addEventListener("mousemove", (e) => {
  const el = tip();
  if (!el.classList.contains("on")) return;
  const w = el.offsetWidth, h = el.offsetHeight;
  let x = e.clientX + 14, y = e.clientY + 14;
  if (x + w > innerWidth - 8) x = e.clientX - w - 14;
  if (y + h > innerHeight - 8) y = e.clientY - h - 14;
  el.style.transform = `translate(${x}px, ${y}px)`;
});

// ---------------------------------------------------------------- small UI pieces
export const stars = (current, attrs = "") => `<span class="stars" ${attrs}>${[1, 2, 3, 4, 5].map((n) =>
  `<button type="button" class="${current && n <= Math.round(current) ? "on" : ""}" data-n="${n}" aria-label="${n} star">★</button>`).join("")}</span>`;
export const chips = (csv, cls = "") => (csv || "").split(",").map((t) => t.trim()).filter(Boolean)
  .map((t) => `<span class="chip ${cls}">${esc(t)}</span>`).join("");
export const sampleBadge = (on) => (on ? `<span class="sample" data-tip="Made-up history so the charts have something to show. Clear it in Settings.">sample data</span>` : "");
export const mapsLinks = (q) => {
  const e = encodeURIComponent(q);
  return `<a href="https://maps.apple.com/?q=${e}" target="_blank" rel="noopener">Apple Maps</a> · <a href="https://www.google.com/maps/search/?api=1&query=${e}" target="_blank" rel="noopener">Google Maps</a>`;
};
export const mapEmbed = (q) => `<iframe class="map" loading="lazy" referrerpolicy="no-referrer" title="map"
  src="https://www.google.com/maps?q=${encodeURIComponent(q)}&output=embed"></iframe>`;
export const remPx = () => parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;

// ---- paused ("closed for winter break"): hidden from suggestions until paused_until (the reopening day) ----
export const isPaused = (r) => !!(r && r.paused_until && r.paused_until > todayIso());
export function pausedChip(r, withBtn = true) {
  if (!isPaused(r)) return "";
  const until = r.paused_until === "9999-12-31" ? "until you reopen it"
    : "back " + new Date(r.paused_until + "T12:00").toLocaleDateString([], { month: "short", day: "numeric" });
  return ` <span class="chip paused" data-tip="Hidden from suggestions ${esc(until)}">⏸ ${esc(r.pause_note || "paused")} · ${esc(until)}</span>`
    + (withBtn ? `<button class="icon small" data-reopen="${esc(r.name)}" data-stop>reopen</button>` : "");
}
/** Wire every [data-reopen] button under root: one click = approval, so it goes straight to /api/actions. */
export function wireReopen(root, after) {
  root.querySelectorAll("[data-reopen]").forEach((b) => (b.onclick = async (e) => {
    e.stopPropagation();
    await post("/api/actions", { actions: [{ type: "resume", title: b.dataset.reopen }] });
    status(`${b.dataset.reopen} reopened`);
    after && after();
  }));
}
