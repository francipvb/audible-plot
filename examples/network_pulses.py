"""Fictional network traffic represented by pulses."""

from audible_plot import (
    AudibleChart,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    PulseRenderer,
    Track,
    scaler,
)


DATA = [
    {"hour": "00:00", "traffic": 0.0},
    {"hour": "01:00", "traffic": 20.0},
    {"hour": "02:00", "traffic": 60.0},
    {"hour": "03:00", "traffic": 100.0},
    {"hour": "04:00", "traffic": 40.0},
]


def create_chart():
    scale = FixedBoundsStrategy(FloatBounds(0.0, 100.0))
    return AudibleChart(
        "Simulated network traffic",
        IterableDataSource(iterable=(), initial_data=DATA),
        traffic=Track(
            name="Traffic",
            description="More traffic produces more pulses.",
            renderer=PulseRenderer(
                scaler("traffic", scale), min_pulses=1, max_pulses=6
            ).volume(0.5),
        ),
    )


def main():
    print("Fictional traffic: one hour per second; scale from 0 to 100 Mbps.")
    print("1 to 6 pulses per row; even the minimum produces one pulse.")
    for row in DATA:
        print(f'{row["hour"]}: {row["traffic"]:g} Mbps')
    create_chart().viewport(offset=0).play()


if __name__ == "__main__":
    main()
