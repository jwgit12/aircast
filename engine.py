"""AirCast: one-room Windows audio sender. Tested with pyatv 0.18."""

import asyncio
import ipaddress
import threading
import time
from collections import deque
from dataclasses import dataclass

import numpy as np
import pyatv
import pyaudiowpatch as pa
import soxr
from pyatv.const import Protocol
from pyatv.exceptions import AuthenticationError
from pyatv.interface import MediaMetadata
from pyatv.protocols.airplay.auth import extract_credentials
from pyatv.protocols.raop.protocols import StreamContext
from pyatv.protocols.raop.protocols.airplayv2 import AirPlayV2
from pyatv.protocols.raop.stream_client import StreamClient
from pyatv.settings import Settings
from pyatv.support.http import http_connect
from pyatv.support.rtsp import RtspSession

from volume import SpeakerVolume

RATE = 44100
ACCESS = (
    "In Apple Home, go to Home Settings > Speakers & TV. On a trusted network, "
    "select Anyone on the Same Network for your Home, then try again."
)


class Problem(Exception):
    pass


def identity(device):
    service = device.get_service(Protocol.AirPlay)
    if (
        service
        and service.identifier
        and device.get_service(Protocol.RAOP)
        and service.properties.get("model", "").startswith("AudioAccessory")
    ):
        return service.identifier.casefold()
    return None


async def scan(host=None):
    """Discover HomePods. Never connect to a cached IP without checking identity."""
    if host:
        host = ipaddress.IPv4Address(host)
        if not host.is_private or host.is_multicast or host.is_unspecified or host.is_loopback:
            raise Problem("Enter a local IPv4 address.")
    devices = await pyatv.scan(
        asyncio.get_running_loop(),
        timeout=2 if host else 4,
        protocol={Protocol.AirPlay, Protocol.RAOP},
        hosts=[str(host)] if host else None,
    )
    return sorted([d for d in devices if identity(d)], key=lambda d: d.name.casefold())


async def discover(identifier, hint=None):
    if hint:
        try:
            direct = await scan(hint)
            if len(direct) == 1 and identity(direct[0]) == identifier:
                return direct[0]
        except (OSError, ValueError, Problem, TimeoutError):
            pass
    matches = [d for d in await scan() if identity(d) == identifier]
    if len(matches) != 1:
        raise Problem("Can't identify the saved HomePod. Check your network and scan again.")
    return matches[0]


def access_issue(device):
    service = device.get_service(Protocol.AirPlay)
    if service.properties.get("acl") == "1" or service.properties.get("act") == "2":
        return ACCESS
    if service.requires_password or device.get_service(Protocol.RAOP).requires_password:
        return "This Home requires an AirPlay password. AirCast supports password-free access on a trusted network only."
    return None


@dataclass(frozen=True)
class Output:
    name: str
    index: int
    channels: int
    rate: int


def outputs(audio):
    try:
        default = audio.get_default_wasapi_loopback()["index"]
    except (LookupError, OSError, StopIteration, RuntimeError):
        default = -1
    items = [
        Output(
            d["name"].removesuffix(" [Loopback]"),
            d["index"],
            d["maxInputChannels"],
            int(d["defaultSampleRate"]),
        )
        for d in audio.get_loopback_device_info_generator()
        if d["maxInputChannels"] > 0 and d["isLoopbackDevice"]
    ]
    items.sort(key=lambda i: i.index != default)
    if not items:
        raise Problem("Connect a Windows playback device, then refresh.")
    return items


