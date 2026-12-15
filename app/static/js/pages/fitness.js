import { $, $$, api, del, esc, go, post, sampleBadge, dayLbl, status } from "../core.js";
import { adherenceBars, chart, feelLine, fitnessCalendar, setsMultiples } from "../charts.js";

// Logging state survives tab switches and re-renders until you log (or reset).
let view = null;          // split being previewed in the log panel
let drafts = {};          // split -> [{name, sets, note, on, keep, isNew, muscle}]
const open = new Set();   // expanded rows in Recent
const FEEL = ["", "rough", "meh", "ok", "good", "great"];

const draftFor = (f, k) => (drafts[k] ||= (f.plans[k] || []).map((x) => ({ ...x, on: true })));

export default async function fitness(el) {
  const f = await api("/api/fitness/stats");
  const st = f.status, p = f.protein;
  const order = f.splits, L = f.labels;
  if (!view || !order.includes(view)) view = st.next_split;
  const pPct = Math.min(100, Math.round((100 * p.protein_g) / Math.max(1, p.protein_target)));
  const planTable = (k) => `<table>${(f.plans[k] || []).map((x) => `<tr><td class="kind k-workout"></td><td class="t">${x.sets ? x.sets + "×" : "—"}</td><td>${esc(x.name)}${x.note ? `<div class="muted small">${esc(x.note)}</div>` : ""}</td></tr>`).join("")}</table>`;
  const sampleTag = f.sample ? ' <span class="sample">sample</span>' : "";

  el.innerHTML = `
    <div class="tiles" style="--n:5">
      <div class="tile k-workout"><div class="k">Next</div><div class="v">${esc(st.next_label)}</div>
        <div class="s">${st.done_today ? `${esc(L[st.done_today_split] || "")} done today ✓` : st.due_today ? `due today · ${st.duration_min}m` : "due " + dayLbl(st.due)}</div></div>
      <div class="tile k-workout" data-tip="Consecutive weeks with at least ${Math.floor(f.target_per_week)} sessions (this week counts once you hit it)">
        <div class="k">Streak${sampleTag}</div><div class="v">${f.streak_weeks}<small> weeks</small></div><div class="s">goal ${f.target_per_week}/week · every ${st.interval_days}d</div></div>
      <div class="tile k-workout"><div class="k">Last 30 days${sampleTag}</div><div class="v">${f.sessions_30d}<small> sessions</small></div>
        <div class="s">${f.feel_30d ? `felt ${f.feel_30d}/5 on average` : ""}</div></div>
      <div class="tile k-workout" data-tip="Least recently trained goes next. Doing a split out of order moves it to the back of the line.">
        <div class="k">Rotation</div><div class="v" style="font-size:1.05rem;margin-top:.35rem">${st.queue.map((k, i) => i === 0 ? `<b>${esc(L[k])}</b>` : `<span class="muted">${esc(L[k])}</span>`).join(" → ")}</div></div>
      <div class="tile link k-meal" id="to-food" data-tip="Open Food"><div class="k">Protein today</div><div class="v">${p.protein_g}<small> / ${p.protein_target}g</small></div>
        <div class="meter"><i style="width:${pPct}%"></i></div></div>
    </div>
    ${st.suggestion ? `<div class="note">${esc(st.suggestion.text)} <button class="btn" id="fit-sugg">Apply</button></div>` : ""}

    <div class="grid2">
      <div class="panel" id="logp"></div>
      <div class="panel">
        <h3>Consistency ${sampleBadge(f.sample)} <span class="r muted small">26 weeks · letter = split</span></h3>
        <div class="chartbox" id="c-cal"></div>
      </div>
    </div>

    <div class="panel" style="margin-top:1.2rem">
      <h3>Weekly sets per muscle ${sampleBadge(f.sample)} <span class="r muted small">from what you logged (plan if not) · shaded = 10–20 sets/week growth range · dashed = this week so far</span></h3>
      <div class="chartbox" id="c-sets"></div>
    </div>

    <div class="grid2 even" style="margin-top:1.2rem">
      <div class="panel"><h3>Sessions per week ${sampleBadge(f.sample)} <span class="r muted small">outlined = skipped</span></h3><div class="chartbox" id="c-adh"></div></div>
      <div class="panel"><h3>How it felt ${sampleBadge(f.sample)} <span class="r muted small">weekly average</span></h3><div class="chartbox" id="c-feel"></div></div>
    </div>

    <h3>Split</h3>
    <div class="grid3" style="grid-template-columns:repeat(${order.length},1fr)">${order.map((k) => `<div>
      <div class="small" style="font-weight:650;margin-bottom:.3rem">${k === st.next_split ? "→ " : ""}${esc(L[k])} <span class="muted">· ${f.durations[k]}m</span></div>${planTable(k)}</div>`).join("")}</div>
    <div class="note">The standing plan lives in <a href="#settings">Settings → Workout plan</a>. Changes while logging only apply to that session unless you tick “keep in plan”.</div>

    <h3>Recent <span class="r muted small">click a session to see what was done</span></h3>
    ${f.recent.length ? `<table class="recent">${f.recent.map((w) => `<tr class="click" data-w="${w.id}">
      <td class="kind k-workout"></td><td style="width:9rem">${dayLbl(w.date)}</td><td>${esc(L[w.split] || w.split)}${w.sample ? ' <span class="sample">sample</span>' : ""}</td>
      <td class="muted small">${esc(w.status === "done" ? `${w.exercises.length} exercises · ${w.exercises.reduce((a, x) => a + (x.sets || 0), 0)} sets` : w.status)}</td>
      <td class="small">${w.feel ? `felt ${w.feel}/5` : ""}</td>
      <td class="r"><span class="muted small caret">${open.has(w.id) ? "▾" : "▸"}</span> <button class="icon" data-del="${w.id}" title="Delete this session">✕</button></td></tr>
      ${open.has(w.id) ? `<tr class="sub"><td></td><td colspan="5">${w.exercises.length ? `<div class="exlist">${w.exercises.map((x) => `<span><b>${x.sets ? x.sets + "×" : "—"}</b> ${esc(x.name)}${x.note ? ` <i class="muted">${esc(x.note)}</i>` : ""}</span>`).join("")}</div>` : ""}
        <div class="muted small">${w.logged ? "as logged" : w.status === "done" ? "no details logged — showing the plan for that split" : ""}${w.notes && w.notes !== "skipped" ? ` · “${esc(w.notes)}”` : ""}</div></td></tr>` : ""}`).join("")}</table>`
      : `<div class="empty">No sessions yet.</div>`}`;

  renderLog($("#logp", el), f, el);
  chart($("#c-cal", el), fitnessCalendar, f);
  chart($("#c-sets", el), setsMultiples, f);
  chart($("#c-adh", el), adherenceBars, f);
  chart($("#c-feel", el), feelLine, f);

  $("#to-food", el).onclick = () => go("food");
  if (st.suggestion) $("#fit-sugg", el).onclick = async () => { await post("/api/actions", { actions: [st.suggestion.action] }); fitness(el); };
  $$("[data-w]", el).forEach((r) => (r.onclick = (e) => {
    if (e.target.closest("[data-del]")) return;
    const id = +r.dataset.w;
    open.has(id) ? open.delete(id) : open.add(id);
    fitness(el);
  }));
  $$("[data-del]", el).forEach((b) => (b.onclick = async () => {
    await del("/api/data/workouts/" + b.dataset.del);
    status("Session deleted. Today and the rotation are updated.");
    fitness(el);
  }));
}

