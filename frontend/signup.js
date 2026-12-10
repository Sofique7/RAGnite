// ADTU Pulse sign-up: details + ADTU ID card, checked by faculty before the account works
const $ = (id) => document.getElementById(id);
const ROLL_RE = /^ADTU\/\d+\/\d{4}-\d{2}\/[A-Z]{2,10}\/\d{3}$/;
let role = "student";

// same rule as the server: odd semesters July-December, even semesters January-June
function semesterFromRoll(roll) {
  const m = roll.match(/\/(\d{4})-(\d{2,4})\//);
  if (!m) return 0;
  const start = +m[1];
  let end = +m[2];
  if (end < 100) end += Math.floor(start / 100) * 100;
  const now = new Date();
  const months = (now.getFullYear() - start) * 12 + now.getMonth() + 1 - 7;
  if (months < 0) return 0;
  return Math.min(Math.floor(months / 6) + 1, Math.max(2, (end - start) * 2));
}
function ordinal(n) { return n + (["th", "st", "nd", "rd"][(n % 100 - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th"); }

function normaliseId(v) {
  return v.replace(/\s+/g, "").toUpperCase();
}

function checkId() {
  const v = normaliseId($("userId").value);
  const hint = $("idHint");
  if (!v) { hint.textContent = ""; hint.className = "field-hint"; return; }
  if (role === "student") {
    const ok = ROLL_RE.test(v);
    hint.textContent = ok ? "✓ Looks like an ADTU roll number" : "Use the full format: ADTU/0/2023-27/BCSI/038";
    hint.className = "field-hint " + (ok ? "ok" : "bad");
    const sem = ok ? semesterFromRoll(v) : 0;
    $("semHint").textContent = sem ? `Your semester will be set automatically: ${ordinal(sem)} semester` : "";
  } else {
    hint.textContent = "";
    hint.className = "field-hint";
  }
}

document.querySelectorAll("input[name=role]").forEach((r) =>
  r.addEventListener("change", () => {
    role = r.value;
    $("idLabel").textContent = role === "student" ? "Roll number (as on your ID card)" : "Employee ID (as on your ID card)";
    $("userId").placeholder = role === "student" ? "ADTU/0/2023-27/BCSI/038" : "e.g. ADTU/EMP/1234";
    $("progLabel").textContent = role === "student" ? "Programme" : "Department";
    $("programme").placeholder = role === "student" ? "e.g. B.Tech Computer Science & Engineering" : "e.g. Computer Science & Engineering";
    checkId();
  })
);
$("userId").addEventListener("input", checkId);

// ID card preview
$("idCard").addEventListener("change", () => {
  const f = $("idCard").files[0];
  const img = $("idPreview");
  $("idDrop").classList.toggle("has-file", !!f);
  if (!f) { img.hidden = true; return; }
  if (f.type.startsWith("image/")) {
    img.src = URL.createObjectURL(f);
    img.hidden = false;
    $("idPrompt").innerHTML = `<strong>🪪 ${escapeHtml(f.name)}</strong><span>Tap to choose a different photo</span>`;
  } else {
    img.hidden = true;
    $("idPrompt").innerHTML = `<strong>📄 ${escapeHtml(f.name)}</strong><span>Tap to choose a different file</span>`;
  }
});

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

$("signupForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("signupError");
  err.textContent = "";
  const id = normaliseId($("userId").value);
  if (role === "student" && !ROLL_RE.test(id)) return (err.textContent = "Enter your full ADTU roll number, like ADTU/0/2023-27/BCSI/038.");
  if ($("password").value !== $("password2").value) return (err.textContent = "The two passwords don't match.");
  const file = $("idCard").files[0];
  if (!file) return (err.textContent = "Please upload a photo of your ADTU ID card.");
  if (file.size > 5 * 1024 * 1024) return (err.textContent = "The ID card file must be under 5 MB.");

  const form = new FormData();
  form.append("role", role);
  form.append("user_id", id);
  form.append("name", $("name").value);
  form.append("email", $("email").value);
  form.append("programme", $("programme").value);
  form.append("password", $("password").value);
  form.append("id_card", file);

  const btn = $("signupBtn");
  btn.disabled = true;
  btn.textContent = "Checking your ID card…";
  try {
    const res = await fetch("/api/signup", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not send the request.");
    $("signupForm").hidden = true;
    $("done").hidden = false;
    $("doneText").textContent =
      `Your request for ${data.user_id} is with ${role === "student" ? "ADTU faculty" : "the ADTU Pulse admin"} for approval. ` +
      "Come back and sign in with your ID and password once it's approved.";
  } catch (ex) {
    err.textContent = ex.message === "Failed to fetch" ? "The ADTU Pulse server is not running." : ex.message;
    btn.disabled = false;
    btn.textContent = "Send request →";
  }
});
