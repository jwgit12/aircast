"""Exercise the native volume control without audio hardware or a network."""

import asyncio
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from volume import SpeakerVolume, percent


class SpeakerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.control = SpeakerVolume()
        self.client = SimpleNamespace(
            set_volume=AsyncMock(),
            info={"initialVolume": -18},
            rtsp=SimpleNamespace(info=AsyncMock(return_value={"initialVolume": -15})),
        )

    def test_scale_and_invalid_reports(self):
        self.assertEqual([percent(db) for db in (-144, -30, -15, 0)], [0, 0, 50, 100])
        for bad in (None, False, "0", float("nan"), float("inf"), 1, -150):
            self.assertIsNone(percent(bad))

    async def test_no_writes_when_idle_or_on_connect(self):
        self.assertFalse(self.control.request(80))
        self.control.attach(self.client.info)
        self.assertEqual(self.control.snapshot(), (40, False, ""))
        for bad in (40, -1, 101, True, 50.2):
            self.assertFalse(self.control.request(bad))
        await self.control.sync(self.client)
        self.client.set_volume.assert_not_awaited()

    async def test_last_slider_position_wins(self):
        self.control.attach(self.client.info)
        for n in range(41, 51):
            self.assertTrue(self.control.request(n))
        await self.control.sync(self.client)
        self.client.set_volume.assert_awaited_once_with(-15)
        self.assertEqual(self.control.snapshot(), (50, False, ""))

    async def test_native_mute_and_full_scale(self):
        self.control.attach(self.client.info)
        for n, db in [(0, -144), (100, 0)]:
            self.client.rtsp.info.return_value = {"initialVolume": db}
            self.control.request(n)
            await self.control.sync(self.client)
            self.client.set_volume.assert_awaited_with(db)
            self.assertEqual(self.control.snapshot(), (n, False, ""))

    async def test_readback_and_external_change(self):
        self.control.attach(self.client.info)
        self.control.request(45)
        await self.control.sync(self.client)
        level, pending, error = self.control.snapshot()
        self.assertEqual((level, pending), (50, False))
        self.assertTrue(error)
        self.client.rtsp.info.return_value = {"initialVolume": -21}
        with patch("volume.time", monotonic=lambda: float("inf")):
            await self.control.sync(self.client)
        self.assertEqual(self.control.snapshot(), (30, False, ""))
        self.assertEqual(self.client.set_volume.await_count, 1)

    async def test_failed_write_never_replayed(self):
        self.control.attach(self.client.info)
        self.client.set_volume.side_effect = TimeoutError()
        self.control.request(80)
        await self.control.sync(self.client)
        self.assertIsNone(self.control.snapshot()[0])
        self.assertFalse(self.control.request(90))
        with patch("volume.time", monotonic=lambda: float("inf")):
            await self.control.sync(self.client)
        self.assertEqual(self.control.snapshot(), (50, False, ""))
        self.assertEqual(self.client.set_volume.await_count, 1)

    async def test_pending_change_dropped_on_shutdown(self):
        stop = threading.Event()
        task = asyncio.create_task(self.control.run(self.client, stop))
        await asyncio.sleep(0)
        self.assertTrue(self.control.request(90))
        stop.set()
        await task
        self.assertEqual(self.control.snapshot(), (None, False, ""))
        self.control.attach(self.client.info)
        await self.control.sync(self.client)
        self.client.set_volume.assert_not_awaited()

    async def test_new_request_during_readback(self):
        self.control.attach(self.client.info)
        self.control.request(50)

        def new_request():
            self.control.request(20)
            return {"initialVolume": -15}

        self.client.rtsp.info.side_effect = new_request
        await self.control.sync(self.client)
        self.assertEqual(self.control.snapshot(), (20, True, ""))
        self.client.rtsp.info.side_effect = None
        self.client.rtsp.info.return_value = {"initialVolume": -24}
        await self.control.sync(self.client)
        self.assertEqual(self.control.snapshot(), (20, False, ""))
