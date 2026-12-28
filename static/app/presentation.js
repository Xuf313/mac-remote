const presentScreen = document.getElementById("present");
const presentDevice = document.getElementById("present-device");
const presentStatus = document.getElementById("present-status");
const presentClock = document.getElementById("present-clock");
const presentElapsed = document.getElementById("present-elapsed");
const presentSurface = document.getElementById("present-next");
const presentStart = document.getElementById("present-start");
const presentStartIcon = document.getElementById("present-start-icon");
const presentStartLabel = document.getElementById("present-start-label");
const presentLaser = document.getElementById("present-laser");
const presentBlack = document.getElementById("present-black");
const presentStyles = document.getElementById("present-styles");
const LASER_FINGER_GAIN = 0.0035;
const SWIPE_BACK_PX = 60;
let presenting = false;
let slideshowRunning = false;
let timerStartedAt = null;
let timerBankedMs = 0;
let timerTick = null;
let laserActive = false;
let laserX = 0.5;
let laserY = 0.5;
let laserStyle = readStored("laserSpotlight", 0) === 1 ? "spotlight" : "dot";
let laserQueued = false;
let laserFinger = null;
let laserWarned = false;
let blackScreen = false;
let surfaceTouch = null;

function formatElapsed(milliseconds) {
  const totalSeconds = Math.floor(milliseconds / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = String(totalSeconds % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${seconds}` : `${minutes}:${seconds}`;
}

function elapsedMs() {
  return timerBankedMs + (timerStartedAt === null ? 0 : Date.now() - timerStartedAt);
}

function renderStatus() {
  presentElapsed.textContent = formatElapsed(elapsedMs());
  const paused = timerStartedAt === null && timerBankedMs > 0;
  presentElapsed.classList.toggle("paused", paused);
  presentDevice.classList.toggle("live", slideshowRunning);
  presentStatus.textContent = slideshowRunning ? (paused ? "Paused" : "Presenting") : "Ready";
  presentClock.textContent = ` · ${new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`;
}

function startTimer() {
  if (timerStartedAt === null) timerStartedAt = Date.now();
  renderStatus();
}

function pauseTimer() {
  if (timerStartedAt !== null) timerBankedMs += Date.now() - timerStartedAt;
  timerStartedAt = null;
  renderStatus();
}

function resetTimer() {
  timerStartedAt = slideshowRunning ? Date.now() : null;
  timerBankedMs = 0;
  renderStatus();
}

function openPresentation() {
  if (presenting) return;
  presenting = true;
  document.body.classList.add("presenting");
  presentScreen.hidden = false;
  keyboardInput.blur();
  refreshPadState();
  renderStatus();
  clearInterval(timerTick);
  timerTick = setInterval(renderStatus, 500);
  keepScreenAwake();
}

function closePresentation() {
  if (!presenting) return;
  stopLaser();
  presenting = false;
  document.body.classList.remove("presenting");
  presentScreen.hidden = true;
  clearInterval(timerTick);
  refreshPadState();
}

function bindKey(element, action) {
  element.addEventListener("pointerdown", event => {
    event.preventDefault();
    element.classList.add("pressed");
    haptic();
    action();
  });
  ["pointerup", "pointercancel", "pointerleave"].forEach(type => element.addEventListener(type, () => element.classList.remove("pressed")));
  element.addEventListener("contextmenu", event => event.preventDefault());
}

function flashSurface() {
  presentSurface.classList.add("pressed");
  setTimeout(() => presentSurface.classList.remove("pressed"), 160);
}

function nextSlide() {
  send({ type: "key", name: "right" });
  if (slideshowRunning) startTimer();
}

function previousSlide() {
  send({ type: "key", name: "left" });
}

function toggleBlack() {
  blackScreen = !blackScreen;
  presentBlack.classList.toggle("active", blackScreen);
  send({ type: "combo", key: "b", modifiers: [] });
}

function setSlideshowRunning(running) {
  slideshowRunning = running;
  presentStartIcon.setAttribute("href", running ? "#g-stop" : "#g-play-circle");
  presentStartLabel.textContent = running ? "End" : "Start";
  presentStart.setAttribute("aria-label", running ? "End slideshow" : "Start slideshow");
  presentStart.classList.toggle("active", running);
  renderStatus();
}

function presentationStarted() {
  setSlideshowRunning(true);
  startTimer();
}

function sendLaser() {
  laserQueued = false;
  if (laserActive) send({ type: "laser", x: laserX, y: laserY, style: laserStyle });
}

function queueLaser() {
  if (laserQueued) return;
  laserQueued = true;
  requestAnimationFrame(sendLaser);
}

function moveLaser(deltaX, deltaY) {
  laserX = Math.min(1, Math.max(0, laserX + deltaX));
  laserY = Math.min(1, Math.max(0, laserY + deltaY));
  queueLaser();
}

function aimLaser(deltaYaw, deltaPitch) {
  if (!laserActive) return;
  const gain = pixelsPerDegree();
  moveLaser(-deltaYaw * gain / screenWidth, -deltaPitch * gain / screenHeight);
}

function startLaser(event) {
  event.preventDefault();
  try { presentLaser.setPointerCapture(event.pointerId); } catch {}
  laserActive = true;
  laserX = 0.5;
  laserY = 0.5;
  laserFinger = { x: event.clientX, y: event.clientY };
  presentLaser.classList.add("active");
  presentSurface.classList.add("aiming");
  document.getElementById("present-title").textContent = laserStyle === "spotlight" ? "Aim the Spotlight" : "Aim the Laser";
  haptic();
  queueLaser();
}

function stopLaser() {
  if (!laserActive) return;
  laserActive = false;
  laserFinger = null;
  presentLaser.classList.remove("active");
  presentSurface.classList.remove("aiming");
  document.getElementById("present-title").textContent = "Tap for Next Slide";
  send({ type: "laserOff" });
}

function laserUnavailable() {
  if (laserWarned) return;
  laserWarned = true;
  showNotice("The laser needs the newest Mac Remote on your Mac");
}

function renderLaserStyle() {
  presentStyles.classList.toggle("second", laserStyle === "spotlight");
  presentStyles.querySelectorAll("[data-laser-style]").forEach(choice => choice.setAttribute("aria-checked", String(choice.dataset.laserStyle === laserStyle)));
}

presentLaser.addEventListener("pointerdown", startLaser);
presentLaser.addEventListener("pointermove", event => {
  if (!laserActive || !laserFinger) return;
  moveLaser((event.clientX - laserFinger.x) * LASER_FINGER_GAIN, (event.clientY - laserFinger.y) * LASER_FINGER_GAIN * (screenWidth / screenHeight));
  laserFinger = { x: event.clientX, y: event.clientY };
});
["pointerup", "pointercancel", "lostpointercapture"].forEach(type => presentLaser.addEventListener(type, stopLaser));
presentLaser.addEventListener("contextmenu", event => event.preventDefault());

presentSurface.addEventListener("pointerdown", event => {
  event.preventDefault();
  surfaceTouch = { x: event.clientX, y: event.clientY };
});
presentSurface.addEventListener("pointerup", event => {
  if (!surfaceTouch) return;
  const travelX = event.clientX - surfaceTouch.x;
  const travelY = event.clientY - surfaceTouch.y;
  surfaceTouch = null;
  haptic();
  flashSurface();
  if (travelX > SWIPE_BACK_PX && Math.abs(travelX) > Math.abs(travelY)) previousSlide();
  else nextSlide();
});
presentSurface.addEventListener("pointercancel", () => { surfaceTouch = null; });

bindKey(document.getElementById("present-previous"), previousSlide);
bindKey(presentBlack, toggleBlack);

presentStart.addEventListener("click", () => {
  haptic();
  if (!slideshowRunning) {
    deckAction("startPresentation");
    return;
  }
  send({ type: "key", name: "escape" });
  setSlideshowRunning(false);
  pauseTimer();
  if (blackScreen) {
    blackScreen = false;
    presentBlack.classList.remove("active");
  }
});

document.getElementById("present-reset").addEventListener("click", () => {
  haptic();
  resetTimer();
});

presentStyles.querySelectorAll("[data-laser-style]").forEach(button => button.addEventListener("click", () => {
  haptic();
  laserStyle = button.dataset.laserStyle;
  writeStored("laserSpotlight", laserStyle === "spotlight" ? 1 : 0);
  renderLaserStyle();
}));

document.getElementById("present-tab").addEventListener("click", () => {
  haptic();
  openPresentation();
});
document.getElementById("present-close").addEventListener("click", () => {
  haptic();
  closePresentation();
});
document.addEventListener("visibilitychange", () => { if (document.hidden) stopLaser(); });
renderLaserStyle();
