// ADTU Pulse (RAGnite engine) frontend: chat, uploads, 4 languages and a voice assistant
const $ = (id) => document.getElementById(id);

// ---------- login: any "please log in" answer from the server goes back to the login page ----------
const realFetch = window.fetch.bind(window);
window.fetch = async (...args) => {
  const res = await realFetch(...args);
  if (res.status === 401 && !String(args[0]).includes("/api/password")) location.replace("/login");
  return res;
};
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
          <b>[${s.n}]</b> ${s.source === "adtu" ? "🏛 " : ""}${escapeHtml(s.filename)} · ${t("page")} ${s.page}${s.published ? ` · ${t("published")} ${escapeHtml(s.published)}` : ""} · ${t("match")} ${(s.score * 100).toFixed(0)}%
          ${s.doc_id ? `<a class="open-link" href="/api/documents/${escapeHtml(s.doc_id)}/file#page=${s.page}" target="_blank" rel="noopener">${t("open")} (p. ${s.page}) ↗</a>`
            : s.url ? `<a class="open-link" href="${escapeHtml(s.url)}" target="_blank" rel="noopener">${t("open")} ↗</a>` : ""}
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
const CATEGORY_ICON = { exam: "📝", "academic-calendar": "📅", rules: "📘", notices: "📢", news: "📰", general: "📄" };

// ---------- ADTU library: one button in the sidebar, a full panel when opened ----------
let allDocs = [];
let libTab = "all";

function prettyTitle(name) {
  let t = (name || "").replace(/\.(pdf|docx?|txt)$/i, "").replace(/_/g, " ").replace(/\s+/g, " ").trim();
  if (t && t === t.toUpperCase()) {   // "ACADEMIC CALENDAR 2026-27" -> "Academic Calendar 2026-27"
    t = t.toLowerCase().replace(/\b([a-z])/g, (c) => c.toUpperCase()).replace(/\b(Adtu|Ug|Pg|Cse|Btech)\b/g, (w) => w.toUpperCase());
  }
  return t;
}

function catOf(d) { return d.source === "adtu" ? d.category || "general" : "uploads"; }
function catName(c) { return (t("catNames") || {})[c] || c; }
function isRecent(d) {
  if (d.source !== "adtu" || !d.published) return false;
  return (Date.now() - new Date(d.published).getTime()) / 86400000 <= 7;
}

function fmtDate(s) {
  const d = new Date((s || "").slice(0, 10));
  if (isNaN(d)) return s || "";
  return d.toLocaleDateString(lang === "en" ? "en-IN" : `${lang}-IN`, { day: "numeric", month: "short", year: "numeric" });
}

function libCard(d, i) {
  const c = catOf(d);
  const title = prettyTitle(d.filename);
  const when = d.source === "adtu" ? d.published : d.uploaded_at;
  const canDelete = d.source !== "adtu" && me && me.role !== "student";
  return `
    <article class="lib-item" style="animation-delay:${Math.min(i, 12) * 35}ms">
      <div class="lib-item-top">
        <span class="lib-item-icon">${CATEGORY_ICON[c] || "📄"}</span>
        ${isRecent(d) ? `<span class="new-badge">${t("isNew")}</span>` : ""}
        ${canDelete ? `<button class="lib-del" data-id="${d.doc_id}" title="${t("remove")}">✕</button>` : ""}
      </div>
      <h4 title="${escapeHtml(title)}">${escapeHtml(title)}</h4>
      <small>${escapeHtml(catName(c))} · ${escapeHtml(fmtDate(when))}</small>
      <div class="lib-item-actions">
        <a class="lib-open" href="/api/documents/${d.doc_id}/file" target="_blank" rel="noopener">📄 ${t("open")}</a>
        <button class="lib-ask" data-title="${escapeHtml(title)}">💬 ${t("ask")}</button>
      </div>
      ${d.url ? `<a class="lib-src" href="${escapeHtml(d.url)}" target="_blank" rel="noopener">adtu.in ↗</a>` : ""}
    </article>`;
}

