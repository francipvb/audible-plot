"""Fictional rainfall intervals represented in stereo."""

from audible_plot import (
    AudibleChart,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    RangeRenderer,
    Track,
)


DATA = [
    {"day": "Monday", "minimum": 0.0, "maximum": 5.0},
    {"day": "Tuesday", "minimum": 5.0, "maximum": 20.0},
    {"day": "Wednesday", "minimum": 15.0, "maximum": 40.0},
    {"day": "Thursday", "minimum": 10.0, "maximum": 30.0},
    {"day": "Friday", "minimum": 0.0, "maximum": 10.0},
]


def create_chart():
    scale = FixedBoundsStrategy(FloatBounds(0.0, 40.0))
    return AudibleChart(
        "Simulated rainfall",
        IterableDataSource(iterable=(), initial_data=DATA),
        rainfall=Track(
            name="Rainfall interval",
            description="Minimum in the left channel, maximum in the right.",
            renderer=RangeRenderer(
                lambda row: row["minimum"], lambda row: row["maximum"], scale
            ).volume(0.5),
        ),
    )


def main():
    print("Fictional forecast: one day per second; scale from 0 to 40 mm.")
    print("Minimum on the left and maximum on the right; more rain means higher pitch.")
    for row in DATA:
        print(f'{row["day"]}: {row["minimum"]:g} to {row["maximum"]:g} mm')
    create_chart().viewport(offset=0).play()


if __name__ == "__main__":
    main()
