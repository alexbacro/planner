import { $, $$, api, esc, go, kindOf, post, remPx, status, t12, todayIso } from "../core.js";
import { loadProposals } from "../ask.js";
import { openEvent } from "../event.js";

let start = null;
const addDays = (iso, n) => { const d = new Date(iso + "T12:00"); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
const mins = (iso) => { const d = new Date(iso); return d.getHours() * 60 + d.getMinutes(); };

export default async function week(el) {
  const w = await api("/api/week" + (start ? `?start=${start}` : ""));
  const days = w.days;
  // visible hours: 7am–11pm, stretched to fit anything earlier/later
  let h0 = 7, h1 = Math.max(23, +w.day_end.slice(0, 2));
  days.forEach((d) => d.events.forEach((e) => {
    if (!e.start) return;
    h0 = Math.min(h0, Math.floor(mins(e.start) / 60));
    h1 = Math.max(h1, Math.ceil(mins(e.end || e.start) / 60));
  }));
  const hh = remPx() * 2.7; // px per hour
  const H = (h1 - h0) * hh;
  const y = (m) => ((m - h0 * 60) / 60) * hh;

  const colHtml = (d) => {
    const evs = d.events.filter((e) => e.start).map((e) => ({ ...e, m0: mins(e.start), m1: Math.max(mins(e.end || e.start), mins(e.start) + 30) }));
    if (d.projected_workout) {
      const p = d.projected_workout, m0 = +p.time.slice(0, 2) * 60 + +p.time.slice(3);
      evs.push({ proj: true, title: `${p.label} day`, m0, m1: m0 + p.minutes, time: `${t12(p.time)} · ${p.minutes}m`, kind: "workout" });
    }
    // lanes for overlaps
    evs.sort((a, b) => a.m0 - b.m0);
    const lanes = [];
    evs.forEach((e) => { let i = lanes.findIndex((end) => end <= e.m0); if (i < 0) { i = lanes.length; lanes.push(0); } lanes[i] = e.m1; e.lane = i; });
    const n = Math.max(1, lanes.length);
    let now = "";
    if (d.today) { const m = new Date().getHours() * 60 + new Date().getMinutes(); if (m >= h0 * 60 && m <= h1 * 60) now = `<div class="now" style="top:${y(m)}px"></div>`; }
    return `<div class="col ${d.today ? "today" : ""}" style="height:${H}px">
      ${Array.from({ length: h1 - h0 }, (_, i) => `<div class="hline" style="top:${i * hh}px"></div>`).join("")}${now}
      ${evs.map((e) => {
        const k = e.proj ? "workout" : kindOf(e);
        const tgt = e.proj ? ["fitness"] : null;
        const top = y(e.m0), ht = Math.max(remPx() * 1.5, y(e.m1) - y(e.m0) - 2);
        const tip = `<b>${esc(e.title)}</b><br>${esc(e.time)}${e.area_label ? " · " + esc(e.area_label) : ""}${e.proj ? "<br>projected from your rotation" : e.hard ? "<br>fixed" : ""}`;
        return `<div class="ev k-${k} ${k === "event" ? "event" : ""} ${e.proj ? "proj" : ""} ${e.status || ""}" data-tip="${esc(tip)}"
          style="top:${top}px;height:${ht}px;left:calc(${(e.lane / n) * 100}% + 3px);right:auto;width:calc(${100 / n}% - 6px)"
          ${tgt ? `data-target='${esc(JSON.stringify(tgt))}'` : `data-evid="${e.id}"`}>
          ${ht > remPx() * 2.2 ? `<span class="tm">${esc(e.time)}</span>` : ""}${esc(e.title)}${e.proj ? " · planned" : ""}</div>`;
      }).join("")}
    </div>`;
  };

  const label = (() => {
    const a = new Date(days[0].date + "T12:00"), b = new Date(days[6].date + "T12:00");
    return `${a.toLocaleDateString([], { month: "short", day: "numeric" })} – ${b.toLocaleDateString([], { month: a.getMonth() === b.getMonth() ? undefined : "short", day: "numeric" })}`;
  })();
  el.innerHTML = `
    <h3><span class="r" style="gap:.6rem"><button class="icon" id="wk-prev" aria-label="Previous week">‹</button>
      <span style="font-size:1rem;color:var(--fg);font-weight:650">${label}</span>
      <button class="icon" id="wk-next" aria-label="Next week">›</button>
      ${start && start !== todayIso() ? `<button class="btn ghost" id="wk-today">Today</button>` : ""}</span>
      <span class="legend">
        <span><i class="swatch k-event"></i>Fixed</span><span><i class="swatch k-task"></i>Task</span>
        <span><i class="swatch k-workout"></i>Workout</span><span><i class="swatch proj"></i>Planned split</span>
        <span><i class="swatch k-meal"></i>Meal</span><span><i class="swatch k-activity"></i>Activity</span>
      </span></h3>
    <div class="wk">
      <div class="hd"></div>
      ${days.map((d) => `<div class="hd ${d.today ? "today" : ""}"><span class="dow">${d.dow}</span><span class="dom">${d.dom}</span>
        <button class="btn ghost plan" data-plan="${d.date}" data-tip="Suggest a plan for ${esc(d.dow)}">Plan</button></div>`).join("")}
      <div class="hours" style="height:${H}px">${Array.from({ length: h1 - h0 }, (_, i) => i ? `<span style="top:${i * hh}px">${t12(String(h0 + i).padStart(2, "0") + ":00")}</span>` : "").join("")}</div>
      ${days.map(colHtml).join("")}
    </div>
    ${w.tasks.length ? `<h3>Unscheduled tasks <span class="r muted small">“Plan” on a day fits these in</span></h3>
      <table>${w.tasks.map((x) => `<tr><td class="kind k-task"></td><td>${esc(x.title)}</td><td class="muted small">${x.duration_min || 60}m</td>
        <td class="muted small r">${x.deadline ? "by " + new Date(x.deadline.slice(0, 10) + "T12:00").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) : ""}</td></tr>`).join("")}</table>` : ""}
    <div class="note">Click a block to mark it done, remove it or change it. Fixed events never move; the planner fits everything else around them.</div>`;

  $$("[data-target]", el).forEach((x) => (x.onclick = () => { const [tab, p] = JSON.parse(x.dataset.target); go(tab, p || {}); }));
  const byId = Object.fromEntries(days.flatMap((d) => d.events).map((e) => [e.id, e]));
  $$("[data-evid]", el).forEach((x) => (x.onclick = () => openEvent(byId[x.dataset.evid], () => week(el))));
  $$("[data-plan]", el).forEach((b) => (b.onclick = async () => {
    const r = await post("/api/plan?d=" + b.dataset.plan);
    if (!r.proposal) status(esc(r.reply));
    loadProposals();
  }));
  $("#wk-prev", el).onclick = () => { start = addDays(days[0].date, -7); week(el); };
  $("#wk-next", el).onclick = () => { start = addDays(days[0].date, 7); week(el); };
  const t = $("#wk-today", el);
  if (t) t.onclick = () => { start = null; week(el); };
}