function renderLibrary() {
  const q = $("libSearch").value.trim().toLowerCase();
  const cats = [...new Set(allDocs.map(catOf))];
  const order = ["exam", "academic-calendar", "notices", "rules", "news", "general", "uploads"];
  cats.sort((a, b) => (order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99));
  if (libTab !== "all" && !cats.includes(libTab)) libTab = "all";
  $("libTabs").innerHTML = ["all", ...cats].map((c) => {
    const n = c === "all" ? allDocs.length : allDocs.filter((d) => catOf(d) === c).length;
    return `<button class="lib-tab ${c === libTab ? "active" : ""}" data-tab="${c}">${c === "all" ? t("all") : (CATEGORY_ICON[c] || "📄") + " " + escapeHtml(catName(c))} <span>${n}</span></button>`;
  }).join("");
  const shown = allDocs.filter((d) => (libTab === "all" || catOf(d) === libTab) &&
    (!q || prettyTitle(d.filename).toLowerCase().includes(q) || catName(catOf(d)).toLowerCase().includes(q)));
  $("libGrid").innerHTML = shown.length ? shown.map(libCard).join("")
    : `<p class="lib-empty">${allDocs.length ? t("nothingFound") : t("noDocs")}</p>`;
}

async function loadDocuments() {
  try {
    const { documents } = await (await fetch("/api/documents")).json();
    const adtu = documents.filter((d) => d.source === "adtu")
      .sort((a, b) => (b.published || "").localeCompare(a.published || ""));
    const mine = documents.filter((d) => d.source !== "adtu")
      .sort((a, b) => (b.uploaded_at || "").localeCompare(a.uploaded_at || ""));
    allDocs = [...adtu, ...mine];
    $("libCount").textContent = allDocs.length;
    $("libCount2").textContent = allDocs.length;
    $("libOpen").classList.toggle("has-new", adtu.some(isRecent));
    if (!$("libModal").hidden) renderLibrary();
  } catch { /* server offline: health check shows it */ }
}

function openLibrary() {
  $("libSearch").placeholder = t("searchLib");
  $("libModal").hidden = false;
  renderLibrary();
  loadSyncStatus();
  setTimeout(() => $("libSearch").focus(), 50);
}

$("libOpen").addEventListener("click", openLibrary);
$("libClose").addEventListener("click", () => ($("libModal").hidden = true));
$("libModal").addEventListener("click", (e) => { if (e.target === $("libModal")) $("libModal").hidden = true; });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") document.querySelectorAll(".modal:not([hidden])").forEach((m) => {
    if (m.id !== "pwModal" || !$("pwCancel").hidden) m.hidden = true;
  });
});
$("libSearch").addEventListener("input", renderLibrary);
$("libTabs").addEventListener("click", (e) => {
  const b = e.target.closest("[data-tab]");
  if (b) { libTab = b.dataset.tab; renderLibrary(); }
});
$("libGrid").addEventListener("click", async (e) => {
  const askBtn = e.target.closest(".lib-ask");
  const del = e.target.closest(".lib-del");
  if (askBtn) {
    $("libModal").hidden = true;
    ask(t("askAbout").replace("{t}", askBtn.dataset.title));
  }
  if (del) {
    await fetch(`/api/documents/${del.dataset.id}`, { method: "DELETE" });
    loadDocuments();
  }
});

async function loadSyncStatus() {
  try {
    const s = await (await fetch("/api/sync")).json();
    const last = s.last_crawl || s.last_folder_sync || "";
    $("lastCheck").textContent = last || t("never");
    const today = new Date().toISOString().slice(0, 10);
    const short = !last ? t("never") : last.startsWith(today) ? last.slice(11, 16) : fmtDate(last);
    $("libSummary").textContent = s.crawling ? t("syncing") : `${t("lastCheck")}: ${short}`;
  } catch {}
}

