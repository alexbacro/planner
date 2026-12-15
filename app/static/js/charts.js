// Small SVG charts drawn at the container's real pixel width (crisp at any size; redrawn on resize).
// Marks follow one system: thin bars with 4px rounded ends, 2px lines, >=8px markers, recessive grid,
// dashed labeled reference lines, hover tooltips (data-tip), text in ink colors (never the series color).
import { esc, hrs, remPx, shortDay, t12 } from "./core.js";

const registry = [];
export function chart(el, draw, data) {
  if (!el) return;
  const entry = { el, draw, data };
  registry.push(entry);
  render(entry);
}
function render({ el, draw, data }) {
  const w = Math.max(240, el.clientWidth);
  el.innerHTML = draw(w, data, remPx());
}
let rt;
addEventListener("resize", () => {
  clearTimeout(rt);
  rt = setTimeout(() => {
    for (let i = registry.length - 1; i >= 0; i--) {
      if (!registry[i].el.isConnected) registry.splice(i, 1);
      else render(registry[i]);
    }
  }, 120);
});

const lin = (d0, d1, r0, r1) => (v) => r0 + ((v - d0) / (d1 - d0 || 1)) * (r1 - r0);
const svg = (w, h, inner, cls = "") => `<svg class="chart ${cls}" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img">${inner}</svg>`;
const clockLabel = (x) => { const h = (12 + x) % 24; return h === 0 ? "12am" : h === 12 ? "12pm" : h < 12 ? `${h}am` : `${h - 12}pm`; };
// Rounded-ends bar path (all four corners, radius r) — used for floating bars.
const pill = (x, y, w, h, r = 4) => { r = Math.min(r, h / 2, w / 2); return `M${x + r},${y}h${w - 2 * r}a${r},${r} 0 0 1 ${r},${r}v${h - 2 * r}a${r},${r} 0 0 1 -${r},${r}h-${w - 2 * r}a${r},${r} 0 0 1 -${r},-${r}v-${h - 2 * r}a${r},${r} 0 0 1 ${r},-${r}z`; };
// Column with rounded data end (top), square at the baseline.
const col = (x, y, w, h, r = 4) => { if (h <= 0) return ""; r = Math.min(r, w / 2, h); return `M${x},${y + h}v-${h - r}a${r},${r} 0 0 1 ${r},-${r}h${w - 2 * r}a${r},${r} 0 0 1 ${r},${r}v${h - r}z`; };

// ================================================================ SLEEP

