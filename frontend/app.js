// RAGnite frontend: chat, uploads, 4 languages and a voice assistant
const $ = (id) => document.getElementById(id);
const messages = $("messages");
const chatHistory = []; // recent turns, so follow-up questions work

// ---------- saved settings (browser storage can fail, so wrap it) ----------
function load(key, fallback) {
  try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
}
function save(key, value) {
  try { localStorage.setItem(key, value); } catch {}
}

let lang = load("ragnite-lang", "en");
if (!LANGS[lang]) lang = "en";
const t = (key) => I18N[lang][key] ?? I18N.en[key];

// ---------- language ----------
function applyLanguage() {
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
  $("question").placeholder = t("placeholder");

  const chips = $("suggestions"); // gone once the chat has started
  if (chips) {
    chips.innerHTML = "";
    t("chips").forEach((text) => {
      const b = document.createElement("button");
      b.className = "chip";
      b.textContent = text;
      b.onclick = () => ask(text);
      chips.appendChild(b);
    });
  }

  document.querySelectorAll("#langSwitch button").forEach((b) => b.classList.toggle("active", b.dataset.lang === lang));
  loadDocuments();
  checkHealth();
}

Object.entries(LANGS).forEach(([code, info]) => {
  const b = document.createElement("button");
  b.textContent = info.label;
  b.dataset.lang = code;
  b.onclick = () => { lang = code; save("ragnite-lang", code); stopSpeaking(); applyLanguage(); };
  $("langSwitch").appendChild(b);
});

// ---------- status pill + 3D orb state ----------
function setStatus(state, text) {
  const bar = $("statusBar");
  bar.className = "status-bar" + (text ? ` show ${state}` : "");
  bar.textContent = text || "";
  window.setOrbState && window.setOrbState(state);
}

