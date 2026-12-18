"""Offline checks for Roomcast audio conversion. No devices are opened."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import numpy as np
import soxr

import engine
from engine import RATE, Output, Source, chime
from session import CableSource, Route, Session, is_cable, selected_output


async def main():
    s = Source(70, True)
    frames = bytearray()
    while data := await s.readframes(352):
        frames.extend(data)
    expected = (chime() * 0.7 * 32767).astype(">i2").tobytes()
    assert frames[: len(expected)] == expected
    for rate, ch in [(48000, 2), (44100, 1), (96000, 8)]:
        live = Source(100)
        live.output = Output("virtual", 0, ch, rate)
        if rate != RATE:
            live.resampler = soxr.ResampleStream(rate, RATE, 2, dtype="float32")
        chunk = np.full((rate // 50, ch), 0.05, dtype=np.float32).tobytes()
        live._callback(chunk, None, None, None)
        assert not live.packets
        assert not any(await live.readframes(352))
        for _ in range(10):
            live._callback(chunk, None, None, None)
        assert any(await live.readframes(352))
        assert not live.drops and live.captured == rate // 5
        live.level = 0
        await live.readframes(352)
        assert not any(await live.readframes(352))
        live.stopping.set()
        assert await live.readframes(352) == b""
        live.close()
    print(
        "Chime, early audio exclusion, resampling, mono/stereo/surround, level and stop passed."
    )


def pod(identifier):
    service = SimpleNamespace(
        identifier=identifier, properties={"model": "AudioAccessory"}, requires_password=False
    )
    return SimpleNamespace(
        name="Kitchen", address="192.0.2.3", get_service=lambda proto: service
    )


class RoomcastTests(unittest.IsolatedAsyncioTestCase):
    async def test_conversion(self):
        await main()

    async def test_changed_address(self):
        old = pod("another-device")
        wanted = pod("Target")
        with patch.object(engine, "scan", side_effect=[[old], [old, wanted]]):
            self.assertIs(await engine.discover("target", "192.0.2.2"), wanted)

    async def test_missing_or_duplicate_identity(self):
        for devices in ([], [pod("other")], [pod("target"), pod("target")]):
            with patch.object(engine, "scan", return_value=devices):
                with self.assertRaises(engine.Problem):
                    await engine.discover("target")

    async def test_reject_remote_host(self):
        with patch.object(engine.pyatv, "scan") as transport:
            with self.assertRaises(engine.Problem):
                await engine.scan("8.8.8.8")
            transport.assert_not_called()

    def test_selected_output(self):
        output = Output("Headphones", 2, 2, 48000)
        self.assertIs(selected_output([output], output.name), output)
        for items in ([], [output, output]):
            with self.assertRaises(engine.Problem):
                selected_output(items, "Headphones")

    def test_automatic_mode_never_uses_headphones(self):
        self.assertTrue(is_cable("CABLE Input (VB-Audio Virtual Cable)"))
        self.assertTrue(is_cable("Music (VB-Audio Virtual Cable)"))
        self.assertFalse(is_cable("CABLE In 16ch (VB-Audio Virtual Cable)"))
        route = Route("id", "Room", "192.0.2.3", "Headphones")
        with self.assertRaises(engine.Problem):
            Session(route, "auto", print)

    def test_standby(self):
        src = CableSource()
        silence = bytes(960 * 8)
        for _ in range(100):
            src._callback(silence, None, None, None)
        self.assertFalse(src.audible.is_set())
        self.assertEqual(len(src.recent), 3)
        tone = np.full((960, 2), 0.1, dtype="float32").tobytes()
        src._callback(tone, None, None, None)
        self.assertTrue(src.audible.is_set())
        self.assertEqual(len(src.packets), 4)
        src.stopping.set()
        src._callback(tone, None, None, None)
        self.assertEqual(len(src.packets), 4)

    async def test_chime_does_not_open_playback_capture(self):
        route = Route("id", "Room", "192.0.2.3", "Headphones")
        with (
            patch("session.discover", return_value=pod("id")),
            patch("session.pa.PyAudio") as audio,
            patch("session.play", new_callable=AsyncMock) as send,
        ):
            await Session(route, "test", print).run()
            audio.assert_not_called()
            self.assertTrue(send.await_args.args[1].test)

    def test_local_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "last.json"
            route = Route("id", "Room", "192.0.2.3", "Headphones")
            self.assertIsNone(Route.load(file))
            route.save(file)
            self.assertEqual(Route.load(file), route)
            file.write_text("broken")
            self.assertIsNone(Route.load(file))
            route.level = 123
            route.save(file)
            self.assertIsNone(Route.load(file))


if __name__ == "__main__":
    unittest.main()