/** Sleep windows: one row per night on a noon-to-noon clock, target bedtime band, tonight's plan on top. */
export function sleepWindows(w, s, rem) {
  const nights = s.nights.slice(-14).reverse();
  const rows = [{ tonight: true, ...s.tonight }, ...nights];
  const xs = rows.flatMap((n) => [n.x0, n.x1]);
  const lo = Math.min(8, Math.floor(Math.min(...xs) - 0.25)), hi = Math.max(22, Math.ceil(Math.max(...xs) + 0.25));
  const L = rem * 4.6, R = 12, T = rem * 1.6, rh = rem * 1.5, bh = rem * 0.62;
  const h = T + rows.length * rh + rem * 1.6;
  const x = lin(lo, hi, L, w - R);
  let g = "";
  for (let t = Math.ceil(lo / 2) * 2; t <= hi; t += 2) {
    g += `<line class="grid" x1="${x(t)}" x2="${x(t)}" y1="${T - 4}" y2="${h - rem * 1.4}"/>`;
    g += `<text class="ax" x="${x(t)}" y="${h - rem * 0.4}" text-anchor="middle">${clockLabel(t)}</text>`;
  }
  const b0 = x(s.target_x - 0.5), b1 = x(s.target_x + 0.5);
  g += `<rect class="band" x="${b0}" y="${T - 4}" width="${b1 - b0}" height="${rows.length * rh + 4}"/>`;
  g += `<text class="ax strong" x="${(b0 + b1) / 2}" y="${T - rem * 0.55}" text-anchor="middle">bed ${t12(s.target_bedtime)} ±30m</text>`;
  rows.forEach((n, i) => {
    const y = T + i * rh + (rh - bh) / 2;
    const label = n.tonight ? "Tonight" : n.label;
    const tip = n.tonight
      ? `<b>Tonight (plan)</b><br>bed ${t12(n.sleep_start)} → wake ${esc(n.wake_label)}<br>${hrs(n.hours)} · ${esc(n.reason)}`
      : `<b>${esc(shortDay(n.night))} night</b><br>${t12(n.start)} → ${t12(n.wake)}${n.est ? " (target)" : ""}<br>${hrs(n.hours)} asleep${n.rating ? ` · ★${n.rating}` : ""}${n.reason && !/h sleep$/.test(n.reason) ? `<br>${esc(n.reason)}` : ""}`;
    g += `<text class="ax${n.tonight ? " strong" : ""}" x="${L - 8}" y="${y + bh * 0.8}" text-anchor="end">${esc(label)}</text>`;
    const cls = n.tonight ? "k-sleep plan" : n.est ? "k-sleep est" : "k-sleep";
    g += `<path class="${cls}" d="${pill(x(n.x0), y, Math.max(4, x(n.x1) - x(n.x0)), bh)}"/>`;
    g += `<rect class="hit" x="${L}" y="${T + i * rh}" width="${w - L - R}" height="${rh}" data-tip="${esc(tip)}"/>`;
  });
  return svg(w, h, g);
}

