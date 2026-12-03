"""Fictional annual percentage of the population below the poverty line."""

import argparse

from audible_plot import (
    AudibleChart,
    CategoryRenderer,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    NoiseRenderer,
    Track,
    WaveformRenderer,
    scaler,
)
from audible_streams import WaveformType


# Year and percentage of the population below the poverty line.
DATA = [
    (2015, 28.0),
    (2016, 27.0),
    (2017, 25.0),
    (2018, 24.0),
    (2019, 26.0),
    (2020, 32.0),
    (2021, 30.0),
    (2022, 27.0),
    (2023, 25.0),
    (2024, 23.0),
]

# Fictional normalized uncertainty, independent of the poverty percentage.
UNCERTAINTY = [0.2, 0.3, 0.25, 0.2, 0.35, 0.6, 0.45, 0.3, 0.25, 0.2]
MODE_ALIASES = {"categorias": "categories", "ruido": "noise"}


def create_chart(mode="original"):
    mode = MODE_ALIASES.get(mode, mode)
    rows = [
        {"poverty": value, "uncertainty": uncertainty}
        for (_, value), uncertainty in zip(DATA, UNCERTAINTY, strict=True)
    ]
    source = IterableDataSource(iterable=(), initial_data=rows)
    scale = FixedBoundsStrategy(FloatBounds(0.0, 100.0))

    if mode == "categories":
        def category(row):
            if row["poverty"] < 25:
                return "low"
            if row["poverty"] < 30:
                return "medium"
            return "high"

        renderer = CategoryRenderer(
            category,
            {"low": 330.0, "medium": 440.0, "high": 660.0},
        )
    elif mode == "noise":
        renderer = NoiseRenderer(lambda _, row: row["uncertainty"], seed=42)
    elif mode != "original":
        raise ValueError(f"Unknown mode: {mode}")
    else:
        renderer = None

    if renderer is not None:
        return AudibleChart(
            "Simulated annual poverty",
            source,
            poverty=Track(
                name=mode,
                description="Simulated data",
                renderer=renderer.volume(0.4),
            ),
        )

    return AudibleChart(
        "Simulated annual poverty",
        source,
        poverty=Track(
            name="Population below the poverty line",
            description="The population percentage controls the frequency.",
            renderer=WaveformRenderer(
                WaveformType.TRIANGLE,
                FloatBounds(220.0, 880.0),
                mapper=scaler("poverty", scale),
            ).volume(0.4),
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", "--modo",
        type=lambda value: MODE_ALIASES.get(value, value),
        choices=("original", "categories", "noise"),
        default="original",
    )
    mode = parser.parse_args(argv).mode
    print("Fictional poverty: percentage of the population below the poverty line.")
    descriptions = {
        "original": "A higher percentage produces a higher pitch.",
        "categories": "Tones: low <25%, medium 25–<30%, high >=30%.",
        "noise": "Noise volume indicates independent fictional uncertainty, from 0 to 1.",
    }
    print(f"One year per second. {descriptions[mode]}")
    for (year, value), uncertainty in zip(DATA, UNCERTAINTY, strict=True):
        extra = f"; fictional uncertainty: {uncertainty:g}" if mode == "noise" else ""
        print(f"{year}: {value:g} %{extra}")
    create_chart(mode).viewport(offset=0).play()


if __name__ == "__main__":
    main()
