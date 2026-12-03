"""Fictional tidal level changes represented by frequency sweeps."""

from audible_plot import AudibleChart, IterableDataSource, Track, TrendRenderer


DATA = [
    {"hour": "00:00", "level": 1.0},
    {"hour": "01:00", "level": 1.5},
    {"hour": "02:00", "level": 2.0},
    {"hour": "03:00", "level": 2.0},
    {"hour": "04:00", "level": 1.2},
    {"hour": "05:00", "level": 0.6},
]


def create_chart():
    return AudibleChart(
        "Simulated tide",
        IterableDataSource(iterable=(), initial_data=DATA),
        level=Track(
            name="Level change",
            description="A sweep based on the change in level in meters.",
            renderer=TrendRenderer(
                lambda row: row["level"], change_range=1.0
            ).volume(0.5),
        ),
    )


def main():
    print("Fictional tide: one hour per second; level in meters.")
    print("Rising or falling sweep according to change; first and unchanged rows are silent.")
    for row in DATA:
        print(f'{row["hour"]}: {row["level"]:g} m')
    create_chart().viewport(offset=0).play()


if __name__ == "__main__":
    main()
