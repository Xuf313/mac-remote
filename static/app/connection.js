const SLOW_ROUND_TRIP_MS = 160;
const PING_INTERVAL_MS = 2000;
const PONG_TIMEOUT_MS = 6500;
const OFFLINE_DELAY_MS = 3000;
const latencyText = document.getElementById("latency-text");
const slowBanner = document.getElementById("slow-banner");
const previewLayer = document.getElementById("preview");
const previewCursor = document.getElementById("preview-cursor");
const PREVIEW_SLOW_ROUND_TRIP_MS = 80;
const PREVIEW_FAST_WIDTH = 1600;
const PREVIEW_SLOW_WIDTH = 720;
const PREVIEW_SLOW_DELAY_MS = 600;
const videoPreviewSupported = "VideoDecoder" in window && "EncodedVideoChunk" in window;
let requestedVideoPreview = false;
let videoDecoder = null;
let lastKeyFrameRequest = 0;
let previewPermissionTimer = null;
const offlineScreen = document.getElementById("offline");

function showNotice(message) {
  const notice = document.getElementById("notice");
  notice.textContent = message;
  notice.classList.add("on");
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => notice.classList.remove("on"), 3200);
}

function startPinging() {
  stopPinging();
  pingTimer = setInterval(() => {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    if (Date.now() - lastPongTime > PONG_TIMEOUT_MS) {
      dropConnection();
      return;
    }
    socket.send(JSON.stringify({ type: "ping", sent: performance.now() }));
  }, PING_INTERVAL_MS);
  socket.send(JSON.stringify({ type: "ping", sent: performance.now() }));
}

function dropConnection() {
  if (typeof stopRtc === "function") stopRtc(false);
  const staleSocket = socket;
  socket = null;
  if (staleSocket) {
    staleSocket.onclose = null;
    staleSocket.onmessage = null;
    try { staleSocket.close(); } catch {}
  }
  setStatus(false);
  stopPinging();
  scheduleOffline();
  setTimeout(connect, 1000);
}

function stopPinging() {
  clearInterval(pingTimer);
  pingTimer = null;
}

function recordRoundTrip(sent) {
  lastPongTime = Date.now();
  if (typeof sent !== "number") return;
  roundTripSamples = [...roundTripSamples.slice(-4), performance.now() - sent];
  const sorted = [...roundTripSamples].sort((first, second) => first - second);
  roundTripMilliseconds = Math.round(sorted[Math.floor(sorted.length / 2)]);
  renderLatency();
  updateSlowConnection();
  updatePreviewTransport();
}

function connectionIsSlow() {
  return roundTripMilliseconds !== null && roundTripSamples.length >= 3 && roundTripMilliseconds > SLOW_ROUND_TRIP_MS;
}

function renderLatency() {
  latencyText.textContent = roundTripMilliseconds === null ? "" : ` · ${roundTripMilliseconds} ms`;
  latencyText.classList.toggle("slow", connectionIsSlow());
}

function updateSlowConnection() {
  const slow = connectionIsSlow();
  if (slow && mode === "point" && autoTrackpad && !switchedForSlowConnection) {
    switchedForSlowConnection = true;
    setMode("trackpad");
    showNotice(`Slow connection · switched to Trackpad`);
  }
  const showBanner = slow && mode === "point" && !slowBannerDismissed;
  slowBanner.hidden = !showBanner;
  if (showBanner) document.getElementById("slow-banner-title").textContent = `Slow connection (${roundTripMilliseconds} ms)`;
}

document.getElementById("slow-banner-switch").addEventListener("click", () => {
  haptic();
  slowBannerDismissed = true;
  setMode("trackpad");
});
