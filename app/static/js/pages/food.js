import { $, $$, ago, api, chips, closeDrawer, del, drawer, esc, mapEmbed, mapsLinks, patch, post, sampleBadge, stars, status, cap, dayLbl, todayIso, pausedChip, wireReopen } from "../core.js";
import { chart, leanBars, tasteMap } from "../charts.js";

let sub = "recipes";            // recipes | restaurants | grab | tastes
let tagFilter = null, cuisineFilter = null, grabMeal = null;
let elRef = null;
const MAINS = ["chicken", "beef", "turkey & pork", "fish", "eggs", "vegetarian", "other"];
const TIER_LABEL = { liked: "Liked it", fine: "It was fine", disliked: "Didn't like it" };
const price = (n) => (n ? "$".repeat(n) : "");
// Rough cost per person incl. tip (Chicago, 2026). A guide for picking, not a rule.
const PRICE_RANGE = { 1: "under $15 a person", 2: "$15–30 a person", 3: "$30–60 a person", 4: "$60+ a person" };
const priceTip = (n) => (n ? `<span data-tip="${esc("$".repeat(n) + " · " + PRICE_RANGE[n])}">${"$".repeat(n)}</span>` : "");
const mealNow = () => { const h = new Date().getHours(); return h < 11 ? "breakfast" : h < 16 ? "lunch" : h < 21 ? "dinner" : "snack"; };

export default async function food(el, params = {}) {
  elRef = el;
  if (params.place) sub = "restaurants";
  if (params.recipe) sub = "recipes";
  const [d, pl] = await Promise.all([api("/api/food"), api("/api/places")]);
  const tt = d.totals;
  const pPct = Math.min(100, Math.round((100 * tt.protein_g) / Math.max(1, tt.protein_target)));
  const cPct = Math.min(100, Math.round((100 * tt.calories) / Math.max(1, tt.calorie_target)));
  const allFoods = d.foods.flatMap((g) => g.items);

  el.innerHTML = `
    <div class="grid2">
      <div>
        <div class="tiles" style="--n:2;margin-bottom:1rem">
          <div class="tile k-meal"><div class="k">Protein</div><div class="v">${tt.protein_g}<small> / ${tt.protein_target}g</small></div><div class="meter"><i style="width:${pPct}%"></i></div></div>
          <div class="tile k-meal"><div class="k">Calories</div><div class="v">${tt.calories}<small> / ${tt.calorie_target}</small></div><div class="meter"><i style="width:${cPct}%"></i></div></div>
        </div>
      </div>
      <div>
        <h3>Quick log</h3>
        <div class="inline"><select id="qf" style="flex:1;min-width:12rem">${allFoods.map((f) => `<option value="${esc(f.name)}">${esc(f.name)} · ${f.calories} cal · ${f.protein_g}g</option>`).join("")}</select>
          <input id="qs" type="number" value="1" step="0.5" min="0.5" style="width:4rem" aria-label="servings">
          <select id="qm">${["breakfast", "lunch", "dinner", "snack"].map((m) => `<option ${m === mealNow() ? "selected" : ""}>${m}</option>`).join("")}</select>
          <button class="btn primary" id="qadd">Add</button></div>
        <div class="note">Or say it: “had 2 cups of orange chicken”, “big burrito for dinner ~900 cal”.</div>
      </div>
    </div>
    ${d.meals.length ? `<table style="margin-bottom:1.2rem">${d.meals.map((m) => m.items.map((x, i) => `<tr>
        <td class="kind k-meal"></td><td class="small muted" style="width:6rem">${i ? "" : cap(m.meal)}</td><td>${esc(x.name)}${amountLabel(x, allFoods)}</td>
        <td class="r small">${x.calories ?? "?"} cal · ${x.protein_g ?? "?"}g</td><td class="r"><button class="icon" data-del="food_log/${x.id}">✕</button></td></tr>`).join("")).join("")}</table>`
      : `<div class="empty" style="margin-bottom:1rem">Nothing logged today.</div>`}

    <div class="inline" style="justify-content:space-between;margin:1.2rem 0 .4rem">
      <div class="seg" id="food-seg">
        ${[["recipes", "Recipes"], ["restaurants", "Restaurants"], ["grab", "Grab & go"], ["tastes", "Tastes"]].map(([k, l]) => `<button data-sub="${k}" class="${sub === k ? "on" : ""}">${l}</button>`).join("")}
      </div>
      <div id="sub-actions"></div>
    </div>
    <div id="food-sub"></div>`;

  $("#qadd", el).onclick = async () => {
    await post("/api/actions", { actions: [{ type: "log_food", title: $("#qf", el).value, servings: +$("#qs", el).value, meal: $("#qm", el).value }] });
    status("Logged.");
    food(el);
  };
  $$("[data-del]", el).forEach((b) => (b.onclick = async () => { await del("/api/data/" + b.dataset.del); food(el); }));
  $$("#food-seg button", el).forEach((b) => (b.onclick = () => { sub = b.dataset.sub; food(el); }));

  const box = $("#food-sub", el), acts = $("#sub-actions", el);
  if (sub === "recipes") renderRecipes(box, acts, d);
  if (sub === "restaurants") renderPlaces(box, acts, pl);
  if (sub === "grab") renderGrab(box, d);
  if (sub === "tastes") renderTastes(box, d);

  if (params.recipe) openRecipe(+params.recipe);
  if (params.place) openPlace(+params.place);
}
const reload = () => elRef && food(elRef);
// "· 8 pieces" / "· 1.5 servings" next to a logged item when it wasn't exactly one serving.
const amountLabel = (x, foods) => {
  if (!x.servings || Math.abs(x.servings - 1) < 0.01) return "";
  const f = x.food_id && foods.find((g) => g.id === x.food_id);
  const sv = f ? parseServing(f.serving) : { n: 1, unit: "servings" };
  const amt = Math.round(x.servings * sv.n * 100) / 100;
  return ` <span class="muted small">· ${amt} ${esc(sv.unit === "serving" ? (amt === 1 ? "serving" : "servings") : sv.unit)}</span>`;
};
const clearParams = () => { if (location.hash.includes("?")) history.replaceState(null, "", "#food"); };

