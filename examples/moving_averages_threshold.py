"""Moving average crossings calculated from a fictional series."""

from audible_plot import (
    AudibleChart,
    IterableDataSource,
    ThresholdRenderer,
    Track,
)

VALUES = [5.0, 4.0, 3.0, 4.0, 6.0, 7.0, 5.0, 3.0, 2.0, 4.0]
DATA = [
    {
        "period": i + 1,
        "value": VALUES[i],
        "fast": sum(VALUES[i - 1 : i + 1]) / 2,
        "slow": sum(VALUES[i - 2 : i + 1]) / 3,
    }
    for i in range(2, len(VALUES))
]


def create_chart():
    return AudibleChart(
        "Simulated moving average crossings",
        IterableDataSource(iterable=(), initial_data=DATA),
        crossing=Track(
            name="Moving average crossing",
            description="An alert when the fast average crosses the slow average.",
            renderer=ThresholdRenderer(
                lambda row: row["fast"] - row["slow"], threshold=0.0
            ).volume(0.5),
        ),
    )


def main():
    print("Fictional series: one value per period; each row plays for one second.")
    print("Rows start at period 3, once the 2- and 3-period averages are available.")
    print("The chart plays an alert when the fast average crosses the slow average.")
    print(
        "Crossing alert: 880 Hz when fast moves from below slow to at or above it; "
        "440 Hz when fast moves back below slow."
    )
    print(
        "Each alert lasts 0.15 seconds; the first row and rows without "
        "crossings are silent."
    )
    for row in DATA:
        print(
            f"Period {row['period']}: value {row['value']:g}, "
            f"fast average {row['fast']:.2f}, slow average {row['slow']:.2f}"
        )
    create_chart().viewport(offset=0).play()


if __name__ == "__main__":
    main()
