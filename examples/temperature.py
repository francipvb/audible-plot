"""Fictional daily temperatures: lows on the left and highs on the right."""

import argparse

from audible_plot import (
    AudibleChart,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    RangeRenderer,
    ThresholdRenderer,
    Track,
    TrendRenderer,
    WaveformRenderer,
    scaler,
)
from audible_streams import WaveformType


# Day, low temperature and high temperature in degrees Celsius.
DATA = [
    ("Monday", 8.0, 18.0),
    ("Tuesday", 9.0, 20.0),
    ("Wednesday", 11.0, 24.0),
    ("Thursday", 13.0, 28.0),
    ("Friday", 15.0, 31.0),
    ("Saturday", 12.0, 25.0),
    ("Sunday", 7.0, 17.0),
]
MODE_ALIASES = {"tendencia": "trend", "umbral": "threshold", "rango": "range"}


def create_chart(mode="original"):
    mode = MODE_ALIASES.get(mode, mode)
    rows = [{"low": low, "high": high} for _, low, high in DATA]
    source = IterableDataSource(iterable=(), initial_data=rows)
    scale = FixedBoundsStrategy(FloatBounds(-10.0, 40.0))

    if mode == "trend":
        renderer = TrendRenderer(lambda row: row["high"], change_range=10.0)
    elif mode == "threshold":
        renderer = ThresholdRenderer(lambda row: row["high"], threshold=28.0)
    elif mode == "range":
        renderer = RangeRenderer(
            lambda row: row["low"], lambda row: row["high"], scale
        )
    elif mode != "original":
        raise ValueError(f"Unknown mode: {mode}")
    else:
        renderer = None

    if renderer is not None:
        return AudibleChart(
            "Simulated daily temperatures",
            source,
            temperature=Track(
                name=mode,
                description="Simulated temperature",
                renderer=renderer.volume(0.5),
            ),
        )

    return AudibleChart(
        "Simulated daily temperatures",
        source,
        low=Track(
            name="Low temperature",
            description="Sine wave on the left.",
            renderer=WaveformRenderer(
                WaveformType.SINE,
                FloatBounds(220.0, 880.0),
                mapper=scaler("low", scale),
            ).pan(-0.8).volume(0.35),
        ),
        high=Track(
            name="High temperature",
            description="Triangle wave on the right.",
            renderer=WaveformRenderer(
                WaveformType.TRIANGLE,
                FloatBounds(220.0, 880.0),
                mapper=scaler("high", scale),
            ).pan(0.8).volume(0.35),
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", "--modo",
        type=lambda value: MODE_ALIASES.get(value, value),
        choices=("original", "trend", "threshold", "range"),
        default="original",
    )
    mode = parser.parse_args(argv).mode
    descriptions = {
        "original": "Low on the left and high on the right; higher temperature means higher pitch.",
        "trend": "Rising or falling sweep based on the change in high temperature; first day is silent.",
        "threshold": "Alerts when the high temperature enters or leaves the range of at least 28 °C.",
        "range": "Low on the left and high on the right, with a shared scale from -10 to 40 °C.",
    }
    print(f"Fictional temperatures; one day per second. {descriptions[mode]}")
    for day, low, high in DATA:
        print(f"{day}: {low:g} to {high:g} °C")
    create_chart(mode).viewport(offset=0).play()


if __name__ == "__main__":
    main()
