// ADTU Pulse login page
const form = document.getElementById("loginForm");
const errorBox = document.getElementById("loginError");
const btn = document.getElementById("loginBtn");
const pw = document.getElementById("password");

document.getElementById("showPw").addEventListener("click", (e) => {
  const hidden = pw.type === "password";
  pw.type = hidden ? "text" : "password";
  e.target.textContent = hidden ? "Hide" : "Show";
});

// already logged in? go straight to the app
fetch("/api/me").then((r) => { if (r.ok) location.replace("/"); }).catch(() => {});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  errorBox.textContent = "";
  btn.disabled = true;
  btn.textContent = "Signing in…";
  try {
    const res = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: document.getElementById("userId").value, password: pw.value }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not sign in.");
    location.replace("/");
  } catch (err) {
    errorBox.textContent = err.message === "Failed to fetch" ? "The ADTU Pulse server is not running." : err.message;
    form.classList.remove("shake"); void form.offsetWidth; form.classList.add("shake");
    btn.disabled = false;
    btn.textContent = "Sign in →";
  }
});