def chime():
    t = np.arange(int(RATE * 0.42), dtype=np.float64) / RATE
    env = np.sin(np.pi * t / 0.42) ** 2
    tones = [np.sin(2 * np.pi * f * t) * env * 0.085 for f in (440, 554.365, 659.255)]
    notes = np.concatenate([np.zeros(RATE // 4), *tones, np.zeros(RATE // 2)])
    return np.repeat(notes.astype("float32")[:, None], 2, axis=1)


class Source:
    """pyatv reads network-order 16-bit stereo PCM at the receiver's clock."""

    duration = 0

    def __init__(self, level=70, test=False):
        self.speaker = SpeakerVolume()
        self.level = level
        self.test = test
        self.buffer = chime() if test else np.empty((0, 2), dtype="float32")
        self.packets = deque(maxlen=32)
        self.max_buffer = 0.32
        self.stream = None
        self.resampler = None
        self.primed = test
        self.peak = 0
        self.count = self.nonzero = self.captured = 0
        self.ready = threading.Event()
        self.stopping = threading.Event()
        self.started = None
        self.last_check = 0
        self.output = None
        self.gain = level / 100
        self.drops = 0
        self.gaps = 0
        self.last_signal = 0

    def start(self, audio, output):
        self.output = output
        if output.rate != RATE:
            self.resampler = soxr.ResampleStream(
                output.rate, RATE, 2, dtype="float32", quality="HQ"
            )
        self.stream = audio.open(
            format=pa.paFloat32,
            channels=output.channels,
            rate=output.rate,
            input=True,
            input_device_index=output.index,
            frames_per_buffer=max(1, output.rate // 50),
            stream_callback=self._callback,
        )

    def close(self):
        if self.stream:
            handle, self.stream = self.stream, None
            handle.close()
        self.packets.clear()

    def _callback(self, chunk, frame_count, timing, flag):
        # Never transmit output collected before the receiver starts playback.
        if chunk and self.ready.is_set() and not self.stopping.is_set():
            self.packets.append(chunk)
        return (None, pa.paContinue)

    def _feed(self):
        chunks = []
        while self.packets:
            data = np.frombuffer(self.packets.popleft(), dtype="<f4").reshape(
                -1, self.output.channels
            )
            self.captured += len(data)
            if data.shape[1] == 1:
                data = np.repeat(data, 2, axis=1)
            elif data.shape[1] > 2:
                # Downmix Windows front, center and rear channels. Omit LFE.
                stereo = data[:, :2].copy()
                if data.shape[1] != 4:
                    stereo += 0.7071 * data[:, 2:3]
                for i in range({4: 2, 5: 3}.get(data.shape[1], 4), data.shape[1]):
                    stereo[:, (i - (1 if data.shape[1] == 5 else 0)) % 2] += 0.5 * data[:, i]
                data = stereo
            if self.resampler is not None:
                data = self.resampler.resample_chunk(data)
            if len(data):
                chunks.append(data)
        if chunks:
            self.buffer = np.concatenate([self.buffer, *chunks])
            if len(self.buffer) > RATE * self.max_buffer:
                self.buffer = self.buffer[-int(RATE * 0.14) :]
                self.drops += 1
            if len(self.buffer) >= RATE * 0.085:
                self.primed = True

    async def readframes(self, nframes):
        if self.stopping.is_set():
            return b""
        if not self.ready.is_set():
            self.started = time.monotonic()
            self.ready.set()
        if not self.test:
            if self.stream and time.monotonic() - self.last_check > 1:
                if not self.stream.is_active():
                    raise Problem(
                        "The selected Windows output disconnected. Refresh and choose an active output."
                    )
                self.last_check = time.monotonic()
            self._feed()
            if not self.primed:
                self.peak *= 0.94
                return bytes(nframes * 4)
        src = self.buffer[:nframes]
        self.buffer = self.buffer[nframes:]
        if self.test and not len(src):
            return b""
        if not self.test and len(src) < nframes:
            self.primed = False
            self.gaps += 1
        self.count += len(src)
        target = self.level / 100
        if self.gain != target:
            data = src * np.linspace(self.gain, target, len(src), dtype="float32")[:, None]
            self.gain = target
        else:
            data = src * self.gain
        peak = float(np.abs(data).max(initial=0))
        self.peak = max(peak, self.peak * 0.95)
        if peak > 0.0001:
            self.nonzero += len(src)
            self.last_signal = time.monotonic()
        pcm = (np.clip(data, -1, 1) * 32767).astype(">i2").tobytes()
        return pcm.ljust(nframes * 4, b"\0")


class Link(AirPlayV2):
    """Use the library's AirPlay 2 transport, counting receiver acknowledgements."""

    def __init__(self, ctx, rtsp):
        super().__init__(ctx, rtsp)
        self.acks = 0
        self.last_ack = time.monotonic()
        self.sent = 0

    async def _feedback_task_loop(self):
        while True:
            try:
                reply = await asyncio.wait_for(self.rtsp.feedback(), 5)
                if reply.code == 200:
                    self.acks += 1
                    self.last_ack = time.monotonic()
            except Exception:
                pass
            await asyncio.sleep(2)

    async def send_audio_packet(self, *args):
        result = await super().send_audio_packet(*args)
        self.sent += 1
        return result


async def play(device, source, audio=None, output=None, notify=lambda *a: None):
    issue = access_issue(device)
    if issue:
        raise Problem(issue)
    service = device.get_service(Protocol.RAOP)
    context = StreamContext()
    context.credentials = extract_credentials(service)
    connection = await asyncio.wait_for(http_connect(str(device.address), service.port), 5)
    rtsp = RtspSession(connection)
    link = Link(context, rtsp)
    client = StreamClient(rtsp, context, link, Settings())
    task = None
    volume_task = None
    try:
        await asyncio.wait_for(client.initialize(service.properties), 12)
        if (context.sample_rate, context.channels, context.bytes_per_channel) != (
            RATE,
            2,
            2,
        ):
            raise Problem("This speaker did not offer 44.1 kHz stereo audio.")
        if not source.test and source.stream is None:
            source.start(audio, output)
        name = "AirCast sound check" if source.test else "Windows audio"
        task = asyncio.create_task(
            client.send_audio(source, MediaMetadata(title=name, artist="AirCast"))
        )
        start = time.monotonic()
        link.last_ack = start
        announced = False
        report_time = start
        while not task.done():
            await asyncio.wait({task}, timeout=0.09)
            if task.done():
                break
            if source.ready.is_set() and not announced:
                if not source.test:
                    volume_task = asyncio.create_task(
                        source.speaker.run(client, source.stopping)
                    )
                notify("playing", None)
                announced = True
            if announced and time.monotonic() - report_time >= 2:
                notify(
                    "stats",
                    dict(
                        packets=link.sent,
                        feedback=link.acks,
                        signal_frames=source.nonzero,
                        gaps=source.gaps,
                        drops=source.drops,
                    ),
                )
                report_time = time.monotonic()
            if source.stopping.is_set():
                client.stop()
                if not announced:
                    task.cancel()
                    return
                await asyncio.wait_for(task, 3)
                return
            if not connection.transport or connection.transport.is_closing():
                raise Problem("The HomePod disconnected. Check your network and try again.")
            if not announced and time.monotonic() - start > 10:
                raise TimeoutError()
            if time.monotonic() - link.last_ack > 16:
                raise Problem("The HomePod stopped responding. Reconnect to resume streaming.")
        await task
        if not source.stopping.is_set() and (not source.test or source.count < len(chime())):
            raise Problem("The audio stream ended early. Check the speaker and reconnect.")
        return {
            "packets_sent": link.sent,
            "feedback_ok": link.acks,
            "source_frames": source.count,
        }
    except AuthenticationError as e:
        raise Problem(ACCESS) from e
    finally:
        if volume_task is not None:
            volume_task.cancel()
            await asyncio.gather(volume_task, return_exceptions=True)
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if client.control_client:
            client.control_client.stop()
        client.close()
        connection.close()
        source.close()


def describe(error):
    if isinstance(error, Problem):
        return str(error)
    if isinstance(error, AuthenticationError):
        return ACCESS
    if isinstance(error, TimeoutError):
        return "The HomePod did not respond in time. Check the network and try again."
    if isinstance(error.__cause__, Problem):
        return str(error.__cause__)
    return f"{type(error).__name__}  {str(error)[:118]}. Refresh the connection and try again."
