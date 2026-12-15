// The ask bar (type or talk) + pending proposals. Lives in the sticky command band on every page.
import { $, $$, api, esc, post, status } from "./core.js";

let refreshPage = () => {};
export const setRefresher = (fn) => (refreshPage = fn);

// ---------------------------------------------------------------- send
async function send(text) {
  text = (text || "").trim();
  if (!text) return;
  const band = $("#band");
  band.classList.add("thinking");
  $("#send").disabled = true;
  status("Thinking…", { sticky: true });
  try {
    const r = await post("/api/chat", { text });
    $("#ask-input").value = "";
    status(r.proposal ? `Review below · <span class="muted">${esc(r.engine)}</span>` : esc(r.reply || "Nothing to change."));
    await loadProposals();
  } catch (err) {
    status("Error: " + esc(err.message), { warn: true });
  } finally {
    band.classList.remove("thinking");
    $("#send").disabled = false;
    syncSend();
  }
}
const syncSend = () => $("#send").classList.toggle("ready", !!$("#ask-input").value.trim());

export function initAsk() {
  $("#ask").onsubmit = (e) => { e.preventDefault(); send($("#ask-input").value); };
  $("#ask-input").addEventListener("input", syncSend);
  initMic();
}

// ---------------------------------------------------------------- dictation
// Web Speech API for words + a live AnalyserNode for the level ring and waveform (Discord-style).
function initMic() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const mic = $("#mic"), input = $("#ask-input"), wave = $("#wave");
  const BARS = 9;
  wave.innerHTML = Array.from({ length: BARS }, () => "<i></i>").join("");
  const bars = $$("#wave i");
  let rec = null, stream = null, ctx = null, raf = 0, listening = false, cancelled = false, base = "", finalText = "";

  if (!window.isSecureContext) {
    // Browsers only allow speech + microphone on https or localhost — not on a LAN name like mymac.local.
    const local = `http://localhost:${location.port || 80}${location.pathname}${location.hash}`;
    mic.dataset.tip = "The mic only works on localhost. Click to switch.";
    mic.onclick = () => status(`Browsers block the mic on <b>${esc(location.hostname)}</b>. <a href="${esc(local)}">Open on localhost</a> to dictate (or press <b>fn</b> twice for macOS dictation).`, { sticky: true });
    return;
  }
  if (!SR) {
    mic.dataset.tip = "Speech isn't available in this browser. Use macOS dictation: press fn twice.";
    mic.onclick = () => { input.focus(); status("Press <b>fn</b> twice for macOS dictation."); };
    return;
  }

  async function startLevel() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      const an = ctx.createAnalyser();
      an.fftSize = 512;
      an.smoothingTimeConstant = 0.6;
      ctx.createMediaStreamSource(stream).connect(an);
      const td = new Uint8Array(an.fftSize), fd = new Uint8Array(an.frequencyBinCount);
      let lvl = 0;
      const tick = () => {
        an.getByteTimeDomainData(td);
        let sum = 0;
        for (let i = 0; i < td.length; i++) { const v = (td[i] - 128) / 128; sum += v * v; }
        const rms = Math.sqrt(sum / td.length);
        const target = Math.min(1, Math.max(0, (rms - 0.01) * 9));
        lvl += (target - lvl) * (target > lvl ? 0.55 : 0.18);
        mic.style.setProperty("--lvl", lvl.toFixed(3));
        mic.classList.toggle("speaking", lvl > 0.12);
        an.getByteFrequencyData(fd);
        const span = 48; // voice range ~ first 48 bins at 512/48k
        bars.forEach((b, i) => {
          const center = Math.abs(i - (BARS - 1) / 2) / ((BARS - 1) / 2);
          const bin = fd[Math.floor(4 + (i / BARS) * span)] / 255;
          const h = 0.15 + Math.min(1, bin * 1.2 * (1 - center * 0.45) + lvl * 0.5);
          b.style.transform = `scaleY(${h.toFixed(3)})`;
        });
        raf = requestAnimationFrame(tick);
      };
      tick();
    } catch {
      // No mic permission for the level meter — recognition may still work; show a gentle pulse instead.
      mic.classList.add("pulse");
    }
  }
  function stopLevel() {
    cancelAnimationFrame(raf);
    stream?.getTracks().forEach((t) => t.stop());
    ctx?.close();
    stream = ctx = null;
    mic.style.setProperty("--lvl", 0);
    mic.classList.remove("speaking", "pulse");
    bars.forEach((b) => (b.style.transform = "scaleY(.15)"));
  }

  function start() {
    cancelled = false;
    base = input.value.trim() ? input.value.trim() + " " : "";
    finalText = "";
    rec = new SR();
    rec.lang = "en-US";
    rec.interimResults = true;
    rec.continuous = true;
    rec.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) finalText += r[0].transcript;
        else interim += r[0].transcript;
      }
      input.value = base + finalText + interim;
      input.classList.toggle("interim", !!interim);
      syncSend();
    };
    rec.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed")
        status("Microphone blocked — allow it in the browser, or press fn twice for macOS dictation.", { warn: true });
      else if (e.error === "no-speech") status("Didn't catch anything.");
      else if (e.error !== "aborted") status("Dictation: " + esc(e.error), { warn: true });
    };
    rec.onend = () => {
      listening = false;
      document.body.classList.remove("listening");
      mic.classList.remove("rec");
      input.classList.remove("interim");
      stopLevel();
      if (!cancelled && input.value.trim() && finalText.trim()) send(input.value);
      else if (!cancelled) status("");
    };
    try { rec.start(); } catch { return; }
    listening = true;
    document.body.classList.add("listening");
    mic.classList.add("rec");
    status("Listening… <span class='muted'>click the mic or press Enter to send · Esc to cancel</span>", { sticky: true });
    startLevel();
  }
  const stop = () => rec && listening && rec.stop();
  const cancel = () => { if (rec && listening) { cancelled = true; input.value = base.trim(); rec.abort(); status("Cancelled."); } };

  mic.onclick = () => (listening ? stop() : start());
  document.addEventListener("keydown", (e) => {
    if (!listening) return;
    if (e.key === "Escape") { e.preventDefault(); cancel(); }
    if (e.key === "Enter") { e.preventDefault(); stop(); }
  });
  // ⌥Space anywhere = talk
  document.addEventListener("keydown", (e) => {
    if (e.altKey && e.code === "Space") { e.preventDefault(); listening ? stop() : start(); }
  });
}

