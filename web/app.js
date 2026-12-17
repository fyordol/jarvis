const logEl = document.getElementById("log");
const form = document.getElementById("form");
const input = document.getElementById("input");
const send = document.getElementById("send");
const pill = document.getElementById("statusPill");
const modelLine = document.getElementById("modelLine");
const mission = document.getElementById("mission");
const stageLabel = document.getElementById("stageLabel");
const stageDetail = document.getElementById("stageDetail");
const railFill = document.getElementById("railFill");
const tape = document.getElementById("tape");

let ready = false;
let busy = false;

const voiceLine = document.getElementById("voiceLine");
const voiceText = document.getElementById("voiceText");
let lastEvent = -1;

const VOICE_LABELS = {
  off: "микрофон выключен",
  armed: "esc — говори",
  listening: "слушаю, отпусти esc",
  recognizing: "разбираю",
  working: "делаю",
  confirm: "подтверди",
  error: "микрофон не работает",
};

function renderVoice(v) {
  if (!v) return;
  voiceLine.dataset.state = v.state;
  if (v.state === "armed") {
    voiceText.textContent = v.text || VOICE_LABELS.armed;
    return;
  }
  const label = VOICE_LABELS[v.state] || v.state;
  voiceText.textContent = v.text ? `${label}: ${v.text}` : label;
}

function renderStage(s) {
  if (!s) return;
  const id = s.id || "idle";
  mission.dataset.stage = id;
  document.body.dataset.stage = id;
  stageLabel.textContent = s.label || id;
  stageDetail.textContent = s.detail || "";
  const live = id !== "idle" && id !== "boot" && (s.progress == null || s.progress < 0);
  mission.classList.toggle("live", live);
  if (s.progress == null || s.progress < 0) {
    railFill.style.width = live ? "42%" : (id === "boot" ? "18%" : "0%");
  } else {
    railFill.style.width = Math.max(0, Math.min(100, s.progress)) + "%";
  }
  const lines = Array.isArray(s.log) ? s.log.slice(-8) : [];
  tape.replaceChildren(...lines.map((item) => {
    const li = document.createElement("li");
    const t = document.createElement("time");
    t.textContent = item.t || "";
    li.appendChild(t);
    li.appendChild(document.createTextNode(item.text || ""));
    return li;
  }));
  if (busy || (id !== "idle" && id !== "boot")) {
    pill.dataset.state = "busy";
    pill.textContent = s.label || "делаю";
  }
}

async function pollEvents() {
  try {
    const r = await fetch(`/api/events?since=${Math.max(lastEvent, 0)}`);
    const data = await r.json();
    if (lastEvent < 0) {
      lastEvent = data.last || 0;
    } else {
      for (const e of data.events) {
        addMsg(e.role, e.text, e.role === "you");
        lastEvent = e.id;
      }
    }
    renderVoice(data.voice);
    renderStage(data.stage);
  } catch {}
}

function addMsg(role, text, voiced = false) {
  const el = document.createElement("div");
  el.className = `msg ${role}${voiced ? " voiced" : ""}`;
  el.textContent = text;
  logEl.appendChild(el);
  logEl.scrollTop = logEl.scrollHeight;
}

function setBusy(on) {
  busy = on;
  const can = ready && !busy;
  input.disabled = !can;
  send.disabled = !can;
  if (on) {
    pill.dataset.state = "busy";
    if (!mission.dataset.stage || mission.dataset.stage === "idle") {
      pill.textContent = "делаю";
    }
  } else if (ready) {
    pill.dataset.state = "ready";
    pill.textContent = "тут";
  }
}

async function refreshStatus() {
  try {
    const r = await fetch("/api/status");
    const data = await r.json();
    renderStage(data.stage);
    if (data.model_error) {
      ready = false;
      pill.dataset.state = "error";
      pill.textContent = "ошибка";
      modelLine.textContent = data.model_error;
      input.disabled = true;
      send.disabled = true;
      return;
    }
    ready = Boolean(data.model_ready);
    if (data.busy) {
      setBusy(true);
      if (data.model) modelLine.textContent = data.model;
      return;
    }
    if (ready) {
      if (!busy) {
        pill.dataset.state = "ready";
        pill.textContent = "тут";
        input.disabled = false;
        send.disabled = false;
      }
      modelLine.textContent = data.model || "";
    } else {
      pill.dataset.state = "boot";
      pill.textContent = "гружу";
      modelLine.textContent = "модель";
      input.disabled = true;
      send.disabled = true;
    }
  } catch {
    pill.dataset.state = "boot";
    pill.textContent = "нет связи";
  }
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || !ready || busy) return;
  input.value = "";
  addMsg("you", text);
  setBusy(true);
  try {
    const r = await fetch("/api/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    const data = await r.json();
    if (!r.ok || data.ok === false) {
      addMsg("bot", data.error || "не вышло");
    } else {
      addMsg("bot", data.result || "сделал");
    }
  } catch {
    addMsg("bot", "нет связи с jarvis");
  } finally {
    setBusy(false);
    await refreshStatus();
    input.focus();
  }
});

document.getElementById("chips").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-cmd]");
  if (!btn || input.disabled) return;
  input.value = btn.dataset.cmd;
  input.focus();
});

addMsg("sys", "тут. пиши, что сделать.");
refreshStatus();
setInterval(refreshStatus, 1200);
pollEvents();
setInterval(pollEvents, 400);
