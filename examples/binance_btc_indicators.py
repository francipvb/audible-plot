"""Sonify recent Binance BTC/USDT candles and technical indicators."""

from typing import Literal, TypedDict

import ccxt
import numpy
import pandas
import talib
from audible_plot import (
    AudibleChart,
    CategoryRenderer,
    IterableDataSource,
    QuantizedNoteRenderer,
    ThresholdRenderer,
    Track,
)

SYMBOL = "BTC/USDT"
TIMEFRAME = "30m"
HISTORY = 120
PLAY_ROWS = 24

type BandPosition = Literal["below", "lower", "upper", "above"]


class IndicatorRow(TypedDict):
    timestamp: pandas.Timestamp
    close: float
    lower: float
    middle: float
    upper: float
    rsi: float
    macd_histogram: float
    position: BandPosition


def band_position(close: float, lower: float, middle: float, upper: float) -> BandPosition:
    if close < lower:
        return "below"
    if close < middle:
        return "lower"
    if close <= upper:
        return "upper"
    return "above"


def fetch_indicators() -> list[IndicatorRow]:
    exchange = ccxt.binance({"enableRateLimit": True})
    candles = exchange.fetch_ohlcv(SYMBOL, timeframe=TIMEFRAME, limit=HISTORY)
    frame = pandas.DataFrame(
        candles, columns=["timestamp", "open", "high", "low", "close", "volume"]
    )
    if frame.empty:
        raise ValueError("Binance returned no OHLCV candles.")

    if not numpy.isfinite(
        frame[["open", "high", "low", "close", "volume"]].to_numpy(dtype=float)
    ).all():
        raise ValueError("Binance returned non-finite OHLCV values.")

    close = frame["close"].to_numpy(dtype=float)
    frame["upper"], frame["middle"], frame["lower"] = talib.BBANDS(
        close, timeperiod=20, nbdevup=2, nbdevdn=2
    )
    frame["rsi"] = talib.RSI(close, timeperiod=14)
    _, _, frame["macd_histogram"] = talib.MACD(
        close, fastperiod=12, slowperiod=26, signalperiod=9
    )
    recent = frame.tail(PLAY_ROWS)
    if not numpy.isfinite(
        recent[["lower", "middle", "upper", "rsi", "macd_histogram"]].to_numpy()
    ).all():
        raise ValueError("Not enough valid data to calculate the requested indicators.")

    rows: list[IndicatorRow] = []
    for row in recent.itertuples(index=False):
        rows.append(
            {
                "timestamp": pandas.to_datetime(row.timestamp, unit="ms", utc=True),
                "close": row.close,
                "lower": row.lower,
                "middle": row.middle,
                "upper": row.upper,
                "rsi": row.rsi,
                "macd_histogram": row.macd_histogram,
                "position": band_position(row.close, row.lower, row.middle, row.upper),
            }
        )
    return rows


def create_chart(rows: list[IndicatorRow]) -> AudibleChart[IndicatorRow]:
    return AudibleChart(
        "Binance BTC/USDT indicators",
        IterableDataSource(iterable=(), initial_data=rows),
        bands=Track(
            name="Bollinger band position",
            description="Four tones for the close relative to the bands and middle.",
            renderer=CategoryRenderer(
                lambda row: row["position"],
                {"below": 330.0, "lower": 440.0, "upper": 550.0, "above": 660.0},
            ).volume(0.5).pan(-0.5),
        ),
        rsi=Track(
            name="RSI",
            description="RSI from 0 to 100 mapped to ascending notes.",
            renderer=QuantizedNoteRenderer(
                lambda _, row: row["rsi"] / 100,
                notes=(261.63, 293.66, 329.63, 349.23, 392.0, 440.0, 493.88, 523.25),
            ).volume(0.4).pan(0.5),
        ),
        macd=Track(
            name="MACD histogram crossing",
            description="Alert when the MACD histogram crosses zero.",
            renderer=ThresholdRenderer(
                lambda row: row["macd_histogram"],
                threshold=0.0,
                entry_frequency=1046.5,
                exit_frequency=783.99,
            ).volume(0.7),
        ),
    )


def main() -> None:
    rows = fetch_indicators()
    print(f"Binance {SYMBOL}: last {len(rows)} {TIMEFRAME} candles, UTC.")
    print("The latest candle may still be forming.")
    print("Bollinger bands: 20-period SMA +/- 2 standard deviations of the close.")
    print("Left: close below lower 330 Hz, lower to middle 440 Hz,")
    print("middle to upper 550 Hz, above upper 660 Hz.")
    print("Middle and upper boundaries belong to upper; lower belongs to lower")
    print("unless it equals the middle, in which case it belongs to upper.")
    print("Right: RSI(14), 0-100 mapped to eight ascending notes.")
    print("Center: MACD(12,26,9) histogram crosses zero: 1046.5 Hz up, 783.99 Hz down.")
    print("One second per candle; the first candle has no MACD crossing alert.")
    print("Historical data and indicators are illustrative, not trading advice.")
    for row in rows:
        print(
            f"{row['timestamp']:%Y-%m-%d %H:%M UTC}: close {row['close']:.2f} USDT; "
            f"bands {row['lower']:.2f}/{row['middle']:.2f}/{row['upper']:.2f}; "
            f"position {row['position']}; RSI {row['rsi']:.2f}; "
            f"MACD histogram {row['macd_histogram']:.2f}"
        )
    create_chart(rows).viewport(offset=0).play()


if __name__ == "__main__":
    main()
