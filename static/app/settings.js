function bindSettingSwitch(id, getValue, setValue) {
  const element = document.getElementById(id);
  element.setAttribute("aria-checked", String(getValue()));
  element.addEventListener("click", () => {
    haptic();
    setValue(!getValue());
    element.setAttribute("aria-checked", String(getValue()));
  });
}

bindSettingSwitch("auto-trackpad-switch", () => autoTrackpad, value => {
  autoTrackpad = value;
  writeStored("autoTrackpad", value ? 1 : 0);
  updateSlowConnection();
});

bindSettingSwitch("keep-awake-switch", () => keepAwakeEnabled, value => {
  keepAwakeEnabled = value;
  writeStored("keepAwake", value ? 1 : 0);
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "keepAwake", enabled: value }));
});

bindSettingSwitch("preview-switch", () => previewEnabled, value => {
  previewEnabled = value;
  writeStored("preview", value ? 1 : 0);
  applyPreviewSetting();
});

function setMode(nextMode) {
  mode = nextMode;
  document.body.classList.toggle("trackpad", mode === "trackpad");
  modeButtons.forEach(button => button.setAttribute("aria-selected", String(button.dataset.mode === mode)));
  writeStored("trackpadMode", mode === "trackpad" ? 1 : 0);
  refreshPadState();
  updateSlowConnection();
}

modeButtons.forEach(button => button.addEventListener("click", () => {
  if (button.dataset.mode === mode) return;
  haptic();
  setMode(button.dataset.mode);
}));

naturalSwitch.setAttribute("aria-checked", String(naturalScrolling));
naturalSwitch.addEventListener("click", () => {
  haptic();
  naturalScrolling = !naturalScrolling;
  naturalSwitch.setAttribute("aria-checked", String(naturalScrolling));
  writeStored("naturalScrolling", naturalScrolling ? 1 : 0);
});

function setSheetOpen(open) {
  document.body.classList.toggle("sheet-open", open);
}

document.getElementById("settings-button").addEventListener("click", () => { haptic(); setSheetOpen(true); });
document.getElementById("scrim").addEventListener("click", () => setSheetOpen(false));
document.getElementById("done-button").addEventListener("click", () => setSheetOpen(false));

function renderSpeed() {
  speedSlider.style.setProperty("--fill", `${speedPercent}%`);
}

speedSlider.value = speedPercent;
renderSpeed();
speedSlider.addEventListener("input", () => {
  speedPercent = Number(speedSlider.value);
  writeStored("speedPercent", speedPercent);
  renderSpeed();
});

keyboardInput.value = KEYBOARD_SENTINEL;
function toggleKeyboard() {
  if (document.activeElement === keyboardInput) keyboardInput.blur();
  else keyboardInput.focus();
}

function markKeyboardButtons(active) {
  document.querySelectorAll('[data-builtin="keyboard"]').forEach(element => element.classList.toggle("active", active));
}

keyboardInput.addEventListener("focus", () => markKeyboardButtons(true));
keyboardInput.addEventListener("blur", () => markKeyboardButtons(false));
keyboardInput.addEventListener("beforeinput", event => {
  event.preventDefault();
  if (event.inputType === "deleteContentBackward") {
    send({ type: "key", name: "backspace" });
  } else if (event.data) {
    send({ type: "text", value: event.data });
  }
});
keyboardInput.addEventListener("input", () => { keyboardInput.value = KEYBOARD_SENTINEL; });
keyboardInput.addEventListener("keydown", event => {
  if (event.key === "Enter") {
    event.preventDefault();
    send({ type: "key", name: "enter" });
  }
});

async function keepScreenAwake() {
  try { await navigator.wakeLock.request("screen"); } catch {}
}

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") {
    keepScreenAwake();
    connect();
  }
});

function showStartError(text) {
  startMessage.textContent = text;
  startMessage.classList.add("error");
}

document.getElementById("start-button").addEventListener("click", async () => {
  if (!window.isSecureContext || !window.DeviceOrientationEvent) {
    showStartError("Motion sensors need HTTPS. Open the https:// link shown on the Mac.");
    return;
  }
  const permissionRequests = [window.DeviceOrientationEvent, window.DeviceMotionEvent]
    .filter(eventType => eventType && typeof eventType.requestPermission === "function")
    .map(eventType => eventType.requestPermission());
  try {
    const results = await Promise.all(permissionRequests);
    if (results.some(result => result !== "granted")) throw new Error("denied");
  } catch {
    setMode("trackpad");
  }
  startScreen.hidden = true;
  keepScreenAwake();
  if (nowPlayingEnabled) startNowPlaying();
});

let loadedVersion = null;
let aboutInfo = null;

function renderAbout(about) {
  aboutInfo = about;
  if (!about) return;
  if (loadedVersion === null) loadedVersion = about.version;
  else if (about.version !== loadedVersion) {
    location.reload();
    return;
  }
  document.getElementById("version-text").textContent = about.version === "dev" ? "Development copy" : about.version;
  const updateRow = document.getElementById("update-row");
  const updateButton = document.getElementById("update-button");
  const footer = document.getElementById("update-footer");
  updateRow.hidden = !about.latest;
  footer.hidden = !about.latest;
  if (!about.latest) return;
  document.getElementById("update-text").textContent = `${about.latest} is available`;
  updateButton.hidden = !about.canUpdate;
  updateButton.disabled = about.updating;
  updateButton.textContent = about.updating ? "Updating…" : "Update";
  footer.textContent = !about.canUpdate
    ? "This copy was installed from a folder. Update it with git pull, then double-click install.command."
    : about.failed
      ? "The last update didn't finish. Try again, or see ~/Library/Logs/mac-remote.log on the Mac."
      : "Updating takes about a minute. The remote reconnects by itself; your settings and link stay the same.";
  if (about.failed && !about.updating) updateButton.textContent = "Try Again";
  document.getElementById("settings-button").classList.toggle("badged", !about.updating);
}

document.getElementById("update-button").addEventListener("click", () => {
  if (!aboutInfo || !aboutInfo.canUpdate) return;
  haptic();
  send({ type: "update" });
  renderAbout({ ...aboutInfo, updating: true });
  showNotice("Updating the Mac… the remote reconnects by itself");
});
