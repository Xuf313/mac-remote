import asyncio
import importlib.util
import fractions
import logging
import time

log = logging.getLogger("remote")

RTP_CLOCK = fractions.Fraction(1, 90000)
QUEUE_FRAMES = 4
STATS_INTERVAL_SECONDS = 1.0
LOSSY_FRACTION = 0.03
SLOW_ROUND_TRIP_SECONDS = 0.25
CALM_ROUND_TRIP_SECONDS = 0.12


def available():
    return all(importlib.util.find_spec(name) is not None for name in ("aiortc", "av"))


class RtcSession:
    def __init__(self, stream, connection):
        self.stream = stream
        self.connection = connection
        self.peer = None
        self.sender = None
        self.queue = asyncio.Queue(maxsize=QUEUE_FRAMES)
        self.connected = False
        self.needs_keyframe = True
        self.started = None
        self.stats_task = None
        self.closed = False

    async def answer(self, offer_sdp):
        from aiortc import RTCConfiguration, RTCPeerConnection, RTCRtpSender, RTCSessionDescription

        self.peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        track = ScreenTrack(self.queue)
        self.sender = self.peer.addTrack(track)
        self.sender._send_keyframe = self.keyframe_requested
        h264 = [codec for codec in RTCRtpSender.getCapabilities("video").codecs if codec.mimeType.lower() in ("video/h264", "video/rtx")]
        for transceiver in self.peer.getTransceivers():
            transceiver.setCodecPreferences(h264)

        @self.peer.on("connectionstatechange")
        async def state_changed():
            state = self.peer.connectionState
            if state == "connected" and not self.connected:
                self.connected = True
                self.needs_keyframe = True
                self.stream.rtc_connected(self.connection)
                self.stats_task = asyncio.create_task(self.watch_quality())
                log.info("Live preview: WebRTC connected")
            elif state in ("failed", "closed", "disconnected") and self.connected:
                self.connected = False
                self.stream.rtc_lost(self.connection)
                log.info("Live preview: WebRTC %s, using the WebSocket stream", state)

        await self.peer.setRemoteDescription(RTCSessionDescription(sdp=offer_sdp, type="offer"))
        answer = await self.peer.createAnswer()
        await self.peer.setLocalDescription(answer)
        return self.peer.localDescription.sdp

    def keyframe_requested(self):
        self.needs_keyframe = True
        self.stream.request_keyframe()

    def push(self, key_frame, annexb):
        import av

        if self.needs_keyframe and not key_frame:
            return
        if self.queue.full():
            while not self.queue.empty():
                self.queue.get_nowait()
            self.needs_keyframe = True
            self.stream.request_keyframe()
            self.stream.congested()
            if not key_frame:
                return
        now = time.monotonic()
        if self.started is None:
            self.started = now
        packet = av.Packet(annexb)
        packet.pts = int((now - self.started) / RTP_CLOCK)
        packet.time_base = RTP_CLOCK
        self.needs_keyframe = False
        self.queue.put_nowait(packet)

    async def watch_quality(self):
        last_lost = None
        while self.connected and not self.closed:
            await asyncio.sleep(STATS_INTERVAL_SECONDS)
            try:
                report = await self.sender.getStats()
            except Exception:
                continue
            for stats in report.values():
                if getattr(stats, "type", "") != "remote-inbound-rtp":
                    continue
                lost = stats.packetsLost or 0
                newly_lost = 0 if last_lost is None else lost - last_lost
                last_lost = lost
                round_trip = stats.roundTripTime
                if (stats.fractionLost or 0) > LOSSY_FRACTION or newly_lost > 0 or (round_trip or 0) > SLOW_ROUND_TRIP_SECONDS:
                    self.stream.congested()
                elif round_trip is not None and round_trip < CALM_ROUND_TRIP_SECONDS:
                    self.stream.maybe_raise_quality()

    async def close(self):
        self.closed = True
        self.connected = False
        if self.stats_task:
            self.stats_task.cancel()
        if self.peer:
            await self.peer.close()


def screen_track_class():
    from aiortc import MediaStreamTrack

    class ScreenTrackImplementation(MediaStreamTrack):
        kind = "video"

        def __init__(self, queue):
            super().__init__()
            self.queue = queue

        async def recv(self):
            return await self.queue.get()

    return ScreenTrackImplementation


def ScreenTrack(queue):
    return screen_track_class()(queue)