/** The log panel: preview any split, adjust sets, add exercises, then Log. */
function renderLog(box, f, el) {
  const st = f.status, L = f.labels, k = view;
  const rows = draftFor(f, k);
  const isNext = k === st.next_split;
  const outOfOrder = !isNext && !st.done_today;
  const lib = f.library || [];
  const totalSets = rows.filter((r) => r.on).reduce((a, r) => a + (r.sets || 0), 0);

  box.innerHTML = `
    <h3>Log a session <span class="r"><button class="icon" id="ex-add" title="Add an exercise" aria-label="Add an exercise" style="font-size:1.1rem">＋</button></span></h3>
    <div class="seg" id="split-seg" style="margin-bottom:.5rem">${f.splits.map((s) => `<button data-v="${s}" class="${s === k ? "on" : ""}">${esc(L[s])}${s === st.next_split ? " ·" : ""}</button>`).join("")}</div>
    <div class="small muted" style="margin-bottom:.4rem">${isNext ? `Up next · ${f.durations[k]}m` : `${f.durations[k]}m`}${outOfOrder ? ` · out of order: ${esc(L[st.next_split])} stays next` : ""} · ${totalSets} sets</div>
    <table class="logt">${rows.map((r, i) => `<tr class="${r.on ? "" : "off"}">
      <td class="kind k-workout"></td>
      <td style="width:1.6rem"><input type="checkbox" data-on="${i}" ${r.on ? "checked" : ""} aria-label="did ${esc(r.name)}"></td>
      <td style="width:6.2rem"><span class="step"><button data-dec="${i}" aria-label="fewer sets">−</button><b>${r.sets || 0}</b><button data-inc="${i}" aria-label="more sets">+</button></span></td>
      <td>${esc(r.name)}${r.isNew ? ' <span class="chip">new</span>' : ""}<div class="muted small">${esc(r.note || "")}${r.keep ? `${r.note ? " · " : ""}keeps in ${esc(L[k])} plan` : ""}</div></td>
      <td class="r">${r.isNew ? `<button class="icon" data-rm="${i}" title="Remove">✕</button>` : ""}</td></tr>`).join("")}</table>
    <form id="ex-form" class="exform" hidden>
      <input name="name" list="ex-lib" placeholder="Exercise (e.g. Cable fly)" required autocomplete="off">
      <datalist id="ex-lib">${lib.map((x) => `<option value="${esc(x.name)}">${esc([x.split ? L[x.split] || x.split : "", x.note].filter(Boolean).join(" · "))}</option>`).join("")}</datalist>
      <input name="sets" type="number" min="0" max="20" value="3" aria-label="sets" style="width:4rem">
      <input name="note" placeholder="Note (optional)" style="flex:1;min-width:8rem">
      <select name="muscle" aria-label="main muscle"><option value="">muscle…</option>${f.muscles.map((m) => `<option>${m}</option>`).join("")}</select>
      <label class="small"><input type="checkbox" name="keep"> keep in ${esc(L[k])} plan</label>
      <button class="btn">Add</button>
    </form>
    <div class="inline" style="margin-top:.8rem">
      <select id="feel" aria-label="How it felt"><option value="">felt…</option>${[5, 4, 3, 2, 1].map((n) => `<option value="${n}">${n} ${FEEL[n]}</option>`).join("")}</select>
      <input id="w-notes" placeholder="Session notes" style="flex:1;min-width:8rem">
      <button class="btn ghost" id="w-skip" title="Mark ${esc(L[st.next_split])} as skipped (rotation doesn't advance)">Skipped</button>
      <button class="btn primary" id="w-log">Log ${esc(L[k])}</button>
    </div>
    ${st.done_today ? `<div class="note">${esc(L[st.done_today_split])} is already logged today. Logging again adds a second session.</div>` : ""}`;

  const rerender = () => renderLog(box, f, el);
  $$("[data-v]", box).forEach((b) => (b.onclick = () => { view = b.dataset.v; rerender(); }));
  $$("[data-on]", box).forEach((c) => (c.onchange = () => { rows[+c.dataset.on].on = c.checked; rerender(); }));
  $$("[data-inc]", box).forEach((b) => (b.onclick = () => { const r = rows[+b.dataset.inc]; r.sets = Math.min(20, (r.sets || 0) + 1); r.on = true; rerender(); }));
  $$("[data-dec]", box).forEach((b) => (b.onclick = () => { const r = rows[+b.dataset.dec]; r.sets = Math.max(0, (r.sets || 0) - 1); rerender(); }));
  $$("[data-rm]", box).forEach((b) => (b.onclick = () => { rows.splice(+b.dataset.rm, 1); rerender(); }));

  const form = $("#ex-form", box);
  $("#ex-add", box).onclick = () => { form.hidden = !form.hidden; if (!form.hidden) form.name.focus(); };
  form.name.oninput = () => {  // autofill sets/note/muscle from the library
    const hit = lib.find((x) => x.name.toLowerCase() === form.name.value.trim().toLowerCase());
    if (hit) { if (hit.sets) form.sets.value = hit.sets; if (hit.note && !form.note.value) form.note.value = hit.note; if (hit.muscle) form.muscle.value = hit.muscle; }
  };
  form.onsubmit = (e) => {
    e.preventDefault();
    const name = form.name.value.trim();
    if (!name) return;
    const existing = rows.find((r) => r.name.toLowerCase() === name.toLowerCase());
    const vals = { sets: +form.sets.value || 0, note: form.note.value.trim(), muscle: form.muscle.value || null, keep: form.keep.checked };
    if (existing) Object.assign(existing, { ...vals, note: vals.note || existing.note, on: true });
    else rows.push({ name: name[0].toUpperCase() + name.slice(1), ...vals, on: true, isNew: true });
    rerender();
    $("#ex-form", box).hidden = false;
    $("#ex-form", box).name.focus();
  };

  $("#w-log", box).onclick = async () => {
    const detail = rows.filter((r) => r.on).map(({ name, sets, note, muscle, keep }) => ({ name, sets, note, muscle, keep }));
    await post("/api/actions", { actions: [{ type: "log_workout", split: k, detail, feel: +$("#feel", box).value || null, notes: $("#w-notes", box).value.trim() || null }] });
    status(`${esc(L[k])} logged.${detail.some((d) => d.keep) ? " Plan updated." : ""}`);
    drafts = {}; view = null;
    fitness(el);
  };
  $("#w-skip", box).onclick = async () => {
    await post("/api/actions", { actions: [{ type: "log_workout", split: st.next_split, notes: "skipped" }] });
    status("Logged as skipped.");
    drafts = {}; view = null;
    fitness(el);
  };
}
