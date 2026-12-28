const AIM_DELAY_MS = 140;
const TAP_MAX_MS = 260;
const TAP_MAX_TRAVEL_PX = 10;
const DOUBLE_TAP_MS = 380;
const SCROLL_GAIN = 2.2;
const REPEAT_DELAY_MS = 380;
const REPEAT_INTERVAL_MS = 90;
const KEYBOARD_SENTINEL = "_";
const WIDEST_FIELD_OF_VIEW_DEGREES = 60;
const NARROWEST_FIELD_OF_VIEW_DEGREES = 14;
const FILTER_MIN_CUTOFF_HZ = 0.9;
const FILTER_SPEED_COEFFICIENT = 0.08;
const FILTER_DERIVATIVE_CUTOFF_HZ = 1;
const MIN_SEND_PIXELS = 0.25;

const token = new URLSearchParams(location.search).get("token") || "";
const deviceElement = document.getElementById("device");
const statusText = document.getElementById("status-text");
const surface = document.getElementById("surface");
const pad = document.getElementById("pad");
const touchTitle = document.getElementById("touch-title");
const touchHint = document.getElementById("touch-hint");
const lockButton = document.getElementById("lock-button");
const lockSwitch = document.getElementById("lock-switch");
const naturalSwitch = document.getElementById("natural-switch");
const speedSlider = document.getElementById("speed");
const keyboardInput = document.getElementById("keyboard-input");
const hapticLabel = document.getElementById("haptic-label");
const startScreen = document.getElementById("start");
const startMessage = document.getElementById("start-message");
const modeButtons = [...document.querySelectorAll("[data-mode]")];

class OneEuroFilter {
  constructor(minCutoff, speedCoefficient, derivativeCutoff) {
    this.minCutoff = minCutoff;
    this.speedCoefficient = speedCoefficient;
    this.derivativeCutoff = derivativeCutoff;
    this.previousValue = null;
    this.previousSpeed = 0;
    this.previousTime = null;
  }

  static smoothing(cutoff, elapsedSeconds) {
    const timeConstant = 1 / (2 * Math.PI * cutoff);
    return 1 / (1 + timeConstant / elapsedSeconds);
  }

  filter(value, timeSeconds) {
    if (this.previousValue === null) {
      this.previousValue = value;
      this.previousTime = timeSeconds;
      return value;
    }
    const elapsedSeconds = Math.max(timeSeconds - this.previousTime, 0.001);
    const rawSpeed = (value - this.previousValue) / elapsedSeconds;
    const speedWeight = OneEuroFilter.smoothing(this.derivativeCutoff, elapsedSeconds);
    this.previousSpeed = speedWeight * rawSpeed + (1 - speedWeight) * this.previousSpeed;
    const cutoff = this.minCutoff + this.speedCoefficient * Math.abs(this.previousSpeed);
    const valueWeight = OneEuroFilter.smoothing(cutoff, elapsedSeconds);
    this.previousValue = valueWeight * value + (1 - valueWeight) * this.previousValue;
    this.previousTime = timeSeconds;
    return this.previousValue;
  }
}

