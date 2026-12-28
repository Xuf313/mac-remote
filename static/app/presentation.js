const presentScreen = document.getElementById("present");
const presentElapsed = document.getElementById("present-elapsed");
const presentClock = document.getElementById("present-clock");
const presentTimer = document.getElementById("present-timer");
const presentStart = document.getElementById("present-start");
const presentLaser = document.getElementById("present-laser");
const presentBlack = document.getElementById("present-black");
const LASER_FINGER_GAIN = 0.0035;
const TIMER_RESET_HOLD_MS = 650;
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
let blackScreen = false;
let laserWarned = false;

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

function renderTimer() {
  presentElapsed.textContent = formatElapsed(elapsedMs());
  presentClock.textContent = new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  presentTimer.classList.toggle("paused", timerStartedAt === null && timerBankedMs > 0);
}

function startTimer() {
  if (timerStartedAt === null) timerStartedAt = Date.now();
  renderTimer();
}

function pauseTimer() {
  if (timerStartedAt !== null) timerBankedMs += Date.now() - timerStartedAt;
  timerStartedAt = null;
  renderTimer();
}

function resetTimer() {
  timerStartedAt = slideshowRunning ? Date.now() : null;
  timerBankedMs = 0;
  renderTimer();
}

function openPresentation() {
  if (presenting) return;
  presenting = true;
  document.body.classList.add("presenting");
  presentScreen.hidden = false;
  keyboardInput.blur();
  refreshPadState();
  renderTimer();
  clearInterval(timerTick);
  timerTick = setInterval(renderTimer, 500);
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

function pressAction(element, action) {
  element.addEventListener("pointerdown", event => {
    event.preventDefault();
    element.classList.add("pressed");
    haptic();
    action();
  });
  ["pointerup", "pointercancel", "pointerleave"].forEach(type => element.addEventListener(type, () => element.classList.remove("pressed")));
  element.addEventListener("contextmenu", event => event.preventDefault());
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
  presentStart.textContent = running ? "End" : "Start";
  presentStart.classList.toggle("ending", running);
  presentStart.setAttribute("aria-label", running ? "End slideshow" : "Start slideshow");
}

function presentationStarted(app) {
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
  haptic();
  queueLaser();
}

function stopLaser() {
  if (!laserActive) return;
  laserActive = false;
  laserFinger = null;
  presentLaser.classList.remove("active");
  send({ type: "laserOff" });
}

function laserUnavailable() {
  if (laserWarned) return;
  laserWarned = true;
  showNotice("The laser needs the newest Mac Remote on your Mac");
}

presentLaser.addEventListener("pointerdown", startLaser);
presentLaser.addEventListener("pointermove", event => {
  if (!laserActive || !laserFinger) return;
  moveLaser((event.clientX - laserFinger.x) * LASER_FINGER_GAIN, (event.clientY - laserFinger.y) * LASER_FINGER_GAIN * (screenWidth / screenHeight));
  laserFinger = { x: event.clientX, y: event.clientY };
});
["pointerup", "pointercancel", "lostpointercapture"].forEach(type => presentLaser.addEventListener(type, stopLaser));
presentLaser.addEventListener("contextmenu", event => event.preventDefault());

pressAction(document.getElementById("present-next"), nextSlide);
pressAction(document.getElementById("present-previous"), previousSlide);
pressAction(presentBlack, toggleBlack);

presentStart.addEventListener("click", () => {
  haptic();
  if (slideshowRunning) {
    send({ type: "key", name: "escape" });
    setSlideshowRunning(false);
    pauseTimer();
    if (blackScreen) {
      blackScreen = false;
      presentBlack.classList.remove("active");
    }
  } else {
    deckAction("startPresentation");
  }
});

let timerHold = null;
presentTimer.addEventListener("pointerdown", () => {
  timerHold = setTimeout(() => {
    timerHold = null;
    haptic();
    resetTimer();
  }, TIMER_RESET_HOLD_MS);
});
presentTimer.addEventListener("pointerup", () => {
  if (timerHold === null) return;
  clearTimeout(timerHold);
  timerHold = null;
  haptic();
  if (timerStartedAt === null) startTimer();
  else pauseTimer();
});
presentTimer.addEventListener("pointercancel", () => { clearTimeout(timerHold); timerHold = null; });

document.querySelectorAll("[data-laser-style]").forEach(button => {
  button.setAttribute("aria-checked", String(button.dataset.laserStyle === laserStyle));
  button.addEventListener("click", () => {
    haptic();
    laserStyle = button.dataset.laserStyle;
    writeStored("laserSpotlight", laserStyle === "spotlight" ? 1 : 0);
    document.querySelectorAll("[data-laser-style]").forEach(choice => choice.setAttribute("aria-checked", String(choice === button)));
  });
});

document.getElementById("present-tab").addEventListener("click", () => {
  haptic();
  openPresentation();
});
document.getElementById("present-close").addEventListener("click", () => {
  haptic();
  closePresentation();
});
document.addEventListener("visibilitychange", () => { if (document.hidden) stopLaser(); });
