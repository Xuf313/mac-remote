const viewer = document.getElementById("viewer");
const viewerStage = document.getElementById("viewer-stage");
const previewFrame = document.getElementById("preview-frame");
const VIEWER_MAX_ZOOM = 6;
const VIEWER_TAP_MAX_MS = 300;
const VIEWER_TAP_MAX_TRAVEL_PX = 10;
const VIEWER_LONG_PRESS_MS = 550;
const VIEWER_DOUBLE_TAP_MS = 350;
let viewerOpen = false;
let viewerZoom = 1;
let viewerOffsetX = 0;
let viewerOffsetY = 0;
let viewerGesture = null;
let viewerLastTap = 0;
let viewerLongPressTimer = null;

function applyViewerTransform() {
  const stageBox = viewerStage.getBoundingClientRect();
  const frameWidth = previewFrame.offsetWidth;
  const frameHeight = previewFrame.offsetHeight;
  const baseLeft = (stageBox.width - frameWidth) / 2;
  const baseTop = (stageBox.height - frameHeight) / 2;
  const maxX = Math.max(0, (frameWidth * viewerZoom - stageBox.width) / 2);
  const maxY = Math.max(0, (frameHeight * viewerZoom - stageBox.height) / 2);
  const centeredX = -(frameWidth * (viewerZoom - 1)) / 2;
  const centeredY = -(frameHeight * (viewerZoom - 1)) / 2;
  viewerOffsetX = Math.min(Math.max(viewerOffsetX, centeredX - maxX), centeredX + maxX);
  viewerOffsetY = Math.min(Math.max(viewerOffsetY, centeredY - maxY), centeredY + maxY);
  if (viewerZoom === 1) {
    viewerOffsetX = 0;
    viewerOffsetY = 0;
  }
  previewFrame.style.transform = `translate(${viewerOffsetX}px, ${viewerOffsetY}px) scale(${viewerZoom})`;
  previewFrame.dataset.base = `${baseLeft},${baseTop}`;
}

function openViewer() {
  if (viewerOpen) return;
  viewerOpen = true;
  haptic();
  viewerZoom = 1;
  viewerOffsetX = 0;
  viewerOffsetY = 0;
  viewerStage.appendChild(previewFrame);
  viewer.hidden = false;
  refreshPadState();
  requestAnimationFrame(applyViewerTransform);
  if (previewEnabled) sendPreviewSubscription();
}

function closeViewer() {
  if (!viewerOpen) return;
  viewerOpen = false;
  viewer.hidden = true;
  previewFrame.style.transform = "";
  previewLayer.appendChild(previewFrame);
  keyboardInput.blur();
  if (previewEnabled) sendPreviewSubscription();
}

function viewerPoint(clientX, clientY) {
  const box = previewFrame.getBoundingClientRect();
  const x = (clientX - box.left) / box.width;
  const y = (clientY - box.top) / box.height;
  return x >= 0 && x <= 1 && y >= 0 && y <= 1 ? { x, y } : null;
}

function showViewerTap(clientX, clientY) {
  const mark = document.createElement("span");
  mark.className = "viewer-tap";
  mark.style.left = `${clientX}px`;
  mark.style.top = `${clientY}px`;
  viewer.appendChild(mark);
  setTimeout(() => mark.remove(), 400);
}

function clickAt(clientX, clientY, button, clickState) {
  const point = viewerPoint(clientX, clientY);
  if (!point) return;
  haptic();
  showViewerTap(clientX, clientY);
  send({ type: "pointAt", x: point.x, y: point.y });
  send({ type: "click", button, clickState });
}

let pendingPointer = null;

function movePointerTo(clientX, clientY) {
  const point = viewerPoint(clientX, clientY);
  if (!point) return;
  const alreadyQueued = pendingPointer !== null;
  pendingPointer = point;
  if (alreadyQueued) return;
  requestAnimationFrame(() => {
    if (pendingPointer) send({ type: "pointAt", x: pendingPointer.x, y: pendingPointer.y });
    pendingPointer = null;
  });
}

function touchDistance(first, second) {
  return Math.hypot(first.clientX - second.clientX, first.clientY - second.clientY);
}

