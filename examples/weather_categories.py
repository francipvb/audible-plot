"""Fictional weather conditions represented by distinct tones."""

from audible_plot import AudibleChart, CategoryRenderer, IterableDataSource, Track

DATA = [
    {"day": "Monday", "condition": "sunny"},
    {"day": "Tuesday", "condition": "cloudy"},
    {"day": "Wednesday", "condition": "rainy"},
    {"day": "Thursday", "condition": "cloudy"},
    {"day": "Friday", "condition": "sunny"},
]


def create_chart():
    return AudibleChart(
        "Simulated weather",
        IterableDataSource(iterable=(), initial_data=DATA),
        condition=Track(
            name="Weather condition",
            description="A distinct tone for each category.",
            renderer=CategoryRenderer(
                lambda row: row["condition"],
                {"sunny": 440.0, "cloudy": 660.0, "rainy": 880.0},
            ).volume(0.5),
        ),
    )


def main():
    print("Fictional weather: one day per second.")
    print("Sunny: 440 Hz; cloudy: 660 Hz; rainy: 880 Hz.")
    for row in DATA:
        print(f'{row["day"]}: {row["condition"]}')
    create_chart().viewport(offset=0).play()


if __name__ == "__main__":
    main()
