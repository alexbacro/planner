import { $, $$, api, del, esc, hrs, post, sampleBadge, t12, dayLbl } from "../core.js";
import { chart, cycleTimeline, debtChart, durationBars, sleepWindows } from "../charts.js";

export default async function sleep(el) {
  const [s, alarms, today] = await Promise.all([api("/api/sleep/stats"), api("/api/data/alarms"), api("/api/today")]);
  const bt = today.sleep.bedtime, tm = today.sleep.tomorrow;
  const last = s.nights[s.nights.length - 1];
  const debtWord = s.debt == null ? "" : s.debt < 5 ? "low" : s.debt <= 10 ? "noticeable" : "high";
  const t = s.tonight;
  const aligned = t.cycles.length ? t.cycles[t.cycles.length - 1] : null;

  el.innerHTML = `
    <div class="tiles" style="--n:5">
      <div class="tile k-sleep"><div class="k">Tonight</div>
        <div class="v">${bt ? (bt.bed === "now" ? "Bed now" : "Bed by " + esc(bt.bed)) : "—"}</div>
        <div class="s">${bt ? `→ wake ${esc(bt.wake)} · ${hrs(bt.hours)}` : ""}${tm ? ` · ${esc(tm.event)}` : ""}</div></div>
      <div class="tile k-sleep"><div class="k">Last night</div>
        <div class="v">${last ? hrs(last.hours) : "—"}</div>
        <div class="s">${last ? `${t12(last.start)} → ${t12(last.wake)}${last.rating ? ` · ★${last.rating}` : ""}` : "nothing logged"}</div></div>
      <div class="tile k-sleep"><div class="k">7-night average</div>
        <div class="v">${s.avg7 != null ? hrs(s.avg7) : "—"}<small> / ${s.need}h</small></div>
        <div class="s">${s.avg_bed ? `bed ~${esc(s.avg_bed)} · up ~${esc(s.avg_wake)}` : ""}</div></div>
      <div class="tile k-sleep" data-tip="Weighted shortfall over the last 14 nights (last night counts most). Approximate: modeled on RISE, whose exact weights aren't public.">
        <div class="k">Sleep debt</div>
        <div class="v">${s.debt != null ? hrs(s.debt) : "—"}</div>
        <div class="s">${s.debt != null ? `${debtWord} · approx.` : "needs ~5 nights"}</div></div>
      <div class="tile k-sleep" data-tip="How often you were in the same state (asleep/awake) at the same clock time as the night before, averaged over the last 4 nights. WHOOP-style.">
        <div class="k">Consistency</div>
        <div class="v">${s.consistency != null ? s.consistency + "%" : "—"}</div>
        <div class="s">${s.bedtime_sd_min != null ? `bedtime varies ±${s.bedtime_sd_min}m` : ""}</div></div>
    </div>

    <div class="panel">
      <h3>Tonight <span class="r muted small">estimated · 90-minute cycles${aligned ? ` · the ${esc(aligned.label)} cycle end is the closest to your alarm` : ""}</span></h3>
      <div class="chartbox" id="c-cycles"></div>
      <div class="inline" style="margin-top:.6rem">
        <span class="small muted">If I go to sleep at</span><input type="time" id="sp-at" value="${esc(s.target_bedtime)}">
        <span id="sp-out" class="small"></span>
        <span style="flex:1"></span>
        <button class="btn" id="sp-start" data-tip="Your iPhone Sleep Focus shortcut normally does this">Start sleep now</button>
        <span id="sp-start-out" class="small muted"></span>
      </div>
      ${tm ? `<div class="note">Tomorrow: <b>${esc(tm.event)}</b> → wake by ${esc(tm.wake_label)} → asleep by ${esc(tm.bed_label)}.</div>` : ""}
    </div>

    <div class="grid2 even" style="margin-top:1.2rem">
      <div class="panel">
        <h3>Sleep windows ${sampleBadge(s.sample)} <span class="r muted small">last 2 weeks · shaded = target bedtime</span></h3>
        <div class="chartbox" id="c-windows"></div>
      </div>
      <div>
        <div class="panel">
          <h3>Hours asleep ${sampleBadge(s.sample)} <span class="r muted small">dashed bars = target wake (not logged)</span></h3>
          <div class="chartbox" id="c-dur"></div>
          ${s.best_rated_hours ? `<div class="note">Your mornings rate best after about <b>${hrs(s.best_rated_hours)}</b>.</div>` : ""}
        </div>
        <div class="panel">
          <h3>Sleep debt ${sampleBadge(s.sample)} <span class="r muted small">approximate</span></h3>
          <div class="chartbox" id="c-debt"></div>
        </div>
      </div>
    </div>

    <div class="grid2 even" style="margin-top:1.2rem">
      <div>
        <h3>Hard alarms <span class="r muted small">always win over the 8h rule</span></h3>
        ${alarms.length ? `<table>${alarms.map((a) => `<tr><td class="kind k-sleep"></td><td class="t">${dayLbl(a.date)} ${t12(a.time)}</td><td>${esc(a.label || "")}</td><td class="r"><button class="icon" data-del="alarms/${a.id}">✕</button></td></tr>`).join("")}</table>`
          : `<div class="empty">None. Say “wake me at 6:30 friday for the interview”.</div>`}
      </div>
      <div>
        <h3>Nights</h3>
        <table><tr><th>Night</th><th>Asleep</th><th>Woke</th><th class="r">Hours</th><th class="r">★</th><th>Why</th></tr>
        ${s.nights.slice().reverse().slice(0, 10).map((n) => `<tr><td>${dayLbl(n.night)}</td><td class="t">${t12(n.start)}</td><td class="t">${t12(n.wake)}${n.est ? "*" : ""}</td>
          <td class="r">${hrs(n.hours)}</td><td class="r">${n.rating ?? ""}</td><td class="muted small">${esc(/h sleep$/.test(n.reason || "") ? "" : n.reason)}</td></tr>`).join("")}</table>
        ${s.nights.some((n) => n.est) ? `<div class="note">* target wake; actual wake wasn't logged.</div>` : ""}
      </div>
    </div>`;

  chart($("#c-cycles", el), cycleTimeline, t);
  chart($("#c-windows", el), sleepWindows, s);
  chart($("#c-dur", el), durationBars, s);
  chart($("#c-debt", el), debtChart, s);

  const preview = async () => {
    const r = await api("/api/sleep/preview?at=" + $("#sp-at", el).value);
    $("#sp-out", el).innerHTML = `→ wake <b>${esc(r.wake_label)}</b> · ${hrs(r.hours)}${r.short ? ` · <span class="warn">${esc(r.reason)}</span>` : ""}`;
  };
  $("#sp-at", el).onchange = preview;
  preview();
  $("#sp-start", el).onclick = async () => {
    const r = await post("/api/sleep/start");
    $("#sp-start-out", el).innerHTML = `alarm ${esc(r.wake_label)} · ${esc(r.reason)}`;
  };
  $$("[data-del]", el).forEach((b) => (b.onclick = async () => { await del("/api/data/" + b.dataset.del); sleep(el); }));
}
