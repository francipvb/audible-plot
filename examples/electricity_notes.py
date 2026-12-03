"""Fictional electricity consumption represented by discrete notes."""

from audible_plot import (
    AudibleChart,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    QuantizedNoteRenderer,
    Track,
    scaler,
)

DATA = [
    {"hour": "00:00", "consumption": 0.0},
    {"hour": "01:00", "consumption": 25.0},
    {"hour": "02:00", "consumption": 50.0},
    {"hour": "03:00", "consumption": 75.0},
    {"hour": "04:00", "consumption": 100.0},
]


def create_chart():
    scale = FixedBoundsStrategy(FloatBounds(0.0, 100.0))
    return AudibleChart(
        "Simulated electricity consumption",
        IterableDataSource(iterable=(), initial_data=DATA),
        consumption=Track(
            name="Electricity consumption",
            description="A note on the scale based on consumption.",
            renderer=QuantizedNoteRenderer(
                scaler("consumption", scale),
                notes=(261.63, 329.63, 392.0, 523.25),
            ).volume(0.5),
        ),
    )


def main():
    print("Fictional consumption: one hour per second; scale from 0 to 100 kWh.")
    print("Each value selects the nearest note from a scale of four ascending notes.")
    for row in DATA:
        print(f'{row["hour"]}: {row["consumption"]:g} kWh')
    create_chart().viewport(offset=0).play()


if __name__ == "__main__":
    main()