// ================================================================ recipes

function renderRecipes(box, acts, d) {
  acts.innerHTML = `<button class="btn" id="new-recipe">+ Recipe</button>`;
  $("#new-recipe", acts).onclick = async () => {
    const name = prompt("Recipe name");
    if (!name) return;
    const r = await post("/api/recipes", { name });
    await reload();
    openRecipe(r.id);
  };
  const sugg = new Set(d.suggested);
  const groups = d.recipe_groups.map((g) => ({ ...g, items: g.items.filter((r) => !tagFilter || (r.tags || "").split(",").map((t) => t.trim()).includes(tagFilter)) })).filter((g) => g.items.length);
  box.innerHTML = `
    <div class="filters">${d.tags.map((t) => `<button class="chip ${tagFilter === t ? "on" : ""}" data-tag="${esc(t)}">${esc(t)}</button>`).join("")}
      ${tagFilter ? `<button class="icon small" data-tag="">clear</button>` : ""}</div>
    <div class="rgroups">${groups.map((g) => `<div><div class="group-h">${esc(g.main)} <span class="n">${g.items.length}</span></div>
      <div class="cards" style="--n:${Math.min(g.items.length, 4)}">${g.items.map((r) => `
        <div class="card" data-recipe="${r.id}">
          <div class="ph" style="${r.photo ? `background-image:url('${esc(r.photo)}')` : ""}">${r.photo ? "" : esc(initials(r.name))}
            ${sugg.has(r.id) ? `<span class="badge">tonight?</span>` : r.staple ? `<span class="badge">staple</span>` : ""}</div>
          <div class="bd"><div class="nm">${esc(r.name)}</div>
            <div class="meta"><span>${r.protein_g != null ? r.protein_g + "g protein" : ""}${r.time_min ? ` · ${r.time_min}m` : ""}</span><span>${r.rating ? "★" + r.rating : ""}</span></div>
            <div class="meta"><span>${chips((r.tags || "").split(",").slice(0, 2).join(","))}</span><span>${r.made ? `${r.made}× · ${ago(r.last)}` : "new"}${r.sample_made ? ' <span class="sample" data-tip="Some of this history is sample data">sample</span>' : ""}</span></div>
          </div></div>`).join("")}</div></div>`).join("") || `<div class="empty">No recipes match.</div>`}</div>`;
  $$("[data-tag]", box).forEach((b) => (b.onclick = () => { tagFilter = b.dataset.tag && b.dataset.tag !== tagFilter ? b.dataset.tag : null; reload(); }));
  $$("[data-recipe]", box).forEach((c) => (c.onclick = () => openRecipe(+c.dataset.recipe)));
}
const initials = (n) => n.split(/\s+/).filter((w) => /^[a-z]/i.test(w)).slice(0, 2).map((w) => w[0].toUpperCase()).join("");

