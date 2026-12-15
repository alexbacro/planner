// Event drawer: open any calendar block in place (Week grid, Today schedule) to mark it, move it or edit it.
import { $, closeDrawer, dayLbl, drawer, esc, go, kindOf, patch, post, status, t12 } from "./core.js";

/** Where an event "lives" in the app, as [tab, params]: shown as a link in the drawer. */
export function targetFor(e) {
  if (e.kind === "workout") return ["fitness"];
  if (e.kind === "meal") return ["food", e.ref_type === "recipe" ? { recipe: e.ref_id } : e.ref_type === "place" ? { place: e.ref_id } : {}];
  if (e.kind === "activity") return ["activities", e.ref_type === "interest" ? { interest: e.ref_id } : {}];
  return null;
}
const TAB = { fitness: "Fitness", food: "Food", activities: "Activities" };
const KIND_LABEL = { event: "Fixed", task: "Task", workout: "Workout", meal: "Meal", activity: "Activity", sleep: "Sleep" };
const hhmm = (iso) => (iso ? iso.slice(11, 16) : "");

/** Open the drawer for event `e` (a row from /api/week or /api/today). `changed()` re-renders the page. */
export function openEvent(e, changed) {
  const k = kindOf(e), tgt = targetFor(e), closed = e.status === "done" || e.status === "skipped";
  const when = e.start ? `${dayLbl(e.start)} · ${t12(e.start)}${e.end ? "–" + t12(e.end) : ""}` : "unscheduled";
  const body = drawer(`
    <h2>${esc(e.title)}</h2>
    <div class="sub"><span class="chip kind" style="--c:var(--k-${k})">${KIND_LABEL[k] || esc(e.kind)}</span>${e.hard ? '<span class="chip hard">fixed</span>' : ""}
      ${esc(when)}${e.area_label ? " · " + esc(e.area_label) : ""}${closed ? ` · <b>${e.status === "done" ? "done" : "removed"}</b>` : ""}</div>
    <div class="inline" style="margin:.7rem 0 .2rem">
      ${closed ? `<button class="btn" data-st="confirmed">↺ Restore</button>`
        : `<button class="btn primary" data-st="done">✓ Done</button><button class="btn" data-st="skipped">✕ ${e.kind === "workout" ? "Skip" : "Remove"}</button>`}
      <span style="flex:1"></span>
      ${tgt ? `<button class="btn ghost" id="ev-open">${TAB[tgt[0]]} ↗</button>` : ""}
    </div>
    <h3>Edit</h3>
    <form id="ev-form" class="pform">
      <label>Title</label><input name="title" value="${esc(e.title)}" required>
      <label>Date</label><input type="date" name="date" value="${esc(e.start ? e.start.slice(0, 10) : "")}">
      <label>Time</label><div class="inline" style="margin:0"><input type="time" name="start_time" value="${hhmm(e.start)}"> – <input type="time" name="end_time" value="${hhmm(e.end)}"></div>
      <label>Fixed</label><label class="small"><input type="checkbox" name="hard" ${e.hard ? "checked" : ""}> the planner never moves it</label>
      <label>Where</label><input name="location" value="${esc(e.location || "")}" placeholder="address or place">
      <label>Notes</label><textarea name="notes" rows="2">${esc(e.notes || "")}</textarea>
      <span></span><div class="inline" style="margin:0"><button class="btn primary">Save</button><span class="small muted">moving it shifts flexible plans out of the way</span></div>
    </form>`);

  body.querySelectorAll("[data-st]").forEach((b) => (b.onclick = async () => {
    await post(`/api/events/${e.id}/status`, { status: b.dataset.st });
    status({ done: "Done.", skipped: e.kind === "workout" ? "Skipped." : "Removed.", confirmed: "Restored." }[b.dataset.st]);
    closeDrawer(); changed && changed();
  }));
  const open = $("#ev-open", body);
  if (open) open.onclick = () => { closeDrawer(); go(tgt[0], tgt[1] || {}); };
  $("#ev-form", body).onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target), out = {};
    const was = { title: e.title, date: e.start ? e.start.slice(0, 10) : "", start_time: hhmm(e.start), end_time: hhmm(e.end),
      location: e.location || "", notes: e.notes || "" };
    for (const key of Object.keys(was)) if ((f.get(key) || "") !== was[key]) out[key] = f.get(key) || "";
    if (!!f.get("hard") !== !!e.hard) out.hard = !!f.get("hard");
    if (!Object.keys(out).length) return closeDrawer();
    // a new start with an untouched end keeps the length; send both so the server doesn't guess
    if (out.start_time && !("end_time" in out) && e.start && e.end) {
      const len = (new Date(e.end) - new Date(e.start)) / 6e4, [h, m] = out.start_time.split(":").map(Number), t = h * 60 + m + len;
      out.end_time = `${String(Math.floor(t / 60) % 24).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
    }
    try {
      const r = await patch(`/api/events/${e.id}`, out);
      status(r.note ? `Saved · ${esc(r.note)}` : "Saved.");
      closeDrawer(); changed && changed();
    } catch (err) { status(esc(err.message || "Couldn't save"), { warn: true }); }
  };
}
