function previewWidth() {
  const limit = roundTripMilliseconds !== null && roundTripMilliseconds > PREVIEW_SLOW_ROUND_TRIP_MS ? PREVIEW_SLOW_WIDTH : PREVIEW_FAST_WIDTH;
  const shownWidth = typeof viewerOpen !== "undefined" && viewerOpen ? Math.max(window.innerWidth, window.innerHeight) : surface.clientWidth;
  return Math.round(Math.min(limit, shownWidth * (window.devicePixelRatio || 1)));
}

function requestNextPreviewFrame() {
  const slow = roundTripMilliseconds !== null && roundTripMilliseconds > PREVIEW_SLOW_ROUND_TRIP_MS;
  setTimeout(() => {
    if (previewEnabled && socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "previewReady", width: previewWidth() }));
  }, slow ? PREVIEW_SLOW_DELAY_MS : 0);
}

function showPreviewFrame(buffer) {
  if (!previewEnabled || buffer.byteLength < 8) return;
  const header = new DataView(buffer, 0, 8);
  const cursorX = header.getFloat32(0, true);
  const cursorY = header.getFloat32(4, true);
  const cursorVisible = cursorX >= 0 && cursorX <= 1 && cursorY >= 0 && cursorY <= 1;
  previewCursor.style.display = cursorVisible ? "block" : "none";
  if (cursorVisible) {
    previewCursor.style.left = `${cursorX * 100}%`;
    previewCursor.style.top = `${cursorY * 100}%`;
  }
  if (buffer.byteLength === 8) {
    requestNextPreviewFrame();
    return;
  }
  const address = URL.createObjectURL(new Blob([buffer.slice(8)], { type: "image/jpeg" }));
  const nextImage = new Image();
  nextImage.alt = "";
  nextImage.src = address;
  nextImage.decode().catch(() => {}).then(() => {
    if (!previewEnabled) {
      URL.revokeObjectURL(address);
      return;
    }
    const currentImage = document.getElementById("preview-image");
    nextImage.id = "preview-image";
    currentImage.replaceWith(nextImage);
    if (currentImage.src.startsWith("blob:")) URL.revokeObjectURL(currentImage.src);
    previewLayer.classList.add("loaded");
    surface.classList.add("preview-showing");
    requestNextPreviewFrame();
  });
}

function applyPreviewSetting() {
  surface.classList.toggle("has-preview", previewEnabled);
  if (!previewEnabled) {
    previewLayer.classList.remove("loaded");
    surface.classList.remove("preview-showing");
    previewCursor.style.display = "none";
    const currentImage = document.getElementById("preview-image");
    if (currentImage.src.startsWith("blob:")) URL.revokeObjectURL(currentImage.src);
    currentImage.removeAttribute("src");
  }
  if (!previewEnabled) {
    resetVideoDecoder(false);
    setPreviewMode("off");
  }
  sendPreviewSubscription();
}

function wantVideoPreview() {
  return videoPreviewSupported && !(roundTripMilliseconds !== null && roundTripSamples.length >= 3 && roundTripMilliseconds > PREVIEW_SLOW_ROUND_TRIP_MS);
}

function sendPreviewSubscription() {
  if (!socket || socket.readyState !== WebSocket.OPEN) return;
  requestedVideoPreview = wantVideoPreview();
  resetVideoDecoder(false);
  socket.send(JSON.stringify({ type: "preview", enabled: previewEnabled, width: previewWidth(), video: requestedVideoPreview }));
}

function updatePreviewTransport() {
  if (previewEnabled && wantVideoPreview() !== requestedVideoPreview) sendPreviewSubscription();
}

function setPreviewMode(mode, webrtcOffered) {
  document.getElementById("preview-frame").classList.toggle("video", mode === "video");
  if (mode === "video" && webrtcOffered) startRtc();
  else if (typeof rtcPeer !== "undefined" && rtcPeer) stopRtc(true);
  document.getElementById("preview-denied").hidden = mode !== "denied";
  surface.classList.toggle("preview-blocked", mode === "denied");
  clearTimeout(previewPermissionTimer);
  if (mode === "denied") previewPermissionTimer = setTimeout(() => { if (previewEnabled) sendPreviewSubscription(); }, 3000);
}

function requestKeyFrame() {
  if (Date.now() - lastKeyFrameRequest < 300) return;
  lastKeyFrameRequest = Date.now();
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "previewKeyframe" }));
}

function codecFromKeyFrame(bytes) {
  for (let index = 0; index + 7 < bytes.length; index++) {
    if (bytes[index] === 0 && bytes[index + 1] === 0 && bytes[index + 2] === 1 && (bytes[index + 3] & 0x1f) === 7) {
      const hex = value => value.toString(16).padStart(2, "0");
      return `avc1.${hex(bytes[index + 4])}${hex(bytes[index + 5])}${hex(bytes[index + 6])}`;
    }
  }
  return null;
}

function resetVideoDecoder(askForKeyFrame) {
  if (videoDecoder) {
    try { videoDecoder.close(); } catch {}
  }
  videoDecoder = null;
  if (askForKeyFrame) requestKeyFrame();
}

function startVideoDecoder(codec) {
  const canvas = document.getElementById("preview-canvas");
  const context = canvas.getContext("2d");
  videoDecoder = new VideoDecoder({
    output: frame => {
      if (canvas.width !== frame.displayWidth || canvas.height !== frame.displayHeight) {
        canvas.width = frame.displayWidth;
        canvas.height = frame.displayHeight;
        previewLayer.style.setProperty("--screen-ratio", String(frame.displayWidth / frame.displayHeight));
      }
      context.drawImage(frame, 0, 0);
      if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "videoAck", sequence: frame.timestamp }));
      frame.close();
      if (!previewEnabled) return;
      previewLayer.classList.add("loaded");
      surface.classList.add("preview-showing");
    },
    error: () => resetVideoDecoder(true),
  });
  videoDecoder.configure({ codec, optimizeForLatency: true });
}

function showVideoChunk(buffer) {
  if (!previewEnabled || buffer.byteLength < 7) return;
  const sequence = new DataView(buffer, 1, 4).getUint32(0);
  const keyFrame = new Uint8Array(buffer, 5, 1)[0] === 1;
  const bytes = new Uint8Array(buffer, 6);
  if (!videoDecoder) {
    const codec = keyFrame ? codecFromKeyFrame(bytes) : null;
    if (!codec) {
      requestKeyFrame();
      return;
    }
    try {
      startVideoDecoder(codec);
    } catch {
      resetVideoDecoder(true);
      return;
    }
  }
  try {
    videoDecoder.decode(new EncodedVideoChunk({ type: keyFrame ? "key" : "delta", timestamp: sequence, data: bytes }));
  } catch {
    resetVideoDecoder(true);
  }
}
