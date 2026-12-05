import asyncio
import contextlib
import io
import itertools
import runpy
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy
from audible_plot import ChartViewport

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class _Context:
    def get_bounds(self, strategy):
        return strategy.compute([])


def _render_track(chart, name, row, previous=None):
    return (
        chart.renderers[name]
        .renderer.render(_Context(), 44100, row, previous)
        .read(44100)
    )


def _peak_hz(signal):
    return numpy.argmax(numpy.abs(numpy.fft.rfft(signal))) * 44100 / len(signal)


class ExamplesTestCase(unittest.TestCase):
    def test_examples_render_every_simulated_row_without_audio_device(self):
        for name in ("temperature", "inflation", "poverty"):
            with self.subTest(example=name):
                example = runpy.run_path(str(EXAMPLES / f"{name}.py"))
                chart = example["create_chart"]()
                viewport = chart.viewport(offset=0)
                try:
                    viewport.start()
                    for row in example["DATA"]:
                        audio = viewport.read(44100)
                        self.assertEqual(audio.shape, (44100, 2))
                        self.assertTrue(numpy.isfinite(audio).all())
                        self.assertGreater(numpy.max(numpy.abs(audio)), 0.0)
                        self.assertLessEqual(numpy.max(numpy.abs(audio)), 1.0)
                        if name == "temperature":
                            expected = (
                                220.0 + (row[1] + 10.0) / 50.0 * 660.0,
                                220.0 + (row[2] + 10.0) / 50.0 * 660.0,
                            )
                        else:
                            scale = 10.0 if name == "inflation" else 100.0
                            expected = (220.0 + row[1] / scale * 660.0,)
                        for channel, frequency in enumerate(expected):
                            samples = audio[-22050:, channel]
                            spectrum = numpy.abs(numpy.fft.rfft(samples))
                            peak_hz = numpy.argmax(spectrum) * 2.0
                            self.assertAlmostEqual(peak_hz, frequency, delta=3.0)
                    self.assertEqual(viewport.read(1).shape, (0, 2))
                finally:
                    viewport.stop()
                    chart.stop()

    def test_scripts_print_their_data_and_start_playback(self):
        for name in ("temperature", "inflation", "poverty"):
            with self.subTest(example=name):
                output = io.StringIO()
                with patch.object(ChartViewport, "play") as play:
                    with (
                        patch.object(sys, "argv", [name]),
                        contextlib.redirect_stdout(output),
                    ):
                        example = runpy.run_path(
                            str(EXAMPLES / f"{name}.py"), run_name="__main__"
                        )
                play.assert_called_once()
                for row in example["DATA"]:
                    self.assertIn(str(row[0]), output.getvalue())

    def test_optional_modes_render_and_finish_without_audio_device(self):
        modes = {
            "temperature": ("trend", "threshold", "range"),
            "inflation": ("pulses", "notes"),
            "poverty": ("categories", "noise"),
        }
        for name, options in modes.items():
            example = runpy.run_path(str(EXAMPLES / f"{name}.py"))
            for mode in options:
                with self.subTest(example=name, mode=mode):
                    chart = example["create_chart"](mode)
                    viewport = chart.viewport(offset=0)
                    audible_rows = 0
                    try:
                        viewport.start()
                        for index, _ in enumerate(example["DATA"]):
                            result = viewport.read(44100)
                            self.assertEqual(result.shape, (44100, 2))
                            self.assertTrue(numpy.isfinite(result).all())
                            self.assertTrue((numpy.abs(result) <= 1.0).all())
                            audible = numpy.any(result)
                            if index == 0 and mode in ("trend", "threshold"):
                                self.assertFalse(audible)
                            if mode not in ("trend", "threshold"):
                                self.assertTrue(audible)
                            audible_rows += int(audible)
                        self.assertGreater(audible_rows, 0)
                        self.assertEqual(viewport.read(1).shape, (0, 2))
                    finally:
                        viewport.stop()
                        chart.stop()

                    output = io.StringIO()
                    with patch.object(ChartViewport, "play") as play:
                        with (
                            patch.object(sys, "argv", [name, "--mode", mode]),
                            contextlib.redirect_stdout(output),
                        ):
                            runpy.run_path(
                                str(EXAMPLES / f"{name}.py"), run_name="__main__"
                            )
                    play.assert_called_once()
                    self.assertTrue(output.getvalue())

    def test_legacy_mode_options_match_english_options(self):
        examples = {
            "temperature": {
                "tendencia": "trend",
                "umbral": "threshold",
                "rango": "range",
            },
            "inflation": {"pulsos": "pulses", "notas": "notes"},
            "poverty": {"categorias": "categories", "ruido": "noise"},
        }
        for name, aliases in examples.items():
            example = runpy.run_path(str(EXAMPLES / f"{name}.py"))
            for legacy, english in aliases.items():
                with self.subTest(example=name, mode=legacy):
                    outputs = []
                    for option, mode in (("--mode", english), ("--modo", legacy)):
                        output = io.StringIO()
                        with patch.object(ChartViewport, "play") as play:
                            with contextlib.redirect_stdout(output):
                                example["main"]([option, mode])
                        play.assert_called_once()
                        outputs.append(output.getvalue())
                    self.assertEqual(*outputs)

    def test_combined_scripts_render_all_rows_and_print_them(self):
        for name in ("air_quality", "transport"):
            with self.subTest(example=name):
                example = runpy.run_path(str(EXAMPLES / f"{name}.py"))
                chart = example["create_chart"]()
                viewport = chart.viewport(offset=0)
                try:
                    viewport.start()
                    for row in example["DATA"]:
                        audio = viewport.read(44100)
                        self.assertEqual(audio.shape, (44100, 2))
                        self.assertTrue(numpy.isfinite(audio).all())
                        self.assertTrue((numpy.abs(audio) <= 1.0).all())
                        self.assertTrue(numpy.any(audio))
                    self.assertEqual(viewport.read(1).shape, (0, 2))
                finally:
                    viewport.stop()
                    chart.stop()

                output = io.StringIO()
                with patch.object(ChartViewport, "play") as play:
                    with contextlib.redirect_stdout(output):
                        runpy.run_path(
                            str(EXAMPLES / f"{name}.py"), run_name="__main__"
                        )
                play.assert_called_once()
                for row in example["DATA"]:
                    self.assertIn(row["hour"], output.getvalue())

    def test_air_example_maps_range_trend_threshold_and_uncertainty(self):
        example = runpy.run_path(str(EXAMPLES / "air_quality.py"))
        rows = example["DATA"]
        chart = example["create_chart"]()
        interval = _render_track(chart, "range_", rows[0])
        self.assertAlmostEqual(_peak_hz(interval[:, 0]), 220 + 440 * 0.12, delta=2)
        self.assertAlmostEqual(_peak_hz(interval[:, 1]), 220 + 440 * 0.22, delta=2)

        self.assertFalse(numpy.any(_render_track(chart, "trend", rows[0])))
        self.assertTrue(numpy.any(_render_track(chart, "trend", rows[1], rows[0])))
        alerts = [
            _render_track(chart, "threshold", row, rows[index - 1] if index else None)
            for index, row in enumerate(rows)
        ]
        self.assertEqual(
            [i for i, alert in enumerate(alerts) if numpy.any(alert)], [2, 5]
        )
        self.assertAlmostEqual(_peak_hz(alerts[2][:6615, 0]), 1320, delta=8)
        self.assertAlmostEqual(_peak_hz(alerts[5][:6615, 0]), 990, delta=8)
        low = _render_track(chart, "uncertainty", rows[0])
        high = _render_track(chart, "uncertainty", rows[1])
        numpy.testing.assert_allclose(high, low * (0.25 / 0.15), atol=1e-15)

    def test_air_example_keeps_sound_between_rows(self):
        example = runpy.run_path(str(EXAMPLES / "air_quality.py"))
        audio = example["create_chart"]().read_samples(44100 * len(example["DATA"]))
        self.assertEqual(audio.shape, (44100 * len(example["DATA"]), 2))

        for boundary in range(44100, len(audio), 44100):
            with self.subTest(boundary=boundary):
                transition = audio[boundary - 88 : boundary + 88]
                reference = audio[boundary - 2205 : boundary - 1764]
                transition_rms = numpy.sqrt(numpy.mean(transition ** 2))
                reference_rms = numpy.sqrt(numpy.mean(reference ** 2))
                self.assertGreater(transition_rms, reference_rms * 0.5)

    def test_transport_example_maps_delays_notes_and_service_states(self):
        example = runpy.run_path(str(EXAMPLES / "transport.py"))
        rows = example["DATA"]
        chart = example["create_chart"]()
        for index, expected in ((0, 1), (4, 6)):
            signal = _render_track(chart, "delay", rows[index])[:, 0]
            blocks = numpy.max(numpy.abs(signal.reshape(100, 441)), axis=1) > 1e-8
            pulse_count = numpy.count_nonzero(blocks & ~numpy.r_[False, blocks[:-1]])
            self.assertEqual(pulse_count, expected)
        note = _render_track(chart, "occupancy", rows[0])
        self.assertAlmostEqual(_peak_hz(note[:, 1]), 329.63, delta=2)
        for index, frequency in ((0, 700), (2, 900), (4, 1100)):
            state = _render_track(chart, "status", rows[index])
            self.assertAlmostEqual(_peak_hz(state[:, 0]), frequency, delta=2)

    def test_individual_renderer_scripts_play_every_row_and_print_data(self):
        examples = {
            "tide_trend": ("hour", {0, 3}),
            "network_pulses": ("hour", set()),
            "moving_averages_threshold": ("period", {0, 1, 3, 4, 6}),
            "rainfall_range": ("day", set()),
            "weather_categories": ("day", set()),
            "electricity_notes": ("hour", set()),
            "sensor_noise": ("hour", {0}),
        }
        for name, (label, silent_rows) in examples.items():
            with self.subTest(example=name):
                example = runpy.run_path(str(EXAMPLES / f"{name}.py"))
                chart = example["create_chart"]()
                viewport = chart.viewport(offset=0)
                try:
                    viewport.start()
                    for index, _ in enumerate(example["DATA"]):
                        audio = viewport.read(44100)
                        self.assertEqual(audio.shape, (44100, 2))
                        self.assertTrue(numpy.isfinite(audio).all())
                        self.assertTrue((numpy.abs(audio) <= 1.0).all())
                        self.assertEqual(
                            bool(numpy.any(audio)), index not in silent_rows
                        )
                    self.assertEqual(viewport.read(1).shape, (0, 2))
                finally:
                    viewport.stop()
                    chart.stop()

                output = io.StringIO()
                with patch.object(ChartViewport, "play") as play:
                    with contextlib.redirect_stdout(output):
                        runpy.run_path(
                            str(EXAMPLES / f"{name}.py"), run_name="__main__"
                        )
                play.assert_called_once()
                for row in example["DATA"]:
                    self.assertIn(str(row[label]), output.getvalue())

    def test_individual_renderer_examples_map_their_data(self):
        marea = runpy.run_path(str(EXAMPLES / "tide_trend.py"))
        rows = marea["DATA"]
        chart = marea["create_chart"]()
        for index, ascending in ((1, True), (4, False)):
            signal = _render_track(chart, "level", rows[index], rows[index - 1])[:, 0]
            start = _peak_hz(signal[:11025])
            end = _peak_hz(signal[-11025:])
            self.assertEqual(end > start, ascending)

        red = runpy.run_path(str(EXAMPLES / "network_pulses.py"))
        for index, expected in ((0, 1), (3, 6)):
            signal = _render_track(
                red["create_chart"](), "traffic", red["DATA"][index]
            )[:, 0]
            blocks = numpy.max(numpy.abs(signal.reshape(100, 441)), axis=1) > 1e-8
            self.assertEqual(
                numpy.count_nonzero(blocks & ~numpy.r_[False, blocks[:-1]]), expected
            )

        medias = runpy.run_path(str(EXAMPLES / "moving_averages_threshold.py"))
        rows = medias["DATA"]
        chart = medias["create_chart"]()
        for row in rows:
            i = row["period"] - 1
            self.assertAlmostEqual(
                row["fast"], sum(medias["VALUES"][i - 1 : i + 1]) / 2
            )
            self.assertAlmostEqual(
                row["slow"], sum(medias["VALUES"][i - 2 : i + 1]) / 3
            )
        for index, frequency in ((2, 880), (5, 440), (7, 880)):
            alert = _render_track(chart, "crossing", rows[index], rows[index - 1])
            self.assertAlmostEqual(_peak_hz(alert[:6615, 0]), frequency, delta=8)
            self.assertFalse(numpy.any(alert[6615:]))

        lluvia = runpy.run_path(str(EXAMPLES / "rainfall_range.py"))
        interval = _render_track(
            lluvia["create_chart"](), "rainfall", lluvia["DATA"][2]
        )
        self.assertAlmostEqual(_peak_hz(interval[:, 0]), 220 + 660 * 15 / 40, delta=2)
        self.assertAlmostEqual(_peak_hz(interval[:, 1]), 880, delta=2)

        clima = runpy.run_path(str(EXAMPLES / "weather_categories.py"))
        for index, frequency in ((0, 440), (1, 660), (2, 880)):
            signal = _render_track(
                clima["create_chart"](), "condition", clima["DATA"][index]
            )
            self.assertAlmostEqual(_peak_hz(signal[:, 0]), frequency, delta=2)

        consumo = runpy.run_path(str(EXAMPLES / "electricity_notes.py"))
        for index, frequency in ((0, 261.63), (2, 392.0), (4, 523.25)):
            signal = _render_track(
                consumo["create_chart"](), "consumption", consumo["DATA"][index]
            )
            self.assertAlmostEqual(_peak_hz(signal[:, 0]), frequency, delta=2)

        sensor = runpy.run_path(str(EXAMPLES / "sensor_noise.py"))
        chart = sensor["create_chart"]()
        low = _render_track(chart, "uncertainty", sensor["DATA"][1])
        high = _render_track(chart, "uncertainty", sensor["DATA"][3])
        numpy.testing.assert_allclose(high, low * 4)

    def test_realtime_viewport_renders_initial_and_live_readings(self):
        example = runpy.run_path(str(EXAMPLES / "realtime_viewport.py"))
        permits = threading.Semaphore(0)
        delays = []
        randint = Mock(side_effect=itertools.cycle((5, 20)))

        async def controlled_sleep(delay):
            delays.append(delay)
            await asyncio.to_thread(permits.acquire)

        with patch.dict(
            example["create_chart"].__globals__,
            {
                "asyncio": SimpleNamespace(sleep=controlled_sleep),
                "random": SimpleNamespace(randint=randint),
            },
        ):
            chart = example["create_chart"]()
            viewport = chart.viewport(offset=0, follow=True)
            output = io.StringIO()
            with (
                ThreadPoolExecutor(max_workers=1) as executor,
                patch.object(
                    viewport, "on_new_data", wraps=viewport.on_new_data
                ) as snapshot,
                patch.object(
                    viewport, "on_new_row", wraps=viewport.on_new_row
                ) as updates,
                contextlib.redirect_stdout(output),
            ):
                viewport.start()
                try:
                    initial = executor.submit(viewport.read, 44100).result(timeout=3)
                    snapshot.assert_awaited_once_with(example["INITIAL_DATA"])
                    self.assertEqual(initial.shape, (44100, 2))
                    self.assertAlmostEqual(_peak_hz(initial[:, 0]), 352, delta=2)

                    idle = executor.submit(viewport.read, 8820).result(timeout=3)
                    self.assertEqual(idle.shape, (8820, 2))
                    self.assertAlmostEqual(_peak_hz(idle[:, 0]), 352, delta=5)

                    for index, frequency in ((1, 484), (2, 616)):
                        permits.release()
                        deadline = time.monotonic() + 3
                        while (
                            updates.await_count < index and time.monotonic() < deadline
                        ):
                            time.sleep(0.01)
                        self.assertGreaterEqual(updates.await_count, index)
                        audio = executor.submit(viewport.read, 44100).result(timeout=3)
                        self.assertEqual(audio.shape, (44100, 2))
                        self.assertTrue(numpy.isfinite(audio).all())
                        self.assertLessEqual(numpy.max(numpy.abs(audio)), 1.0)
                        self.assertAlmostEqual(
                            _peak_hz(audio[-22050:, 0]), frequency, delta=2
                        )
                    self.assertEqual(
                        [call.args[0]["index"] for call in updates.await_args_list[:2]],
                        [1, 2],
                    )
                    self.assertEqual(
                        [
                            call.args[0]["duration"]
                            for call in updates.await_args_list[:2]
                        ],
                        [2.5, 1.5],
                    )
                finally:
                    try:
                        viewport.stop()
                    finally:
                        try:
                            chart.stop()
                        finally:
                            permits.release()

            self.assertFalse(chart.source.is_running)
            self.assertGreaterEqual(len(delays), 2)
            self.assertEqual(delays[:2], [0.5, 2.0])
            randint.assert_called_with(5, 20)
            self.assertIn("Live reading 1: 40% (duration: 2.5s)", output.getvalue())
            self.assertIn("Live reading 2: 60% (duration: 1.5s)", output.getvalue())

    def test_realtime_script_explains_and_starts_playback(self):
        output = io.StringIO()
        with patch.object(ChartViewport, "play") as play:
            with contextlib.redirect_stdout(output):
                runpy.run_path(
                    str(EXAMPLES / "realtime_viewport.py"), run_name="__main__"
                )
        play.assert_called_once()
        self.assertIn("Initial reading 0: 20% (duration: 1.5s)", output.getvalue())
        self.assertIn(
            "Duration is metadata, not the update delay or audio row length. "
            "Updates arrive after random delays of 0.5 to 2 seconds.",
            output.getvalue(),
        )
        self.assertIn("Ctrl+C", output.getvalue())


if __name__ == "__main__":
    unittest.main()