/** Hours asleep per night vs goal (dashed) with a 7-night average line. */
export function durationBars(w, s, rem) {
  const n = s.nights.slice(-21);
  if (!n.length) return `<div class="empty">No nights yet.</div>`;
  const L = rem * 2.2, R = rem * 5.4, T = rem * 1.9, B = rem * 1.6, h = rem * 13;
  const ymax = Math.max(10, Math.ceil(Math.max(...n.map((d) => d.hours)) + 0.5));
  const y = lin(0, ymax, h - B, T);
  const bw = (w - L - R) / n.length, barW = Math.max(4, Math.min(bw * 0.62, rem * 1.4));
  let g = "";
  for (let v = 0; v <= ymax; v += 2) {
    g += `<line class="grid" x1="${L}" x2="${w - R}" y1="${y(v)}" y2="${y(v)}"/><text class="ax" x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
  }
  n.forEach((d, i) => {
    const cx = L + bw * i + bw / 2, top = y(d.hours);
    const tip = `<b>${esc(shortDay(d.night))} night</b><br>${hrs(d.hours)} asleep${d.est ? " (target wake)" : ""}${d.rating ? ` · ★${d.rating}` : ""}`;
    g += `<path class="k-sleep${d.est ? " est" : ""}" d="${col(cx - barW / 2, top, barW, y(0) - top)}"/>`;
    g += `<rect class="hit" x="${cx - bw / 2}" y="${T}" width="${bw}" height="${h - B - T}" data-tip="${esc(tip)}"/>`;
    if (i % Math.ceil(n.length / 11) === 0 || i === n.length - 1)
      g += `<text class="ax" x="${cx}" y="${h - rem * 0.45}" text-anchor="middle">${esc(d.label.split(" ")[1])}</text>`;
  });
  const gy = y(s.need);
  g += `<line class="ref" x1="${L}" x2="${w - R}" y1="${gy}" y2="${gy}"/><text class="ax strong" x="${w - R + 6}" y="${gy + 4}">${s.need}h goal</text>`;
  const pts = n.map((d, i) => `${L + bw * i + bw / 2},${y(d.avg7)}`);
  g += `<polyline class="line ink" points="${pts.join(" ")}"/>`;
  const last = n[n.length - 1];
  g += `<text class="ax" x="${w - R + 6}" y="${y(last.avg7) + (Math.abs(y(last.avg7) - gy) < rem ? rem : 4)}">avg ${last.avg7.toFixed(1)}h</text>`;
  g += legend([["k-sleep", "asleep"], ["line ink", "7-night avg", "line"], ["ref", "goal", "line"]], L, rem * 0.9, rem);
  return svg(w, h, g);
}

/** Sleep debt (approximate, RISE-style) with low/noticeable/high bands. */
export function debtChart(w, s, rem) {
  const d = s.debt_series;
  if (!d.length) return `<div class="empty">Needs about 5 nights of data.</div>`;
  const L = rem * 2.2, R = rem * 4.8, T = rem * 0.8, B = rem * 1.6, h = rem * 10;
  const ymax = Math.max(12, Math.ceil(Math.max(...d.map((p) => p.debt)) + 1));
  const y = lin(0, ymax, h - B, T), x = lin(0, Math.max(1, d.length - 1), L, w - R);
  let g = "";
  [[0, 5, "low"], [5, 10, "noticeable"], [10, ymax, "high"]].forEach(([a, b, lbl], i) => {
    g += `<rect class="zone z${i}" x="${L}" y="${y(b)}" width="${w - R - L}" height="${y(a) - y(b)}"/>`;
    g += `<text class="ax" x="${w - R + 6}" y="${(y(a) + y(b)) / 2 + 4}">${lbl}</text>`;
  });
  for (let v = 0; v <= ymax; v += 5) g += `<text class="ax" x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v}h</text>`;
  const pts = d.map((p, i) => [x(i), y(p.debt)]);
  g += `<path class="area k-sleep" d="M${pts[0][0]},${y(0)}L${pts.map((p) => p.join(",")).join("L")}L${pts[pts.length - 1][0]},${y(0)}Z"/>`;
  g += `<polyline class="line k-sleep-line" points="${pts.map((p) => p.join(",")).join(" ")}"/>`;
  d.forEach((p, i) => {
    const [px, py] = pts[i];
    if (i === d.length - 1) g += `<circle class="dot k-sleep" cx="${px}" cy="${py}" r="4.5"/>`;
    g += `<rect class="hit" x="${px - (w - L - R) / d.length / 2}" y="${T}" width="${(w - L - R) / d.length}" height="${h - B - T}" data-tip="${esc(`<b>${esc(p.label)}</b><br>debt ≈ ${p.debt}h`)}"/>`;
    if (i % Math.ceil(d.length / 7) === 0 || i === d.length - 1) g += `<text class="ax" x="${px}" y="${h - rem * 0.45}" text-anchor="middle">${esc(p.label.split(" ")[1])}</text>`;
  });
  return svg(w, h, g);
}

/** Tonight: bed → fall asleep → 90-minute cycles → wake (estimated). */
export function cycleTimeline(w, t, rem) {
  const st = new Date(t.sleep_start), wake = new Date(t.wake), asleep = new Date(t.asleep);
  const L = 8, R = 8, h = rem * 4.2, y0 = rem * 1.5, bh = rem * 0.9;
  const x = lin(st.getTime(), wake.getTime(), L, w - R);
  let g = `<path class="k-sleep faint" d="${pill(x(+st), y0, x(+asleep) - x(+st), bh)}" data-tip="falling asleep (~${Math.round((asleep - st) / 6e4)}m)"/>`;
  let prev = asleep;
  t.cycles.forEach((c, i) => {
    const end = new Date(c.end);
    const e2 = end > wake ? wake : end;
    g += `<path class="k-sleep ${i % 2 ? "alt" : ""}" d="${pill(x(+prev) + 1, y0, Math.max(2, x(+e2) - x(+prev) - 2), bh)}" data-tip="cycle ${i + 1} · ends ${esc(c.label)}"/>`;
    g += `<text class="ax" x="${x(+e2)}" y="${y0 + bh + rem * 1.1}" text-anchor="middle">${esc(c.label)}</text>`;
    prev = e2;
  });
  if (prev < wake) g += `<path class="k-sleep faint" d="${pill(x(+prev) + 1, y0, x(+wake) - x(+prev) - 1, bh)}" data-tip="partial cycle"/>`;
  g += `<text class="ax strong" x="${L}" y="${rem * 0.95}">bed ${t12(t.sleep_start)}</text>`;
  g += `<text class="ax strong" x="${w - R}" y="${rem * 0.95}" text-anchor="end">wake ${t12(t.wake)}</text>`;
  return svg(w, h, g);
}

// ================================================================ FITNESS

/** Consistency calendar: weeks × weekdays; filled = done (split letter), outlined × = skipped. */
export function fitnessCalendar(w, f, rem) {
  const start = new Date(f.calendar_start + "T12:00");
  const weeks = 26, L = rem * 2, T = rem * 1.3;
  const gap = 3, size = Math.min(rem * 1.45, (w - L) / weeks - gap);
  const h = T + 7 * (size + gap) + 2;
  const byDate = {};
  f.calendar.forEach((d) => { (byDate[d.date] ||= []).push(d); });
  const today = new Date(); today.setHours(12, 0, 0, 0);
  const letter = { chest: "C", back: "B", legs: "L", shoulders_arms: "S" };
  let g = "";
  ["M", "", "W", "", "F", "", "S"].forEach((d, i) => d && (g += `<text class="ax" x="${L - 6}" y="${T + i * (size + gap) + size * 0.72}" text-anchor="end">${d}</text>`));
  let lastMonth = -1;
  for (let wk = 0; wk < weeks; wk++) {
    for (let dow = 0; dow < 7; dow++) {
      const d = new Date(start.getTime() + (wk * 7 + dow) * 864e5);
      if (d > today) continue;
      const iso = new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
      const cx = L + wk * (size + gap), cy = T + dow * (size + gap);
      if (dow === 0 && d.getMonth() !== lastMonth) {
        lastMonth = d.getMonth();
        g += `<text class="ax" x="${cx}" y="${rem * 0.9}">${d.toLocaleDateString([], { month: "short" })}</text>`;
      }
      const items = byDate[iso] || [];
      const done = items.find((x) => x.status === "done"), skip = items.find((x) => x.status === "skipped");
      const isToday = +d === +today;
      const tip = done ? `<b>${esc(f.labels[done.split] || done.split)}</b> · ${esc(shortDay(iso))}${done.feel ? `<br>felt ${done.feel}/5` : ""}`
        : skip ? `Skipped ${esc(f.labels[skip.split] || "")} · ${esc(shortDay(iso))}` : esc(shortDay(iso));
      if (done) {
        g += `<rect class="k-workout" x="${cx}" y="${cy}" width="${size}" height="${size}" rx="3"/>`;
        if (size > rem * 0.9) g += `<text class="cell-l" x="${cx + size / 2}" y="${cy + size * 0.7}" text-anchor="middle">${letter[done.split] || "•"}</text>`;
      } else if (skip) {
        g += `<rect class="skip" x="${cx + 0.75}" y="${cy + 0.75}" width="${size - 1.5}" height="${size - 1.5}" rx="3"/>`;
        g += `<path class="skip-x" d="M${cx + size * 0.32},${cy + size * 0.32}L${cx + size * 0.68},${cy + size * 0.68}M${cx + size * 0.68},${cy + size * 0.32}L${cx + size * 0.32},${cy + size * 0.68}"/>`;
      } else {
        g += `<rect class="cell" x="${cx}" y="${cy}" width="${size}" height="${size}" rx="3"/>`;
      }
      if (isToday) g += `<rect class="today-ring" x="${cx - 1.5}" y="${cy - 1.5}" width="${size + 3}" height="${size + 3}" rx="4"/>`;
      g += `<rect class="hit" x="${cx}" y="${cy}" width="${size + gap}" height="${size + gap}" data-tip="${esc(tip)}"/>`;
    }
  }
  return svg(w, h, g);
}

/** Small multiples: weekly sets per muscle (from your plan), with the 10–20 sets/week reference band. */
export function setsMultiples(w, f, rem) {
  const cols = w > rem * 44 ? 4 : 2;
  const gapX = rem * 1.2, pw = (w - gapX * (cols - 1)) / cols, ph = rem * 6.2;
  const rows = Math.ceil(f.muscles.length / cols);
  const H = rows * (ph + rem * 2.1);
  const wk = f.weeks;
  const ymax = Math.max(22, ...wk.flatMap((x) => Object.values(x.sets)));
  let g = "";
  f.muscles.forEach((m, k) => {
    const ox = (k % cols) * (pw + gapX), oy = Math.floor(k / cols) * (ph + rem * 2.1) + rem * 1.3;
    const y = lin(0, ymax, oy + ph, oy), L = ox + rem * 1.4, R = ox + pw;
    const avg = f.avg_sets_4w[m];
    g += `<text class="ax strong" x="${ox}" y="${oy - rem * 0.4}">${esc(m)}</text><text class="ax" x="${R}" y="${oy - rem * 0.4}" text-anchor="end">${avg} / wk</text>`;
    g += `<rect class="band" x="${L}" y="${y(20)}" width="${R - L}" height="${y(10) - y(20)}"/>`;
    [0, 10, 20].forEach((v) => (g += `<text class="ax xs" x="${L - 4}" y="${y(v) + 3}" text-anchor="end">${v}</text>`));
    g += `<line class="axis" x1="${L}" x2="${R}" y1="${y(0)}" y2="${y(0)}"/>`;
    const bw = (R - L) / wk.length, barW = Math.max(3, bw * 0.6);
    wk.forEach((x, i) => {
      const v = x.sets[m], cx = L + bw * i + bw / 2;
      g += `<path class="k-workout${x.current ? " est" : ""}" d="${col(cx - barW / 2, y(v), barW, y(0) - y(v), 3)}"/>`;
      g += `<rect class="hit" x="${cx - bw / 2}" y="${oy}" width="${bw}" height="${ph}" data-tip="${esc(`<b>${m}</b> · week of ${x.label}<br>${v} sets${x.current ? " (so far)" : ""}`)}"/>`;
    });
  });
  return svg(w, H, g);
}

/** Sessions per week (done + skipped) with the target as a dashed line. */
export function adherenceBars(w, f, rem) {
  const wk = f.weeks;
  const L = rem * 1.6, R = rem * 4.6, T = rem * 0.8, B = rem * 1.5, h = rem * 8;
  const ymax = Math.max(5, ...wk.map((x) => x.done + x.skipped));
  const y = lin(0, ymax, h - B, T), bw = (w - L - R) / wk.length, barW = Math.min(rem * 1.6, bw * 0.6);
  let g = "";
  for (let v = 0; v <= ymax; v += 1) if (v % 2 === 0) g += `<line class="grid" x1="${L}" x2="${w - R}" y1="${y(v)}" y2="${y(v)}"/><text class="ax" x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
  wk.forEach((x, i) => {
    const cx = L + bw * i + bw / 2;
    const top = y(x.done);
    if (x.done) g += `<path class="k-workout${x.current ? " est" : ""}" d="${col(cx - barW / 2, top, barW, y(0) - top)}"/>`;
    if (x.skipped) g += `<rect class="skip" x="${cx - barW / 2 + 0.75}" y="${y(x.done + x.skipped) + 2}" width="${barW - 1.5}" height="${y(x.done) - y(x.done + x.skipped) - 2.75}" rx="3"/>`;
    g += `<rect class="hit" x="${cx - bw / 2}" y="${T}" width="${bw}" height="${h - B - T}" data-tip="${esc(`<b>Week of ${x.label}</b><br>${x.done} done${x.skipped ? ` · ${x.skipped} skipped` : ""}${x.current ? " (this week)" : ""}`)}"/>`;
    if (i % 2 === wk.length % 2 || i === wk.length - 1) g += `<text class="ax" x="${cx}" y="${h - rem * 0.4}" text-anchor="middle">${esc(x.label)}</text>`;
  });
  const gy = y(f.target_per_week);
  g += `<line class="ref" x1="${L}" x2="${w - R}" y1="${gy}" y2="${gy}"/><text class="ax strong" x="${w - R + 6}" y="${gy + 4}">goal ${f.target_per_week}</text>`;
  return svg(w, h, g);
}