// ---------- helpers ----------
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function renderMarkdown(text) {
  const lines = escapeHtml(text).split("\n");
  let html = "", inList = false;
  for (let line of lines) {
    line = line.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\[(\d+)\]/g, "<sup>[$1]</sup>");
    if (/^\s*([-*•]|\d+\.)\s+/.test(line)) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${line.replace(/^\s*([-*•]|\d+\.)\s+/, "")}</li>`;
    } else {
      if (inList) { html += "</ul>"; inList = false; }
      if (line.trim()) html += `<p>${line}</p>`;
    }
  }
  return html + (inList ? "</ul>" : "");
}

function scrollDown() { messages.scrollTop = messages.scrollHeight; }

function addMessage(role, text, sources = [], isError = false) {
  messages.querySelector(".welcome")?.remove();
  document.body.classList.remove("empty");

  const div = document.createElement("div");
  div.className = `msg ${role}${isError ? " error" : ""}`;

  if (role === "user") {
    div.textContent = text;
  } else {
    div.innerHTML = `<div class="body">${renderMarkdown(text)}</div>`;
    if (!isError) {
      const actions = document.createElement("div");
      actions.className = "actions";
      const speakBtn = document.createElement("button");
      speakBtn.textContent = "🔊 " + t("speak");
      speakBtn.onclick = () => toggleSpeak(text, speakBtn);
      const copyBtn = document.createElement("button");
      copyBtn.textContent = "📋 " + t("copy");
      copyBtn.onclick = () => {
        navigator.clipboard?.writeText(text);
        copyBtn.textContent = "✓ " + t("copied");
        setTimeout(() => (copyBtn.textContent = "📋 " + t("copy")), 1500);
      };
      actions.append(speakBtn, copyBtn);
      div.appendChild(actions);
      div._speakBtn = speakBtn;
    }
    if (sources.length) {
      const items = sources.map((s) => `
        <div class="source">
          <b>[${s.n}]</b> ${escapeHtml(s.filename)} · ${t("page")} ${s.page} · ${t("match")} ${(s.score * 100).toFixed(0)}%
          <p>${escapeHtml(s.snippet)}</p>
        </div>`).join("");
      div.insertAdjacentHTML("beforeend", `<details class="sources"><summary>📄 ${sources.length} ${t("sources")}</summary>${items}</details>`);
    }
  }
  messages.appendChild(div);
  scrollDown();
  return div;
}

function showTyping() {
  const div = document.createElement("div");
  div.className = "msg bot";
  div.innerHTML = '<div class="typing"><span></span><span></span><span></span></div>';
  messages.appendChild(div);
  scrollDown();
  return div;
}

// ---------- documents ----------
async function loadDocuments() {
  try {
    const { documents } = await (await fetch("/api/documents")).json();
    $("docCount").textContent = documents.length;
    const list = $("docList");
    if (!documents.length) {
      list.innerHTML = `<li class="empty-note">${t("noDocs")}</li>`;
      return;
    }
    list.innerHTML = documents.map((d, i) => `
      <li style="animation-delay:${i * 60}ms">
        <div class="name" title="${escapeHtml(d.filename)}">📄 ${escapeHtml(d.filename)}
          <small>${d.chunks} chunks · ${escapeHtml(d.uploaded_at)}</small></div>
        <button data-id="${d.doc_id}" title="${t("remove")}">✕</button>
      </li>`).join("");
    list.querySelectorAll("button").forEach((btn) =>
      btn.addEventListener("click", async () => {
        await fetch(`/api/documents/${btn.dataset.id}`, { method: "DELETE" });
        loadDocuments();
      })
    );
  } catch { /* server offline: health check shows it */ }
}

async function uploadFiles(files) {
  if (!files.length) return;
  const status = $("uploadStatus");
  status.className = "upload-status busy";
  status.textContent = t("processing").replace("{n}", files.length);
  setStatus("thinking", "");
  const form = new FormData();
  for (const f of files) form.append("files", f);
  try {
    const data = await (await fetch("/api/upload", { method: "POST", body: form })).json();
    if (data.errors?.length) {
      status.className = "upload-status err";
      status.textContent = data.errors.map((e) => `${e.filename}: ${e.error}`).join(" | ");
    } else {
      status.className = "upload-status ok";
      status.textContent = data.uploaded.map((u) => `✓ ${u.filename} (${u.chunks} chunks)`).join("  ");
    }
  } catch (e) {
    status.className = "upload-status err";
    status.textContent = t("uploadFailed") + ": " + e.message;
  }
  setStatus("idle", "");
  $("fileInput").value = "";
  loadDocuments();
}

// ---------- chat ----------
async function ask(question, fromVoice = false) {
  question = question.trim();
  if (!question) return;
  stopSpeaking();
  addMessage("user", question);
  $("sendBtn").disabled = true;
  const typing = showTyping();
  setStatus("thinking", t("thinking"));
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history: chatHistory.slice(-4), language: lang }),
    });
    const data = await res.json();
    typing.remove();
    setStatus("idle", "");
    if (!res.ok) {
      addMessage("bot", data.detail || "Error", [], true);
    } else {
      const msg = addMessage("bot", data.answer, data.sources);
      chatHistory.push({ role: "user", content: question }, { role: "assistant", content: data.answer });
      if (fromVoice || $("autoSpeak").checked) toggleSpeak(data.answer, msg._speakBtn);
    }
  } catch {
    typing.remove();
    setStatus("idle", "");
    addMessage("bot", t("serverError"), [], true);
  }
  $("sendBtn").disabled = false;
}

async function checkHealth() {
  try {
    const h = await (await fetch("/api/health")).json();
    $("health").innerHTML = `<span class="dot" style="color:var(--ok);background:var(--ok)"></span>${t("online")} · LLM: ${escapeHtml(h.llm_provider)}`;
  } catch {
    $("health").innerHTML = `<span class="dot" style="color:var(--err);background:var(--err)"></span>${t("offline")}`;
  }
}

// ---------- voice input (speech to text) ----------
const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognizer = null;

function startListening() {
  if (!SpeechRec) { alert(t("voiceUnsupported")); return; }
  stopSpeaking();
  recognizer = new SpeechRec();
  recognizer.lang = LANGS[lang].speech;
  recognizer.interimResults = true;
  recognizer.continuous = false;
  let finalText = "";

  recognizer.onresult = (e) => {
    let interim = "";
    for (const r of e.results) {
      if (r.isFinal) finalText = r[0].transcript;
      else interim += r[0].transcript;
    }
    $("question").value = finalText || interim;
  };
  recognizer.onerror = () => stopListening();
  recognizer.onend = () => {
    stopListening();
    const text = $("question").value.trim();
    if (text) { $("question").value = ""; ask(text, true); }
  };

  $("micBtn").classList.add("listening");
  setStatus("listening", "🎙 " + t("listening"));
  recognizer.start();
}

function stopListening() {
  $("micBtn").classList.remove("listening");
  if ($("statusBar").classList.contains("listening")) setStatus("idle", "");
}

$("micBtn").onclick = () => {
  if ($("micBtn").classList.contains("listening")) recognizer && recognizer.stop();
  else startListening();
};

// ---------- voice output (text to speech) ----------
let voices = [];
function refreshVoices() { voices = window.speechSynthesis ? speechSynthesis.getVoices() : []; }
if (window.speechSynthesis) {
  refreshVoices();
  speechSynthesis.onvoiceschanged = refreshVoices;
}

// Pick the clearest voice for the language.
// Chrome's "Google" voices and Mac "Enhanced/Premium" voices sound much better.
function pickVoice() {
  const want = LANGS[lang].speech.toLowerCase();
  const prefixes = lang === "as" ? ["as", "bn"] : [lang]; // Assamese: Bengali voice reads the same script
  let best = null, bestScore = -1;
  for (const v of voices) {
    const vl = v.lang.toLowerCase().replace("_", "-");
    const p = prefixes.findIndex((x) => vl.startsWith(x));
    if (p === -1) continue;
    let score = 10 - p * 5;
    if (vl === want) score += 3;
    if (/google/i.test(v.name)) score += 4;
    if (/enhanced|premium|natural/i.test(v.name)) score += 3;
    if (score > bestScore) { best = v; bestScore = score; }
  }
  return best;
}

// Join sentences into pieces of about 200 characters:
// fewer pauses than one-sentence pieces, and short enough that Chrome won't cut off
function splitForSpeech(text) {
  const sentences = text.match(/[^.!?।\n]+[.!?।]?/g) || [text];
  const pieces = [];
  let cur = "";
  for (const s of sentences) {
    if ((cur + " " + s).length > 200 && cur) { pieces.push(cur.trim()); cur = s; }
    else cur += " " + s;
  }
  if (cur.trim()) pieces.push(cur.trim());
  return pieces;
}

let activeBtn = null;
function stopSpeaking() {
  if (window.speechSynthesis) speechSynthesis.cancel();
  if (activeBtn) { activeBtn.classList.remove("playing"); activeBtn.textContent = "🔊 " + t("speak"); }
  activeBtn = null;
  if ($("statusBar") && !$("statusBar").classList.contains("show")) window.setOrbState && window.setOrbState("idle");
}

function toggleSpeak(text, btn) {
  if (!window.speechSynthesis) return;
  if (activeBtn === btn) { stopSpeaking(); return; }
  stopSpeaking();

  const clean = text
    .replace(/\[\d+\]/g, "")          // remove [1] citations
    .replace(/[*#•_`>]/g, "")         // remove markdown symbols
    .replace(/^\s*[-–]\s*/gm, "")     // remove bullet dashes
    .replace(/\s+/g, " ")
    .trim();
  const voice = pickVoice();
  if (!voice && lang !== "en") console.warn(t("noVoice"));

  activeBtn = btn;
  if (btn) { btn.classList.add("playing"); btn.textContent = "⏹ " + t("stop"); }
  window.setOrbState && window.setOrbState("speaking");

  const pieces = splitForSpeech(clean);
  pieces.forEach((piece, i) => {
    const u = new SpeechSynthesisUtterance(piece);
    u.lang = voice ? voice.lang : LANGS[lang].speech;
    if (voice) u.voice = voice;
    u.rate = 1.05;
    u.pitch = 1;
    if (i === pieces.length - 1) u.onend = () => { if (activeBtn === btn) stopSpeaking(); };
    speechSynthesis.speak(u);
  });
}