let socket = null;
const queuedMessages = [];
let nowPlayingEnabled = readStored("nowPlaying", 0) === 1;
let nowPlayingAudio = null;
let nowPlayingArtworkUrl = null;
let macNowPlaying = null;
let keepAwakeEnabled = readStored("keepAwake", 1) === 1;
let previewEnabled = readStored("preview", 0) === 1;
let autoTrackpad = readStored("autoTrackpad", 1) === 1;
let roundTripSamples = [];
let roundTripMilliseconds = null;
let lastPongTime = 0;
let lastHeardTime = 0;
let pingTimer = null;
let offlineTimer = null;
let slowBannerDismissed = false;
let switchedForSlowConnection = false;
let pausingNowPlayingOnPurpose = false;
let noticeTimer = null;
let screenWidth = 1512;
let screenHeight = 982;
let speedPercent = readStored("speedPercent", 50);
let naturalScrolling = readStored("naturalScrolling", 1) === 1;
let mode = readStored("trackpadMode", 0) === 1 ? "trackpad" : "point";
let pendingX = 0;
let pendingY = 0;
let aimingFromPad = false;
let aimingFromDrag = false;
let pointerLocked = false;
let padTouch = null;
let aimTimer = null;
let lastTapTime = 0;
let tapCount = 0;
let previousRawYaw = null;
let unwrappedYaw = 0;
let lastFilteredYaw = null;
let lastFilteredPitch = null;
const yawFilter = new OneEuroFilter(FILTER_MIN_CUTOFF_HZ, FILTER_SPEED_COEFFICIENT, FILTER_DERIVATIVE_CUTOFF_HZ);
const pitchFilter = new OneEuroFilter(FILTER_MIN_CUTOFF_HZ, FILTER_SPEED_COEFFICIENT, FILTER_DERIVATIVE_CUTOFF_HZ);

function readStored(key, fallback) {
  try {
    const stored = localStorage.getItem(key);
    return stored === null ? fallback : Number(stored);
  } catch {
    return fallback;
  }
}

function writeStored(key, value) {
  try { localStorage.setItem(key, String(value)); } catch {}
}

function haptic() {
  if (navigator.vibrate) {
    navigator.vibrate(8);
  } else if (!document.activeElement || document.activeElement.tagName !== "INPUT") {
    hapticLabel.click();
  }
}

function connect() {
  if (socket && (socket.readyState === WebSocket.CONNECTING || socket.readyState === WebSocket.OPEN)) return;
  socket = new WebSocket(`wss://${location.host}/ws?token=${encodeURIComponent(token)}`);
  socket.binaryType = "arraybuffer";
  socket.onopen = () => {
    setStatus(true);
    lastHeardTime = Date.now();
    lastPongTime = Date.now();
    hideOffline();
    socket.send(JSON.stringify({ type: "keepAwake", enabled: keepAwakeEnabled }));
    sendPreviewSubscription();
    startPinging();
    if (nowPlayingEnabled) socket.send(JSON.stringify({ type: "nowPlaying", enabled: true }));
    queuedMessages.splice(0).forEach(message => socket.send(JSON.stringify(message)));
  };
  socket.onmessage = event => {
    if (event.data instanceof ArrayBuffer) {
      lastHeardTime = Date.now();
      const kind = new Uint8Array(event.data, 0, 1)[0];
      if (kind === 1) showPreviewFrame(event.data.slice(1));
      if (kind === 2) showVideoChunk(event.data);
      return;
    }
    try {
      const message = JSON.parse(event.data);
      lastHeardTime = Date.now();
      if (message.type === "about") renderAbout(message.about);
      if (message.type === "laserUnavailable" && typeof laserUnavailable === "function") laserUnavailable();
      if (message.type === "presentationStarted" && typeof presentationStarted === "function") presentationStarted(message.app);
      if (message.type === "screen" && message.width > 0) {
        screenWidth = message.width;
        if (message.height > 0) screenHeight = message.height;
        if (message.height > 0) previewLayer.style.setProperty("--screen-ratio", String(message.width / message.height));
      }
      if (message.type === "pong") recordRoundTrip(message.sent);
      if (message.type === "previewMode") setPreviewMode(message.mode, message.webrtc);
      if (message.type === "rtcAnswer") acceptRtcAnswer(message.sdp);
      if (message.type === "rtcUnavailable") rtcUnavailable();
      if (message.type === "apps") {
        renderAppList(message.names);
        if (typeof refreshEditorOptions === "function") refreshEditorOptions();
      }
      if (message.type === "shortcuts" && typeof receiveShortcutNames === "function") receiveShortcutNames(message.names);
      if (message.type === "frontApp") renderQuitChoices(message.app);
      if (message.type === "findResults") renderFindResults(message.id, message.results);
      if (message.type === "nowPlaying") {
        macNowPlaying = message.info;
        updateNowPlayingMetadata();
        applyMacPlayback();
      }
    } catch {}
  };
  socket.onclose = () => {
    if (typeof stopRtc === "function") stopRtc(false);
    setStatus(false);
    stopPinging();
    scheduleOffline();
    setTimeout(connect, 1000);
  };
}