async function openRecipe(id) {
  const r = await api(`/api/recipes/${id}`);
  const ing = (r.ingredients || "").split("\n").filter(Boolean), steps = (r.steps || "").split("\n").filter(Boolean);
  const body = drawer(`
    <div class="photo" id="r-photo" style="${r.photo ? `background-image:url('${esc(r.photo)}')` : ""}">
      ${r.photo ? "" : "<span>No photo yet</span>"}
      ${r.photo_credit && r.photo_credit !== "yours" ? `<span class="credit">${esc(r.photo_credit)}</span>` : ""}
      <div class="acts"><label class="btn">Upload<input type="file" id="r-file" accept="image/*" hidden></label><button class="btn" id="r-find">Find a photo</button></div>
    </div>
    <div id="r-cand"></div>
    <h2><input id="r-name" value="${esc(r.name)}" aria-label="name"></h2>
    <div class="sub">${chips(r.tags)} <button class="icon small" id="r-tags-edit">edit tags</button>
      <div id="r-tags-box" hidden><input id="r-tags" value="${esc(r.tags || "")}" style="width:100%" placeholder="quick, high protein, frozen, batch…"></div></div>
    <div class="kv">
      ${[["protein_g", "Protein g"], ["calories", "Calories"], ["time_min", "Minutes"], ["servings", "Servings"]].map(([k, l]) => `<div><div class="k">${l}</div><input data-f="${k}" type="number" value="${r[k] ?? ""}"></div>`).join("")}
    </div>
    <div class="inline" style="justify-content:space-between">
      <span>${stars(r.rating, 'id="r-stars"')} <span class="muted small">${r.made ? `made ${r.made}× · last ${ago(r.last)}` : "never made"}</span></span>
      <span class="inline" style="margin:0" data-tip="Counts toward “made ${r.made || 0}×” and adds what you ate to today's food log (protein + calories).">
        <select id="r-ate" aria-label="how much you ate">${[[0, "didn't eat any"], [0.5, "ate ½ serving"], [1, "ate 1 serving"], [1.5, "ate 1½ servings"], [2, "ate 2 servings"]].map(([v, l]) => `<option value="${v}" ${v === 1 ? "selected" : ""}>${l}</option>`).join("")}</select>
        <button class="btn primary" id="r-made">Made it today</button></span>
    </div>
    <div class="inline">
      <select id="r-main" aria-label="main protein">${MAINS.map((m) => `<option ${((r.main || "other") === m) ? "selected" : ""}>${m}</option>`).join("")}</select>
      <label class="small"><input type="checkbox" id="r-staple" ${r.staple ? "checked" : ""}> staple</label>
      <span style="flex:1"></span>
      <button class="btn" id="r-draft" data-tip="Ask the local model to draft ingredients + steps. You review before saving.">${ing.length && steps.length ? "Redraft with AI" : "Draft with AI"}</button>
    </div>
    <div id="r-draftbox"></div>
    <h3>Ingredients <span class="r"><button class="icon small" data-edit="ingredients">edit</button></span></h3>
    <div data-view="ingredients">${ing.length ? `<ul class="ingr">${ing.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : `<div class="empty">None yet.</div>`}</div>
    <h3>Steps <span class="r"><button class="icon small" data-edit="steps">edit</button></span></h3>
    <div data-view="steps">${steps.length ? `<ol class="steps">${steps.map((x) => `<li>${esc(x)}</li>`).join("")}</ol>` : `<div class="empty">None yet.</div>`}</div>
    <h3>My notes</h3>
    <textarea id="r-notes" placeholder="What to tweak next time, where to buy…">${esc(r.notes || "")}</textarea>
    ${r.history.length ? `<h3>History</h3><table>${r.history.map((h) => `<tr><td>${dayLbl(h.date)}</td><td>${h.rating ? "★" + h.rating : ""}</td><td class="muted small">${esc(h.notes || "")}${h.sample ? ' <span class="sample">sample</span>' : ""}</td></tr>`).join("")}</table>` : ""}
    <div style="margin-top:2rem"><button class="btn ghost warn" id="r-del">Remove recipe</button></div>`, { close: () => { clearParams(); reload(); } });

  const save = (vals) => patch(`/api/recipes/${id}`, vals).then(() => status("Saved."));
  $("#r-name", body).onchange = (e) => save({ name: e.target.value });
  $("#r-tags-edit", body).onclick = () => { $("#r-tags-box", body).hidden = false; $("#r-tags", body).focus(); };
  $("#r-tags", body).onchange = (e) => save({ tags: e.target.value.split(",").map((t) => t.trim().toLowerCase()).filter(Boolean).join(",") }).then(() => openRecipe(id));
  $$("[data-f]", body).forEach((i) => (i.onchange = () => save({ [i.dataset.f]: i.value === "" ? null : +i.value })));
  $("#r-main", body).onchange = (e) => save({ main: e.target.value });
  $("#r-staple", body).onchange = (e) => save({ staple: e.target.checked ? 1 : 0 });
  $("#r-notes", body).onchange = (e) => save({ notes: e.target.value });
  $$("#r-stars button", body).forEach((b) => (b.onclick = async () => { await post(`/api/recipes/${id}/rate`, { rating: +b.dataset.n }); openRecipe(id); }));
  $("#r-made", body).onclick = async () => {
    const ate = +$("#r-ate", body).value;
    await post(`/api/recipes/${id}/made`, { servings: ate, meal: mealNow() });
    status(ate ? `Made it · ${Math.round((r.protein_g || 0) * ate)}g protein added to today.` : "Made it · not added to the food log.");
    openRecipe(id);
  };
  $("#r-del", body).onclick = async () => { if (confirm(`Remove ${r.name}?`)) { await del(`/api/data/recipes/${id}`); closeDrawer(); } };

  $$("[data-edit]", body).forEach((b) => (b.onclick = () => {
    const f = b.dataset.edit, view = $(`[data-view="${f}"]`, body);
    view.innerHTML = `<textarea data-ta="${f}" placeholder="one per line">${esc(r[f] || "")}</textarea><div class="inline"><button class="btn primary" data-save="${f}">Save</button></div>`;
    $(`[data-save="${f}"]`, view).onclick = async () => { await save({ [f]: $(`[data-ta="${f}"]`, view).value.trim() }); openRecipe(id); };
  }));

  // photos
  $("#r-file", body).onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    status("Uploading…", { sticky: true });
    const data = await new Promise((res) => { const fr = new FileReader(); fr.onload = () => res(fr.result); fr.readAsDataURL(file); });
    try { await post(`/api/recipes/${id}/photo`, { data }); status("Photo saved."); openRecipe(id); }
    catch (err) { status(esc(err.message), { warn: true }); }
  };
  $("#r-find", body).onclick = async () => {
    $("#r-find", body).disabled = true;
    const { candidate } = await post(`/api/recipes/${id}/find_photo`);
    $("#r-find", body).disabled = false;
    $("#r-cand", body).innerHTML = candidate
      ? `<div class="inline panel" style="padding:.5rem"><img src="${esc(candidate.url)}" alt="" style="width:7rem;height:4.5rem;object-fit:cover;border-radius:.4rem">
          <span class="small muted" style="flex:1">${esc(candidate.credit)}</span><button class="btn primary" id="r-use">Use</button><button class="icon" id="r-nope">✕</button></div>`
      : `<div class="note">No similar dish found. Upload your own?</div>`;
    if (candidate) {
      $("#r-use", body).onclick = async () => { await save({ photo: candidate.url, photo_credit: candidate.credit }); openRecipe(id); };
      $("#r-nope", body).onclick = () => ($("#r-cand", body).innerHTML = "");
    }
  };
  // AI draft (review before saving)
  $("#r-draft", body).onclick = async () => {
    const btn = $("#r-draft", body), box = $("#r-draftbox", body);
    btn.disabled = true;
    box.innerHTML = `<div class="note">Drafting with the local model… (first request after launch can take ~60s)</div>`;
    try {
      const dr = await post(`/api/recipes/${id}/draft`);
      box.innerHTML = `<div class="panel"><h3>Draft <span class="r muted small">${esc(dr.engine)} · review, then use</span></h3>
        <div class="small muted">${chips(dr.tags)} · ${dr.protein_g}g protein · ${dr.calories} cal · ${dr.time_min}m · serves ${dr.servings} · ${esc(dr.main)}</div>
        <ul class="ingr">${dr.ingredients.split("\n").map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        <ol class="steps">${dr.steps.split("\n").map((x) => `<li>${esc(x)}</li>`).join("")}</ol>
        <div class="inline"><button class="btn primary" id="d-use">Use draft</button><button class="btn" id="d-no">Discard</button></div></div>`;
      $("#d-use", box).onclick = async () => {
        const { engine, ...vals } = dr;
        if (r.protein_g != null) delete vals.protein_g;
        if (r.calories != null) delete vals.calories;
        if (r.tags) vals.tags = [...new Set([...(r.tags || "").split(","), ...dr.tags.split(",")].map((t) => t.trim()).filter(Boolean))].join(",");
        await save(vals);
        openRecipe(id);
      };
      $("#d-no", box).onclick = () => (box.innerHTML = "");
    } catch (err) {
      box.innerHTML = `<div class="note warn">${esc(err.message)}</div>`;
    } finally { btn.disabled = false; }
  };
}

// ================================================================ restaurants + Beli

function renderPlaces(box, acts, pl) {
  acts.innerHTML = `<button class="btn" id="new-place">+ Restaurant</button>`;
  $("#new-place", acts).onclick = async () => {
    const name = prompt("Restaurant name");
    if (!name) return;
    const r = await post("/api/places", { name, type: "restaurant" });
    await reload();
    openPlace(r.id);
  };
  const counts = {};
  pl.areas.forEach((a) => a.places.forEach((p) => [p.cuisine, ...(p.tags || "").split(",")].forEach((c) => { c = (c || "").trim(); if (c) counts[c] = (counts[c] || 0) + 1; })));
  const top = Object.entries(counts).filter(([, n]) => n >= 2).sort((a, b) => b[1] - a[1]).slice(0, 16).map(([c]) => c);
  const match = (p) => !cuisineFilter || [p.cuisine, ...(p.tags || "").split(",")].map((c) => (c || "").trim()).includes(cuisineFilter);
  box.innerHTML = `
    <div class="filters">${top.map((c) => `<button class="chip ${cuisineFilter === c ? "on" : ""}" data-cui="${esc(c)}">${esc(c)}</button>`).join("")}
      ${cuisineFilter ? `<button class="icon small" data-cui="">clear</button>` : ""}
      <span style="flex:1"></span><span class="small muted">score = your Beli-style rank</span></div>
    <div class="grid2 even">${[pl.areas.slice(0, 1), pl.areas.slice(1)].map((col) => `<div>${col.map((a) => { const ps = a.places.filter(match); return ps.length ? `
      <div class="group-h">${esc(a.label)} <span class="n">${ps.length}</span></div>
      <table>${ps.map((p) => `<tr class="click place-row" data-place="${p.id}">
        <td style="width:3rem">${scoreBadge(p)}</td>
        <td class="nm">${esc(p.name)}${pausedChip(p, false)}${isSamplePlace(p) ? ` <span class="sample" data-tip="${SAMPLE_TIP}">sample</span>` : ""}<div>${chips([p.cuisine, ...(p.tags || "").split(",")].filter((x, i, arr) => x && arr.indexOf(x) === i).slice(0, 4).join(","))}</div></td>
        <td class="muted small">${priceTip(p.price)}</td>
        <td class="muted small r">${p.visits ? `${p.visits}× · ${ago(p.last)}` : p.been ? "been" : "not yet"}</td>
        <td class="r">${p.menu_url ? `<a class="small" href="${esc(p.menu_url)}" target="_blank" rel="noopener" data-stop>menu ↗</a>` : ""}</td></tr>`).join("")}</table>` : ""; }).join("")}</div>`).join("")}</div>
    ${pl.other.length ? `<div class="note" style="margin-top:1.5rem">Climbing gyms, parks, museums and cafes live under Activities.</div>` : ""}`;
  $$("[data-cui]", box).forEach((b) => (b.onclick = () => { cuisineFilter = b.dataset.cui && b.dataset.cui !== cuisineFilter ? b.dataset.cui : null; reload(); }));
  $$("[data-place]", box).forEach((r) => (r.onclick = (e) => { if (!e.target.closest("[data-stop]")) openPlace(+r.dataset.place); }));
}
const scoreBadge = (p, big = false) => p.score != null
  ? `<span class="score ${p.tier} ${big ? "big" : ""} ${p.sample_rank ? "is-sample" : ""}" data-tip="${esc(TIER_LABEL[p.tier] || "")}${p.sample_rank ? " · sample ranking" : ""}">${p.score.toFixed(1)}</span>`
  : `<span class="score none ${big ? "big" : ""}" data-tip="Not ranked yet">–</span>`;

const isSamplePlace = (p) => !!(p.sample_rank || p.sample_visits);
const SAMPLE_TIP = "Made-up ranking/visits so the page has something to show. Clear in Settings → Sample data.";

const BEEN_ICON = `<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="8.2"/><path d="M6.2 10.3l2.6 2.6 5-5.4"/></svg>`;

async function openPlace(id) {
  const p = await api(`/api/places/${id}`);
  const q = [p.name, p.address || p.area_label, "Chicago"].filter(Boolean).join(", ");
  const menuLink = p.menu_url || `https://www.google.com/search?q=${encodeURIComponent(p.name + " Chicago menu")}`;
  const tags = new Set((p.tags || "").split(",").map((t) => t.trim().toLowerCase()).filter(Boolean));
  let priceSel = p.price || 0;
  const body = drawer(`
    <h2>${esc(p.name)}</h2>
    ${pausedChip(p) ? `<div class="sub">${pausedChip(p)}</div>` : ""}
    <div class="sub">${[esc(p.cuisine || ""), priceTip(p.price), esc(p.area_label || "")].filter(Boolean).join(" · ")}${p.notes && /^Closed/.test(p.notes) ? ` · <span class="warn">${esc(p.notes)}</span>` : ""}</div>
    ${isSamplePlace(p) ? `<div class="samplebar" data-tip="${SAMPLE_TIP}"><span class="sample">sample</span> The ${[p.sample_rank ? "ranking" : "", p.sample_visits ? "visits" : ""].filter(Boolean).join(" and ")} below are made up. Rank it yourself to make it yours.</div>` : ""}
    <div class="inline" style="gap:.8rem">${scoreBadge(p, true)}
      <div class="small">${p.tier ? `<b>${esc(TIER_LABEL[p.tier])}</b>${p.sample_rank ? ' <span class="sample">sample</span>' : ""}<br><span class="muted">#${p.tier_rank} of ${p.tier_size} in this tier</span>` : `<span class="muted">Not ranked yet</span>`}</div>
      <span style="flex:1"></span><button class="btn primary" id="p-rank">${p.tier ? "Re-rank" : "Rank it"}</button></div>
    <div id="p-rankbox"></div>
    ${mapEmbed(q)}
    <div class="small" id="p-addr">${p.address ? `${esc(p.address)} · ${mapsLinks(q)} · <button class="icon small" id="p-wrong">wrong location?</button>` : `<span class="muted">Finding the ${esc(p.area_label || "")} location…</span>`}</div>
    <div id="p-cands"></div>
    <div class="inline" style="margin-top:.6rem">
      <a class="btn" href="${esc(menuLink)}" target="_blank" rel="noopener">${p.menu_url ? "Menu ↗" : "Find menu ↗"}</a>
      ${p.website ? `<a class="btn" href="${esc(p.website)}" target="_blank" rel="noopener">Website ↗</a>` : ""}
      <span style="flex:1"></span>
      <button class="btn been-toggle ${p.been || p.visits ? "on" : ""}" id="p-been" aria-pressed="${!!(p.been || p.visits)}"
        data-tip="${p.visits ? "You've logged visits here" : p.been ? "Been here · click to undo" : "Mark that you've been, no date needed"}">${BEEN_ICON}Been</button>
      <input type="date" id="p-vdate" value="${todayIso()}" max="${todayIso()}" data-tip="Visit date">
      <button class="btn" id="p-visit">Log visit</button>
    </div>
    <div class="sub" style="margin-top:.8rem">${chips(p.tags)}</div>
    <h3>My notes</h3>
    <textarea id="p-notes" placeholder="What to order, who to bring…">${esc(p.notes && !/^Closed/.test(p.notes) ? p.notes : "")}</textarea>
    <h3>Visits <span class="r muted small">${p.visits ? `${p.visits} total · ${p.visits_90d} in 90 days` : ""}</span></h3>
    ${p.history.length ? `<table class="visits">${p.history.map((h) => `<tr><td>${dayLbl(h.date)}</td><td class="muted small">${esc(h.notes || "")}${h.sample ? ' <span class="sample">sample</span>' : ""}</td>
      <td class="r">${h.kind === "restaurant" && (h.ref_id === p.id || h.place === p.name) ? `<button class="icon small rm" data-unvisit="${h.id}" data-tip="Remove this visit" aria-label="Remove visit">✕</button>` : ""}</td></tr>`).join("")}</table>` : `<div class="empty">${p.been ? "Been, no dated visits." : "No visits yet."}</div>`}
    <h3>Details <span class="r"><button class="icon small" id="p-edit">edit</button></span></h3>
    <form id="p-form" hidden class="pform">
      <label>Name</label><input name="name" value="${esc(p.name)}">
      <label>Cuisine</label><input name="cuisine" list="p-cuis" value="${esc(p.cuisine || "")}" placeholder="e.g. thai">
      <datalist id="p-cuis">${(p.cuisines || []).map((c) => `<option value="${esc(c)}">`).join("")}</datalist>
      <label>Tags</label><div><div class="tagpick" id="p-tags"></div>
        <input id="p-newtag" placeholder="+ new tag, Enter" style="margin-top:.35rem;width:12rem"></div>
      <label>Price</label><div class="seg" id="p-price">${[1, 2, 3, 4].map((n) => `<button type="button" data-p="${n}" class="${priceSel === n ? "on" : ""}" data-tip="${PRICE_RANGE[n]}">${"$".repeat(n)}</button>`).join("")}</div>
      <label>Area</label><select name="area">${(p.areas || []).map((a) => `<option value="${a.key}" ${a.key === p.area ? "selected" : ""}>${esc(a.label)}</option>`).join("")}</select>
      <label>Address</label><div class="inline" style="margin:0"><input name="address" value="${esc(p.address || "")}" style="flex:1" placeholder="filled in from the map search"><button type="button" class="btn" id="p-find">Find</button></div>
      <label>Menu URL</label><input name="menu_url" value="${esc(p.menu_url || "")}" placeholder="https://">
      <label>Website</label><input name="website" value="${esc(p.website || "")}" placeholder="https://">
      <span></span><div class="inline"><button class="btn primary">Save</button><button type="button" class="btn ghost" id="p-cancel">Cancel</button></div>
    </form>
    <div style="margin-top:2rem"><button class="btn ghost warn" id="p-del">Remove</button></div>`, { close: () => { clearParams(); reload(); } });

  // ---- location: the branch in this place's area, or let you pick
  const showCands = async (auto) => {
    const box = $("#p-cands", body);
    box.innerHTML = `<div class="note">Searching OpenStreetMap…</div>`;
    let r;
    try { r = await api(`/api/places/${id}/locate`); }
    catch (err) { box.innerHTML = `<div class="note warn">${esc(err.message)}</div>`; if (auto) $("#p-addr", body).innerHTML = `<span class="muted">No address · ${mapsLinks(q)}</span>`; return; }
    if (auto && r.picked) return openPlace(id);  // saved automatically; redraw the map on that branch
    if (auto) $("#p-addr", body).innerHTML = `<span class="muted">No address yet · ${mapsLinks(q)}</span>`;
    box.innerHTML = r.candidates.length ? `<div class="panel cands"><div class="small" style="font-weight:650;margin-bottom:.3rem">${auto ? "Which location?" : "Pick the right location"}</div>
      <table>${r.candidates.map((c, i) => `<tr class="click" data-c="${i}"><td>${esc(c.address)}</td><td class="muted small">${esc([c.neighborhood, c.city].filter(Boolean).join(", "))}</td><td class="r muted small">${c.km != null ? c.km + " km away" : ""}</td></tr>`).join("")}</table></div>`
      : `<div class="note">No match on OpenStreetMap. Type the address under Details → edit.</div>`;
    $$("[data-c]", box).forEach((tr) => (tr.onclick = async () => {
      const c = r.candidates[+tr.dataset.c];
      await post(`/api/places/${id}/locate`, { address: c.address, lat: c.lat, lon: c.lon });
      status(`Location set: ${esc(c.address)}`);
      openPlace(id);
    }));
  };
  if (!p.address) showCands(true);
  else $("#p-wrong", body).onclick = () => showCands(false);

  // ---- edit form: tag menu, clickable price, area select, address search
  const form = $("#p-form", body);
  let allTags = false;
  const drawTags = () => {  // selected + the most-used ~20; "more" shows the rest
    const pool = (p.all_tags || []).filter((t) => !tags.has(t));
    const shown = [...tags, ...(allTags ? pool : pool.slice(0, 20))];
    $("#p-tags", body).innerHTML = shown.map((t) => `<button type="button" class="chip ${tags.has(t) ? "on" : ""}" data-t="${esc(t)}">${esc(t)}</button>`).join("")
      + (pool.length > 20 ? `<button type="button" class="icon small" id="p-moretags">${allTags ? "fewer" : `+${pool.length - 20} more`}</button>` : "");
    $$("[data-t]", body).forEach((b) => (b.onclick = () => { tags.has(b.dataset.t) ? tags.delete(b.dataset.t) : tags.add(b.dataset.t); drawTags(); }));
    const more = $("#p-moretags", body);
    if (more) more.onclick = () => { allTags = !allTags; drawTags(); };
  };
  drawTags();
  $("#p-newtag", body).onkeydown = (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const t = e.target.value.trim().toLowerCase().replace(/,/g, "");
    if (t) { tags.add(t); e.target.value = ""; drawTags(); }
  };
  $$("[data-p]", body).forEach((b) => (b.onclick = () => {
    priceSel = priceSel === +b.dataset.p ? 0 : +b.dataset.p;
    $$("[data-p]", body).forEach((x) => x.classList.toggle("on", +x.dataset.p === priceSel));
  }));
  let picked = null;
  $("#p-find", body).onclick = async () => {
    const box = $("#p-cands", body);
    await patch(`/api/places/${id}`, { area: form.area.value, name: form.name.value.trim() || p.name });
    box.innerHTML = `<div class="note">Searching…</div>`;
    try {
      const r = await api(`/api/places/${id}/locate`);
      box.innerHTML = r.candidates.length ? `<div class="panel cands"><table>${r.candidates.map((c, i) => `<tr class="click" data-fc="${i}"><td>${esc(c.address)}</td><td class="muted small">${esc([c.neighborhood, c.city].filter(Boolean).join(", "))}</td><td class="r muted small">${c.km != null ? c.km + " km" : ""}</td></tr>`).join("")}</table></div>` : `<div class="note">No match. Type it in.</div>`;
      $$("[data-fc]", box).forEach((tr) => (tr.onclick = () => { picked = r.candidates[+tr.dataset.fc]; form.address.value = picked.address; box.innerHTML = ""; }));
    } catch (err) { box.innerHTML = `<div class="note warn">${esc(err.message)}</div>`; }
  };
  $("#p-edit", body).onclick = () => { form.hidden = !form.hidden; };
  $("#p-cancel", body).onclick = () => { form.hidden = true; };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const vals = Object.fromEntries(new FormData(form).entries());
    vals.price = priceSel || null;
    vals.tags = [...tags].join(",");
    vals.cuisine = (vals.cuisine || "").trim().toLowerCase() || null;
    if (vals.address !== (p.address || "")) Object.assign(vals, picked && picked.address === vals.address ? { lat: picked.lat, lon: picked.lon } : { lat: null, lon: null });
    await patch(`/api/places/${id}`, vals);
    status("Saved.");
    openPlace(id);
  };

  $("#p-rank", body).onclick = () => rankFlow(p, $("#p-rankbox", body));
  wireReopen(body, () => openPlace(id));
  $("#p-visit", body).onclick = async () => {
    const d = $("#p-vdate", body).value || todayIso();
    await post(`/api/places/${id}/visit`, { date: d });
    status(`Visit logged · ${dayLbl(d)}`); openPlace(id);
  };
  $("#p-been", body).onclick = async () => {
    if (p.visits) return status("You've logged visits here. Remove them below to unmark.", { warn: true });
    await post(`/api/places/${id}/been`, { been: !p.been });
    openPlace(id);
  };
  $$("[data-unvisit]", body).forEach((b) => (b.onclick = async () => {
    await del(`/api/places/${id}/visits/${b.dataset.unvisit}`);
    status("Visit removed."); openPlace(id);
  }));
  $("#p-notes", body).onchange = (e) => patch(`/api/places/${id}`, { notes: e.target.value }).then(() => status("Saved."));
  $("#p-del", body).onclick = async () => { if (confirm(`Remove ${p.name}?`)) { await del(`/api/data/places/${id}`); closeDrawer(); } };
}

/** Beli-style: pick a tier, then binary-insert by "which was better?" comparisons. */
function rankFlow(p, box) {
  box.innerHTML = `<div class="panel" style="margin:.6rem 0">
    <div class="small" style="font-weight:650">How was ${esc(p.name)}?</div>
    <div class="tierbtns">
      <button data-tier="liked" style="--tc:var(--tier-liked)"><i></i>I liked it</button>
      <button data-tier="fine" style="--tc:var(--tier-fine)"><i></i>It was fine</button>
      <button data-tier="disliked" style="--tc:var(--tier-disliked)"><i></i>I didn't like it</button>
    </div>
    <label class="small muted"><input type="checkbox" id="rk-visit"> Also log a visit on <input type="date" id="rk-date" value="${todayIso()}" max="${todayIso()}"></label>
    <div class="small muted">You'll compare it only with places you've ranked yourself, not the samples.</div>
  </div>`;
  $("#rk-date", box).onchange = () => ($("#rk-visit", box).checked = true);
  $$("[data-tier]", box).forEach((b) => (b.onclick = async () => {
    const tier = b.dataset.tier, visit = $("#rk-visit", box).checked, date = $("#rk-date", box).value || todayIso();
    const list = await api(`/api/rank/list?tier=${tier}&exclude=${p.id}`);
    let lo = 0, hi = list.length, step = 0;
    const total = Math.max(1, Math.ceil(Math.log2(list.length + 1)));
    const finish = async (index) => {
      const r = await post("/api/rank", { place_id: p.id, tier, index, visit, date });
      status(`${esc(p.name)} → ${r.score.toFixed(1)}`);
      openPlace(p.id);
    };
    const ask = () => {
      if (lo >= hi) return finish(lo);
      const mid = (lo + hi) >> 1, other = list[mid];
      step++;
      box.innerHTML = `<div class="panel" style="margin:.6rem 0">
        <div class="inline" style="justify-content:space-between;margin:0"><span class="small" style="font-weight:650">Which did you like more?</span><span class="small muted">${step} / ~${total}</span></div>
        <div class="progress"><i style="width:${Math.min(100, (100 * (step - 1)) / total)}%"></i></div>
        <div class="vs">
          <button class="pick" data-pick="new"><b>${esc(p.name)}</b><span class="small muted">${esc(p.cuisine || "")}</span></button>
          <span class="or">or</span>
          <button class="pick" data-pick="old"><b>${esc(other.name)}</b><span class="small muted">${esc([other.cuisine, other.area_label].filter(Boolean).join(" · "))} · ${other.score?.toFixed(1) ?? ""}</span></button>
        </div>
        <div class="inline" style="justify-content:center"><button class="btn ghost" data-pick="tie">Too close to call</button></div>
      </div>`;
      $$("[data-pick]", box).forEach((x) => (x.onclick = () => {
        if (x.dataset.pick === "new") hi = mid;
        else if (x.dataset.pick === "old") lo = mid + 1;
        else return finish(mid);
        ask();
      }));
    };
    ask();
  }));
}

// ================================================================ grab & go + tastes

function renderGrab(box, d) {
  grabMeal = grabMeal || mealNow();
  box.innerHTML = `<div class="inline"><span class="small muted">Log as</span><select id="gm">${["breakfast", "lunch", "dinner", "snack"].map((m) => `<option ${m === grabMeal ? "selected" : ""}>${m}</option>`).join("")}</select>
      <span class="small muted">· Trader Joe's numbers are approximate (~)</span></div>
    <div class="grid2 even">${d.foods.map((g) => `<div><div class="group-h">${esc(g.category)} <span class="n">${g.items.length}</span></div>
      <table>${g.items.map((f) => `<tr><td class="kind k-meal"></td><td>${esc(f.name)}<div class="muted small">${esc(f.serving || "")}${f.frozen ? " · frozen" : ""}</div></td>
        <td class="r small">${f.calories}${f.approx ? "~" : ""} cal</td><td class="r small">${f.protein_g}g</td>
        <td class="r"><button class="btn" data-amt="${f.id}">+ Log</button></td></tr>
        <tr class="amtrow" id="amt-${f.id}" hidden><td></td><td colspan="4"></td></tr>`).join("")}</table></div>`).join("")}</div>`;
  $("#gm", box).onchange = (e) => (grabMeal = e.target.value);
  const foods = Object.fromEntries(d.foods.flatMap((g) => g.items).map((f) => [f.id, f]));
  $$("[data-amt]", box).forEach((b) => (b.onclick = () => {
    const f = foods[b.dataset.amt], row = $(`#amt-${f.id}`, box), cell = row.lastElementChild;
    if (!row.hidden) { row.hidden = true; return; }
    $$(".amtrow", box).forEach((r) => (r.hidden = true));
    const sv = parseServing(f.serving);
    cell.innerHTML = `<div class="inline amt">
      <span class="step"><button data-d="-1" aria-label="less">−</button><input id="amt-v" type="number" min="0" step="${sv.step}" value="${sv.n}"><button data-d="1" aria-label="more">+</button></span>
      <span class="small">${esc(sv.unit)}</span><span class="small muted" id="amt-calc"></span><span style="flex:1"></span>
      <button class="btn primary" id="amt-go">Log</button></div>`;
    row.hidden = false;
    const inp = $("#amt-v", cell);
    const calc = () => {
      const k = (+inp.value || 0) / sv.n;
      $("#amt-calc", cell).textContent = `= ${Math.round(k * 100) / 100} serving · ${Math.round(f.calories * k)} cal · ${Math.round(f.protein_g * k)}g protein`;
    };
    $$("[data-d]", cell).forEach((x) => (x.onclick = () => { inp.value = Math.max(0, Math.round(((+inp.value || 0) + +x.dataset.d * sv.step) * 100) / 100); calc(); }));
    inp.oninput = calc;
    calc();
    inp.select();
    const go = async () => {
      const k = (+inp.value || 0) / sv.n;
      if (!k) return;
      await post("/api/actions", { actions: [{ type: "log_food", title: f.name, servings: Math.round(k * 1000) / 1000, meal: grabMeal }] });
      status(`Logged ${esc(inp.value)} ${esc(sv.unit)} of ${esc(f.name)}.`);
      reload();
    };
    $("#amt-go", cell).onclick = go;
    inp.onkeydown = (e) => { if (e.key === "Enter") go(); };
  }));
}