// ---------- events ----------
$("chatForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = $("question").value;
  $("question").value = "";
  ask(q);
});

$("question").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("chatForm").requestSubmit(); }
});
$("question").addEventListener("input", (e) => {
  e.target.style.height = "auto";
  e.target.style.height = Math.min(e.target.scrollHeight, 160) + "px";
});

$("fileInput").addEventListener("change", (e) => uploadFiles(e.target.files));
const dz = $("dropzone");
dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("drag"); });
dz.addEventListener("dragleave", () => dz.classList.remove("drag"));
dz.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("drag"); uploadFiles(e.dataTransfer.files); });

// 3D tilt on the upload box
dz.addEventListener("mousemove", (e) => {
  const r = dz.getBoundingClientRect();
  const x = (e.clientX - r.left) / r.width - 0.5;
  const y = (e.clientY - r.top) / r.height - 0.5;
  dz.style.transform = `perspective(600px) rotateY(${x * 14}deg) rotateX(${-y * 14}deg)`;
});
dz.addEventListener("mouseleave", () => (dz.style.transform = ""));

$("autoSpeak").checked = load("ragnite-autospeak", "0") === "1";
$("autoSpeak").addEventListener("change", (e) => save("ragnite-autospeak", e.target.checked ? "1" : "0"));

applyLanguage();
setInterval(checkHealth, 15000);