function setStatus(connected) {
  deviceElement.classList.toggle("online", connected);
  statusText.textContent = connected ? "Connected" : "Connecting…";
  if (!connected) {
    roundTripSamples = [];
    roundTripMilliseconds = null;
  }
  renderLatency();
  updateNowPlayingMetadata();
}

function send(message) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify(message));
  } else if (["media", "key", "shortcut", "seek", "seekTo"].includes(message.type)) {
    queuedMessages.push(message);
    connect();
  }
}

function flushMovement() {
  if (Math.abs(pendingX) < MIN_SEND_PIXELS && Math.abs(pendingY) < MIN_SEND_PIXELS) return;
  send({ type: "move", dx: Number(pendingX.toFixed(2)), dy: Number(pendingY.toFixed(2)) });
  pendingX = 0;
  pendingY = 0;
}

function speedShare() {
  return speedPercent / 100;
}

function pixelsPerDegree() {
  const fieldOfView = WIDEST_FIELD_OF_VIEW_DEGREES - speedShare() * (WIDEST_FIELD_OF_VIEW_DEGREES - NARROWEST_FIELD_OF_VIEW_DEGREES);
  return screenWidth / fieldOfView;
}

function trackpadGain(fingerSpeed) {
  const baseGain = 1 + speedShare() * 2;
  return baseGain * (0.6 + Math.min(fingerSpeed, 4) * 0.8);
}

function pointerActive() {
  if (typeof viewerOpen !== "undefined" && viewerOpen) return false;
  if (typeof presenting !== "undefined" && presenting) return false;
  if (typeof customizing !== "undefined" && customizing) return false;
  if (padTouch && padTouch.scrolling) return false;
  if (aimingFromDrag) return mode === "point";
  return mode === "point" && (aimingFromPad || pointerLocked);
}

function refreshPadState() {
  const scrolling = Boolean(padTouch && padTouch.scrolling);
  const active = pointerActive();
  surface.classList.toggle("aiming", active);
  surface.classList.toggle("scrolling", scrolling);
  if (mode === "trackpad") {
    touchTitle.textContent = aimingFromDrag ? "Dragging" : scrolling ? "Scrolling" : "Trackpad";
    touchHint.textContent = "Drag to move · Two fingers to scroll";
    return;
  }
  touchHint.textContent = "Tap to click · Swipe to scroll";
  if (scrolling) touchTitle.textContent = "Scrolling";
  else if (aimingFromDrag) touchTitle.textContent = "Dragging";
  else if (active) touchTitle.textContent = pointerLocked && !aimingFromPad ? "Always Aiming" : "Aiming";
  else touchTitle.textContent = "Hold to Aim";
}

function wrapDegrees(angle) {
  return ((angle + 540) % 360) - 180;
}

window.addEventListener("deviceorientation", event => {
  if (event.alpha === null || event.beta === null) return;
  const timeSeconds = (event.timeStamp || performance.now()) / 1000;
  unwrappedYaw = previousRawYaw === null ? event.alpha : unwrappedYaw + wrapDegrees(event.alpha - previousRawYaw);
  previousRawYaw = event.alpha;
  const filteredYaw = yawFilter.filter(unwrappedYaw, timeSeconds);
  const filteredPitch = pitchFilter.filter(event.beta, timeSeconds);
  if (pointerActive() && lastFilteredYaw !== null) {
    const gain = pixelsPerDegree();
    pendingX -= (filteredYaw - lastFilteredYaw) * gain;
    pendingY -= (filteredPitch - lastFilteredPitch) * gain;
    flushMovement();
  } else if (lastFilteredYaw !== null && typeof aimLaser === "function") {
    aimLaser(filteredYaw - lastFilteredYaw, filteredPitch - lastFilteredPitch);
  }
  lastFilteredYaw = filteredYaw;
  lastFilteredPitch = filteredPitch;
});

