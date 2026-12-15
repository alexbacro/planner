import { $, $$, api, esc, post, status } from "../core.js";

// [key, label, help shown on hover/focus]
const SECTIONS = [
  ["Sleep", [
    ["sleep_hours", "Sleep goal (hours)", "How long you want to be asleep. Wake time = when you go to bed + fall-asleep buffer + this."],
    ["fall_asleep_min", "Fall-asleep buffer (min)", "Time between getting in bed and actually being asleep. Added before the sleep goal starts counting."],
    ["target_bedtime", "Target bedtime", "Used for the Tonight tile and the shaded band on the sleep charts. HH:MM, 24-hour."],
    ["prep_min", "Wake before a fixed event (min)", "If something fixed is on the calendar in the morning, wake at least this long before it, even if that means less sleep."],
    ["commute_downtown_min", "Extra if it's downtown (min)", "Added to the prep time when the fixed event isn't near home."],
    ["latest_wake", "Latest wake cap", "Optional, e.g. 09:30, so weekends don't drift. Leave blank for pure 8 hours."],
  ]],
  ["Schedule", [
    ["day_end", "Don't schedule after", "The planner won't put anything after this time. HH:MM."],
    ["home_area", "Home area", "Where you live (hyde_park). Events elsewhere get travel time and change restaurant picks."],
  ]],
  ["Fitness", [
    ["workout_interval_days", "Workout every N days", "2 = every other day. The rotation moves on each time you log a session."],
    ["workout_time", "Preferred workout time", "Where the planner tries to place workouts, and where planned splits show in Week."],
    ["workout_duration_min", "Workout length (min)", "Base length. Per-split extras (legs + stretch) are added on top."],
    ["gym", "Gym", "Optional. Shown as the workout location."],
  ]],
  ["Food", [
    ["body_weight_lb", "Body weight (lb)", "Used for the protein target."],
    ["protein_g_per_lb", "Protein (g per lb)", "1.0 is the common lifting target. 150 lb × 1.0 = 150 g/day."],
    ["calorie_target", "Calories per day", "Daily target for the Food meter. Bump it up if you're trying to gain."],
    ["cook_days_per_week", "Cook nights per week", "Dinner suggestions lean to cooking until you hit this, then to eating out."],
    ["new_recipe_every_days", "Try something new every N days", "How often a recipe you haven't made gets nudged into suggestions."],
    ["staple_repeat_gap_days", "Min days between repeats", "Keeps the same staple from being suggested two nights in a row."],
  ]],
  ["Language", [
    ["llm_engine", "Engine", "auto = local model if oMLX is open, then Claude if signed in, then simple rules. Or force local, claude or rules."],
    ["local_llm_model", "Local model", "oMLX model id (no org prefix). The default is the fast one."],
  ]],
  ["Alarm device", [
    ["alarm_device", "Device", "lametric, webhook, or blank for none. The iPhone alarm is always set as a backup."],
    ["lametric_ip", "LaMetric IP", "Find it in the LaMetric app → device → Wi-Fi."],
    ["lametric_api_key", "LaMetric API key", "From developer.lametric.com → Devices. Stays on this Mac."],
    ["lametric_widget_id", "LaMetric clock widget id", "From the device's local API (see docs)."],
    ["alarm_webhook_url", "Webhook URL", "Gets a POST with the wake time, for any other clock or automation."],
  ]],
];
const CHOICES = { llm_engine: ["auto", "local", "claude", "rules"], alarm_device: ["", "lametric", "webhook"] };