/** Average "felt" (1–5) per week. */
export function feelLine(w, f, rem) {
  const wk = f.weeks;
  const L = rem * 1.6, R = rem * 4.6, T = rem * 0.8, B = rem * 1.5, h = rem * 6.5;
  const y = lin(1, 5, h - B, T), bw = (w - L - R) / wk.length;
  let g = "";
  [1, 3, 5].forEach((v) => (g += `<line class="grid" x1="${L}" x2="${w - R}" y1="${y(v)}" y2="${y(v)}"/><text class="ax" x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`));
  const pts = wk.map((x, i) => (x.feel ? [L + bw * i + bw / 2, y(x.feel), x] : null)).filter(Boolean);
  if (pts.length > 1) g += `<polyline class="line ink" points="${pts.map((p) => p[0] + "," + p[1]).join(" ")}"/>`;
  pts.forEach(([px, py, x]) => {
    g += `<circle class="dot ink" cx="${px}" cy="${py}" r="4.5"/>`;
    g += `<rect class="hit" x="${px - bw / 2}" y="${T}" width="${bw}" height="${h - B - T}" data-tip="${esc(`<b>Week of ${x.label}</b><br>felt ${x.feel}/5`)}"/>`;
  });
  wk.forEach((x, i) => { if (i % 2 === wk.length % 2 || i === wk.length - 1) g += `<text class="ax" x="${L + bw * i + bw / 2}" y="${h - rem * 0.4}" text-anchor="middle">${esc(x.label)}</text>`; });
  g += `<text class="ax" x="${w - R + 6}" y="${y(5) + 4}">great</text><text class="ax" x="${w - R + 6}" y="${y(1) + 4}">rough</text>`;
  return svg(w, h, g);
}

