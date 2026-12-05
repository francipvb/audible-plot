import asyncio
import threading
import unittest

import numpy

from audible_plot import (
    AudibleChart,
    CategoryRenderer,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    NoiseRenderer,
    PulseRenderer,
    QuantizedNoteRenderer,
    RangeRenderer,
    ThresholdRenderer,
    Track,
    TrendRenderer,
)
from audible_streams import WaveformGenerator, WaveformType


class _Context:
    def get_bounds(self, strategy):
        return strategy.compute([])


CONTEXT = _Context()
SAMPLES = 44100


def audio(renderer, current, previous=None, samples=SAMPLES):
    return renderer.render(CONTEXT, samples, current, previous).read(samples)


def peak(signal):
    spectrum = numpy.abs(numpy.fft.rfft(signal))
    return numpy.argmax(spectrum) * SAMPLES / len(signal)


class RendererTestCase(unittest.TestCase):
    def test_trend_silence_and_direction(self):
        renderer = TrendRenderer(lambda row: row["value"], change_range=10.0)
        current = {"value": 5.0}
        self.assertFalse(numpy.any(audio(renderer, current)))
        self.assertFalse(numpy.any(audio(renderer, current, current)))
        rising = audio(renderer, current, {"value": -5.0})[:, 0]
        falling = audio(renderer, current, {"value": 15.0})[:, 0]
        length = SAMPLES // 4
        self.assertLess(peak(rising[:length]), peak(rising[-length:]))
        self.assertGreater(peak(falling[:length]), peak(falling[-length:]))

    def test_pulses_follow_normalized_value(self):
        renderer = PulseRenderer(lambda _, row: row["value"], min_pulses=1, max_pulses=4)
        for value, count in ((-1.0, 1), (0.5, 3), (2.0, 4)):
            signal = audio(renderer, {"value": value})[:, 0]
            for slot in numpy.array_split(signal, count):
                self.assertGreater(numpy.max(numpy.abs(slot[:len(slot) // 2])), 0.1)
                self.assertFalse(numpy.any(slot[len(slot) // 2:]))

    def test_threshold_crossings_include_boundary_and_have_distinct_tones(self):
        renderer = ThresholdRenderer(lambda x: x, 5.0)
        for current, previous in ((5.0, None), (6.0, 5.0), (4.0, 4.0)):
            self.assertFalse(numpy.any(audio(renderer, current, previous)))
        entry = audio(renderer, 5.0, 4.0)[:, 0]
        exit_ = audio(renderer, 4.0, 5.0)[:, 0]
        end = int(SAMPLES * 0.15)
        self.assertFalse(numpy.any(entry[end:]))
        self.assertFalse(numpy.any(exit_[end:]))
        self.assertAlmostEqual(peak(entry[:end]), 880.0, delta=8.0)
        self.assertAlmostEqual(peak(exit_[:end]), 440.0, delta=8.0)

    def test_range_has_independent_left_and_right_tones(self):
        renderer = RangeRenderer(
            lambda row: row["low"],
            lambda row: row["high"],
            FixedBoundsStrategy(FloatBounds(0.0, 10.0)),
        )
        result = audio(renderer, {"low": 0.0, "high": 10.0})
        self.assertAlmostEqual(peak(result[:, 0]), 220.0, delta=2.0)
        self.assertAlmostEqual(peak(result[:, 1]), 880.0, delta=2.0)
        with self.assertRaises(ValueError):
            audio(renderer, {"low": 5.0, "high": 4.0})

    def test_smooth_range_preserves_phase_between_rows_and_idle(self):
        bounds = FixedBoundsStrategy(FloatBounds(0.0, 10.0))
        renderer = RangeRenderer(
            lambda row: row["low"],
            lambda row: row["high"],
            bounds,
            smooth=True,
        )
        row = {"low": 5.0, "high": 5.0}
        signal = numpy.concatenate(
            (audio(renderer, row), audio(renderer, row, row), audio(renderer, row))
        )
        expected = WaveformGenerator().chunk(
            WaveformType.SINE, SAMPLES * 3, 550.0
        ).read(SAMPLES * 3) * 0.5
        numpy.testing.assert_allclose(signal, expected, rtol=0, atol=1e-6)

        updated = audio(renderer, {"low": 0.0, "high": 10.0}, row)
        self.assertAlmostEqual(peak(updated[-SAMPLES // 2:, 0]), 220.0, delta=2.0)
        self.assertAlmostEqual(peak(updated[-SAMPLES // 2:, 1]), 880.0, delta=2.0)
        with self.assertRaises(ValueError):
            audio(renderer, row, {"low": 5.0, "high": 4.0})

        default = RangeRenderer(lambda row: row["low"], lambda row: row["high"], bounds)
        faded = audio(default, row)
        self.assertFalse(numpy.any(faded[0]))
        self.assertFalse(numpy.any(faded[-1]))

    def test_category_mapping_and_unknown_category(self):
        renderer = CategoryRenderer(lambda row: row["state"], {"normal": 330.0, "alert": 660.0})
        for state, frequency in (("normal", 330.0), ("alert", 660.0)):
            self.assertAlmostEqual(peak(audio(renderer, {"state": state})[:, 0]), frequency, delta=2.0)
        with self.assertRaisesRegex(ValueError, "Unknown category"):
            audio(renderer, {"state": "unknown"})

    def test_quantized_notes_clamp_and_round_half_up(self):
        renderer = QuantizedNoteRenderer(lambda _, value: value, notes=(220.0, 440.0, 880.0))
        for value, frequency in ((-1.0, 220.0), (0.25, 440.0), (0.74, 440.0), (1.0, 880.0), (2.0, 880.0)):
            self.assertAlmostEqual(peak(audio(renderer, value)[:, 0]), frequency, delta=2.0)
        one_note = QuantizedNoteRenderer(lambda _, value: value, notes=(440.0,))
        self.assertAlmostEqual(peak(audio(one_note, 1.0)[:, 0]), 440.0, delta=2.0)

    def test_noise_intensity_seed_and_partial_reads(self):
        mapper = lambda _, row: row["uncertainty"]
        renderer = NoiseRenderer(mapper, seed=7)
        self.assertFalse(numpy.any(audio(renderer, {"uncertainty": 0.0})))
        quiet = audio(renderer, {"uncertainty": 0.2})
        loud = audio(renderer, {"uncertainty": 0.8})
        numpy.testing.assert_allclose(loud, quiet * 4)
        numpy.testing.assert_array_equal(loud, audio(NoiseRenderer(mapper, seed=7), {"uncertainty": 0.8}))
        self.assertFalse(numpy.array_equal(loud, audio(NoiseRenderer(mapper, seed=8), {"uncertainty": 0.8})))
        stream = renderer.render(CONTEXT, SAMPLES, {"uncertainty": 0.8})
        numpy.testing.assert_array_equal(numpy.concatenate([stream.read(17), stream.read(SAMPLES - 17)]), loud)

    def test_noise_is_reproducible_after_viewport_reset(self):
        renderer = NoiseRenderer(lambda _, value: value, seed=3)
        chart = AudibleChart(
            "noise", IterableDataSource([0.6]),
            noise=Track(name="noise", description="noise", renderer=renderer),
        )
        viewport = chart.viewport(offset=0)
        try:
            viewport.start()
            first = viewport.read(512)
            viewport.reset()
            numpy.testing.assert_array_equal(first, viewport.read(512))
        finally:
            viewport.stop()
            chart.stop()

    def test_invalid_configuration_and_nonfinite_values(self):
        constructors = (
            lambda: TrendRenderer(lambda x: x, change_range=0),
            lambda: PulseRenderer(lambda _, x: x, min_pulses=4, max_pulses=2),
            lambda: PulseRenderer(lambda _, x: x, duty_cycle=1),
            lambda: PulseRenderer(lambda _, x: x, frequency=float("inf")),
            lambda: TrendRenderer(lambda x: x, frequency=FloatBounds(0.0, 100.0)),
            lambda: ThresholdRenderer(lambda x: x, 1, entry_frequency=440, exit_frequency=440),
            lambda: CategoryRenderer(lambda x: x, {}),
            lambda: QuantizedNoteRenderer(lambda _, x: x, notes=()),
            lambda: QuantizedNoteRenderer(lambda _, x: x, notes=(440, 220)),
            lambda: NoiseRenderer(lambda _, x: x, seed=-1),
        )
        for constructor in constructors:
            with self.subTest(constructor=constructor), self.assertRaises(ValueError):
                constructor()
        for renderer in (
            TrendRenderer(lambda x: x),
            ThresholdRenderer(lambda x: x, 1),
            PulseRenderer(lambda _, x: x),
            QuantizedNoteRenderer(lambda _, x: x),
            NoiseRenderer(lambda _, x: x),
        ):
            with self.subTest(renderer=renderer), self.assertRaises(ValueError):
                audio(renderer, float("nan"))

    def test_lengths_bounds_and_composition(self):
        renderers = (
            (TrendRenderer(lambda x: x), 1.0, 0.0),
            (ThresholdRenderer(lambda x: x, 1), 1.0, 0.0),
            (PulseRenderer(lambda _, x: x), 1.0, None),
            (RangeRenderer(lambda x: x[0], lambda x: x[1], FixedBoundsStrategy(FloatBounds(0.0, 1.0))), (0.0, 1.0), None),
            (CategoryRenderer(lambda x: x, {"ok": 440.0}), "ok", None),
            (QuantizedNoteRenderer(lambda _, x: x), 0.5, None),
            (NoiseRenderer(lambda _, x: x, seed=1), 0.5, None),
        )
        for renderer, current, previous in renderers:
            for samples in (0, 1, 3, 1000):
                with self.subTest(renderer=renderer, samples=samples):
                    result = audio(renderer, current, previous, samples)
                    self.assertEqual(result.shape, (samples, 2))
                    self.assertTrue(numpy.isfinite(result).all())
                    self.assertTrue((numpy.abs(result) <= 1.0).all())
                    wrapped = renderer.pan(0.0).volume(0.5)
                    self.assertEqual(audio(wrapped, current, previous, samples).shape, (samples, 2))
                    stream = renderer.render(CONTEXT, samples, current, previous)
                    split = samples // 2
                    parts = numpy.concatenate((stream.read(split), stream.read(samples - split)))
                    numpy.testing.assert_array_equal(parts, result)

    def test_event_renderers_stay_silent_while_continuous_source_waits(self):
        for renderer in (
            TrendRenderer(lambda value: value),
            ThresholdRenderer(lambda value: value, 5.0),
        ):
            with self.subTest(renderer=renderer):
                release = threading.Event()

                async def wait_for_stop():
                    await asyncio.to_thread(release.wait)
                    if False:
                        yield 0.0

                chart = AudibleChart(
                    "event", IterableDataSource([4.0, 5.0], wait_for_stop()),
                    event=Track(name="event", description="event", renderer=renderer, is_continuous=True),
                )
                viewport = chart.viewport(offset=0)
                try:
                    viewport.start()
                    self.assertFalse(numpy.any(viewport.read(SAMPLES)))
                    event = viewport.read(SAMPLES)
                    self.assertTrue(numpy.any(event))
                    idle = viewport.read(SAMPLES // 5)
                    self.assertFalse(numpy.any(idle))
                    viewport.reset()
                    self.assertFalse(numpy.any(viewport.read(SAMPLES)))
                    numpy.testing.assert_array_equal(viewport.read(SAMPLES), event)
                finally:
                    release.set()
                    viewport.stop()
                    chart.stop()

    def test_composed_renderer_preserves_slides_across_partial_reads(self):
        renderer = (
            PulseRenderer(lambda _, value: value)
            .volume(lambda _, value: value, slide_time=0.5)
            .pan(0.0, slide_time=0.0)
        )
        expected = audio(renderer, 1.0, 0.2, 1000)
        stream = renderer.render(CONTEXT, 1000, 1.0, 0.2)
        actual = numpy.concatenate((stream.read(123), stream.read(234), stream.read(643)))
        numpy.testing.assert_array_equal(actual, expected)


if __name__ == "__main__":
    unittest.main()