function findTouch(touchList, identifier) {
  for (const touch of touchList) if (touch.identifier === identifier) return touch;
  return null;
}

function centroidOf(touchList) {
  let sumX = 0;
  let sumY = 0;
  for (const touch of touchList) {
    sumX += touchX(touch);
    sumY += touchY(touch);
  }
  return { x: sumX / touchList.length, y: sumY / touchList.length };
}

function showRipple(touch) {
  const bounds = surface.getBoundingClientRect();
  const ripple = document.createElement("span");
  ripple.className = "ripple";
  ripple.style.left = `${touch.clientX - bounds.left}px`;
  ripple.style.top = `${touch.clientY - bounds.top}px`;
  ripple.addEventListener("animationend", () => ripple.remove());
  surface.appendChild(ripple);
}

pad.addEventListener("touchstart", event => {
  event.preventDefault();
  const fingers = event.targetTouches.length;
  if (padTouch) {
    padTouch.fingers = Math.max(padTouch.fingers, fingers);
    padTouch.centroid = centroidOf(event.targetTouches);
    aimingFromPad = false;
    refreshPadState();
    return;
  }
  const touch = event.changedTouches[0];
  showRipple(touch);
  padTouch = {
    identifier: touch.identifier,
    startX: touchX(touch),
    startY: touchY(touch),
    lastX: touchX(touch),
    lastY: touchY(touch),
    lastTime: performance.now(),
    startTime: performance.now(),
    fingers,
    centroid: centroidOf(event.targetTouches),
    scrolling: false,
    moved: false,
  };
  if (mode === "point") {
    aimTimer = setTimeout(() => {
      if (padTouch && !padTouch.scrolling && padTouch.fingers === 1) {
        aimingFromPad = true;
        haptic();
        refreshPadState();
      }
    }, AIM_DELAY_MS);
  }
}, { passive: false });

function sendScroll(deltaX, deltaY) {
  const direction = naturalScrolling ? 1 : -1;
  send({ type: "scroll", dx: deltaX * SCROLL_GAIN * direction, dy: deltaY * SCROLL_GAIN * direction });
}

function handleTrackpadMove(event) {
  if (event.targetTouches.length >= 2) {
    const centroid = centroidOf(event.targetTouches);
    sendScroll(centroid.x - padTouch.centroid.x, centroid.y - padTouch.centroid.y);
    padTouch.centroid = centroid;
    if (!padTouch.scrolling) {
      padTouch.scrolling = true;
      refreshPadState();
    }
    return;
  }
  const touch = findTouch(event.targetTouches, padTouch.identifier);
  if (!touch || padTouch.scrolling) return;
  const now = performance.now();
  const deltaX = touchX(touch) - padTouch.lastX;
  const deltaY = touchY(touch) - padTouch.lastY;
  const fingerSpeed = Math.hypot(deltaX, deltaY) / Math.max(now - padTouch.lastTime, 1);
  if (Math.hypot(touchX(touch) - padTouch.startX, touchY(touch) - padTouch.startY) > TAP_MAX_TRAVEL_PX) padTouch.moved = true;
  const gain = trackpadGain(fingerSpeed);
  pendingX += deltaX * gain;
  pendingY += deltaY * gain;
  flushMovement();
  padTouch.lastX = touchX(touch);
  padTouch.lastY = touchY(touch);
  padTouch.lastTime = now;
}