// ---------------------------------------------------------------- proposals
export async function loadProposals(list) {
  if (!list) list = (await api("/api/today")).pending;
  renderProposals(list);
}
function renderProposals(list) {
  const el = $("#proposals");
  el.innerHTML = (list || []).map((p) => `
    <div class="prop" data-id="${p.id}">
      <div class="head"><div><b>${esc(p.reply || "Review changes")}</b>
        <span class="muted small">${p.text && !/^(auto|plan|discover):/.test(p.text) ? "“" + esc(p.text) + "”" : esc(p.engine)}</span></div>
        <div class="actions"><button class="btn primary" data-a="approve">Approve</button><button class="btn" data-a="discard">Discard</button></div></div>
      ${p.actions.map((a, i) => `<label><input type="checkbox" checked data-i="${i}"> <span>${esc(a.summary)}</span></label>`).join("")}
    </div>`).join("");
  $("#band").classList.toggle("has-props", !!(list || []).length);
  $$(".prop", el).forEach((card) => {
    card.querySelector('[data-a="approve"]').onclick = async () => {
      const keep = $$("input[data-i]", card).filter((c) => c.checked).map((c) => +c.dataset.i);
      const r = await post(`/api/proposals/${card.dataset.id}/approve`, { keep });
      const errs = r.results.filter((x) => x.ok === false).map((x) => x.error);
      status(errs.length ? esc(errs.join("; ")) : "Applied.", { warn: !!errs.length });
      await loadProposals();
      refreshPage();
    };
    card.querySelector('[data-a="discard"]').onclick = async () => {
      await post(`/api/proposals/${card.dataset.id}/discard`);
      loadProposals();
    };
  });
}
