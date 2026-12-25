const chatThread = document.getElementById("chat-thread");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const micBtn = document.getElementById("mic-btn");
const micStatus = document.getElementById("mic-status");
const headerAvatar = document.getElementById("header-avatar");
const heroAvatar = document.getElementById("hero-avatar");
const statePill = document.getElementById("state-pill");
const tierBtn = document.getElementById("tier-btn");
const auditBtn = document.getElementById("audit-btn");
const auditDialog = document.getElementById("audit-dialog");
const closeAuditBtn = document.getElementById("close-audit-btn");
const auditList = document.getElementById("audit-list");
const installBtn = document.getElementById("install-btn");

let currentTier = "prod";
let alertSettleTimer = null;
let deferredPrompt = null;
const inMemoryHistory = []; // Ephemeral only; never written to localStorage

function setAvatarState(state) {
  if (alertSettleTimer) {
    clearTimeout(alertSettleTimer);
    alertSettleTimer = null;
  }
  headerAvatar.setAttribute("state", state);
  heroAvatar.setAttribute("state", state);
  statePill.textContent = state;
  statePill.setAttribute("data-state", state);

  if (state === "alert") {
    alertSettleTimer = setTimeout(() => {
      if (headerAvatar.getAttribute("state") === "alert") {
        setAvatarState("idle");
      }
    }, 6000);
  }
}

document.addEventListener("sherlock-state-settled", (ev) => {
  const next = ev.detail?.to || "idle";
  statePill.textContent = next;
  statePill.setAttribute("data-state", next);
  if (ev.target === heroAvatar) {
    headerAvatar.setAttribute("state", next);
  } else if (ev.target === headerAvatar) {
    heroAvatar.setAttribute("state", next);
  }
});

function escapeHtml(str) {
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderMarkdownLite(text) {
  let html = escapeHtml(text);
  html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
  html = html.replace(
    /(https?:\/\/[^\s<]+)/g,
    '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>'
  );
  html = html.replace(/\n/g, "<br />");
  return html;
}

function persistMetadataOnly(toolCalls) {
  if (!Array.isArray(toolCalls) || toolCalls.length === 0) return;
  try {
    const key = "sherlock_meta_log";
    const existing = JSON.parse(localStorage.getItem(key) || "[]");
    for (const tc of toolCalls) {
      existing.push({
        timestamp: new Date().toISOString(),
        tool_name: tc.name || "unknown",
        learner_code: tc.result?.learner_code || tc.args?.learner_code || "N/A",
        status: tc.result?.status || "OK",
      });
    }
    localStorage.setItem(key, JSON.stringify(existing.slice(-50)));
  } catch {
    // Ignore storage quota errors
  }
}

function appendMessage(role, text, options = {}) {
  const div = document.createElement("article");
  div.className = `msg ${role}${options.isAlert ? " is-alert" : ""}`;
  div.innerHTML = renderMarkdownLite(text);

  if (Array.isArray(options.toolCalls) && options.toolCalls.length > 0) {
    const badges = document.createElement("div");
    badges.className = "tool-badges";
    for (const tc of options.toolCalls) {
      const span = document.createElement("span");
      const isAlert = Boolean(tc.result?.alert);
      span.className = `tool-badge${isAlert ? " alert" : ""}`;
      span.textContent = `${tc.name} · ${tc.result?.status || "OK"}`;
      badges.appendChild(span);
    }
    div.appendChild(badges);
  }

  chatThread.appendChild(div);
  chatThread.scrollTop = chatThread.scrollHeight;
}

async function sendMessage(rawText) {
  const text = rawText.trim();
  if (!text) return;

  appendMessage("user", text);
  inMemoryHistory.push({ role: "user", content: text });
  chatInput.value = "";
  chatInput.style.height = "auto";
  setAvatarState("thinking");

  try {
    const resp = await fetch("/api/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Sherlock-Tier": currentTier,
      },
      body: JSON.stringify({
        message: text,
        tier: currentTier,
        history: inMemoryHistory.slice(-6),
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data.error || "Request failed");
    }

    const isAlert = data.avatar_state === "alert";
    appendMessage("assistant", data.reply || "Done.", {
      isAlert,
      toolCalls: data.tool_calls || [],
    });
    inMemoryHistory.push({ role: "assistant", content: data.reply || "" });
    persistMetadataOnly(data.tool_calls || []);
    setAvatarState(isAlert ? "alert" : "idle");
  } catch (err) {
    appendMessage("assistant", `Could not reach Sherlock server: ${err.message}`, {
      isAlert: true,
    });
    setAvatarState("alert");
  }
}

chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  sendMessage(chatInput.value);
});

