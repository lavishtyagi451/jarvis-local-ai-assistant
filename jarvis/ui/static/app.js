const chatScroll = document.getElementById("chatScroll");
const welcomeBlock = document.getElementById("welcomeBlock");
const commandForm = document.getElementById("commandForm");
const commandInput = document.getElementById("commandInput");
const statusLabel = document.getElementById("statusLabel");
const sideOrb = document.getElementById("sideOrb");
const micBtn = document.getElementById("micBtn");
const stopBtn = document.getElementById("stopBtn");
const modelSelect = document.getElementById("modelSelect");
const screenPill = document.getElementById("screenPill");

let micEnabled = false;
let ws = null;

function setOrbState(state) {
  const label = (state || "idle").replace(/_/g, " ");
  statusLabel.textContent = label.charAt(0).toUpperCase() + label.slice(1);
  sideOrb.className = "orb";
  if (state === "listening_for_wake_word" || state === "awaiting_command") {
    sideOrb.classList.add("listening");
  } else if (state === "processing") {
    sideOrb.classList.add("processing");
  } else if (state === "speaking") {
    sideOrb.classList.add("speaking");
  }
}

function setMicState(enabled) {
  micEnabled = Boolean(enabled);
  micBtn.textContent = micEnabled ? "Mic On" : "Mic Off";
  micBtn.classList.toggle("mic-on", micEnabled);
}

function updateScreen(screen) {
  if (!screen) return;
  const title = screen.window_title || "Desktop";
  screenPill.textContent = `Seeing: ${title}`;
}

function appendMessage(entry) {
  if (!entry || !entry.text) return;
  if (welcomeBlock) welcomeBlock.style.display = "none";
  const div = document.createElement("div");
  div.className = `msg ${entry.role === "user" ? "user" : "assistant"}`;
  const textNode = document.createElement("div");
  textNode.textContent = entry.role === "user" ? `u = ${entry.text}` : entry.text;
  div.appendChild(textNode);

  if (entry.timestamp) {
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = entry.timestamp;
    div.appendChild(meta);
  }
  chatScroll.appendChild(div);
  chatScroll.scrollTop = chatScroll.scrollHeight;
}

function clearMessages() {
  chatScroll.querySelectorAll(".msg").forEach((el) => el.remove());
  if (welcomeBlock) welcomeBlock.style.display = "block";
}

function sendCommand(text) {
  const clean = (text || "").trim();
  if (!clean) return;
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ action: "command", text: clean }));
  } else {
    fetch("/api/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: clean }),
    });
  }
  commandInput.value = "";
}

function connectWS() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    if (data.type === "snapshot") {
      clearMessages();
      (data.history || []).forEach(appendMessage);
      setOrbState(data.state);
      setMicState(data.mic_enabled);
      updateScreen(data.screen);
      if (data.active_provider) modelSelect.value = data.active_provider;
    } else if (data.type === "message") {
      appendMessage(data.entry);
    } else if (data.type === "state") {
      setOrbState(data.state);
    } else if (data.type === "mic") {
      setMicState(data.enabled);
    } else if (data.type === "screen") {
      updateScreen(data.screen);
    } else if (data.type === "model_changed") {
      modelSelect.value = data.active_provider;
    } else if (data.type === "cleared") {
      clearMessages();
    }
  };
  ws.onclose = () => setTimeout(connectWS, 1500);
}

commandForm.addEventListener("submit", (e) => {
  e.preventDefault();
  sendCommand(commandInput.value);
});

micBtn.addEventListener("click", () => {
  fetch("/api/mic", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled: !micEnabled }),
  });
});

stopBtn.addEventListener("click", () => fetch("/api/cancel", { method: "POST" }));
document.getElementById("newChatBtn").addEventListener("click", () => fetch("/api/clear", { method: "POST" }));
document.getElementById("observeBtn").addEventListener("click", () => sendCommand("what is on my screen?"));

function openMiniBar() {
  window.open("/mini", "JarvisMiniBar", "width=540,height=190");
}
document.getElementById("openMiniBtn").addEventListener("click", openMiniBar);
document.getElementById("miniHeaderBtn").addEventListener("click", openMiniBar);

modelSelect.addEventListener("change", () => {
  fetch("/api/model", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ provider: modelSelect.value }),
  });
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => sendCommand(chip.dataset.cmd));
});

connectWS();
