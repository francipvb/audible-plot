# pyright: strict
import asyncio
from collections.abc import AsyncIterator, Sequence
from typing import Any, NamedTuple, Self, cast, no_type_check

import audible_plot as ap
import ccxt.pro as ccxt  # type: ignore
import numpy
import pandas as pd
import talib as ta
from audible_streams import WaveformType

type RawRow = tuple[int, float, float, float, float, float]
binance = ccxt.binance()


def get_data(
    symbol: str,
    timeframe: str,
    infinite: bool = True,
    num_items: int = 500,
) -> ap.DataSource[ap.DataRow]:
    def to_data_row(row: RawRow) -> ap.DataRow:
        return {
            "Timestamp": row[0],
            "Open": row[1],
            "High": row[2],
            "Low": row[3],
            "Close": row[4],
            "Volume": row[5],
        }

    @no_type_check
    async def _initial_data():
        return [
            to_data_row(cast(RawRow, data))
            for data in await binance.fetch_ohlcv(symbol, timeframe, limit=num_items)
        ]

    @no_type_check
    async def infinite_iterator() -> AsyncIterator[ap.DataRow]:
        while True:
            if not infinite:
                break
            try:
                ohlcv = cast(
                    list[RawRow],
                    await binance.watch_ohlcv(symbol, timeframe),
                )
                for data in ohlcv:
                    row = to_data_row(data)
                    yield row
            except asyncio.CancelledError:
                break
            except ccxt.RequestTimeout:
                continue

        await binance.close(clean_instance_data=True)

    source = ap.IterableDataSource(
        iterable=infinite_iterator(),
        initial_data=_initial_data,
    )
    return source


def map_data(data: Sequence[ap.DataRow]):
    df = pd.DataFrame(data)
    df.drop_duplicates("Timestamp", keep="last", inplace=True)
    df["Close"] = df["Close"].astype(float)
    df["Open"] = df["Open"].astype(float)
    df["High"] = df["High"].astype(float)
    df["Low"] = df["Low"].astype(float)
    df["Volume"] = df["Volume"].astype(float)
    df["Timestamp"] = pd.DatetimeIndex(
        pd.to_datetime(df["Timestamp"], unit="ms"), name="Timestamp"
    )
    add_indicators(df)
    df = df.dropna()
    return df.to_dict("records")


def add_indicators(df: pd.DataFrame):
    df["SMA20"] = ta.SMA(df["Close"], 20)  # type: ignore
    df["SMA50"] = ta.SMA(df["Close"], 50)  # type: ignore
    df["SMA80"] = ta.SMA(df["Close"], 80)  # type: ignore

    df["BB_Up"], df["BB_Mid"], df["BB_Low"] = ta.BBANDS(numpy.array(df["Close"]), 20)


source = get_data("BTC/USDT", "1h").map_data(map_data)


class Candlestick(NamedTuple):
    open_: float
    high: float
    low: float
    close: float
    volume: float

    @classmethod
    def from_dict(cls, candle: dict[str, Any]) -> Self:
        return cls(
            candle.get("Open", 0.0),
            candle.get("High", 0.0),
            candle.get("Low", 0.0),
            candle.get("Close", 0.0),
            candle.get("Volume", 0.0),
        )


price_strategy = ap.MinMaxStrategy[ap.DataRow](
    "Close",
    "Open",
    "High",
    "Low",
    "SMA20",
    "SMA50",
    "SMA80",
    "BB_Up",
    "BB_Mid",
    "BB_Low",
)
volume_strategy = ap.MinMaxStrategy[ap.DataRow]("Volume")
price_frequency = ap.FloatBounds(min=220, max=880)


chart = ap.AudibleChart(
    "Test chart",
    source,
    close_=ap.Track(
        renderer=ap.WaveformRenderer(
            waveform_type=WaveformType.SINE,
            frequency=price_frequency,
            slide_duration=1.0,
            mapper=ap.scaler("Close", price_strategy),
        )
        .pan(ap.scaler("Close", price_strategy), 0.8)
        .volume(0.8),
        name="Close renderer",
        description="Renders the close price",
    ),
    bb_up=ap.Track(
        name="bb_up",
        description="Renders the bollinger upper band.",
        renderer=ap.WaveformRenderer[ap.DataRow](WaveformType.TRIANGLE, 500)
        .pan(ap.scaler("BB_Up", price_strategy), 0.5)
        .volume(0.2),
        is_continuous=True,
    ),
    bb_low=ap.Track(
        name="bb_low",
        description="Renders the bollinger lower band.",
        renderer=ap.WaveformRenderer[ap.DataRow](WaveformType.TRIANGLE, 300)
        .pan(ap.scaler("BB_Low", price_strategy), 0.5)
        .volume(0.2),
        is_continuous=True,
    ),
    bb_mid=ap.Track(
        name="bb_mid",
        description="Renders the middle upper band.",
        renderer=ap.WaveformRenderer[Any](WaveformType.TRIANGLE, 400)
        .pan(ap.scaler("BB_Mid", price_strategy), 0.5)
        .volume(0.2),
        is_continuous=True,
    ),
    sma50=ap.Track(
        name="SMA10",
        description="Renders the SMA10",
        renderer=ap.WaveformRenderer(
            waveform_type=WaveformType.SAWTOOTH,
            frequency=price_frequency,
            mapper=ap.scaler("SMA50", price_strategy),
            slide_duration=0.8,
        ).volume(0.2),
        is_continuous=True,
    ),
    sma80=ap.Track(
        name="SMA20",
        description="Renders the SMA20",
        renderer=ap.WaveformRenderer(
            waveform_type=WaveformType.SQUARE,
            frequency=price_frequency,
            mapper=ap.scaler("SMA80", price_strategy),
            slide_duration=0.8,
        )
        .pan(0.9)
        .volume(0.2),
        is_continuous=True,
    ),
    sma20=ap.Track(
        name="SMA20",
        is_continuous=True,
        description="Renders the SMA20",
        renderer=ap.WaveformRenderer(
            waveform_type=WaveformType.SQUARE,
            frequency=price_frequency,
            mapper=ap.scaler("SMA20", price_strategy),
            slide_duration=0.5,
        )
        .volume(0.2)
        .pan(-0.9),
    ),
)


if __name__ == "__main__":
    chart.viewport(offset=0).play()