/** "7 pieces" -> {n: 7, unit: "pieces", step: 1}; "3/4 cup" -> {n: .75, unit: "cup", step: .25}; else servings. */
function parseServing(s) {
  const m = (s || "").match(/^~?\s*(\d+(?:\.\d+)?|\d+\/\d+)\s*([a-z][^()]*?)\s*(?:\(.*\))?$/i);
  if (!m) return { n: 1, unit: "serving", step: 0.5 };
  const n = m[1].includes("/") ? m[1].split("/").reduce((a, b) => a / b) : +m[1];
  const unit = m[2].trim();
  const countable = /piece|meatball|egg|dumpling|nugget|strip|patt|slice|bar|tray|pouch|can|wrap|taco/i.test(unit);
  return { n, unit, step: countable ? 1 : n >= 2 ? 1 : 0.25 };
}

async function renderTastes(box, d) {
  box.innerHTML = `<div class="grid2 even">
      <div class="panel"><h3>Taste map <span class="r muted small" id="tm-badge"></span></h3><div class="chartbox" id="c-taste"></div>
        <div class="note" id="tm-lean"></div></div>
      <div class="panel"><h3>By cuisine <span class="r muted small">from your ranks, visits and recipes</span></h3><div class="chartbox" id="c-lean"></div></div>
    </div><div id="taste-lists" style="margin-top:1.2rem"></div>`;
  renderTasteLists($("#taste-lists", box), d);
  const t = await api("/api/taste");
  $("#tm-badge", box).innerHTML = sampleBadge(t.sample);
  if (!t.points.length) {
    $("#c-taste", box).innerHTML = `<div class="empty">Rank a few restaurants or log recipes and your map fills in.</div>`;
    return;
  }
  $("#tm-lean", box).innerHTML = `<b>${esc(t.leaning)}</b> · filled = you like it, hollow = so-so, dashed = not for you · dashed line = how you've moved by month. Positions are rough judgment calls (like a whisky flavour map), not measurements.`;
  chart($("#c-taste", box), tasteMap, t);
  chart($("#c-lean", box), leanBars, t);
}

function renderTasteLists(box, d) {
  const by = (c) => d.tastes.filter((t) => t.category === c);
  const list = (items, empty) => items.length ? `<table>${items.map((t) => `<tr><td>${esc(t.name)}${t.details ? `<div class="muted small">${esc(t.details)}</div>` : ""}</td><td class="r"><button class="icon" data-del="interests/${t.id}">✕</button></td></tr>`).join("")}</table>` : `<div class="empty">${empty}</div>`;
  box.innerHTML = `<div class="grid3">
    <div><h3>Cuisines you like</h3>${list(by("cuisine"), "Say “I love Thai food”.")}</div>
    <div><h3>Foods you like</h3>${list(by("food"), "Say “I like salmon”.")}</div>
    <div><h3>Avoid</h3>${list(by("dislike"), "Say “I don't like mushrooms”.")}</div></div>
    <div class="note">These steer recipe and restaurant picks.</div>`;
  $$("[data-del]", box).forEach((b) => (b.onclick = async () => { await del("/api/data/" + b.dataset.del); reload(); }));
}
