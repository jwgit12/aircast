"""Lifecycle of one explicitly selected audio route."""

import asyncio
import json
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass

import numpy as np

from engine import Problem, Source, describe, discover, outputs, pa, play

IDLE = 18


def is_cable(name):
    return name.casefold().endswith(
        " (vb-audio virtual cable)"
    ) and "16ch" not in name.casefold().replace(" ", "")


def selected_output(items, name):
    matches = [item for item in items if item.name == name]
    if len(matches) != 1:
        raise Problem("Selected output missing or ambiguous. Stop and rescan your devices.")
    return matches[0]


@dataclass
class Route:
    speaker: str
    name: str
    host: str
    output: str
    level: int = 70

    def save(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self)), encoding="utf8")
        tmp.replace(path)

    @classmethod
    def load(cls, path):
        try:
            value = cls(**json.loads(path.read_text(encoding="utf8")))
            if (
                all(
                    isinstance(s, str) and s
                    for s in (value.speaker, value.name, value.host, value.output)
                )
                and type(value.level) is int
                and 0 <= value.level <= 100
            ):
                return value
        except (TypeError, ValueError, OSError):
            pass
        return None


class CableSource(Source):
    def __init__(self):
        super().__init__(100)
        self.packets = deque(maxlen=275)
        self.max_buffer = 5.8
        self.audible = threading.Event()
        self.recent = deque(maxlen=3)
        self.last_input = 0

    def _callback(self, chunk, frame_count, timing, flag):
        if chunk and not self.stopping.is_set():
            if np.max(np.abs(np.frombuffer(chunk, dtype="<f4")), initial=0) > 0.00006:
                self.last_input = time.monotonic()
                if not self.audible.is_set():
                    self.packets.extend(self.recent)
                    self.recent.clear()
                    self.audible.set()
            if self.audible.is_set():
                self.packets.append(chunk)
            else:
                self.recent.append(chunk)
        return (None, pa.paContinue)


class Session:
    def __init__(self, route, mode, emit):
        if mode not in ("test", "mirror", "auto"):
            raise ValueError(mode)
        if mode == "auto" and not is_cable(route.output):
            raise Problem("Automatic mode requires the stereo VB-CABLE playback output.")
        self.route = route
        self.mode = mode
        self.emit = emit
        self.stop = threading.Event()
        self.source = None

    async def once(self):
        recurring = self.mode == "auto"
        src = CableSource() if recurring else Source(self.route.level, self.mode == "test")
        self.source = src
        src.level = self.route.level
        src.gain = src.level / 100
        audio = None
        output = None
        try:
            if self.mode != "test":
                audio = pa.PyAudio()
                output = selected_output(outputs(audio), self.route.output)
            if recurring:
                src.start(audio, output)
                self.emit(
                    "Ready",
                    "Waiting for audio on the selected cable. Route your music app to this output in Windows Volume mixer.",
                )
                while not src.audible.is_set():
                    if self.stop.is_set():
                        return
                    if not src.stream.is_active():
                        raise Problem("Playback device disconnected.")
                    await asyncio.sleep(0.1)
            if self.stop.is_set():
                return
            self.emit("Connecting", "Opening an AirPlay session…")

            def notify(kind, value):
                if kind == "playing":
                    if src.test:
                        self.emit("Testing", "Listen for three rising notes from the HomePod.")
                    else:
                        self.emit(
                            "Streaming",
                            "Only sounds on the selected Windows output are being sent. AirPlay adds a few seconds of delay.",
                        )

            async def connect():
                device = await discover(self.route.speaker, self.route.host)
                self.route.host = str(device.address)
                if not self.stop.is_set():
                    await play(device, src, audio, output, notify)

            task = asyncio.create_task(connect())
            try:
                while not task.done():
                    await asyncio.wait({task}, timeout=0.1)
                    if task.done():
                        break
                    src.level = self.route.level
                    if self.stop.is_set() or (
                        recurring and time.monotonic() - src.last_input > IDLE
                    ):
                        src.stopping.set()
                        if not src.ready.is_set():
                            task.cancel()
                            return
                        break
                await asyncio.wait_for(task, 4)
            finally:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        finally:
            src.close()
            self.source = None
            if audio is not None:
                audio.terminate()

    async def run(self):
        while not self.stop.is_set():
            try:
                await self.once()
            except Exception as e:
                if self.stop.is_set():
                    return
                if self.mode != "auto":
                    raise
                self.emit("Retrying", describe(e))
                for _ in range(100):
                    if self.stop.is_set():
                        return
                    await asyncio.sleep(0.1)
            if self.mode != "auto":
                return
