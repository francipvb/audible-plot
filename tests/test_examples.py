import contextlib
import io
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy
from audible_plot import ChartViewport


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class _Context:
    def get_bounds(self, strategy):
        return strategy.compute([])


def _render_track(chart, name, row, previous=None):
    return chart.renderers[name].renderer.render(
        _Context(), 44100, row, previous
    ).read(44100)


def _peak_hz(signal):
    return numpy.argmax(numpy.abs(numpy.fft.rfft(signal))) * 44100 / len(signal)


class ExamplesTestCase(unittest.TestCase):
    def test_examples_render_every_simulated_row_without_audio_device(self):
        for name in ("temperatura", "inflacion", "pobreza"):
            with self.subTest(example=name):
                example = runpy.run_path(str(EXAMPLES / f"{name}.py"))
                viewport = example["crear_grafico"]().viewport(offset=0)
                try:
                    viewport.start()
                    for row in example["DATOS"]:
                        audio = viewport.read(44100)
                        self.assertEqual(audio.shape, (44100, 2))
                        self.assertTrue(numpy.isfinite(audio).all())
                        self.assertGreater(numpy.max(numpy.abs(audio)), 0.0)
                        self.assertLessEqual(numpy.max(numpy.abs(audio)), 1.0)
                        if name == "temperatura":
                            expected = (
                                220.0 + (row[1] + 10.0) / 50.0 * 660.0,
                                220.0 + (row[2] + 10.0) / 50.0 * 660.0,
                            )
                        else:
                            scale = 10.0 if name == "inflacion" else 100.0
                            expected = (220.0 + row[1] / scale * 660.0,)
                        for channel, frequency in enumerate(expected):
                            samples = audio[-22050:, channel]
                            spectrum = numpy.abs(numpy.fft.rfft(samples))
                            peak_hz = numpy.argmax(spectrum) * 2.0
                            self.assertAlmostEqual(peak_hz, frequency, delta=3.0)
                    self.assertEqual(viewport.read(1).shape, (0, 2))
                finally:
                    viewport.stop()

    def test_scripts_print_their_data_and_start_playback(self):
        for name in ("temperatura", "inflacion", "pobreza"):
            with self.subTest(example=name):
                output = io.StringIO()
                with patch.object(ChartViewport, "play") as play:
                    with patch.object(sys, "argv", [name]), contextlib.redirect_stdout(output):
                        example = runpy.run_path(
                            str(EXAMPLES / f"{name}.py"), run_name="__main__"
                        )
                play.assert_called_once()
                for row in example["DATOS"]:
                    self.assertIn(str(row[0]), output.getvalue())

    def test_optional_modes_render_and_finish_without_audio_device(self):
        modes = {
            "temperatura": ("tendencia", "umbral", "rango"),
            "inflacion": ("pulsos", "notas"),
            "pobreza": ("categorias", "ruido"),
        }
        for name, options in modes.items():
            example = runpy.run_path(str(EXAMPLES / f"{name}.py"))
            for mode in options:
                with self.subTest(example=name, mode=mode):
                    viewport = example["crear_grafico"](mode).viewport(offset=0)
                    audible_rows = 0
                    try:
                        viewport.start()
                        for index, _ in enumerate(example["DATOS"]):
                            result = viewport.read(44100)
                            self.assertEqual(result.shape, (44100, 2))
                            self.assertTrue(numpy.isfinite(result).all())
                            self.assertTrue((numpy.abs(result) <= 1.0).all())
                            audible = numpy.any(result)
                            if index == 0 and mode in ("tendencia", "umbral"):
                                self.assertFalse(audible)
                            if mode not in ("tendencia", "umbral"):
                                self.assertTrue(audible)
                            audible_rows += int(audible)
                        self.assertGreater(audible_rows, 0)
                        self.assertEqual(viewport.read(1).shape, (0, 2))
                    finally:
                        viewport.stop()

                    output = io.StringIO()
                    with patch.object(ChartViewport, "play") as play:
                        with patch.object(sys, "argv", [name, "--modo", mode]), contextlib.redirect_stdout(output):
                            runpy.run_path(str(EXAMPLES / f"{name}.py"), run_name="__main__")
                    play.assert_called_once()
                    self.assertTrue(output.getvalue())

    def test_combined_scripts_render_all_rows_and_print_them(self):
        for name in ("calidad_aire", "transporte"):
            with self.subTest(example=name):
                example = runpy.run_path(str(EXAMPLES / f"{name}.py"))
                viewport = example["crear_grafico"]().viewport(offset=0)
                try:
                    viewport.start()
                    for row in example["DATOS"]:
                        audio = viewport.read(44100)
                        self.assertEqual(audio.shape, (44100, 2))
                        self.assertTrue(numpy.isfinite(audio).all())
                        self.assertTrue((numpy.abs(audio) <= 1.0).all())
                        self.assertTrue(numpy.any(audio))
                    self.assertEqual(viewport.read(1).shape, (0, 2))
                finally:
                    viewport.stop()

                output = io.StringIO()
                with patch.object(ChartViewport, "play") as play:
                    with contextlib.redirect_stdout(output):
                        runpy.run_path(str(EXAMPLES / f"{name}.py"), run_name="__main__")
                play.assert_called_once()
                for row in example["DATOS"]:
                    self.assertIn(row["hora"], output.getvalue())

    def test_air_example_maps_range_trend_threshold_and_uncertainty(self):
        example = runpy.run_path(str(EXAMPLES / "calidad_aire.py"))
        rows = example["DATOS"]
        chart = example["crear_grafico"]()
        interval = _render_track(chart, "rango", rows[0])
        self.assertAlmostEqual(_peak_hz(interval[:, 0]), 220 + 440 * 0.12, delta=2)
        self.assertAlmostEqual(_peak_hz(interval[:, 1]), 220 + 440 * 0.22, delta=2)

        self.assertFalse(numpy.any(_render_track(chart, "tendencia", rows[0])))
        self.assertTrue(numpy.any(_render_track(chart, "tendencia", rows[1], rows[0])))
        alerts = [
            _render_track(chart, "umbral", row, rows[index - 1] if index else None)
            for index, row in enumerate(rows)
        ]
        self.assertEqual([i for i, alert in enumerate(alerts) if numpy.any(alert)], [2, 5])
        self.assertAlmostEqual(_peak_hz(alerts[2][:6615, 0]), 1320, delta=8)
        self.assertAlmostEqual(_peak_hz(alerts[5][:6615, 0]), 990, delta=8)
        low = _render_track(chart, "incertidumbre", rows[0])
        high = _render_track(chart, "incertidumbre", rows[1])
        numpy.testing.assert_allclose(high, low * (0.25 / 0.15), atol=1e-15)

    def test_transport_example_maps_delays_notes_and_service_states(self):
        example = runpy.run_path(str(EXAMPLES / "transporte.py"))
        rows = example["DATOS"]
        chart = example["crear_grafico"]()
        for index, expected in ((0, 1), (4, 6)):
            signal = _render_track(chart, "retraso", rows[index])[:, 0]
            blocks = numpy.max(numpy.abs(signal.reshape(100, 441)), axis=1) > 1e-8
            pulse_count = numpy.count_nonzero(blocks & ~numpy.r_[False, blocks[:-1]])
            self.assertEqual(pulse_count, expected)
        note = _render_track(chart, "ocupacion", rows[0])
        self.assertAlmostEqual(_peak_hz(note[:, 1]), 329.63, delta=2)
        for index, frequency in ((0, 700), (2, 900), (4, 1100)):
            state = _render_track(chart, "estado", rows[index])
            self.assertAlmostEqual(_peak_hz(state[:, 0]), frequency, delta=2)


if __name__ == "__main__":
    unittest.main()