pad.addEventListener("touchmove", event => {
  event.preventDefault();
  if (!padTouch) return;
  if (mode === "trackpad") {
    handleTrackpadMove(event);
    return;
  }
  if (aimingFromPad) return;
  const touch = findTouch(event.targetTouches, padTouch.identifier);
  if (!touch) return;
  const travel = Math.hypot(touchX(touch) - padTouch.startX, touchY(touch) - padTouch.startY);
  if (!padTouch.scrolling && travel > TAP_MAX_TRAVEL_PX) {
    padTouch.scrolling = true;
    clearTimeout(aimTimer);
    refreshPadState();
  }
  if (padTouch.scrolling) sendScroll(touchX(touch) - padTouch.lastX, touchY(touch) - padTouch.lastY);
  padTouch.lastX = touchX(touch);
  padTouch.lastY = touchY(touch);
}, { passive: false });

function endPadTouch(event) {
  event.preventDefault();
  if (!padTouch || event.targetTouches.length > 0) return;
  clearTimeout(aimTimer);
  const quick = performance.now() - padTouch.startTime < TAP_MAX_MS;
  const isTap = quick && !padTouch.scrolling && !padTouch.moved && !aimingFromPad;
  if (isTap && padTouch.fingers >= 2) {
    send({ type: "click", button: "right", clickState: 1 });
    haptic();
  } else if (isTap) {
    const now = performance.now();
    tapCount = now - lastTapTime < DOUBLE_TAP_MS ? tapCount + 1 : 1;
    lastTapTime = now;
    send({ type: "click", button: "left", clickState: tapCount });
    haptic();
  }
  aimingFromPad = false;
  padTouch = null;
  refreshPadState();
}

pad.addEventListener("touchend", endPadTouch, { passive: false });
pad.addEventListener("touchcancel", endPadTouch, { passive: false });

function bindPress(element, onPress, onRelease) {
  element.addEventListener("pointerdown", event => {
    event.preventDefault();
    try { element.setPointerCapture(event.pointerId); } catch {}
    element.classList.add("pressed");
    haptic();
    onPress();
  });
  const release = () => {
    if (!element.classList.contains("pressed")) return;
    element.classList.remove("pressed");
    if (onRelease) onRelease();
  };
  element.addEventListener("pointerup", release);
  element.addEventListener("pointercancel", release);
}

function bindRepeating(element, action) {
  let delayTimer = null;
  let repeatTimer = null;
  bindPress(element, () => {
    action();
    delayTimer = setTimeout(() => { repeatTimer = setInterval(action, REPEAT_INTERVAL_MS); }, REPEAT_DELAY_MS);
  }, () => {
    clearTimeout(delayTimer);
    clearInterval(repeatTimer);
  });
}

function bindAction(element, action) {
  (element.hasAttribute("data-repeat") ? bindRepeating : bindPress)(element, action);
}

document.querySelectorAll("[data-key]").forEach(element => {
  bindAction(element, () => send({ type: "key", name: element.dataset.key }));
});

document.querySelectorAll("[data-shortcut]").forEach(element => {
  bindPress(element, () => send({ type: "shortcut", name: element.dataset.shortcut }));
});

document.querySelectorAll("[data-media]").forEach(element => {
  bindAction(element, () => send({ type: "media", name: element.dataset.media }));
});

function startHoldDrag() {
  send({ type: "button", button: "left", pressed: true });
  aimingFromDrag = true;
  refreshPadState();
}

function endHoldDrag() {
  send({ type: "button", button: "left", pressed: false });
  aimingFromDrag = false;
  refreshPadState();
}

function setPointerLocked(locked) {
  pointerLocked = locked;
  lockButton.classList.toggle("active", locked);
  lockSwitch.setAttribute("aria-checked", String(locked));
  refreshPadState();
}

bindPress(lockButton, () => setPointerLocked(!pointerLocked));
lockSwitch.addEventListener("click", () => { haptic(); setPointerLocked(!pointerLocked); });

function touchX(touch) {
  const [x] = contentPoint(touch.clientX, touch.clientY);
  return x;
}

function touchY(touch) {
  const [, y] = contentPoint(touch.clientX, touch.clientY);
  return y;
}

function contentPoint(x, y) {
  return [x, y];
}
