import contextlib
import io
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy
from audible_plot import ChartViewport


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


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
                    with contextlib.redirect_stdout(output):
                        example = runpy.run_path(
                            str(EXAMPLES / f"{name}.py"), run_name="__main__"
                        )
                play.assert_called_once()
                for row in example["DATOS"]:
                    self.assertIn(str(row[0]), output.getvalue())


if __name__ == "__main__":
    unittest.main()
