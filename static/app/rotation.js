let lockedRotationDegrees = 0;

function deviceTurnDegrees() {
  if (typeof window.orientation === "number") return window.orientation;
  const angle = screen.orientation ? screen.orientation.angle : 0;
  return angle > 180 ? angle - 360 : angle;
}

function applyRotationLock() {
  const turn = deviceTurnDegrees();
  const sideways = (turn === 90 || turn === -90) && !(typeof viewerOpen !== "undefined" && viewerOpen);
  lockedRotationDegrees = sideways ? -turn : 0;
  const body = document.body;
  body.classList.toggle("rotation-locked", sideways);
  body.classList.toggle("turned-left", sideways && turn === 90);
  body.classList.toggle("turned-right", sideways && turn === -90);
  if (sideways) {
    body.style.width = `${window.innerHeight}px`;
    body.style.height = `${window.innerWidth}px`;
    body.style.transform = `translate(-50%, -50%) rotate(${lockedRotationDegrees}deg)`;
  } else {
    body.style.width = "";
    body.style.height = "";
    body.style.transform = "";
  }
}

window.addEventListener("orientationchange", () => setTimeout(applyRotationLock, 50));
window.addEventListener("resize", applyRotationLock);
if (screen.orientation) screen.orientation.addEventListener("change", applyRotationLock);
applyRotationLock();