// ================================================================ ACTIVITIES

/** Tiny distribution bars (e.g. time of day / weekday), single hue. */
export function miniBars(w, d, rem) {
  const { labels, values, cls = "k-activity" } = d;
  const h = rem * 4.4, B = rem * 1.3, max = Math.max(1, ...values);
  const bw = w / labels.length, barW = Math.min(rem * 1.6, bw * 0.6);
  const y = lin(0, max, h - B, rem * 0.4);
  let g = `<line class="axis" x1="0" x2="${w}" y1="${y(0)}" y2="${y(0)}"/>`;
  labels.forEach((l, i) => {
    const cx = bw * i + bw / 2;
    g += `<path class="${cls}" d="${col(cx - barW / 2, y(values[i]), barW, y(0) - y(values[i]), 3)}"/>`;
    g += `<text class="ax" x="${cx}" y="${h - rem * 0.25}" text-anchor="middle">${esc(l)}</text>`;
    g += `<rect class="hit" x="${cx - bw / 2}" y="0" width="${bw}" height="${h}" data-tip="${esc(`${l}: ${values[i]}×`)}"/>`;
  });
  return svg(w, h, g);
}

function legend(items, x, y, rem) {
  let g = "", cx = x;
  for (const [cls, label, kind] of items) {
    if (kind === "line") g += `<line class="${cls}" x1="${cx}" x2="${cx + rem * 1.1}" y1="${y - rem * 0.28}" y2="${y - rem * 0.28}"/>`;
    else g += `<rect class="${cls}" x="${cx}" y="${y - rem * 0.62}" width="${rem * 0.7}" height="${rem * 0.7}" rx="2"/>`;
    g += `<text class="ax" x="${cx + rem * 1.4}" y="${y}">${esc(label)}</text>`;
    cx += rem * 1.6 + label.length * rem * 0.42 + rem * 0.8;
  }
  return g;
}

