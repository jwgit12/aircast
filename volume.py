"""Native speaker volume for one active AirPlay connection."""

import asyncio
import math
import threading
import time

from pyatv.protocols.airplay.utils import dbfs_to_pct, pct_to_dbfs


def percent(db):
    """Reject missing or out-of-range reports instead of inventing a starting level."""
    if type(db) not in (int, float) or not math.isfinite(db) or not -144 <= db <= 0:
        return None
    return round(dbfs_to_pct(db))


class SpeakerVolume:
    """The UI posts requests. Only the AirPlay worker touches the RTSP client.

    Each audio source owns a fresh instance, so disconnects discard pending changes.
    Never write a volume at startup, on readback, or on reconnection.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._active = False
        self._confirmed = None
        self._desired = None
        self._revision = 0
        self._error = ""
        self._poll_at = 0.0

    def snapshot(self):
        with self._lock:
            level = self._desired if self._desired is not None else self._confirmed
            return level, self._desired is not None, self._error

    def attach(self, info):
        with self._lock:
            self._active = True
            self._confirmed = percent(info.get("initialVolume"))
            self._error = "" if self._confirmed is not None else "Reading volume…"
            self._poll_at = time.monotonic() + 3 if self._confirmed is not None else 0

    def detach(self):
        with self._lock:
            self._active = False
            self._confirmed = self._desired = None
            self._revision += 1
            self._error = ""

    def request(self, level):
        with self._lock:
            if not self._active or self._confirmed is None:
                return False
            if type(level) is not int or not 0 <= level <= 100:
                return False
            if self._desired == level or (self._desired is None and self._confirmed == level):
                return False
            self._desired = level
            self._revision += 1
            self._error = ""
            return True

    async def sync(self, client):
        with self._lock:
            target, revision = self._desired, self._revision
            if not self._active or (target is None and time.monotonic() < self._poll_at):
                return
        reported = None
        error = ""
        try:
            if target is not None:
                await asyncio.wait_for(client.set_volume(pct_to_dbfs(target)), 2)
                # Give the receiver time to update its reported hardware level.
                await asyncio.sleep(0.2)
            info = await asyncio.wait_for(client.rtsp.info(), 2)
            reported = percent(info.get("initialVolume"))
            if reported is None:
                error = "Volume unavailable"
            elif target is not None and abs(reported - target) > 1:
                error = "Speaker reported"
        except Exception:
            # A failed control command must not interrupt music or be retried as a write.
            error = "Readback unavailable"
        with self._lock:
            if revision != self._revision or not self._active:
                return
            self._desired = None
            self._confirmed = reported
            self._error = error
            self._poll_at = time.monotonic() + (1.5 if error else 3)

    async def run(self, client, stopping):
        self.attach(client.info)
        try:
            while not stopping.is_set():
                # Collapse rapid slider changes and serialize readbacks with writes.
                await asyncio.sleep(0.1)
                if not stopping.is_set():
                    await self.sync(client)
        finally:
            self.detach()
