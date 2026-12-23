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
const fileTabs = document.getElementById("fileTabs");
const fileEmpty = document.getElementById("fileEmpty");
const fileMd = document.getElementById("fileMd");
const filePdf = document.getElementById("filePdf");
const fileImg = document.getElementById("fileImg");
const fileText = document.getElementById("fileText");
const fileEdit = document.getElementById("fileEdit");
const editBtn = document.getElementById("editBtn");
let shown = null;

let ready = false;
let busy = false;
let openFiles = [];
let activeKey = "";

const voiceLine = document.getElementById("voiceLine");
const voiceText = document.getElementById("voiceText");
let lastEvent = -1;

let ptt = "scroll lock";
const VOICE_LABELS = {
  off: "микрофон выключен",
  armed: "scroll lock — говори",
  listening: "слушаю, отпусти scroll lock",
  recognizing: "разбираю",
  working: "делаю",
  confirm: "подтверди",
  error: "микрофон не работает",
};

function applyPtt(label) {
  if (!label) return;
  ptt = label;
  VOICE_LABELS.armed = `${ptt} — говори`;
  VOICE_LABELS.listening = `слушаю, отпусти ${ptt}`;
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function inlineMd(s) {
  let t = escapeHtml(s);
  t = t.replace(/`([^`]+)`/g, "<code>$1</code>");
  t = t.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  t = t.replace(/(^|[^\*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
  t = t.replace(
    /\[([^\]]+)\]\((https?:[^)]+)\)/g,
    '<a href="$2" target="_blank" rel="noreferrer">$1</a>',
  );
  t = t.replace(
    /([A-Za-z]:\\[^\s<&]+)/g,
    '<button type="button" class="file-link" data-path="$1">$1</button>',
  );
  return t;
}

function renderMarkdown(src) {
  const root = document.createElement("div");
  root.className = "md-body";
  const lines = String(src || "").replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  let para = [];
  let list = null;

  function flushPara() {
    if (!para.length) return;
    const p = document.createElement("p");
    p.innerHTML = inlineMd(para.join("\n"));
    root.appendChild(p);
    para = [];
  }

  function flushList() {
    if (!list) return;
    root.appendChild(list);
    list = null;
  }

  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith("```")) {
      flushPara();
      flushList();
      const buf = [];
      i += 1;
      while (i < lines.length && !lines[i].startsWith("```")) {
        buf.push(lines[i]);
        i += 1;
      }
      const pre = document.createElement("pre");
      pre.textContent = buf.join("\n");
      root.appendChild(pre);
      i += 1;
      continue;
    }
    if (/^---+$/.test(line.trim())) {
      flushPara();
      flushList();
      root.appendChild(document.createElement("hr"));
      i += 1;
      continue;
    }
    const hm = /^(#{1,3})\s+(.*)$/.exec(line);
    if (hm) {
      flushPara();
      flushList();
      const h = document.createElement("h" + hm[1].length);
      h.innerHTML = inlineMd(hm[2]);
      root.appendChild(h);
      i += 1;
      continue;
    }
    const lm = /^\s*[-*]\s+(.*)$/.exec(line);
    if (lm) {
      flushPara();
      if (!list) list = document.createElement("ul");
      const li = document.createElement("li");
      li.innerHTML = inlineMd(lm[1]);
      list.appendChild(li);
      i += 1;
      continue;
    }
    if (!line.trim()) {
      flushPara();
      flushList();
      i += 1;
      continue;
    }
    flushList();
    para.push(line);
    i += 1;
  }
  flushPara();
  flushList();
  return root;
}

function looksMd(text) {
  const t = String(text || "");
  return /(^|\n)#{1,3}\s/.test(t) || t.includes("**") || t.includes("`") || t.includes("\n- ");
}

function fileKey(item) {
  return String(item.id || item.path || item.name || "");
}

function hideViews() {
  fileEmpty.hidden = true;
  fileMd.hidden = true;
  filePdf.hidden = true;
  fileImg.hidden = true;
  fileText.hidden = true;
  fileEdit.hidden = true;
  editBtn.hidden = true;
  editBtn.textContent = "править";
  shown = null;
  fileMd.replaceChildren();
  filePdf.removeAttribute("src");
  fileImg.removeAttribute("src");
  fileText.textContent = "";
}

