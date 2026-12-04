import asyncio
import threading
import unittest
from unittest.mock import patch

import numpy
from audible_streams import AudioStream, MonoAudioChunk, WaveformGenerator, WaveformType

from audible_plot import (
    AudibleChart,
    DataRenderer,
    FloatBounds,
    IterableDataSource,
    RenderContext,
    Track,
    WaveformRenderer,
    scaler,
)


class _ValueRenderer(DataRenderer[int]):
    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: int,
        previous: int | None = None,
    ) -> AudioStream:
        return MonoAudioChunk(numpy.full(num_samples, current, dtype=numpy.float64))


class AudibleChartTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_chart_reads_samples_and_stops_at_end_of_source(self):
        source = IterableDataSource([], initial_data=[1, 2, 3])
        chart = AudibleChart(
            "values",
            source,
            values=Track(name="values", description="Render values", renderer=_ValueRenderer()),
        )

        with patch("audible_streams.streams.pyaudio.PyAudio") as audio_device:
            audio = await asyncio.to_thread(chart.read_samples, 44100 * 3, offset=1, size=1)

        self.assertEqual(audio.shape, (44100, 2))
        self.assertEqual(audio.dtype, numpy.float64)
        numpy.testing.assert_array_equal(audio, numpy.full((44100, 2), 2.0))
        self.assertFalse(source.is_running)
        audio_device.assert_not_called()

    async def test_chart_reads_exact_frame_count_across_rows(self):
        source = IterableDataSource([], initial_data=[1, 2])
        chart = AudibleChart(
            "values",
            source,
            values=Track(name="values", description="Render values", renderer=_ValueRenderer()),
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

        source = IterableDataSource(values(), initial_data=[1])
        chart = AudibleChart(
            "values",
            source,
            values=Track(name="values", description="Fail rendering", renderer=FailingRenderer()),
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
        source = IterableDataSource([], initial_data=[1, 2, 3])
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

        numpy.testing.assert_array_equal(audio, numpy.full((16, 2), 2.0))

    async def test_negative_viewport_offset_counts_from_end(self):
        source = IterableDataSource([], initial_data=[1, 2, 3])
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

        numpy.testing.assert_array_equal(audio, numpy.full((16, 2), 2.0))

    async def test_following_viewport_emits_rows_after_initial_slice(self):
        source = IterableDataSource([3], initial_data=[1, 2])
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

        numpy.testing.assert_array_equal(audio[::44100, 0], [1.0, 2.0, 3.0])

    async def test_reset_replays_viewport_rows(self):
        source = IterableDataSource([], initial_data=[1, 2])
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

        numpy.testing.assert_array_equal(first_audio, numpy.full((16, 2), 1.0))
        numpy.testing.assert_array_equal(replayed_audio, first_audio)

    async def test_viewport_context_supplies_bounds_to_renderer(self):
        source = IterableDataSource([], initial_data=[{"value": 2.0}, {"value": 4.0}])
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

        self.assertEqual(audio.shape, (16, 2))

    async def test_continuous_track_renders_between_rows(self):
        release = threading.Event()

        async def values():
            await asyncio.to_thread(release.wait)
            if False:
                yield 0

        source = IterableDataSource(values(), initial_data=[2])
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

        numpy.testing.assert_array_equal(idle_audio, numpy.full((16, 2), 2.0))

    async def test_continuous_track_does_not_wait_between_idle_chunks(self):
        async def values():
            await asyncio.Event().wait()
            yield 1.0

        chart = AudibleChart(
            "continuous",
            IterableDataSource(values(), initial_data=[1.0]),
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

        expected = WaveformGenerator().chunk(WaveformType.SINE, 132300, 440.0).read(132300)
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

    async def test_viewport_stops_live_data_mapped_source(self):
        release = threading.Event()

        async def values():
            await asyncio.to_thread(release.wait)
            if False:
                yield {"value": 0}

        source = IterableDataSource(values(), initial_data=[{"value": 2}])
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
        finally:
            release.set()

        numpy.testing.assert_array_equal(audio, numpy.full((16, 2), 2.0))
        self.assertFalse(source.is_running)
        self.assertFalse(mapped.is_running)
