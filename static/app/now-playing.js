function silentAudioUrl() {
  const sampleRate = 8000;
  const sampleCount = sampleRate * 5;
  const buffer = new ArrayBuffer(44 + sampleCount * 2);
  const view = new DataView(buffer);
  const writeText = (offset, value) => [...value].forEach((character, index) => view.setUint8(offset + index, character.charCodeAt(0)));
  writeText(0, "RIFF");
  view.setUint32(4, 36 + sampleCount * 2, true);
  writeText(8, "WAVE");
  writeText(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeText(36, "data");
  view.setUint32(40, sampleCount * 2, true);
  return URL.createObjectURL(new Blob([buffer], { type: "audio/wav" }));
}

function artworkUrl() {
  if (nowPlayingArtworkUrl) return nowPlayingArtworkUrl;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 512;
  const context = canvas.getContext("2d");
  const gradient = context.createLinearGradient(0, 0, 0, 512);
  gradient.addColorStop(0, "#3d9bff");
  gradient.addColorStop(1, "#0066e0");
  context.fillStyle = gradient;
  context.fillRect(0, 0, 512, 512);
  context.strokeStyle = "#ffffff";
  context.lineWidth = 22;
  context.beginPath();
  context.roundRect(176, 86, 160, 340, 52);
  context.stroke();
  context.beginPath();
  context.arc(256, 186, 44, 0, Math.PI * 2);
  context.stroke();
  context.fillStyle = "#ffffff";
  [[220, 290], [292, 290], [220, 350], [292, 350]].forEach(([dotX, dotY]) => {
    context.beginPath();
    context.arc(dotX, dotY, 15, 0, Math.PI * 2);
    context.fill();
  });
  nowPlayingArtworkUrl = canvas.toDataURL("image/png");
  return nowPlayingArtworkUrl;
}

function absoluteArtworkUrl(artwork) {
  if (!artwork) return artworkUrl();
  if (/^\/artwork\/[\w-]+$/.test(artwork)) return new URL(`${artwork}?token=${encodeURIComponent(token)}`, location.href).href;
  return /^https?:\/\//i.test(artwork) ? artwork : artworkUrl();
}

function updateNowPlayingMetadata() {
  if (!nowPlayingAudio || !nowPlayingEnabled || !("mediaSession" in navigator)) return;
  const connected = socket && socket.readyState === WebSocket.OPEN;
  if (macNowPlaying) {
    navigator.mediaSession.metadata = new MediaMetadata({
      title: macNowPlaying.title,
      artist: macNowPlaying.subtitle,
      album: "Mac Remote",
      artwork: [{ src: absoluteArtworkUrl(macNowPlaying.artwork) }],
    });
    return;
  }
  navigator.mediaSession.metadata = new MediaMetadata({
    title: "Mac Remote",
    artist: connected ? "Controlling your Mac" : "Reconnecting to your Mac…",
    artwork: [{ src: artworkUrl(), sizes: "512x512", type: "image/png" }],
  });
}

function applyMacPlayback() {
  if (!nowPlayingAudio || !nowPlayingEnabled || !("mediaSession" in navigator)) return;
  const info = macNowPlaying;
  if (info && info.playing !== (navigator.mediaSession.playbackState === "playing")) setNowPlayingState(info.playing);
  if (typeof navigator.mediaSession.setPositionState !== "function") return;
  try {
    if (info && info.duration > 0 && info.position !== null) {
      navigator.mediaSession.setPositionState({
        duration: info.duration,
        position: Math.min(Math.max(info.position, 0), info.duration),
        playbackRate: 1,
      });
    } else {
      navigator.mediaSession.setPositionState({ duration: Infinity, position: 0, playbackRate: 1 });
    }
  } catch {
    try { navigator.mediaSession.setPositionState(); } catch {}
  }
}

function moveMacPosition(position) {
  if (!macNowPlaying || macNowPlaying.position === null || !macNowPlaying.duration) return;
  macNowPlaying = { ...macNowPlaying, position: Math.min(Math.max(position, 0), macNowPlaying.duration) };
  applyMacPlayback();
}

function seekBy(seconds) {
  send({ type: "seek", seconds });
  if (macNowPlaying && macNowPlaying.position !== null) moveMacPosition(macNowPlaying.position + seconds);
}

function pauseNowPlayingAudio() {
  if (nowPlayingAudio.paused) return;
  pausingNowPlayingOnPurpose = true;
  nowPlayingAudio.pause();
}

function setNowPlayingState(playing) {
  navigator.mediaSession.playbackState = playing ? "playing" : "paused";
  if (playing) nowPlayingAudio.play().catch(() => {});
  else pauseNowPlayingAudio();
}

function handleNowPlayingInterrupted() {
  if (pausingNowPlayingOnPurpose) {
    pausingNowPlayingOnPurpose = false;
    return;
  }
  if (!nowPlayingEnabled) return;
  nowPlayingEnabled = false;
  stopNowPlaying();
  nowPlayingSwitch.setAttribute("aria-checked", "false");
  writeStored("nowPlaying", 0);
  showNotice("Media Controls off · music started on iPhone");
}

async function startNowPlaying() {
  if (!("mediaSession" in navigator)) return false;
  if (!nowPlayingAudio) {
    nowPlayingAudio = new Audio(silentAudioUrl());
    nowPlayingAudio.loop = true;
    nowPlayingAudio.setAttribute("playsinline", "");
    nowPlayingAudio.addEventListener("pause", handleNowPlayingInterrupted);
  }
  try {
    await nowPlayingAudio.play();
  } catch {
    return false;
  }
  updateNowPlayingMetadata();
  navigator.mediaSession.playbackState = "playing";
  navigator.mediaSession.setActionHandler("play", () => {
    send({ type: "media", name: "play_pause" });
    setNowPlayingState(true);
  });
  navigator.mediaSession.setActionHandler("pause", () => {
    send({ type: "media", name: "play_pause" });
    setNowPlayingState(false);
  });
  navigator.mediaSession.setActionHandler("nexttrack", null);
  navigator.mediaSession.setActionHandler("previoustrack", null);
  navigator.mediaSession.setActionHandler("seekbackward", details => seekBy(-((details && details.seekOffset) || 10)));
  navigator.mediaSession.setActionHandler("seekforward", details => seekBy((details && details.seekOffset) || 10));
  try {
    navigator.mediaSession.setActionHandler("seekto", details => {
      send({ type: "seekTo", position: details.seekTime });
      moveMacPosition(details.seekTime);
    });
  } catch {}
  send({ type: "nowPlaying", enabled: true });
  applyMacPlayback();
  return true;
}

function stopNowPlaying() {
  if (!nowPlayingAudio) return;
  pauseNowPlayingAudio();
  send({ type: "nowPlaying", enabled: false });
  macNowPlaying = null;
  ["play", "pause", "seekbackward", "seekforward", "seekto"].forEach(action => {
    try { navigator.mediaSession.setActionHandler(action, null); } catch {}
  });
  navigator.mediaSession.metadata = null;
  navigator.mediaSession.playbackState = "none";
}

const nowPlayingSwitch = document.getElementById("now-playing-switch");
if (!("mediaSession" in navigator)) document.getElementById("now-playing-group").hidden = true;
nowPlayingSwitch.setAttribute("aria-checked", String(nowPlayingEnabled));
nowPlayingSwitch.addEventListener("click", async () => {
  haptic();
  nowPlayingEnabled = !nowPlayingEnabled;
  if (nowPlayingEnabled && !(await startNowPlaying())) nowPlayingEnabled = false;
  if (!nowPlayingEnabled) stopNowPlaying();
  nowPlayingSwitch.setAttribute("aria-checked", String(nowPlayingEnabled));
  writeStored("nowPlaying", nowPlayingEnabled ? 1 : 0);
});