async function syncNow() {
  const btn = $("syncBtn");
  btn.disabled = true; btn.classList.add("spinning");
  const status = $("uploadStatus");
  status.className = "upload-status busy";
  status.textContent = t("syncing");
  setStatus("thinking", "");
  try {
    const data = await (await fetch("/api/sync", { method: "POST" })).json();
    const n = (data.result.folder.added || 0) + (data.result.folder.updated || 0);
    status.className = "upload-status ok";
    status.textContent = n ? t("newFound").replace("{n}", n) : t("upToDate");
  } catch (e) {
    status.className = "upload-status err";
    status.textContent = "Sync failed: " + e.message;
  }
  btn.disabled = false; btn.classList.remove("spinning");
  setStatus("idle", "");
  loadDocuments(); loadSyncStatus();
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
  const started = performance.now();
  let text = "";
  let sources = [];
  let error = "";
  let bubble = null;
  let paintQueued = false;

  // show the answer word by word as it arrives
  const paint = () => {
    paintQueued = false;
    if (!bubble) {
      typing.innerHTML = '<div class="body streaming"></div>';
      bubble = typing.querySelector(".body");
      setStatus("speaking", "");
    }
    bubble.innerHTML = renderMarkdown(text) + '<span class="cursor"></span>';
    scrollDown();
  };

  try {
    const res = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history: chatHistory.slice(-2), language: lang }),
    });
    if (!res.ok || !res.body) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || t("serverError"));
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let nl;
      while ((nl = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, nl).trim();
        buffer = buffer.slice(nl + 1);
        if (!line) continue;
        const ev = JSON.parse(line);
        if (ev.sources) sources = ev.sources;
        if (ev.t) {
          text += ev.t;
          if (!paintQueued) { paintQueued = true; requestAnimationFrame(paint); }
        }
        if (ev.error) error = ev.error;
      }
    }
  } catch (e) {
    error = e.message || t("serverError");
  }

  typing.remove();
  setStatus("idle", "");
  if (error && !text) {
    addMessage("bot", error, [], true);
  } else {
    const secs = ((performance.now() - started) / 1000).toFixed(1);
    const msg = addMessage("bot", text, sources);
    msg.querySelector(".actions")?.insertAdjacentHTML("beforeend", `<span class="timing" title="Time to answer">⚡ ${secs}s</span>`);
    chatHistory.push({ role: "user", content: question }, { role: "assistant", content: text });
    if (fromVoice || $("autoSpeak").checked) toggleSpeak(text, msg._speakBtn);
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

// Tell the user exactly why the microphone did not work, instead of failing silently
const MIC_HELP = {
  insecure: "🎙 Voice needs a secure page. On this computer open http://localhost:8000 instead of the IP address.",
  "not-allowed": "🎙 Microphone is blocked. Click the icon left of the address bar → Microphone → Allow, then reload. On a Mac also check System Settings → Privacy & Security → Microphone → Google Chrome ON.",
  "service-not-allowed": "🎙 Chrome's voice service is blocked. Use Google Chrome (not Safari) and allow the microphone.",
  network: "🎙 Voice typing needs internet: Chrome sends your speech to Google to turn it into text. Check the WiFi and try again.",
  "no-speech": "🎙 I didn't hear anything. Tap the mic and start speaking straight away.",
  "audio-capture": "🎙 No microphone found. Check that a mic is connected and selected in System Settings → Sound → Input.",
  "language-not-supported": "🎙 Chrome can't do voice typing in this language here. Try English, or type your question.",
  unsupported: "🎙 This browser can't do voice typing. Please use Google Chrome.",
};
let micErrorTimer = null;
function micError(code) {
  stopListening();
  clearTimeout(micErrorTimer);
  setStatus("error", MIC_HELP[code] || `🎙 Voice error: ${code}. Try again or type your question.`);
  micErrorTimer = setTimeout(() => setStatus("idle", ""), 9000);
  console.warn("[voice] speech recognition error:", code);
}

function startListening() {
  if (!SpeechRec) { micError("unsupported"); return; }
  if (!window.isSecureContext) { micError("insecure"); return; }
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
  let failed = false;
  recognizer.onerror = (e) => { failed = e.error !== "aborted"; if (failed) micError(e.error); else stopListening(); };
  recognizer.onend = () => {
    if (failed) return;
    stopListening();
    const text = $("question").value.trim();
    if (text) { $("question").value = ""; ask(text, true); }
  };

  $("micBtn").classList.add("listening");
  setStatus("listening", "🎙 " + t("listening"));
  try {
    recognizer.start();
  } catch (e) {
    micError(e.name === "NotAllowedError" ? "not-allowed" : e.message);
  }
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
  speechSynthesis.resume();             // Chrome can get stuck "paused"
  setTimeout(() => speakPieces(pieces, voice, btn), 60);   // give cancel() a moment, or Chrome drops the first piece
}

let speechKeepAlive = null;
function speakPieces(pieces, voice, btn) {
  clearInterval(speechKeepAlive);
  // Chrome on Mac stops long speech after ~15 s unless it is nudged
  speechKeepAlive = setInterval(() => {
    if (!speechSynthesis.speaking) { clearInterval(speechKeepAlive); return; }
    speechSynthesis.pause(); speechSynthesis.resume();
  }, 10000);
  pieces.forEach((piece, i) => {
    const u = new SpeechSynthesisUtterance(piece);
    u.lang = voice ? voice.lang : LANGS[lang].speech;
    if (voice) u.voice = voice;
    u.rate = 1.05;
    u.pitch = 1;
    if (i === pieces.length - 1) u.onend = () => { clearInterval(speechKeepAlive); if (activeBtn === btn) stopSpeaking(); };
    u.onerror = (e) => { if (e.error !== "interrupted" && e.error !== "canceled") console.warn("[voice] speech error:", e.error); };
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

$("syncBtn").addEventListener("click", syncNow);

// ---------- who is logged in ----------
const ROLE_LABEL = { student: "Student", faculty: "Faculty", admin: "Admin" };
let me = null;

async function loadMe() {
  try {
    const res = await fetch("/api/me");
    if (!res.ok) return;
    me = (await res.json()).user;
  } catch { return; }
  document.body.classList.toggle("role-student", me.role === "student");
  document.body.classList.toggle("role-staff", me.role !== "student");
  $("userName").textContent = me.name;
  showCourse();
  $("userAvatar").textContent = (me.name || "?").trim().split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  if (me.must_change) openPwModal(true);
  else if (me.role === "student" && !me.programme && !me.guest) openCourseModal();
}

// ---------- my course (programme + semester) ----------
function ordinal(n) { return n + (["th", "st", "nd", "rd"][(n % 100 - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th"); }

function showCourse() {
  const bits = [ROLE_LABEL[me.role] || me.role];
  if (me.semester) bits.push(`Sem ${me.semester}`);
  if (me.programme) bits.push(me.programme);
  if (!me.programme) bits.push(me.user_id);
  $("userRole").textContent = bits.join(" · ");
  $("userRole").title = bits.join(" · ");
  // the course card in the sidebar and the chip above the question box
  const course = [me.programme, me.semester ? `${ordinal(me.semester)} sem` : ""].filter(Boolean).join(" · ");
  const label = course || (me.role === "student" ? "Choose your course" : "Choose your department");
  $("courseLabel").textContent = label;
  $("courseChipText").textContent = label;
  $("courseCard").classList.toggle("unset", !course);
  $("courseChip").classList.toggle("unset", !course);
}

function openCourseModal() {
  const student = me.role === "student";
  $("courseProgLabel").textContent = student ? "Programme" : "Department";
  $("courseProgramme").value = me.programme || "";
  $("courseSemWrap").hidden = !student;
  const autoSem = me.semester_auto ? me.semester : 0;
  const sel = $("courseSemester");
  sel.innerHTML = `<option value="0">Automatic${autoSem ? ` – ${ordinal(autoSem)} semester` : ""}</option>` +
    Array.from({ length: 10 }, (_, i) => `<option value="${i + 1}">${ordinal(i + 1)} semester</option>`).join("");
  sel.value = me.semester_auto ? "0" : String(me.semester || 0);
  $("courseError").textContent = "";
  $("courseModal").hidden = false;
  $("courseProgramme").focus();
}

$("courseBtn").addEventListener("click", openCourseModal);
$("courseCard").addEventListener("click", openCourseModal);
$("courseChip").addEventListener("click", openCourseModal);
$("courseCancel").addEventListener("click", () => ($("courseModal").hidden = true));
$("courseForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await fetch("/api/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ programme: $("courseProgramme").value, semester: +$("courseSemester").value }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not save.");
    me = { ...me, ...data.user };
    showCourse();
    $("courseModal").hidden = true;
  } catch (err) {
    $("courseError").textContent = err.message;
  }
});

function openPwModal(forced) {
  $("pwForm").reset();
  $("pwError").textContent = "";
  $("pwNote").textContent = forced ? "You signed in with a temporary password. Please choose your own." : "";
  $("pwCancel").hidden = !!forced;
  $("pwModal").hidden = false;
  $("pwOld").focus();
}

$("pwBtn").addEventListener("click", () => openPwModal(false));
$("pwCancel").addEventListener("click", () => ($("pwModal").hidden = true));
$("pwForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if ($("pwNew").value !== $("pwNew2").value) {
    $("pwError").textContent = "The two new passwords don't match.";
    return;
  }
  try {
    const res = await fetch("/api/password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ old_password: $("pwOld").value, new_password: $("pwNew").value }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not change the password.");
    $("pwModal").hidden = true;
    if (me) me.must_change = false;
  } catch (err) {
    $("pwError").textContent = err.message;
  }
});

$("logoutBtn").addEventListener("click", async () => {
  try { await realFetch("/api/logout", { method: "POST" }); } catch {}
  location.replace("/login");
});

// ---------- sign-up requests (faculty approve students, admin approves faculty) ----------
const CHECK_LABEL = {
  match: ["ok", "✓ ID card matches"],
  partial: ["warn", "⚠ Partly matches"],
  no_match: ["bad", "✕ Doesn't match"],
  unavailable: ["muted", "Check by eye"],
};

async function loadRequests() {
  if (!me || me.role === "student") return [];
  try {
    const res = await fetch("/api/requests");
    if (!res.ok) return [];
    const { requests } = await res.json();
    $("reqCount").textContent = requests.length;
    $("reqBtn").classList.toggle("has-new", requests.length > 0);
    return requests;
  } catch { return []; }
}

function requestCard(r) {
  const [cls, label] = CHECK_LABEL[r.id_check?.status] || CHECK_LABEL.unavailable;
  const proof = `/api/requests/proof?user_id=${encodeURIComponent(r.user_id)}`;
  const detail = [
    ...(r.id_check?.found || []).map((f) => `✓ ${f}`),
    ...(r.id_check?.missing || []).map((f) => `✕ ${f} not found`),
  ].join(" · ") || escapeHtml(r.id_check?.note || "");
  return `
    <div class="req-item">
      <a class="req-proof" href="${proof}" target="_blank" rel="noopener">
        ${r.proof_type === "pdf" ? `<span class="pdf-thumb">📄 PDF</span>` : `<img src="${proof}" alt="ID card of ${escapeHtml(r.name)}" />`}
      </a>
      <div class="req-info">
        <strong>${escapeHtml(r.name)}</strong>
        <span>${escapeHtml(r.user_id)}</span>
        <span>${r.role === "faculty" ? "👩‍🏫 Faculty" : "🎓 Student"}${r.programme ? " · " + escapeHtml(r.programme) : ""}${r.email ? " · " + escapeHtml(r.email) : ""} · ${escapeHtml(r.created)}</span>
        <span class="check ${cls}" title="Automatic check of the card photo">${label}</span>
        <small>${detail}</small>
        <div class="req-actions">
          <button class="ghost-btn" data-reject="${escapeHtml(r.user_id)}">Reject</button>
          <button class="login-btn" data-approve="${escapeHtml(r.user_id)}">Approve</button>
        </div>
      </div>
    </div>`;
}

async function openRequests() {
  $("reqModal").hidden = false;
  $("reqList").innerHTML = `<p class="muted">Loading…</p>`;
  const list = await loadRequests();
  $("reqList").innerHTML = list.length ? list.map(requestCard).join("") : `<p class="muted">No requests waiting. 🎉</p>`;
}

async function decide(userId, approve) {
  let reason = "";
  if (!approve) {
    reason = window.prompt(`Reason for rejecting ${userId}? (shown to them when they try to sign in)`, "The ID card could not be verified.");
    if (reason === null) return;
  }
  const res = await fetch("/api/requests/decide", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, approve, reason }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    window.alert(data.detail || "Could not save the decision.");
  }
  openRequests();
}

$("reqBtn").addEventListener("click", openRequests);
$("reqClose").addEventListener("click", () => ($("reqModal").hidden = true));
$("reqList").addEventListener("click", (e) => {
  const a = e.target.closest("[data-approve]");
  const r = e.target.closest("[data-reject]");
  if (a) decide(a.dataset.approve, true);
  if (r) decide(r.dataset.reject, false);
});
setInterval(loadRequests, 30000);

loadMe().then(loadRequests);
applyLanguage();
loadSyncStatus();
setInterval(checkHealth, 15000);
// the server checks the knowledge_base folder every minute: refresh the library list too
setInterval(() => { loadDocuments(); loadSyncStatus(); }, 30000);
