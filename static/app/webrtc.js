const previewVideo = document.getElementById("preview-video");
const RTC_GATHER_TIMEOUT_MS = 1500;
const RTC_RETRY_MS = 10000;
const rtcSupported = "RTCPeerConnection" in window;
let rtcPeer = null;
let rtcRetryTimer = null;
let rtcGaveUp = false;

function waitForIceGathering(peer) {
  if (peer.iceGatheringState === "complete") return Promise.resolve();
  return new Promise(resolve => {
    const timer = setTimeout(resolve, RTC_GATHER_TIMEOUT_MS);
    peer.addEventListener("icegatheringstatechange", () => {
      if (peer.iceGatheringState === "complete") {
        clearTimeout(timer);
        resolve();
      }
    });
  });
}

function showRtcVideo(active) {
  document.getElementById("preview-frame").classList.toggle("rtc", active);
  if (active) {
    previewLayer.classList.add("loaded");
    surface.classList.add("preview-showing");
  }
}

async function startRtc() {
  if (!rtcSupported || rtcPeer || rtcGaveUp || !previewEnabled || !socket || socket.readyState !== WebSocket.OPEN) return;
  clearTimeout(rtcRetryTimer);
  const peer = new RTCPeerConnection({ iceServers: [] });
  rtcPeer = peer;
  peer.addTransceiver("video", { direction: "recvonly" });
  peer.ontrack = event => {
    if ("jitterBufferTarget" in event.receiver) event.receiver.jitterBufferTarget = 0;
    if ("playoutDelayHint" in event.receiver) event.receiver.playoutDelayHint = 0;
    previewVideo.srcObject = event.streams[0] || new MediaStream([event.track]);
    previewVideo.play().catch(() => {});
  };
  peer.onconnectionstatechange = () => {
    if (rtcPeer !== peer) return;
    if (["failed", "closed", "disconnected"].includes(peer.connectionState)) {
      stopRtc(false);
      rtcRetryTimer = setTimeout(startRtc, RTC_RETRY_MS);
    }
  };
  try {
    await peer.setLocalDescription(await peer.createOffer());
    await waitForIceGathering(peer);
    if (rtcPeer !== peer) return;
    send({ type: "rtcOffer", sdp: peer.localDescription.sdp });
  } catch {
    stopRtc(false);
  }
}

async function acceptRtcAnswer(sdp) {
  if (!rtcPeer) return;
  try {
    await rtcPeer.setRemoteDescription({ type: "answer", sdp });
  } catch {
    stopRtc(true);
  }
}

function stopRtc(tellMac) {
  const peer = rtcPeer;
  rtcPeer = null;
  showRtcVideo(false);
  previewVideo.srcObject = null;
  if (peer) {
    try { peer.close(); } catch {}
    if (tellMac) send({ type: "rtcClose" });
    resetVideoDecoder(true);
  }
}

function rtcUnavailable() {
  rtcGaveUp = true;
  stopRtc(false);
}

previewVideo.addEventListener("playing", () => { if (rtcPeer) showRtcVideo(true); });
if ("requestVideoFrameCallback" in previewVideo) {
  const watchFrames = () => {
    if (rtcPeer && previewVideo.videoWidth) {
      showRtcVideo(true);
      previewLayer.style.setProperty("--screen-ratio", String(previewVideo.videoWidth / previewVideo.videoHeight));
    }
    previewVideo.requestVideoFrameCallback(watchFrames);
  };
  previewVideo.requestVideoFrameCallback(watchFrames);
}
