import asyncio
import itertools
import unittest
from typing import ClassVar
from unittest.mock import create_autospec

from audible_plot.source import DataListener, IterableDataSource


class IterableDataSourceTestCase(unittest.IsolatedAsyncioTestCase):
    """Tests for the iterable data source."""

    initial_data: ClassVar[list[int]] = [1, 2, 3, 4]
    data: ClassVar[list[int]] = [5, 6, 7, 8]

    async def test_sync_iterables(self):
        source = IterableDataSource(self.initial_data, iter(self.data))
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

    async def test_multiple_iterables_deliver_rows_in_order(self):
        async def last():
            yield 5
            yield 6

        class AsyncRows:
            def __aiter__(self):
                return last()

        for tail in ([5, 6], iter([5, 6]), AsyncRows(), last()):
            with self.subTest(tail=type(tail).__name__):
                source = IterableDataSource([0], [1, 2], (3, 4), tail)
                listener = create_autospec(DataListener)
                subscription = await source.subscribe(listener)
                await source.start()
                await asyncio.wait_for(self._wait_until_stopped(source), 1)
                await subscription.dispose_async()

                snapshot = [0, 1, 2, 3, 4]
                if isinstance(tail, list):
                    snapshot += [5, 6]
                listener.on_new_data.assert_awaited_once_with(snapshot)
                self.assertEqual(
                    [call.args[0] for call in listener.on_new_row.await_args_list],
                    [] if isinstance(tail, list) else [5, 6],
                )
                self.assertEqual(source.data, [0, 1, 2, 3, 4, 5, 6])

    async def test_empty_sequence_is_an_initial_snapshot(self):
        source = IterableDataSource([], iter([1]))
        listener = create_autospec(DataListener)
        subscription = await source.subscribe(listener)
        await source.start()
        await asyncio.wait_for(self._wait_until_stopped(source), 1)
        await subscription.dispose_async()
        listener.on_new_data.assert_awaited_once_with([])
        listener.on_new_row.assert_awaited_once_with(1)

    async def test_iterator_without_sequences_emits_rows_without_snapshot(self):
        source = IterableDataSource(iter([1, 2]))
        listener = create_autospec(DataListener)
        subscription = await source.subscribe(listener)
        await source.start()
        await asyncio.wait_for(self._wait_until_stopped(source), 1)
        await subscription.dispose_async()
        listener.on_new_data.assert_not_awaited()
        self.assertEqual(
            [call.args[0] for call in listener.on_new_row.await_args_list], [1, 2]
        )

    async def test_infinite_sync_tail_can_be_stopped_without_listeners(self):
        source = IterableDataSource([1, 2], itertools.count(3))
        await source.start()
        try:
            await asyncio.sleep(0)
            while len(source.data) < 4:
                await asyncio.sleep(0)
            await asyncio.wait_for(source.stop(), 1)
            self.assertEqual(source.data[:4], [1, 2, 3, 4])
        finally:
            if source.is_running:
                await source.stop()

    async def test_stop_closes_generator_while_delivering_row(self):
        for asynchronous in (False, True):
            with self.subTest(asynchronous=asynchronous):
                delivering = asyncio.Event()
                closed = asyncio.Event()

                def sync_rows():
                    try:
                        yield 2
                    finally:
                        closed.set()

                async def async_rows():
                    try:
                        yield 2
                    finally:
                        closed.set()

                class BlockingListener(DataListener):
                    async def on_new_row(self, row):
                        if row == 2:
                            delivering.set()
                            await asyncio.Event().wait()

                source = IterableDataSource(
                    [1], async_rows() if asynchronous else sync_rows()
                )
                subscription = await source.subscribe(BlockingListener())
                await source.start()
                try:
                    await asyncio.wait_for(delivering.wait(), 1)
                    await asyncio.wait_for(source.stop(), 1)
                    self.assertTrue(closed.is_set())
                finally:
                    if source.is_running:
                        await source.stop()
                    await subscription.dispose_async()

    def test_rejects_unordered_or_nonsequence_inputs(self):
        class AsyncRows:
            def __aiter__(self):
                return self

            async def __anext__(self):
                raise StopAsyncIteration

        for invalid in ({1, 2}, {"one": 1}, iter([1, 2]), AsyncRows()):
            with self.subTest(position="first", invalid=type(invalid).__name__):
                with self.assertRaises(TypeError):
                    IterableDataSource(invalid, [3])
        for invalid in ({1, 2}, {"one": 1}, 42):
            with self.subTest(position="last", invalid=type(invalid).__name__):
                with self.assertRaises(TypeError):
                    IterableDataSource([1], invalid)

    def test_removed_initial_data_argument_is_rejected(self):
        with self.assertRaises(TypeError):
            IterableDataSource([1], initial_data=[2])  # type: ignore[call-arg]

    async def test_listener_subscribed_while_running_receives_current_data(self):
        release = asyncio.Event()
        iterator_started = asyncio.Event()

        async def values():
            iterator_started.set()
            await release.wait()
            if False:
                yield 0

        source = IterableDataSource(self.initial_data, values())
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

        source = IterableDataSource(self.initial_data, values())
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
        source = IterableDataSource(self.initial_data)
        mapped = source.map_rows(lambda row: row * 2)

        await mapped.start()
        await asyncio.wait_for(self._wait_until_stopped(mapped), timeout=1)

        self.assertEqual(mapped.data, [2, 4, 6, 8])

    async def test_data_mapped_source_finishes_when_upstream_stops_naturally(self):
        source = IterableDataSource(self.initial_data)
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

        source = IterableDataSource(self.initial_data, values())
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
        source = IterableDataSource(self.initial_data)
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

        source = IterableDataSource(self.initial_data, values())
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