// ================================================================ FOOD

/** Taste map (two-axis flavour map): cuisines you've eaten, your weighted position, its uncertainty ring and monthly trail. */
export function tasteMap(w, t, rem) {
  const size = Math.min(w, rem * 26);
  const L = rem * 1.4, R = rem * 1.4, T = rem * 1.4, B = rem * 1.6;
  const h = size;
  const x = lin(0, 1, L, w - R), y = lin(0, 1, h - B, T);
  let g = "";
  // frame + midlines (the "neutral" cross)
  g += `<rect class="frame" x="${x(0)}" y="${y(1)}" width="${x(1) - x(0)}" height="${y(0) - y(1)}" rx="6"/>`;
  g += `<line class="grid" x1="${x(.5)}" x2="${x(.5)}" y1="${y(0)}" y2="${y(1)}"/><line class="grid" x1="${x(0)}" x2="${x(1)}" y1="${y(.5)}" y2="${y(.5)}"/>`;
  // axis ends
  g += `<text class="ax strong" x="${x(0)}" y="${h - rem * 0.35}">← ${esc(t.axes.x[0])}</text><text class="ax strong" x="${x(1)}" y="${h - rem * 0.35}" text-anchor="end">${esc(t.axes.x[1])} →</text>`;
  g += `<text class="ax strong" x="${x(0) + 4}" y="${y(1) - rem * 0.4}">↑ ${esc(t.axes.y[1])}</text><text class="ax" x="${x(.5) + 6}" y="${y(0) - 6}">${esc(t.axes.y[0])}</text>`;
  // quadrant names, very quiet
  [["light & bold", .02, .97, "start"], ["rich & bold", .98, .97, "end"], ["light & mild", .02, .04, "start"], ["rich & mild", .98, .04, "end"]]
    .forEach(([l, qx, qy, a]) => (g += `<text class="ax xs quad" x="${x(qx)}" y="${y(qy) + (qy > .5 ? rem * 0.9 : -rem * 0.15)}" text-anchor="${a}">${l}</text>`));
  // label placer: try right / left / above / below; skip a label rather than overlap marks or other labels
  const boxes = [];
  const hits = (b) => b.x0 < L || b.x1 > w - R + rem || b.y0 < 0 || b.y1 > h || boxes.some((o) => b.x0 < o.x1 && b.x1 > o.x0 && b.y0 < o.y1 && b.y1 > o.y0);
  const label = (text, px, py, r, cls = "ax") => {
    const tw = text.length * rem * 0.43, th = rem * 0.8;
    for (const [dx, dy, a] of [[r + 4, 0, "start"], [-r - 4, 0, "end"], [0, -r - th * 0.55, "middle"], [0, r + th * 0.75, "middle"]]) {
      const x0 = a === "start" ? px + dx : a === "end" ? px + dx - tw : px - tw / 2;
      const b = { x0, x1: x0 + tw, y0: py + dy - th * 0.6, y1: py + dy + th * 0.4 };
      if (!hits(b)) { boxes.push(b); return `<text class="${cls}" x="${px + dx}" y="${py + dy + 4}" text-anchor="${a}">${esc(text)}</text>`; }
    }
    return "";
  };
  const mark = (px, py, r) => boxes.push({ x0: px - r, x1: px + r, y0: py - r, y1: py + r });
  const ux = t.you ? x(t.you.x) : 0, uy = t.you ? y(t.you.y) : 0;
  if (t.you) mark(ux, uy, 7);
  // cuisines
  const pts = t.points.slice().sort((a, b) => b.n - a.n);
  const geom = pts.map((p) => ({ p, px: x(p.xy[0]), py: y(p.xy[1]), r: 4 + Math.min(8, 2.2 * Math.sqrt(p.n)) }));
  geom.forEach(({ px, py, r }) => mark(px, py, r));
  geom.forEach(({ p, px, py, r }) => {
    const cls = p.said === "avoid" || p.affinity < -0.15 ? "tm-avoid" : p.affinity > 0.15 ? "tm-like" : "tm-meh";
    g += `<circle class="${cls}" cx="${px}" cy="${py}" r="${r}"/>`;
    g += label(p.cuisine, px, py, r);
    const tip = `<b>${esc(p.cuisine)}</b>${p.sample ? " · sample" : ""}<br>${p.n}× · ${p.affinity > 0.15 ? "you like it" : p.affinity < -0.15 ? "not for you" : "so-so"}${p.said ? ` · you said ${p.said}` : ""}<br><span class='muted'>${p.names.map(esc).join(", ")}</span>`;
    g += `<circle class="hit" cx="${px}" cy="${py}" r="${Math.max(r + 4, 10)}" data-tip="${esc(tip)}"/>`;
  });
  // trail + you
  if (t.trail.length > 1) {
    g += `<polyline class="tm-trail" points="${t.trail.map((c) => x(c.x) + "," + y(c.y)).join(" ")}"/>`;
    t.trail.slice(0, -1).forEach((c, i) => {
      g += `<circle class="tm-step" cx="${x(c.x)}" cy="${y(c.y)}" r="3"/>`;
      if (i === 0) g += label(c.label, x(c.x), y(c.y), 4, "ax xs");   // only where the trail starts
    });
  }
  if (t.you) {
    const ur = Math.max(8, t.you.r * (x(1) - x(0)));
    g = `<circle class="tm-ring" cx="${ux}" cy="${uy}" r="${ur}"/>` + g;   // ring sits behind everything
    g += `<circle class="dot ink" cx="${ux}" cy="${uy}" r="6"/>`;
    boxes.splice(0, 1);
    g += label("you", ux, uy, 7, "ax strong");
    g += `<circle class="hit" cx="${ux}" cy="${uy}" r="${ur}" data-tip="${esc(`<b>You</b><br>${t.leaning}<br><span class='muted'>ring = how sure: shrinks as you rank and cook more</span>`)}"/>`;
  }
  return svg(w, h, g);
}

