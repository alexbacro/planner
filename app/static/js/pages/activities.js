import { $, $$, ago, api, closeDrawer, del, drawer, esc, mapEmbed, mapsLinks, patch, post, status, t12, todayIso, dayLbl, hrs, pausedChip, wireReopen } from "../core.js";
import { loadProposals } from "../ask.js";
import { chart, miniBars } from "../charts.js";

let discView = "week";
let elRef = null;
const AREA = { hyde_park: "Hyde Park", loop: "Loop", south_loop: "South Loop", west_loop: "West Loop", river_north: "River North",
  lincoln_park: "Lincoln Park", wicker_park: "Wicker Park", logan_square: "Logan Square", lakeview: "Lakeview", uptown: "Uptown",
  old_town: "Old Town", west_side: "West Side", suburbs: "Suburbs", kenwood: "Kenwood", bronzeville: "Bronzeville", chinatown: "Chinatown" };
const areaChip = (a) => (a ? `<span class="chip ${a === "hyde_park" ? "hp" : ""}">${esc(AREA[a] || a.replace(/_/g, " "))}</span>` : "");

export default async function activities(el, params = {}) {
  elRef = el;
  const [ov, disc] = await Promise.all([api("/api/activities"), api("/api/discover")]);
  el.innerHTML = `
    <div class="grid2">
      <div>
        <h3>Your activities <span class="r"><button class="btn" id="new-act">+ Activity</button></span></h3>
        ${ov.folders.length ? ov.folders.map((f) => `
          <div class="group-h">${esc(f.name)} <span class="n">${f.items.length}</span></div>
          <table>${f.items.map((i) => `<tr class="click act-row" data-act="${i.id}">
            <td class="kind k-activity"></td>
            <td><b>${esc(i.name)}</b>${pausedChip(i)}${i.sample ? ' <span class="sample">sample</span>' : i.sample_history ? ' <span class="sample" data-tip="Your activity, but the history it learned from is made up. Clear it in Settings.">sample history</span>' : ""}<div class="learned">${esc(i.learned.summary || i.details || "no history yet")}</div></td>
            <td class="r">${spark(i.recent)}</td>
            <td class="r small muted">${i.learned.last ? ago(i.learned.last) : ""}</td></tr>`).join("")}</table>`).join("")
          : `<div class="empty">Nothing yet. Say “I like bouldering on weekend afternoons, usually at First Ascent”.</div>`}
        <div class="note">Folders are automatic. Move anything by opening it. The planner learns when you usually go, for how long and where, from what you log.</div>
        <h3>Places</h3>
        <table>${ov.places.map((p) => `<tr><td>${esc(p.name)}${pausedChip(p)}<div class="muted small">${esc(p.address || "")}</div></td><td class="small muted">${esc(p.type)}</td>
          <td>${areaChip(p.area)}</td><td class="r small">${mapsLinks([p.name, p.address, "Chicago"].filter(Boolean).join(", "))}</td></tr>`).join("")}</table>
      </div>
      <div>
        <h3>Around Chicago <span class="r muted small">${disc.refreshed ? "updated " + ago(disc.refreshed) : ""} <button class="icon" id="disc-refresh" data-tip="Refresh now">↻</button></span></h3>
        <div class="seg" id="disc-seg" style="margin-bottom:.6rem">
          ${[["week", "This week"], ["season", "In season"], ["ongoing", "Exhibits"]].map(([k, l]) => `<button data-v="${k}" class="${discView === k ? "on" : ""}">${l}</button>`).join("")}
        </div>
        <div id="disc" class="discbox"></div>
        <div class="note">From UChicago Events, Chicago Public Library, Art Institute and Choose Chicago, plus a seasonal list. Refreshed daily; doesn't follow your tastes on purpose.</div>
      </div>
    </div>`;

  $$("[data-act]", el).forEach((r) => (r.onclick = () => openActivity(+r.dataset.act)));
  wireReopen(el, () => activities(el));
  $("#new-act", el).onclick = async () => {
    const name = prompt("Activity (e.g. pickup basketball)");
    if (!name) return;
    await post("/api/actions", { actions: [{ type: "add_interest", title: name, category: "activity" }] });
    activities(el);
  };
  $$("#disc-seg button", el).forEach((b) => (b.onclick = () => { discView = b.dataset.v; renderDisc($("#disc", el), disc); $$("#disc-seg button", el).forEach((x) => x.classList.toggle("on", x === b)); }));
  $("#disc-refresh", el).onclick = async () => { status("Refreshing Chicago events…", { sticky: true }); await post("/api/discover/refresh"); status("Updated."); activities(el); };
  renderDisc($("#disc", el), disc);
  if (params.interest) openActivity(+params.interest);
}

