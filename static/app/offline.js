function isTailscaleAddress(hostname) {
  const tailscaleRange = /^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+$/;
  return tailscaleRange.test(hostname) || hostname.endsWith(".ts.net") || (!hostname.includes(".") && hostname !== "localhost");
}

function describeElapsed(milliseconds) {
  const seconds = Math.round(milliseconds / 1000);
  if (seconds < 60) return `${seconds} seconds ago`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return minutes === 1 ? "1 minute ago" : `${minutes} minutes ago`;
  const hours = Math.round(minutes / 60);
  return hours === 1 ? "1 hour ago" : `${hours} hours ago`;
}

function setCheck(id, state, label, detail) {
  const row = document.getElementById(id);
  const icon = row.querySelector("i");
  icon.className = state === "good" ? "" : state;
  icon.textContent = state === "good" ? "✓" : state === "bad" ? "!" : "?";
  row.querySelector("span").textContent = label;
  row.querySelector("small").textContent = detail;
}

function renderOffline() {
  document.getElementById("check-tailscale").hidden = !isTailscaleAddress(location.hostname);
  if (navigator.onLine === false) setCheck("check-online", "bad", "This iPhone is offline", "Check mobile data or Wi-Fi");
  else setCheck("check-online", "good", "This iPhone is online", "Mobile data or Wi-Fi is working");
  const heard = lastHeardTime ? `Last heard from your Mac ${describeElapsed(Date.now() - lastHeardTime)}` : "Your Mac hasn't answered yet";
  if (!lastHeardTime) setCheck("check-awake", "unknown", heard, "After a reinstall, open the new link from show-link.command");
  else if (keepAwakeEnabled) setCheck("check-awake", "good", heard, "Keep Mac Awake is on");
  else setCheck("check-awake", "unknown", heard, "If it's asleep, turn on Keep Mac Awake next time");
  document.getElementById("check-link-detail").textContent = location.host;
}

function scheduleOffline() {
  if (offlineTimer || !offlineScreen.hidden) return;
  offlineTimer = setTimeout(() => {
    offlineTimer = null;
    if (socket && socket.readyState === WebSocket.OPEN) return;
    if (!startScreen.hidden) return;
    renderOffline();
    offlineScreen.hidden = false;
  }, OFFLINE_DELAY_MS);
}

function hideOffline() {
  clearTimeout(offlineTimer);
  offlineTimer = null;
  offlineScreen.hidden = true;
}

setInterval(() => { if (!offlineScreen.hidden) renderOffline(); }, 1000);

document.getElementById("try-again-button").addEventListener("click", () => {
  haptic();
  if (!socket || socket.readyState !== WebSocket.OPEN) {
    if (socket) {
      socket.onclose = null;
      try { socket.close(); } catch {}
    }
    socket = null;
    connect();
  }
});