/** Lean per cuisine, -1 (not for you) .. +1 (love it): diverging bars around a neutral midline. */
export function leanBars(w, t, rem) {
  const rows = t.points;
  const L = rem * 7.5, R = rem * 2.2, rh = rem * 1.45, T = rem * 0.4;
  const h = T + rows.length * rh + rem * 1.4;
  const x = lin(-1, 1, L, w - R), bh = rem * 0.55;
  let g = `<line class="ref" x1="${x(0)}" x2="${x(0)}" y1="${T}" y2="${T + rows.length * rh}"/>`;
  g += `<text class="ax" x="${x(-1)}" y="${h - rem * 0.3}">not for you</text><text class="ax" x="${x(0)}" y="${h - rem * 0.3}" text-anchor="middle">so-so</text><text class="ax" x="${x(1)}" y="${h - rem * 0.3}" text-anchor="end">love it</text>`;
  rows.forEach((p, i) => {
    const cy = T + i * rh + rh / 2, v = Math.max(-1, Math.min(1, p.affinity));
    const x0 = Math.min(x(0), x(v)), bw = Math.max(2, Math.abs(x(v) - x(0)));
    g += `<text class="ax" x="${L - 8}" y="${cy + 4}" text-anchor="end">${esc(p.cuisine)}</text>`;
    g += `<path class="${v >= 0 ? "lean-pos" : "lean-neg"}" d="${pill(x0, cy - bh / 2, bw, bh, 3)}"/>`;
    g += `<text class="ax xs" x="${w - R + 6}" y="${cy + 4}">${p.n}×</text>`;
    g += `<rect class="hit" x="0" y="${cy - rh / 2}" width="${w}" height="${rh}" data-tip="${esc(`<b>${p.cuisine}</b>${p.sample ? " · sample" : ""}<br>${p.n}× · ${p.names.map(esc).join(", ")}`)}"/>`;
  });
  return svg(w, h, g);
}