function spark(recent) {
  const weeks = 10, now = new Date(todayIso() + "T12:00"), counts = Array(weeks).fill(0);
  (recent || []).forEach((h) => { const w = Math.floor((now - new Date(h.date + "T12:00")) / (7 * 864e5)); if (w >= 0 && w < weeks) counts[weeks - 1 - w]++; });
  const max = Math.max(1, ...counts);
  return `<span class="spark" data-tip="last 10 weeks">${counts.map((c) => `<i class="${c ? "" : "z"}" style="height:${c ? 30 + (70 * c) / max : 12}%"></i>`).join("")}</span>`;
}

function renderDisc(box, d) {
  const row = (r, timeLabel, hidden = false) => `<tr data-disc="${r.id}" ${hidden ? "hidden" : ""}>
    <td class="t">${esc(timeLabel)}</td>
    <td>${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a>` : esc(r.title)}<div class="muted small">${esc(r.venue || "")}</div></td>
    <td>${areaChip(r.area)}</td>
    <td class="r acts"><button class="btn" data-plan="${r.id}">Plan</button><button class="icon" data-hide="${r.id}" data-tip="Hide">✕</button></td></tr>`;
  if (discView === "week") {
    const days = {};
    d.events.forEach((e) => (days[e.start.slice(0, 10)] ||= []).push(e));
    box.innerHTML = Object.keys(days).length ? Object.entries(days).map(([day, evs]) => `<div class="disc-day">${dayLbl(day)}</div>
      <table class="disc">${evs.map((e, i) => row(e, t12(e.start), i >= 6)).join("")}</table>${evs.length > 6 ? `<button class="icon small" data-more>+${evs.length - 6} more</button>` : ""}`).join("")
      : `<div class="empty">Nothing fetched yet. Hit ↻ (needs internet).</div>`;
  } else if (discView === "season") {
    box.innerHTML = `<table class="disc">${d.seasonal.map((r) => row(r, r.until ? "until " + new Date(r.until + "T12:00").toLocaleDateString([], { month: "short", day: "numeric" }) : "now")).join("")}</table>
      ${d.coming_up.length ? `<div class="disc-day">Coming up</div><table class="disc">${d.coming_up.map((r) => row(r, new Date(r.start + "T12:00").toLocaleDateString([], { month: "short", day: "numeric" }))).join("")}</table>` : ""}`;
  } else {
    box.innerHTML = d.ongoing.length ? `<table class="disc">${d.ongoing.map((r) => row(r, "")).join("")}</table>` : `<div class="empty">No exhibits this week.</div>`;
  }
  $$("[data-plan]", box).forEach((b) => (b.onclick = async () => {
    await post(`/api/discover/${b.dataset.plan}/plan`);
    status("Review the plan above. Nothing changes until you approve.");
    loadProposals();
  }));
  $$("[data-more]", box).forEach((b) => (b.onclick = () => { b.previousElementSibling.querySelectorAll("tr[hidden]").forEach((r) => (r.hidden = false)); b.remove(); }));
  $$("[data-hide]", box).forEach((b) => (b.onclick = async () => { await post(`/api/discover/${b.dataset.hide}/hide`); b.closest("tr").remove(); }));
}

async function openActivity(id) {
  const i = await api(`/api/activities/${id}`);
  const lr = i.learned, h = i.history;
  const tod = { morning: 0, afternoon: 0, evening: 0 }, dow = Array(7).fill(0), places = {};
  h.forEach((x) => {
    if (x.start) { const hr = +x.start.slice(11, 13); tod[hr < 12 ? "morning" : hr < 17 ? "afternoon" : "evening"]++; }
    dow[(new Date(x.date + "T12:00").getDay() + 6) % 7]++;
    if (x.place) (places[x.place] ||= { n: 0, address: x.address, area: x.area }).n++;
  });
  const topPlace = Object.entries(places).sort((a, b) => b[1].n - a[1].n)[0];
  const body = drawer(`
    <h2>${esc(i.name)}${pausedChip(i, false)}</h2>
    <div class="sub inline" style="margin-top:.2rem">
      <select id="a-folder" aria-label="folder">${i.folders.map((f) => `<option ${f === i.folder ? "selected" : ""}>${esc(f)}</option>`).join("")}<option value="__new">New folder…</option></select>
      ${i.sample ? '<span class="sample">sample</span>' : ""}
    </div>
    <div class="panel"><h3>What the planner has learned <span class="r muted small">${lr.count} logged</span></h3>
      <div>${esc(lr.summary || "Log a few times and patterns show up here.")}</div>
      ${h.length ? `<div class="grid2 even" style="gap:1.2rem;margin-top:.6rem"><div class="chartbox" id="a-tod"></div><div class="chartbox" id="a-dow"></div></div>` : ""}
    </div>
    <h3>Preferences <span class="r muted small">what you set wins over what it learned</span></h3>
    <form id="a-form" class="settings">
      <div class="setrow"><label>Days</label><input name="preferred_days" value="${esc(i.preferred_days || "")}" placeholder="${esc(lr.days ? "learned: " + lr.days : "e.g. sat,sun or weekday")}"></div>
      <div class="setrow"><label>Time of day</label><select name="preferred_time">${["", "morning", "afternoon", "evening"].map((t) => `<option value="${t}" ${i.preferred_time === t ? "selected" : ""}>${t || (lr.time ? "learned: " + lr.time : "any")}</option>`).join("")}</select></div>
      <div class="setrow"><label>Usual length (min)</label><input name="duration_min" type="number" value="${esc(i.duration_min ?? "")}"></div>
      <div class="setrow"><label>Times per week</label><input name="per_week" type="number" step="0.5" value="${esc(i.per_week ?? "")}"></div>
      <div class="setrow"><label>Notes</label><input name="details" value="${esc(i.details || "")}"></div>
      <div class="inline"><button class="btn primary">Save</button></div>
    </form>
    ${topPlace ? `<h3>Where</h3>${mapEmbed([topPlace[0], topPlace[1].address, "Chicago"].filter(Boolean).join(", "))}
      <table>${Object.entries(places).sort((a, b) => b[1].n - a[1].n).map(([n, p]) => `<tr><td>${esc(n)}<div class="muted small">${esc(p.address || "")} ${areaChip(p.area)}</div></td>
        <td class="r small">${p.n}×</td><td class="r small">${mapsLinks([n, p.address, "Chicago"].filter(Boolean).join(", "))}</td></tr>`).join("")}</table>` : ""}
    <h3>Log it</h3>
    <form id="a-log" class="inline">
      <input type="date" name="date" value="${todayIso()}"><input type="time" name="start" value="${lr.time === "morning" ? "08:00" : lr.time === "evening" ? "19:00" : "14:00"}">
      <input type="number" name="duration_min" value="${lr.duration_min || i.duration_min || 60}" style="width:5rem" aria-label="minutes"> <span class="small muted">min</span>
      <input name="place" list="a-places" placeholder="where" value="${esc(lr.place || "")}"><datalist id="a-places">${i.place_options.map((p) => `<option value="${esc(p.name)}">`).join("")}</datalist>
      <button class="btn primary">Log</button>
    </form>
    <h3>History</h3>
    ${h.length ? `<table>${h.slice(0, 25).map((x) => `<tr><td class="kind k-activity"></td><td>${dayLbl(x.date)}</td><td class="t">${x.start ? t12(x.start) : ""}</td>
      <td class="small">${x.duration_min ? hrs(x.duration_min / 60) : ""}</td><td class="small muted">${esc(x.place || "")}${x.sample ? ' <span class="sample">sample</span>' : ""}</td></tr>`).join("")}</table>` : `<div class="empty">Nothing logged yet.</div>`}
    <div style="margin-top:2rem"><button class="btn ghost warn" id="a-del">Remove activity</button></div>`, { close: () => { if (location.hash.includes("?")) history.replaceState(null, "", "#activities"); elRef && activities(elRef); } });

  if (h.length) {
    chart($("#a-tod", body), miniBars, { labels: ["morning", "afternoon", "evening"], values: Object.values(tod) });
    chart($("#a-dow", body), miniBars, { labels: ["M", "T", "W", "T", "F", "S", "S"], values: dow });
  }
  $("#a-folder", body).onchange = async (e) => {
    let f = e.target.value;
    if (f === "__new") { f = prompt("Folder name"); if (!f) { e.target.value = i.folder; return; } }
    await patch(`/api/interests/${id}`, { folder: f });
    status(`Moved to ${esc(f)}.`);
    openActivity(id);
  };
  $("#a-form", body).onsubmit = async (e) => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(e.target).entries());
    ["duration_min", "per_week"].forEach((k) => (v[k] = v[k] === "" ? null : +v[k]));
    await patch(`/api/interests/${id}`, v);
    status("Saved.");
  };
  $("#a-log", body).onsubmit = async (e) => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(e.target).entries());
    v.duration_min = +v.duration_min || null;
    await post(`/api/activities/${id}/log`, v);
    status("Logged.");
    openActivity(id);
  };
  $("#a-del", body).onclick = async () => { if (confirm(`Remove ${i.name}?`)) { await del(`/api/data/interests/${id}`); closeDrawer(); } };
}
