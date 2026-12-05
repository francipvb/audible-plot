import asyncio
import gc
import threading
import unittest
import weakref
from unittest.mock import patch

import numpy
from audible_plot import (
    AudibleChart,
    DataListener,
    DataRenderer,
    DataSource,
    FloatBounds,
    IterableDataSource,
    MinMaxStrategy,
    RenderContext,
    Track,
    WaveformRenderer,
    scaler,
)
from audible_streams import AudioStream, MonoAudioChunk, WaveformGenerator, WaveformType


class _ValueRenderer(DataRenderer[int]):
    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: int,
        previous: int | None = None,
    ) -> AudioStream:
        return MonoAudioChunk(numpy.full(num_samples, current, dtype=numpy.float64))


class _RecordingListener(DataListener[int]):
    def __init__(self):
        self.events = []

    async def on_start(self):
        self.events.append(("start",))

    async def on_new_data(self, data):
        self.events.append(("data", list(data)))

    async def on_new_row(self, row):
        self.events.append(("row", row))

    async def on_stop(self):
        self.events.append(("stop",))


class AudibleChartTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_subscriptions_before_start_receive_synchronous_events(self):
        class ImmediateSource(DataSource[int]):
            def __init__(self):
                super().__init__()
                self._running = False
                self._data = []

            @property
            def data(self):
                return self._data.copy()

            @property
            def is_running(self):
                return self._running

            async def start(self):
                self._running = True
                await self._listeners.on_start()
                self._data = [1, 2]
                await self._listeners.on_new_data(self.data)
                self._data.append(3)
                await self._listeners.on_new_row(3)
                self._running = False
                await self._listeners.on_stop()

            async def stop(self):
                self._running = False
                await self._listeners.on_stop()

        source = ImmediateSource()
        chart = AudibleChart("values", source)
        first = _RecordingListener()
        second = _RecordingListener()
        first_subscription = chart.subscribe(first)
        second_subscription = chart.subscribe(second)
        self.assertFalse(chart.is_started)
        self.assertFalse(source.is_running)
        self.assertEqual(first.events, [])
        self.assertEqual(second.events, [])
        try:
            with patch.object(chart._runner, "start", wraps=chart._runner.start) as start:
                chart.start()
                start.assert_called_once_with()
            expected = [("start",), ("data", [1, 2]), ("row", 3), ("stop",)]
            self.assertEqual(first.events, expected)
            self.assertEqual(second.events, expected)
            late = _RecordingListener()
            late_subscription = chart.subscribe(late)
            try:
                self.assertEqual(
                    late.events, [("start",), ("data", [1, 2, 3]), ("stop",)]
                )
            finally:
                late_subscription.dispose()
        finally:
            first_subscription.dispose()
            second_subscription.dispose()
            chart.stop()

    async def test_disposing_subscriptions_before_start_cleans_up_runner(self):
        chart = AudibleChart("values", IterableDataSource([1]))
        first = _RecordingListener()
        second = _RecordingListener()
        first_subscription = chart.subscribe(first)
        second_subscription = chart.subscribe(second)
        first_subscription.dispose()
        self.assertEqual(first.events, [("stop",)])
        self.assertTrue(chart._runner.is_open)
        second_subscription.dispose()
        self.assertEqual(second.events, [("stop",)])
        self.assertFalse(chart._runner.is_open)

        current = _RecordingListener()
        current_subscription = chart.subscribe(current)
        try:
            first_subscription.dispose()
            self.assertEqual(chart._runner.listener_count, 1)
            chart.start()
            self.assertTrue(chart.is_started)
        finally:
            current_subscription.dispose()
            chart.stop()

    async def test_failed_start_cleans_up_subscribers_and_allows_restart(self):
        class FailingSource(DataSource[int]):
            def __init__(self):
                super().__init__()
                self._running = False
                self.fail = True
                self.stop_count = 0

            @property
            def data(self):
                return []

            @property
            def is_running(self):
                return self._running

            async def start(self):
                self._running = True
                await self._listeners.on_start()
                if self.fail:
                    raise ValueError("start failed")

            async def stop(self):
                self.stop_count += 1
                self._running = False
                await self._listeners.on_stop()

        source = FailingSource()
        chart = AudibleChart("values", source)
        old = _RecordingListener()
        old_subscription = chart.subscribe(old)
        with self.assertRaisesRegex(ValueError, "start failed"):
            chart.start()
        self.assertEqual(old.events, [("start",), ("stop",)])
        self.assertEqual(source.stop_count, 1)
        self.assertFalse(source.is_running)
        self.assertFalse(chart.is_started)
        self.assertFalse(chart._runner.is_open)

        source.fail = False
        current = _RecordingListener()
        current_subscription = chart.subscribe(current)
        try:
            chart.start()
            old_subscription.dispose()
            self.assertEqual(chart._runner.listener_count, 1)
            self.assertEqual(current.events, [("start",)])
        finally:
            current_subscription.dispose()
            chart.stop()

    async def test_stopping_chart_closes_subscriptions_before_start(self):
        source = IterableDataSource([1])
        chart = AudibleChart("values", source)
        listener = _RecordingListener()
        subscription = chart.subscribe(listener)
        chart.stop()
        self.assertEqual(listener.events, [("stop",)])
        self.assertFalse(source.is_running)
        self.assertFalse(chart._runner.is_open)
        subscription.dispose()

    async def test_stopping_chart_releases_view_subscriptions(self):
        chart = AudibleChart("values", IterableDataSource([1]))
        viewport = chart.viewport(offset=0)
        viewport.start()
        await asyncio.to_thread(chart.stop)
        viewport.stop()
        reference = weakref.ref(viewport)
        del viewport
        gc.collect()
        self.assertIsNone(reference())

    async def test_old_view_disposal_does_not_detach_restarted_chart_views(self):
        chart = AudibleChart(
            "values",
            IterableDataSource([1]),
            values=Track(
                name="values", description="Values", renderer=_ValueRenderer()
            ),
        )
        old = chart.viewport(offset=0)
        old.start()
        chart.stop()
        new = chart.viewport(offset=0)
        try:
            new.start()
            old.stop()
            audio = await asyncio.to_thread(new.read, 16)
            numpy.testing.assert_array_equal(audio, numpy.full((16, 2), 1.0))
        finally:
            new.stop()
            chart.stop()

    async def test_first_view_is_subscribed_before_synchronous_source_events(self):
        class ImmediateSource(DataSource[int]):
            def __init__(self):
                super().__init__()
                self._running = False
                self._data = []

            @property
            def data(self):
                return self._data.copy()

            @property
            def is_running(self):
                return self._running

            async def start(self):
                self._running = True
                self._data = [1, 2]
                await self._listeners.on_new_data(self.data)
                self._data.append(3)
                await self._listeners.on_new_row(3)
                self._running = False
                await self._listeners.on_stop()

            async def stop(self):
                self._running = False
                await self._listeners.on_stop()

        chart = AudibleChart(
            "values",
            ImmediateSource(),
            values=Track(
                name="values", description="Values", renderer=_ValueRenderer()
            ),
        )
        first = chart.viewport(offset=-2, size=2)
        late = chart.viewport(offset=-2, size=2)
        try:
            first.start()
            late.start()
            first_audio = await asyncio.to_thread(first.read, 44100 * 3)
            late_audio = await asyncio.to_thread(late.read, 44100 * 3)
            numpy.testing.assert_array_equal(first_audio[::44100, 0], [1.0, 2.0, 3.0])
            numpy.testing.assert_array_equal(late_audio[::44100, 0], [2.0, 3.0])
        finally:
            first.stop()
            late.stop()
            chart.stop()

    async def test_snapshot_and_new_rows_are_delivered_once_during_subscription(self):
        release_source = threading.Event()
        source_ready = threading.Event()
        snapshot_started = threading.Event()
        release_snapshot = threading.Event()

        async def values():
            await asyncio.to_thread(release_source.wait)
            source_ready.set()
            yield 2

        chart = AudibleChart(
            "values",
            IterableDataSource([1], values()),
            values=Track(
                name="values", description="Values", renderer=_ValueRenderer()
            ),
        )
        first = chart.viewport(offset=0)
        second = chart.viewport(offset=0)
        first.start()
        try:
            await asyncio.to_thread(first.read, 16)
            original_snapshot = second.on_new_data

            async def delayed_snapshot(data):
                snapshot_started.set()
                await asyncio.to_thread(release_snapshot.wait)
                await original_snapshot(data)

            with patch.object(second, "on_new_data", side_effect=delayed_snapshot):
                starting = asyncio.create_task(asyncio.to_thread(second.start))
                try:
                    self.assertTrue(await asyncio.to_thread(snapshot_started.wait, 2))
                    release_source.set()
                    self.assertTrue(await asyncio.to_thread(source_ready.wait, 2))
                finally:
                    release_snapshot.set()
                await asyncio.wait_for(starting, 2)

            try:
                audio = await asyncio.wait_for(
                    asyncio.to_thread(second.read, 44100 * 3), 2
                )
                numpy.testing.assert_array_equal(audio[::44100, 0], [1.0, 2.0])
                self.assertEqual(len(audio), 44100 * 2)
            finally:
                second.stop()
        finally:
            release_source.set()
            release_snapshot.set()
            first.stop()
            chart.stop()

    async def test_views_share_one_chart_runner_and_stop_independently(self):
        release = threading.Event()

        async def values():
            await asyncio.to_thread(release.wait)
            yield 3

        source = IterableDataSource([1, 2], values())
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values", description="Values", renderer=_ValueRenderer()
            ),
        )
        first = chart.viewport(offset=0)
        second = chart.viewport(offset=0)
        try:
            with patch.object(
                chart._runner, "start", wraps=chart._runner.start
            ) as start:
                first.start()
                second.start()
                start.assert_called_once()
            numpy.testing.assert_array_equal(
                await asyncio.to_thread(first.read, 16), numpy.full((16, 2), 1.0)
            )
            numpy.testing.assert_array_equal(
                await asyncio.to_thread(second.read, 16), numpy.full((16, 2), 1.0)
            )
            first.stop()
            self.assertTrue(source.is_running)
            release.set()
            remaining = await asyncio.wait_for(
                asyncio.to_thread(second.read, 44100 * 2 + 16), timeout=3
            )
            self.assertEqual(remaining[-1, 0], 3.0)
            second.stop()
            self.assertTrue(chart.is_started)
        finally:
            release.set()
            if chart.is_started:
                await asyncio.to_thread(chart.stop)
        self.assertFalse(source.is_running)

    async def test_views_use_independent_bounds_and_renderer_state(self):
        class NormalizedRenderer(DataRenderer[dict[str, float]]):
            def __init__(self):
                self.strategy = MinMaxStrategy("value")

            def render(self, context, num_samples, current, previous=None):
                value = context.get_bounds(self.strategy).map(current["value"])
                return MonoAudioChunk(numpy.full(num_samples, value))

        source = IterableDataSource(
            [{"value": 0.0}, {"value": 10.0}, {"value": 20.0}]
        )
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values", description="Values", renderer=NormalizedRenderer()
            ),
        )
        first = chart.viewport(offset=0, size=2)
        second = chart.viewport(offset=1, size=2)
        try:
            first.start()
            second.start()
            first_audio = await asyncio.to_thread(first.read, 44100 * 2)
            second_audio = await asyncio.to_thread(second.read, 44100 * 2)
            numpy.testing.assert_array_equal(first_audio[::44100, 0], [0.0, 1.0])
            numpy.testing.assert_array_equal(second_audio[::44100, 0], [0.0, 1.0])
        finally:
            first.stop()
            second.stop()
            chart.stop()

        chart = AudibleChart(
            "wave",
            IterableDataSource([1.0]),
            tone=Track(
                name="tone",
                description="Tone",
                renderer=WaveformRenderer(WaveformType.SINE, 441.5)
                .volume(0.5)
                .pan(0.3),
            ),
        )
        first = chart.viewport(offset=0)
        second = chart.viewport(offset=0)
        try:
            first.start()
            second.start()
            first_audio = await asyncio.to_thread(first.read, 512)
            second_audio = await asyncio.to_thread(second.read, 512)
            numpy.testing.assert_allclose(first_audio, second_audio, rtol=0, atol=1e-12)
            first.reset()
            replayed = await asyncio.to_thread(first.read, 512)
            numpy.testing.assert_allclose(first_audio, replayed, rtol=0, atol=1e-12)
        finally:
            first.stop()
            second.stop()
            chart.stop()

    async def test_chart_stop_unblocks_waiting_view(self):
        async def values():
            await asyncio.Event().wait()
            yield 1

        chart = AudibleChart("values", IterableDataSource(values()))
        viewport = chart.viewport(offset=0)
        viewport.start()
        pending = asyncio.create_task(asyncio.to_thread(viewport.read, 16))
        try:
            await asyncio.sleep(0.05)
            self.assertFalse(pending.done())
            await asyncio.to_thread(chart.stop)
            self.assertEqual((await asyncio.wait_for(pending, 2)).shape, (0, 2))
        finally:
            if chart.is_started:
                await asyncio.to_thread(chart.stop)
            viewport.stop()

    async def test_following_view_recalculates_its_local_bounds(self):
        release = threading.Event()

        async def values():
            await asyncio.to_thread(release.wait)
            yield {"value": 20.0}

        class NormalizedRenderer(DataRenderer[dict[str, float]]):
            def __init__(self):
                self.strategy = MinMaxStrategy("value")

            def render(self, context, num_samples, current, previous=None):
                value = context.get_bounds(self.strategy).map(current["value"])
                return MonoAudioChunk(numpy.full(num_samples, value))

        chart = AudibleChart(
            "values",
            IterableDataSource(
                [{"value": 0.0}, {"value": 10.0}, {"value": 1000.0}],
                values(),
            ),
            values=Track(
                name="values", description="Values", renderer=NormalizedRenderer()
            ),
        )
        viewport = chart.viewport(offset=0, size=2, follow=True)
        try:
            viewport.start()
            initial = await asyncio.to_thread(viewport.read, 44100 * 2)
            numpy.testing.assert_array_equal(initial[::44100, 0], [0.0, 1.0])
            release.set()
            updated = await asyncio.wait_for(asyncio.to_thread(viewport.read, 16), 2)
            numpy.testing.assert_array_equal(updated, numpy.full((16, 2), 1.0))
        finally:
            release.set()
            viewport.stop()
            chart.stop()

    async def test_one_off_read_leaves_explicitly_started_chart_running(self):
        async def values():
            await asyncio.Event().wait()
            yield 1

        source = IterableDataSource([2], values())
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values", description="Values", renderer=_ValueRenderer()
            ),
        )
        chart.start()
        try:
            audio = await asyncio.to_thread(chart.read_samples, 16)
            numpy.testing.assert_array_equal(audio, numpy.full((16, 2), 2.0))
            self.assertTrue(chart.is_started)
            self.assertTrue(source.is_running)
        finally:
            await asyncio.to_thread(chart.stop)
        self.assertFalse(source.is_running)

    async def test_viewport_play_closes_only_its_own_chart(self):
        async def values():
            await asyncio.Event().wait()
            yield 1

        chart = AudibleChart("values", IterableDataSource([1], values()))
        with patch.object(AudioStream, "play"):
            await asyncio.to_thread(chart.viewport(offset=0).play)
            self.assertFalse(chart.is_started)
            chart.start()
            try:
                await asyncio.to_thread(chart.viewport(offset=0).play)
                self.assertTrue(chart.is_started)
            finally:
                await asyncio.to_thread(chart.stop)

    async def test_chart_reads_samples_and_stops_at_end_of_source(self):
        source = IterableDataSource([1, 2, 3])
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values", description="Render values", renderer=_ValueRenderer()
            ),
        )

        with patch("audible_streams.streams.pyaudio.PyAudio") as audio_device:
            audio = await asyncio.to_thread(
                chart.read_samples, 44100 * 3, offset=1, size=1
            )

        self.assertEqual(audio.shape, (44100, 2))
        self.assertEqual(audio.dtype, numpy.float64)
        numpy.testing.assert_array_equal(audio, numpy.full((44100, 2), 2.0))
        self.assertFalse(source.is_running)
        audio_device.assert_not_called()

    async def test_chart_reads_exact_frame_count_across_rows(self):
        source = IterableDataSource([1, 2])
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values", description="Render values", renderer=_ValueRenderer()
            ),
        )

        audio = await asyncio.to_thread(chart.read_samples, 44116)

        self.assertEqual(audio.shape, (44116, 2))
        numpy.testing.assert_array_equal(audio[:44100], numpy.full((44100, 2), 1.0))
        numpy.testing.assert_array_equal(audio[44100:], numpy.full((16, 2), 2.0))
        self.assertFalse(source.is_running)

    async def test_chart_read_samples_stops_source_after_render_error(self):
        async def values():
            await asyncio.Event().wait()
            yield 1

        class FailingRenderer(DataRenderer[int]):
            def render(self, context, num_samples, current, previous=None):
                raise ValueError("render failed")

        source = IterableDataSource([1], values())
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values", description="Fail rendering", renderer=FailingRenderer()
            ),
        )
        with self.assertRaisesRegex(ValueError, "render failed"):
            await asyncio.to_thread(chart.read_samples, 16)
        self.assertFalse(source.is_running)

    async def test_chart_read_samples_rejects_invalid_frame_counts(self):
        chart = AudibleChart("values", IterableDataSource([]))
        with self.assertRaises(TypeError):
            chart.read_samples(1.5)
        with self.assertRaises(ValueError):
            chart.read_samples(-1)
        self.assertFalse(chart.source.is_running)

    async def test_viewport_renders_requested_data_slice(self):
        source = IterableDataSource([1, 2, 3])
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values",
                description="Render values",
                renderer=_ValueRenderer(),
            ),
        )
        viewport = chart.viewport(offset=1, size=1)

        try:
            viewport.start()
            audio = await asyncio.to_thread(viewport.read, 16)
        finally:
            viewport.stop()
            chart.stop()

        numpy.testing.assert_array_equal(audio, numpy.full((16, 2), 2.0))

    async def test_negative_viewport_offset_counts_from_end(self):
        source = IterableDataSource([1], [2, 3])
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values",
                description="Render values",
                renderer=_ValueRenderer(),
            ),
        )
        viewport = chart.viewport(offset=-2, size=1)

        try:
            viewport.start()
            audio = await asyncio.to_thread(viewport.read, 16)
        finally:
            viewport.stop()
            chart.stop()

        numpy.testing.assert_array_equal(audio, numpy.full((16, 2), 2.0))

    async def test_following_viewport_emits_rows_after_initial_slice(self):
        source = IterableDataSource([1, 2], iter([3]))
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values",
                description="Render values",
                renderer=_ValueRenderer(),
            ),
        )
        viewport = chart.viewport(offset=-2, size=2)

        try:
            viewport.start()
            audio = await asyncio.to_thread(viewport.read, 44100 * 3)
        finally:
            viewport.stop()
            chart.stop()

        numpy.testing.assert_array_equal(audio[::44100, 0], [1.0, 2.0, 3.0])

    async def test_reset_replays_viewport_rows(self):
        source = IterableDataSource([1, 2])
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values",
                description="Render values",
                renderer=_ValueRenderer(),
            ),
        )
        viewport = chart.viewport(offset=0, size=1)

        try:
            viewport.start()
            first_audio = await asyncio.to_thread(viewport.read, 16)
            viewport.reset()
            replayed_audio = await asyncio.to_thread(viewport.read, 16)
        finally:
            viewport.stop()
            chart.stop()

        numpy.testing.assert_array_equal(first_audio, numpy.full((16, 2), 1.0))
        numpy.testing.assert_array_equal(replayed_audio, first_audio)

    async def test_viewport_context_supplies_bounds_to_renderer(self):
        source = IterableDataSource([{"value": 2.0}, {"value": 4.0}])
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values",
                description="Render values",
                renderer=WaveformRenderer(
                    waveform_type=WaveformType.SINE,
                    frequency=FloatBounds(220.0, 880.0),
                    mapper=scaler("value"),
                ),
            ),
        )
        viewport = chart.viewport(offset=0, size=1)

        try:
            viewport.start()
            audio = await asyncio.to_thread(viewport.read, 16)
        finally:
            viewport.stop()
            chart.stop()

        self.assertEqual(audio.shape, (16, 2))

    async def test_continuous_track_renders_between_rows(self):
        release = threading.Event()

        async def values():
            await asyncio.to_thread(release.wait)
            if False:
                yield 0

        source = IterableDataSource([2], values())
        chart = AudibleChart(
            "values",
            source,
            values=Track(
                name="values",
                description="Keep the last value audible",
                renderer=_ValueRenderer(),
                is_continuous=True,
            ),
        )
        viewport = chart.viewport(offset=0, size=1)

        try:
            viewport.start()
            await asyncio.to_thread(viewport.read, 44100)
            idle_audio = await asyncio.to_thread(viewport.read, 16)
        finally:
            release.set()
            viewport.stop()
            chart.stop()

        numpy.testing.assert_array_equal(idle_audio, numpy.full((16, 2), 2.0))

    async def test_continuous_track_does_not_wait_between_idle_chunks(self):
        async def values():
            await asyncio.Event().wait()
            yield 1.0

        chart = AudibleChart(
            "continuous",
            IterableDataSource([1.0], values()),
            tone=Track(
                name="tone",
                description="Keep a sine wave playing",
                renderer=WaveformRenderer(WaveformType.SINE, 440.0),
                is_continuous=True,
            ),
        )
        viewport = chart.viewport(offset=0)
        try:
            viewport.start()
            first = await asyncio.wait_for(asyncio.to_thread(viewport.read, 44100), 2)
            idle = await asyncio.wait_for(asyncio.to_thread(viewport.read, 88200), 1)
        finally:
            await asyncio.to_thread(viewport.stop)
            await asyncio.to_thread(chart.stop)

        expected = (
            WaveformGenerator().chunk(WaveformType.SINE, 132300, 440.0).read(132300)
        )
        numpy.testing.assert_allclose(
            numpy.concatenate((first, idle)), expected, rtol=0, atol=1e-6
        )

    async def test_waits_for_data_when_idle_audio_is_unavailable(self):
        for continuous, has_previous in ((True, False), (False, True)):
            with self.subTest(continuous=continuous, has_previous=has_previous):
                chart = AudibleChart(
                    "values",
                    IterableDataSource([]),
                    values=Track(
                        name="values",
                        description="Render values",
                        renderer=_ValueRenderer(),
                        is_continuous=continuous,
                    ),
                )
                viewport = chart.viewport(offset=0)
                if has_previous:
                    await viewport.on_new_row(1)
                    await asyncio.to_thread(viewport.read, 44100)

                pending = asyncio.create_task(asyncio.to_thread(viewport.read, 16))
                try:
                    await asyncio.sleep(0.05)
                    self.assertFalse(pending.done())
                    await viewport.on_new_row(2)
                    result = await asyncio.wait_for(asyncio.shield(pending), 1)
                    numpy.testing.assert_array_equal(result, numpy.full((16, 2), 2.0))
                finally:
                    await viewport.on_stop()
                    await pending

    async def test_chart_stops_live_data_mapped_source(self):
        release = threading.Event()

        async def values():
            await asyncio.to_thread(release.wait)
            if False:
                yield {"value": 0}

        source = IterableDataSource([{"value": 2}], values())
        mapped = source.map_data(lambda rows: [row["value"] for row in rows])
        chart = AudibleChart(
            "values",
            mapped,
            values=Track(
                name="values",
                description="Render mapped values",
                renderer=_ValueRenderer(),
            ),
        )
        viewport = chart.viewport(offset=0, size=1)

        try:
            viewport.start()
            audio = await asyncio.to_thread(viewport.read, 16)
            await asyncio.wait_for(asyncio.to_thread(viewport.stop), timeout=1)
            self.assertTrue(source.is_running)
            self.assertTrue(mapped.is_running)
            await asyncio.wait_for(asyncio.to_thread(chart.stop), timeout=1)
        finally:
            release.set()

        numpy.testing.assert_array_equal(audio, numpy.full((16, 2), 2.0))
        self.assertFalse(source.is_running)
        self.assertFalse(mapped.is_running)
