"""Sonification of fictional airborne particle measurements."""

from typing import TypedDict

from audible_plot import (
    AudibleChart,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    NoiseRenderer,
    RangeRenderer,
    ThresholdRenderer,
    Track,
    TrendRenderer,
)


class Measurement(TypedDict):
    hour: str
    minimum: float
    maximum: float
    uncertainty: float


# Fictional concentrations in micrograms per cubic meter and an independent
# uncertainty normalized between 0 and 1.
DATA: list[Measurement] = [
    {"hour": "07:00", "minimum": 12.0, "maximum": 22.0, "uncertainty": 0.15},
    {"hour": "08:00", "minimum": 20.0, "maximum": 40.0, "uncertainty": 0.25},
    {"hour": "09:00", "minimum": 30.0, "maximum": 52.0, "uncertainty": 0.4},
    {"hour": "10:00", "minimum": 42.0, "maximum": 66.0, "uncertainty": 0.5},
    {"hour": "11:00", "minimum": 35.0, "maximum": 55.0, "uncertainty": 0.35},
    {"hour": "12:00", "minimum": 28.0, "maximum": 47.0, "uncertainty": 0.25},
    {"hour": "13:00", "minimum": 19.0, "maximum": 38.0, "uncertainty": 0.2},
    {"hour": "14:00", "minimum": 11.0, "maximum": 24.0, "uncertainty": 0.15},
]


def create_chart() -> AudibleChart[Measurement]:
    source = IterableDataSource(iterable=(), initial_data=DATA)
    scale = FixedBoundsStrategy(FloatBounds(0.0, 100.0))

    return AudibleChart(
        "Simulated air quality",
        source,
        range_=Track(
            name="Concentration range",
            description="Minimum on the left and maximum on the right.",
            renderer=RangeRenderer(
                lambda row: row["minimum"],
                lambda row: row["maximum"],
                scale,
                frequency=FloatBounds(220.0, 660.0),
                smooth=True,
            ).volume(0.7),
        ),
        trend=Track(
            name="Change in mean concentration",
            description="Rising or falling sweep between hours.",
            renderer=TrendRenderer(
                lambda row: (row["minimum"] + row["maximum"]) / 2,
                change_range=20.0,
                frequency=FloatBounds(660.0, 990.0),
            ).volume(0.5),
        ),
        threshold=Track(
            name="Illustrative threshold crossing",
            description="Alert on reaching or falling below 50 micrograms per cubic meter.",
            renderer=ThresholdRenderer(
                lambda row: row["maximum"],
                threshold=50.0,
                entry_frequency=1320.0,
                exit_frequency=990.0,
            ).volume(0.8),
        ),
        uncertainty=Track(
            name="Fictional uncertainty",
            description="Noise amplitude reflects independent uncertainty.",
            renderer=NoiseRenderer(
                lambda _, row: row["uncertainty"], seed=42
            ).volume(0.3),
        ),
    )


def main() -> None:
    print("Fictional air quality: one hour per second.")
    print("Range: minimum on the left, maximum on the right (0–100 µg/m³ scale).")
    print("Sweep: change in mean. Alert: crossing the illustrative threshold of 50 µg/m³.")
    print("Noise: independent fictional uncertainty, from 0 to 1.")
    print("Values and threshold are examples, not measurements or recommendations.")
    for row in DATA:
        print(
            f'{row["hour"]}: {row["minimum"]:g}–{row["maximum"]:g} µg/m³; '
            f'uncertainty {row["uncertainty"]:g}'
        )
    create_chart().viewport(offset=0).play()


if __name__ == "__main__":
    main()