viewer.addEventListener("touchstart", event => {
  if (event.target.closest(".viewer-bar")) return;
  event.preventDefault();
  clearTimeout(viewerLongPressTimer);
  const touches = event.touches;
  if (touches.length >= 2) {
    const [first, second] = touches;
    viewerGesture = {
      kind: "pinch",
      startDistance: touchDistance(first, second),
      startZoom: viewerZoom,
      startMidX: (first.clientX + second.clientX) / 2,
      startMidY: (first.clientY + second.clientY) / 2,
      startOffsetX: viewerOffsetX,
      startOffsetY: viewerOffsetY,
    };
    return;
  }
  const touch = touches[0];
  viewerGesture = { kind: "pan", startX: touch.clientX, startY: touch.clientY, startTime: performance.now(), startOffsetX: viewerOffsetX, startOffsetY: viewerOffsetY, moved: false, longPressed: false };
  const gesture = viewerGesture;
  viewerLongPressTimer = setTimeout(() => {
    if (viewerGesture !== gesture || gesture.moved) return;
    gesture.longPressed = true;
    clickAt(gesture.startX, gesture.startY, "right", 1);
  }, VIEWER_LONG_PRESS_MS);
}, { passive: false });

viewer.addEventListener("touchmove", event => {
  if (!viewerGesture) return;
  event.preventDefault();
  const touches = event.touches;
  if (viewerGesture.kind === "pinch" && touches.length >= 2) {
    const [first, second] = touches;
    const stageBox = viewerStage.getBoundingClientRect();
    const midX = (first.clientX + second.clientX) / 2;
    const midY = (first.clientY + second.clientY) / 2;
    const nextZoom = Math.min(VIEWER_MAX_ZOOM, Math.max(1, viewerGesture.startZoom * touchDistance(first, second) / viewerGesture.startDistance));
    const frameLeft = stageBox.left + (stageBox.width - previewFrame.offsetWidth) / 2;
    const frameTop = stageBox.top + (stageBox.height - previewFrame.offsetHeight) / 2;
    const contentX = (viewerGesture.startMidX - frameLeft - viewerGesture.startOffsetX) / viewerGesture.startZoom;
    const contentY = (viewerGesture.startMidY - frameTop - viewerGesture.startOffsetY) / viewerGesture.startZoom;
    viewerZoom = nextZoom;
    viewerOffsetX = midX - frameLeft - contentX * nextZoom;
    viewerOffsetY = midY - frameTop - contentY * nextZoom;
    applyViewerTransform();
    return;
  }
  if (viewerGesture.kind === "pan" && touches.length === 1) {
    const touch = touches[0];
    const travelX = touch.clientX - viewerGesture.startX;
    const travelY = touch.clientY - viewerGesture.startY;
    if (Math.hypot(travelX, travelY) > VIEWER_TAP_MAX_TRAVEL_PX) viewerGesture.moved = true;
    if (viewerGesture.moved && !viewerGesture.panning) movePointerTo(touch.clientX, touch.clientY);
  }
}, { passive: false });

viewer.addEventListener("touchend", event => {
  if (!viewerGesture) return;
  clearTimeout(viewerLongPressTimer);
  const gesture = viewerGesture;
  if (event.touches.length > 0) {
    if (gesture.kind === "pinch" && event.touches.length === 1) {
      const touch = event.touches[0];
      viewerGesture = { kind: "pan", startX: touch.clientX, startY: touch.clientY, startTime: 0, startOffsetX: viewerOffsetX, startOffsetY: viewerOffsetY, moved: true, longPressed: false, panning: true };
    }
    return;
  }
  viewerGesture = null;
  if (gesture.kind !== "pan" || gesture.moved || gesture.longPressed) return;
  if (performance.now() - gesture.startTime > VIEWER_TAP_MAX_MS) return;
  const now = performance.now();
  const doubleTap = now - viewerLastTap < VIEWER_DOUBLE_TAP_MS;
  viewerLastTap = doubleTap ? 0 : now;
  clickAt(gesture.startX, gesture.startY, "left", doubleTap ? 2 : 1);
});

viewer.addEventListener("touchcancel", () => {
  clearTimeout(viewerLongPressTimer);
  viewerGesture = null;
});

document.getElementById("expand-button").addEventListener("click", openViewer);
document.getElementById("viewer-done").addEventListener("click", () => {
  haptic();
  closeViewer();
});
document.getElementById("viewer-keyboard").addEventListener("click", () => {
  haptic();
  if (document.activeElement === keyboardInput) keyboardInput.blur();
  else keyboardInput.focus();
});
window.addEventListener("resize", () => { if (viewerOpen) applyViewerTransform(); });
