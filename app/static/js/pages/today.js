import { $, $$, api, esc, go, hrs, kindOf, post, status, t12, dayLbl } from "../core.js";
import { loadProposals } from "../ask.js";

import { openEvent, targetFor } from "../event.js";
export { targetFor };

export default async function today(el) {
  const t = await api("/api/today?autoplan=1");
  loadProposals(t.pending);
  const sl = t.sleep, f = t.fitness, fd = t.food;
  const last = sl.last && sl.last.wake_target && sl.last.wake_target.slice(0, 10) === t.date ? sl.last : null;
  const bt = sl.bedtime;
  const dinner = t.schedule.find((e) => e.kind === "meal" && e.status !== "skipped" && +e.start.slice(11, 13) >= 16);
  const pPct = Math.min(100, Math.round((100 * fd.protein_g) / Math.max(1, fd.protein_target)));
  const cPct = Math.min(100, Math.round((100 * fd.calories) / Math.max(1, fd.calorie_target)));

  el.innerHTML = `
    <div class="tiles">
      <div class="tile link k-sleep" data-go="sleep">
        <div class="k">Woke</div>
        <div class="v">${last ? t12(last.woke_at || last.wake_target) : "—"}</div>
        <div class="s">${last ? `${hrs(((new Date(last.woke_at || last.wake_target)) - new Date(last.sleep_start)) / 36e5 - 0.25)} asleep${last.rating ? ` · ★${last.rating}` : ""}` : "no sleep logged"}</div>
      </div>
      <div class="tile link k-sleep" data-go="sleep">
        <div class="k">Tonight</div>
        <div class="v">${bt ? (bt.bed === "now" ? "Bed now" : `Bed by ${esc(bt.bed)}`) : "—"}</div>
        <div class="s">${bt ? `→ wake ${esc(bt.wake)} · ${hrs(bt.hours)}${bt.why && !/^\d/.test(bt.why) ? ` · ${esc(bt.why)}` : ""}` : ""}</div>
      </div>
      <div class="tile link k-workout" data-go="fitness">
        <div class="k">Workout</div>
        <div class="v">${f.done_today ? "Done ✓" : f.due_today ? esc(f.next_label) : "Rest day"}</div>
        <div class="s">${f.due_today ? `${f.duration_min}m · ${f.plan.length} exercises` : f.done_today ? `next: ${esc(f.next_label)}` : `${esc(f.next_label)} ${dayLbl(f.due)}`}</div>
      </div>
      <div class="tile link k-meal" data-go="food">
        <div class="k">Protein</div>
        <div class="v">${fd.protein_g}<small> / ${fd.protein_target}g</small></div>
        <div class="meter"><i style="width:${pPct}%"></i></div>
        <div class="s">${fd.calories} / ${fd.calorie_target} cal</div>
      </div>
    </div>
    <div class="grid2">
      <div>
        <h3>Schedule <span class="r"><button class="btn" id="plan-btn">Plan my day</button></span></h3>
        ${t.schedule.length ? `<table>${t.schedule.map((e) => {
          return `<tr class="${e.hard ? "hard" : ""} ${e.status} click" data-evid="${e.id}">
            <td class="kind k-${kindOf(e)}"></td>
            <td class="t">${esc(e.time)}</td>
            <td class="title">${esc(e.title)}${e.hard ? ' <span class="chip hard">fixed</span>' : ""}</td>
            <td class="muted small">${esc(e.area_label || "")}</td>
            <td class="r">${e.status === "done" || e.status === "skipped" ? (e.kind === "workout" ? `<button class="icon" title="Undo (also removes the logged session)" data-ev="${e.id}" data-st="confirmed">↺</button>` : "") : `<button class="icon" title="Done" data-ev="${e.id}" data-st="done">✓</button><button class="icon" title="Skip" data-ev="${e.id}" data-st="skipped">✕</button>`}</td>
          </tr>`; }).join("")}</table>` : `<div class="empty">Nothing scheduled. Type or say what's on your plate above.</div>`}
        ${t.free.length ? `<div class="note">Free ${t.free.map((x) => `${t12(x.start)}–${t12(x.end)}`).join(" · ")}</div>` : ""}

        <h3>Tasks</h3>
        ${t.tasks.length ? `<table>${t.tasks.map((x) => `<tr><td class="kind k-task"></td><td class="title">${esc(x.title)}</td><td class="muted small">${x.duration_min || 60}m</td>
          <td class="muted small">${x.deadline ? "by " + dayLbl(x.deadline) : ""}</td><td class="r"><button class="icon" title="Done" data-ev="${x.id}" data-st="done">✓</button></td></tr>`).join("")}</table>`
          : `<div class="empty">No open tasks.</div>`}

        <h3>Free-time ideas</h3>
        ${t.fun.length || t.wildcard ? `<table>
          ${t.fun.map((x) => `<tr class="click" data-target='${esc(JSON.stringify(["activities", { interest: x.interest_id }]))}'>
            <td class="kind k-activity"></td><td class="t">${esc(x.time)}</td><td class="title">${esc(x.name)}</td><td class="muted small">${esc(x.why)}</td><td></td></tr>`).join("")}
          ${t.wildcard ? `<tr><td class="kind k-activity"></td><td class="t">${esc(t.wildcard.time || "")}</td>
            <td class="title">${t.wildcard.url ? `<a href="${esc(t.wildcard.url)}" target="_blank" rel="noopener">${esc(t.wildcard.title)}</a>` : esc(t.wildcard.title)}
              <div class="muted small">${esc(t.wildcard.venue || "")}</div></td>
            <td class="muted small">something different</td>
            <td class="r"><button class="btn" id="wild-plan">Plan</button></td></tr>` : ""}
        </table>` : `<div class="empty">Tell me what you like doing (“bouldering on weekends”) and ideas show up here.</div>`}
      </div>
      <div>
        ${dinner ? `<h3>Dinner · planned</h3>
          <table><tr class="click" ${targetFor(dinner) ? `data-target='${esc(JSON.stringify(targetFor(dinner)))}'` : ""}><td class="kind k-meal"></td><td class="t">${esc(dinner.time)}</td>
            <td class="title">${esc(dinner.title.replace(/^(Cook|Dinner): /, ""))}</td><td class="muted small r">${dinner.title.startsWith("Cook") ? "cooking" : "eating out"}</td></tr></table>
          <h3>Other ideas · ${esc(fd.area)}</h3>${recipeRows(fd.recipes.slice(0, 2))}${placeRows(fd.restaurants.slice(0, 2))}` : `
        <h3>Dinner · ${fd.cook ? "cook" : "eat out"} <span class="r muted small">${esc(fd.cook_why)}</span></h3>
        ${fd.cook ? recipeRows(fd.recipes) : placeRows(fd.restaurants)}
        <h3>${fd.cook ? "Or eat out" : "Or cook"} · ${esc(fd.area)}</h3>
        ${fd.cook ? placeRows(fd.restaurants.slice(0, 2)) : recipeRows(fd.recipes.slice(0, 2))}`}
        <h3>Eaten today <span class="r"><a class="small muted" href="#food">log →</a></span></h3>
        ${fd.log.length ? `<table>${fd.log.map((x) => `<tr><td class="kind k-meal"></td><td>${esc(x.name)}</td><td class="muted small">${esc(x.meal || "")}</td><td class="r small">${x.calories ?? "?"} cal · ${x.protein_g ?? "?"}g</td></tr>`).join("")}</table>`
          : `<div class="empty">Nothing logged. Try “had a TJ's tikka masala for lunch”.</div>`}
        ${f.due_today && f.plan.length ? `<h3>${esc(f.next_label)} · ${f.duration_min}m <span class="r"><a class="small muted" href="#fitness">fitness →</a></span></h3>
          <table>${f.plan.map((x) => `<tr><td class="kind k-workout"></td><td class="t">${x.sets ? x.sets + "×" : ""}</td><td>${esc(x.name)}${x.note ? `<span class="muted small"> · ${esc(x.note)}</span>` : ""}</td></tr>`).join("")}</table>` : ""}
        ${f.suggestion ? `<div class="note">${esc(f.suggestion.text)} <button class="btn" id="fit-sugg">Apply</button></div>` : ""}
      </div>
    </div>`;

  $$("[data-go]", el).forEach((x) => (x.onclick = () => go(x.dataset.go)));
  $$("[data-target]", el).forEach((x) => (x.onclick = (ev) => {
    if (ev.target.closest("button, a")) return;
    const [tab, params] = JSON.parse(x.dataset.target);
    go(tab, params || {});
  }));
  $$("[data-evid]", el).forEach((x) => (x.onclick = (ev) => {
    if (ev.target.closest("button, a")) return;
    openEvent(t.schedule.find((e) => String(e.id) === x.dataset.evid), () => today(el));
  }));
  $$("[data-ev]", el).forEach((b) => (b.onclick = async () => {
    await post(`/api/events/${b.dataset.ev}/status`, { status: b.dataset.st });
    today(el);
  }));
  $("#plan-btn", el).onclick = async () => {
    const r = await post("/api/plan?d=" + t.date);
    if (!r.proposal) status(esc(r.reply));
    loadProposals();
  };
  if (t.wildcard) $("#wild-plan", el).onclick = async () => {
    await post(`/api/discover/${t.wildcard.id}/plan`);
    status("Review the plan above.");
    loadProposals();
  };
  if (f.suggestion) $("#fit-sugg", el).onclick = async () => { await post("/api/actions", { actions: [f.suggestion.action] }); today(el); };
}

const recipeRows = (rs) => rs.length ? `<table>${rs.map((r) => `<tr class="click" data-target='${esc(JSON.stringify(["food", { recipe: r.id }]))}'>
  <td class="kind k-meal"></td><td class="title">${esc(r.name)}${r.staple ? ' <span class="chip">staple</span>' : ""}<div class="muted small">${esc(r.why)}</div></td>
  <td class="muted small r">${r.protein_g != null ? r.protein_g + "g protein" : ""}${r.time_min ? ` · ${r.time_min}m` : ""}</td></tr>`).join("")}</table>`
  : `<div class="empty">Add recipes: “my go-to is chicken rice bowls, ~45g protein”.</div>`;
const placeRows = (ps) => ps.length ? `<table>${ps.map((p) => `<tr class="click" data-target='${esc(JSON.stringify(["food", { place: p.id }]))}'>
  <td class="kind k-meal"></td><td class="title">${esc(p.name)}<div class="muted small">${esc(p.cuisine || "")} · ${esc(p.area_label)}${p.why ? " · " + esc(p.why) : ""}</div></td>
  <td class="r">${p.beli != null ? `<span class="score">${p.beli.toFixed(1)}</span>` : ""}</td></tr>`).join("")}</table>`
  : `<div class="empty">No restaurants for this area yet.</div>`;