async function showFile(item) {
  if (!item) {
    hideViews();
    fileEmpty.hidden = false;
    return;
  }
  activeKey = fileKey(item);
  paintTabs();
  hideViews();
  const q = item.id
    ? `id=${encodeURIComponent(item.id)}`
    : `path=${encodeURIComponent(item.path || "")}`;
  const kind = item.kind || "";
  if (kind === "pdf" && item.path) {
    filePdf.src = `/api/preview?${q}`;
    filePdf.hidden = false;
    return;
  }
  if (kind === "image" && item.path) {
    fileImg.src = `/api/preview?${q}`;
    fileImg.hidden = false;
    return;
  }
  try {
    const r = await fetch(`/api/preview?${q}`);
    const data = await r.json();
    if (!r.ok || !data.ok) {
      fileEmpty.hidden = false;
      fileEmpty.textContent = data.error || "не открылось";
      return;
    }
    const text = data.text || "";
    if (item.id) {
      shown = { item, text };
      editBtn.hidden = false;
    }
    if ((data.kind || kind) === "md" || looksMd(text)) {
      fileMd.replaceChildren(renderMarkdown(text));
      fileMd.hidden = false;
    } else {
      fileText.textContent = text;
      fileText.hidden = false;
    }
  } catch {
    fileEmpty.hidden = false;
    fileEmpty.textContent = "нет связи";
  }
}

function paintTabs() {
  fileTabs.replaceChildren(...openFiles.map((item) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = item.name || "файл";
    b.title = item.path || item.name || "";
    if (fileKey(item) === activeKey) b.className = "on";
    b.addEventListener("click", () => {
      if (leaveEditor()) showFile(item);
    });
    return b;
  }));
}

function applyFiles(list) {
  if (!Array.isArray(list) || !list.length) return;
  const keys = list.map(fileKey).join("|");
  const prev = openFiles.map(fileKey).join("|");
  if (keys === prev) return;
  openFiles = list;
  paintTabs();
  if (fileEdit.hidden) showFile(list[list.length - 1]);
}

function leaveEditor() {
  if (fileEdit.hidden || fileEdit.value === shown.text) return true;
  return window.confirm("Выйти без сохранения?");
}

async function saveEditor() {
  const { item } = shown;
  try {
    const r = await fetch("/api/file", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: String(item.id), text: fileEdit.value }),
    });
    const data = await r.json();
    if (!r.ok || !data.ok) {
      addMsg("sys", data.error || "не сохранилось");
      return;
    }
    addMsg("sys", `сохранил ${item.name}`);
    await showFile(item);
  } catch {
    addMsg("sys", "нет связи с jarvis");
  }
}

editBtn.addEventListener("click", () => {
  if (!shown) return;
  if (!fileEdit.hidden) {
    saveEditor();
    return;
  }
  fileMd.hidden = true;
  fileText.hidden = true;
  fileEdit.value = shown.text;
  fileEdit.hidden = false;
  editBtn.textContent = "сохранить";
  fileEdit.focus();
});

fileEdit.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && leaveEditor()) showFile(shown.item);
  if (e.key.toLowerCase() === "s" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    saveEditor();
  }
});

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
        if (e.id <= lastEvent) continue;
        addMsg(e.role, e.text, e.role === "you");
        lastEvent = e.id;
      }
    }
    applyPtt(data.ptt);
    renderVoice(data.voice);
    renderStage(data.stage);
    applyFiles(data.files);
  } catch {}
}

function addMsg(role, text, voiced = false) {
  const el = document.createElement("div");
  el.className = `msg ${role}${voiced ? " voiced" : ""}`;
  if (role === "bot" && looksMd(text)) {
    el.appendChild(renderMarkdown(text));
  } else if (role === "bot") {
    const p = document.createElement("p");
    p.className = "md-body";
    p.innerHTML = inlineMd(text);
    el.appendChild(p);
  } else {
    el.textContent = text;
  }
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
    applyPtt(data.ptt);
    renderStage(data.stage);
    applyFiles(data.files);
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
    await pollEvents();
    if (!r.ok || data.ok === false) {
      addMsg("bot", data.error || "не вышло");
    } else {
      addMsg("bot", data.result || "сделал");
      applyFiles(data.files);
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

logEl.addEventListener("click", (e) => {
  const btn = e.target.closest(".file-link");
  if (!btn) return;
  const path = btn.getAttribute("data-path");
  if (!path) return;
  if (!leaveEditor()) return;
  const item = { path, name: path.split(/\\|\//).pop(), kind: path.toLowerCase().endsWith(".pdf") ? "pdf" : "md" };
  openFiles = [...openFiles.filter((x) => x.path !== path), item];
  showFile(item);
});

addMsg("sys", "слева файлы, справа чат. стоп — клавиша pause.");
refreshStatus();
setInterval(refreshStatus, 1200);
pollEvents();
setInterval(pollEvents, 400);
