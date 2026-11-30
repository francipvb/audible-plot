import asyncio
import unittest
from typing import ClassVar
from unittest.mock import create_autospec

from audible_plot.source import DataListener, IterableDataSource


class IterableDataSourceTestCase(unittest.IsolatedAsyncioTestCase):
    """Tests for the iterable data source."""

    initial_data: ClassVar[list[int]] = [1, 2, 3, 4]
    data: ClassVar[list[int]] = [5, 6, 7, 8]

    async def test_sync_iterables(self):
        source = IterableDataSource(self.data, self.initial_data)
        mock = create_autospec(DataListener)
        sub = await source.subscribe(mock)

        await source.start()
        while source.is_running:
            await asyncio.sleep(0)
        await sub.dispose_async()

        mock.on_start.assert_called_once()
        mock.on_stop.assert_called_once()
        mock.on_new_data.assert_called_once_with(self.initial_data)
        for item in self.data:
            mock.on_new_row.assert_any_call(item)

        # Assertions
        self.assertEqual(source.data, self.initial_data + self.data)

    async def test_listener_subscribed_while_running_receives_current_data(self):
        release = asyncio.Event()
        iterator_started = asyncio.Event()

        async def values():
            iterator_started.set()
            await release.wait()
            if False:
                yield 0

        source = IterableDataSource(values(), initial_data=self.initial_data)
        listener = create_autospec(DataListener)
        await source.start()
        await iterator_started.wait()

        subscription = await source.subscribe(listener)
        listener.on_start.assert_awaited_once()
        listener.on_new_data.assert_awaited_once_with(self.initial_data)

        release.set()
        while source.is_running:
            await asyncio.sleep(0)
        await subscription.dispose_async()

    async def test_stop_cancels_pending_async_iterator_and_notifies_listeners(self):
        iterator_started = asyncio.Event()
        iterator_closed = asyncio.Event()

        async def values():
            try:
                iterator_started.set()
                await asyncio.Future()
                yield 0
            finally:
                iterator_closed.set()

        source = IterableDataSource(values(), initial_data=self.initial_data)
        listener = create_autospec(DataListener)
        subscription = await source.subscribe(listener)
        await source.start()
        await iterator_started.wait()

        await source.stop()

        self.assertFalse(source.is_running)
        self.assertTrue(iterator_closed.is_set())
        listener.on_stop.assert_awaited_once()
        await subscription.dispose_async()

    async def test_mapped_source_finishes_when_upstream_stops_naturally(self):
        source = IterableDataSource([], initial_data=self.initial_data)
        mapped = source.map_rows(lambda row: row * 2)

        await mapped.start()
        await asyncio.wait_for(self._wait_until_stopped(mapped), timeout=1)

        self.assertEqual(mapped.data, [2, 4, 6, 8])

    async def test_data_mapped_source_finishes_when_upstream_stops_naturally(self):
        source = IterableDataSource([], initial_data=self.initial_data)
        mapped = source.map_data(lambda rows: [row * 2 for row in rows])

        await mapped.start()
        await asyncio.wait_for(self._wait_until_stopped(mapped), timeout=1)

        self.assertEqual(mapped.data, [2, 4, 6, 8])

    async def test_data_mapped_source_can_attach_to_running_upstream(self):
        iterator_started = asyncio.Event()
        release = asyncio.Event()

        async def values():
            iterator_started.set()
            await release.wait()
            if False:
                yield 0

        source = IterableDataSource(values(), initial_data=self.initial_data)
        mapped = source.map_data(lambda rows: [row * 2 for row in rows])

        try:
            await source.start()
            await iterator_started.wait()
            await asyncio.wait_for(mapped.start(), timeout=1)

            self.assertEqual(mapped.data, [2, 4, 6, 8])

            await mapped.stop()
            self.assertFalse(source.is_running)
            self.assertFalse(mapped.is_running)
        finally:
            release.set()

    async def test_viewport_negative_offset_and_explicit_follow_value(self):
        source = IterableDataSource([], initial_data=self.initial_data)
        viewport = source.viewport(offset=-2, size=2, follow=False)

        await viewport.start()
        await asyncio.wait_for(self._wait_until_stopped(viewport), timeout=1)

        self.assertEqual(viewport.data, [3, 4])
        self.assertFalse(viewport.viewport_following)

    async def test_viewport_can_attach_to_running_source(self):
        iterator_started = asyncio.Event()
        release = asyncio.Event()

        async def values():
            iterator_started.set()
            await release.wait()
            if False:
                yield 0

        source = IterableDataSource(values(), initial_data=self.initial_data)
        viewport = source.viewport(offset=-2, size=2)

        try:
            await source.start()
            await iterator_started.wait()
            await asyncio.wait_for(viewport.start(), timeout=1)

            self.assertEqual(viewport.data, [3, 4])
            self.assertTrue(viewport.viewport_following)

            await viewport.stop()
            self.assertFalse(source.is_running)
            self.assertFalse(viewport.is_running)
        finally:
            release.set()

    @staticmethod
    async def _wait_until_stopped(source):
        while source.is_running:
            await asyncio.sleep(0)
