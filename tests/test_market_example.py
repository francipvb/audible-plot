import contextlib
import io
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy
import talib
from audible_plot import ChartViewport

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "binance_btc_indicators.py"
INTERVAL_MS = 30 * 60 * 1000


def candles():
    return [
        [i * INTERVAL_MS, 100 + i, 102 + i, 98 + i, 100 + i + 5 * numpy.sin(i / 4), 10]
        for i in range(120)
    ]


class MarketExampleTestCase(unittest.TestCase):
    def setUp(self):
        self.example = runpy.run_path(str(EXAMPLE))
        self.exchange = Mock()
        self.exchange.fetch_ohlcv.return_value = candles()

    def fetch(self):
        with patch("ccxt.binance", return_value=self.exchange):
            return self.example["fetch_indicators"]()

    def test_candles_and_indicators(self):
        rows = self.fetch()
        self.exchange.fetch_ohlcv.assert_called_once_with(
            "BTC/USDT", timeframe="30m", limit=120
        )
        self.assertEqual(len(rows), 24)
        self.assertEqual(rows[0]["timestamp"].value // 1_000_000, 96 * INTERVAL_MS)
        self.assertEqual(rows[-1]["timestamp"].value // 1_000_000, 119 * INTERVAL_MS)

        closes = numpy.array([row[4] for row in candles()])
        upper, middle, lower = talib.BBANDS(closes, timeperiod=20, nbdevup=2, nbdevdn=2)
        rsi = talib.RSI(closes, timeperiod=14)
        _, _, histogram = talib.MACD(closes, fastperiod=12, slowperiod=26, signalperiod=9)
        for index, row in enumerate(rows, start=96):
            self.assertAlmostEqual(row["close"], closes[index])
            self.assertAlmostEqual(row["lower"], lower[index])
            self.assertAlmostEqual(row["middle"], middle[index])
            self.assertAlmostEqual(row["upper"], upper[index])
            self.assertAlmostEqual(row["rsi"], rsi[index])
            self.assertAlmostEqual(row["macd_histogram"], histogram[index])

    def test_band_boundaries_and_track_sounds(self):
        classify = self.example["band_position"]
        for close, expected in (
            (9, "below"), (10, "lower"), (15, "upper"), (20, "upper"), (21, "above")
        ):
            with self.subTest(close=close):
                self.assertEqual(classify(close, 10, 15, 20), expected)
        self.assertEqual(classify(10, 10, 10, 10), "upper")

        row = self.fetch()[0]
        chart = self.example["create_chart"]([row])
        context = Mock()
        for position, frequency in (
            ("below", 330), ("lower", 440), ("upper", 550), ("above", 660)
        ):
            with self.subTest(position=position):
                sample = dict(row, position=position)
                signal = chart.renderers["bands"].renderer.render(
                    context, 44100, sample
                ).read(44100)[:, 0]
                self.assertEqual(numpy.argmax(numpy.abs(numpy.fft.rfft(signal))), frequency)

        previous = dict(row, macd_histogram=-1.0)
        current = dict(row, macd_histogram=0.0)
        renderer = chart.renderers["macd"].renderer
        self.assertFalse(numpy.any(renderer.render(context, 44100, previous).read(44100)))
        self.assertFalse(
            numpy.any(renderer.render(context, 44100, previous, previous).read(44100))
        )
        up = renderer.render(context, 44100, current, previous).read(44100)[:6615, 0]
        down = renderer.render(context, 44100, previous, current).read(44100)[:6615, 0]
        for signal, expected in ((up, 1046.5), (down, 783.99)):
            peak = numpy.argmax(numpy.abs(numpy.fft.rfft(signal))) * 44100 / len(signal)
            self.assertAlmostEqual(peak, expected, delta=8)

        for value, expected in ((0.0, 261.63), (100.0, 523.25)):
            signal = chart.renderers["rsi"].renderer.render(
                context, 44100, dict(row, rsi=value)
            ).read(44100)[:, 1]
            peak = numpy.argmax(numpy.abs(numpy.fft.rfft(signal)))
            self.assertAlmostEqual(peak, expected, delta=2)

        viewport = chart.viewport(offset=0)
        try:
            viewport.start()
            audio = viewport.read(44100)
            self.assertEqual(audio.shape, (44100, 2))
            self.assertTrue(numpy.isfinite(audio).all())
            self.assertTrue(numpy.any(audio))
            self.assertEqual(viewport.read(1).shape, (0, 2))
        finally:
            viewport.stop()
            chart.stop()

    def test_rejects_empty_or_invalid_data_and_propagates_fetch_error(self):
        nonfinite = candles()
        nonfinite[-2][4] = float("nan")
        for bad in ([], candles()[:50], nonfinite):
            with self.subTest(length=len(bad)):
                self.exchange.fetch_ohlcv.return_value = bad
                with self.assertRaises(ValueError):
                    self.fetch()
        self.exchange.fetch_ohlcv.side_effect = RuntimeError("network failure")
        with self.assertRaisesRegex(RuntimeError, "network failure"):
            self.fetch()

    def test_main_prints_indicator_rows_and_plays(self):
        output = io.StringIO()
        with (
            patch("ccxt.binance", return_value=self.exchange),
            patch.object(ChartViewport, "play") as play,
            contextlib.redirect_stdout(output),
        ):
            self.example["main"]()
        play.assert_called_once()
        self.assertIn("last 24 30m candles, UTC", output.getvalue())
        self.assertIn("latest candle may still be forming", output.getvalue())
        self.assertIn("RSI", output.getvalue())
        self.assertIn("MACD histogram", output.getvalue())
        self.assertEqual(output.getvalue().count(" USDT; bands "), 24)


if __name__ == "__main__":
    unittest.main()
