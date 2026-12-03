"""Fictional sensor uncertainty represented by white noise."""

from audible_plot import AudibleChart, IterableDataSource, NoiseRenderer, Track


DATA = [
    {"hour": "00:00", "uncertainty": 0.0},
    {"hour": "01:00", "uncertainty": 0.2},
    {"hour": "02:00", "uncertainty": 0.5},
    {"hour": "03:00", "uncertainty": 0.8},
    {"hour": "04:00", "uncertainty": 0.3},
]


def create_chart():
    return AudibleChart(
        "Simulated sensor uncertainty",
        IterableDataSource(iterable=(), initial_data=DATA),
        uncertainty=Track(
            name="Uncertainty",
            description="Noise amplitude represents normalized uncertainty.",
            renderer=NoiseRenderer(
                lambda _, row: row["uncertainty"], seed=42
            ).volume(0.5),
        ),
    )


def main():
    print("Fictional, independent uncertainty: one hour per second; scale from 0 to 1.")
    print("Greater uncertainty increases white noise amplitude; zero is silent.")
    print("A fixed seed makes the noise reproducible.")
    for row in DATA:
        print(f'{row["hour"]}: uncertainty {row["uncertainty"]:g}')
    create_chart().viewport(offset=0).play()


if __name__ == "__main__":
    main()