chatInput.addEventListener("input", () => {
  chatInput.style.height = "auto";
  chatInput.style.height = `${Math.min(chatInput.scrollHeight, 120)}px`;
});

chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage(chatInput.value);
  }
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    const prompt = chip.getAttribute("data-prompt");
    if (prompt) sendMessage(prompt);
  });
});

tierBtn.addEventListener("click", () => {
  currentTier = currentTier === "prod" ? "trial" : "prod";
  tierBtn.textContent = currentTier === "prod" ? "Prod" : "Trial";
  tierBtn.setAttribute("data-tier", currentTier);
});

auditBtn.addEventListener("click", async () => {
  auditList.innerHTML = "<div class='audit-row'>Loading metadata…</div>";
  auditDialog.showModal();
  try {
    const resp = await fetch("/api/audit-log");
    const data = await resp.json();
    const events = data.events || [];
    if (events.length === 0) {
      auditList.innerHTML = "<div class='audit-row'>No tool events recorded yet.</div>";
      return;
    }
    auditList.innerHTML = events
      .map(
        (ev) => `
        <div class="audit-row">
          <div>
            <strong>${escapeHtml(ev.tool_name)}</strong> · <code>${escapeHtml(ev.learner_code)}</code><br />
            <span style="color:var(--muted)">${escapeHtml(ev.timestamp)}</span>
          </div>
          <span>${escapeHtml(ev.status)}</span>
        </div>`
      )
      .join("");
  } catch {
    auditList.innerHTML = "<div class='audit-row'>Failed to load audit log.</div>";
  }
});

closeAuditBtn.addEventListener("click", () => auditDialog.close());

// Hold-to-speak voice input
const SpeechRecognition =
  window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition = null;
let capturedTranscript = "";
let isHoldingMic = false;

function startListening(e) {
  e.preventDefault();
  if (isHoldingMic) return;
  isHoldingMic = true;
  capturedTranscript = "";
  micBtn.classList.add("listening");
  micStatus.classList.remove("hidden");
  setAvatarState("listening");

  if (SpeechRecognition) {
    recognition = new SpeechRecognition();
    recognition.lang = "en-GB";
    recognition.interimResults = true;
    recognition.continuous = true;
    recognition.onresult = (event) => {
      let text = "";
      for (let i = 0; i < event.results.length; i++) {
        text += event.results[i][0].transcript;
      }
      capturedTranscript = text.trim();
      if (capturedTranscript) {
        chatInput.value = capturedTranscript;
      }
    };
    recognition.onerror = () => {};
    try {
      recognition.start();
    } catch {
      // Ignore already-started errors
    }
  }
}

function stopListening() {
  if (!isHoldingMic) return;
  isHoldingMic = false;
  micBtn.classList.remove("listening");
  micStatus.classList.add("hidden");

  if (recognition) {
    try {
      recognition.stop();
    } catch {
      // Ignore stop errors
    }
    recognition = null;
  }

  const textToSend = (capturedTranscript || chatInput.value).trim();
  if (textToSend) {
    sendMessage(textToSend);
  } else {
    setAvatarState("idle");
  }
}

micBtn.addEventListener("pointerdown", startListening);
window.addEventListener("pointerup", stopListening);
window.addEventListener("pointercancel", stopListening);

// PWA Service Worker & Install prompt
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}

window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  deferredPrompt = e;
  installBtn.classList.remove("hidden");
});

installBtn.addEventListener("click", async () => {
  if (!deferredPrompt) return;
  deferredPrompt.prompt();
  await deferredPrompt.userChoice;
  deferredPrompt = null;
  installBtn.classList.add("hidden");
});