export default async function settings(el) {
  const [s, sample] = await Promise.all([api("/api/settings"), api("/api/sample")]);
  const plan = s.workout_plan || {}, extra = s.workout_extra_min || {};
  const field = (k, v) => CHOICES[k]
    ? `<select id="s-${k}" name="${k}">${CHOICES[k].map((c) => `<option value="${c}" ${String(v ?? "") === c ? "selected" : ""}>${c || "none"}</option>`).join("")}</select>`
    : `<input id="s-${k}" name="${k}" value="${esc(v ?? "")}">`;
  el.innerHTML = `
    <div class="grid2">
      <form class="settings" id="sf">
        ${SECTIONS.map(([title, rows]) => `<div class="sec"><h3>${title}</h3>
          ${rows.map(([k, l, help]) => `<div class="setrow"><label for="s-${k}">${esc(l)}</label>${field(k, s[k])}<div class="help">${esc(help)}</div></div>`).join("")}</div>`).join("")}
        <div class="inline"><button class="btn primary" type="submit">Save</button><span id="sf-out" class="muted small"></span></div>
      </form>
      <div>
        <h3>Status</h3>
        <div class="note">Local model (oMLX): <b>${s._engines.local ? "running ✓" : "not running (open oMLX.app)"}</b></div>
        <h3>iPhone Shortcut</h3>
        <div class="note">POST <code>http://${location.hostname === "127.0.0.1" || location.hostname === "localhost" ? "&lt;your-mac&gt;.local" : esc(location.hostname)}:${location.port || 8765}/api/sleep/start</code><br>
          header <code>X-Token: ${esc(s.api_token)}</code> · see docs/IPHONE_SHORTCUT.md</div>
        <h3>Sample data</h3>
        <div class="note">${sample.loaded ? `Loaded: ${sample.sleep} nights, ${sample.workouts} workouts, ${sample.interests} activities, ${sample.history} history rows, ${sample.ranked} ranked restaurants. Anything you edit or log yourself is kept when you clear it.` : "Not loaded. Fills the charts with two weeks of made-up history."}</div>
        <div class="inline"><button class="btn" id="smp-load">${sample.loaded ? "Reload sample data" : "Load sample data"}</button>${sample.loaded ? `<button class="btn" id="smp-clear">Clear sample data</button>` : ""}</div>
        <h3>Workout plan</h3>
        <div class="note">One exercise per line: <code>sets | exercise | note</code>. 0 sets = not counted (stretching).</div>
        ${s.workout_split.map((k) => `<div class="setrow" style="grid-template-columns:6rem 1fr;align-items:start"><label>${k === "shoulders_arms" ? "Sharms" : k[0].toUpperCase() + k.slice(1)}
            <div class="small muted">+<input data-extra="${k}" value="${esc(extra[k] ?? 0)}" style="width:3rem"> min</div></label>
          <textarea data-plan="${k}" style="min-height:${(plan[k] || []).length * 1.5 + 1.5}rem;font-family:var(--mono);font-size:.82rem">${esc((plan[k] || []).map((x) => `${x[0]} | ${x[1]}${x[2] ? " | " + x[2] : ""}`).join("\n"))}</textarea></div>`).join("")}
        <div class="inline"><button class="btn primary" id="plan-save">Save plan</button></div>
      </div>
    </div>`;

  $("#sf", el).onsubmit = async (e) => {
    e.preventDefault();
    await post("/api/settings", Object.fromEntries(new FormData(e.target).entries()));
    $("#sf-out", el).textContent = "Saved.";
  };
  $("#plan-save", el).onclick = async () => {
    const wp = {}, ex = {};
    $$("[data-plan]", el).forEach((t) => {
      wp[t.dataset.plan] = t.value.split("\n").map((l) => l.split("|").map((x) => x.trim())).filter((p) => p[1] || p[0])
        .map(([sets, name, note]) => (isNaN(+sets) ? [3, sets, name || ""] : [+sets, name || "", note || ""]));
    });
    $$("[data-extra]", el).forEach((i) => (ex[i.dataset.extra] = +i.value || 0));
    await post("/api/settings", { workout_plan: wp, workout_extra_min: ex });
    status("Workout plan saved.");
  };
  $("#smp-load", el).onclick = async () => { await post("/api/sample/load"); status("Sample data loaded."); settings(el); };
  const c = $("#smp-clear", el);
  if (c) c.onclick = async () => { await post("/api/sample/clear"); status("Sample data cleared."); settings(el); };
}
