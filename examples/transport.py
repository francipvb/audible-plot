"""Sonification of fictional transport occupancy, delay, and status."""

from typing import Literal, TypedDict

from audible_plot import (
    AudibleChart,
    CategoryRenderer,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    PulseRenderer,
    QuantizedNoteRenderer,
    Track,
    scaler,
)


class Service(TypedDict):
    hour: str
    occupancy: float
    delay: float
    status: Literal["normal", "delayed", "suspended"]


# Occupancy as a percentage and delay in minutes, both fictional.
DATA: list[Service] = [
    {"hour": "07:00", "occupancy": 20.0, "delay": 0.0, "status": "normal"},
    {"hour": "08:00", "occupancy": 45.0, "delay": 3.0, "status": "normal"},
    {"hour": "09:00", "occupancy": 75.0, "delay": 12.0, "status": "delayed"},
    {"hour": "10:00", "occupancy": 90.0, "delay": 24.0, "status": "delayed"},
    {"hour": "11:00", "occupancy": 0.0, "delay": 30.0, "status": "suspended"},
    {"hour": "12:00", "occupancy": 55.0, "delay": 15.0, "status": "delayed"},
    {"hour": "13:00", "occupancy": 35.0, "delay": 2.0, "status": "normal"},
]


def create_chart() -> AudibleChart[Service]:
    source = IterableDataSource(iterable=(), initial_data=DATA)
    delay_scale = FixedBoundsStrategy(FloatBounds(0.0, 30.0))
    occupancy_scale = FixedBoundsStrategy(FloatBounds(0.0, 100.0))

    return AudibleChart(
        "Simulated transport",
        source,
        delay=Track(
            name="Delay",
            description="Greater delay produces more pulses on the left.",
            renderer=PulseRenderer(
                scaler("delay", delay_scale),
                min_pulses=1,
                max_pulses=6,
                frequency=180.0,
            ).pan(-0.8).volume(0.6),
        ),
        occupancy=Track(
            name="Occupancy",
            description="Occupancy selects a note on the right.",
            renderer=QuantizedNoteRenderer(
                scaler("occupancy", occupancy_scale),
                notes=(261.63, 329.63, 392.0, 523.25),
            ).pan(0.8).volume(0.5),
        ),
        status=Track(
            name="Service status",
            description="A distinct tone identifies each status.",
            renderer=CategoryRenderer(
                lambda row: row["status"],
                {"normal": 700.0, "delayed": 900.0, "suspended": 1100.0},
            ).volume(0.35),
        ),
    )


def main() -> None:
    print("Fictional transport service: one hour per second.")
    print("Left: 1–6 pulses for delays of 0–30 minutes.")
    print("Right: ascending notes for occupancy from 0–100%.")
    print("Center: normal (700 Hz), delayed (900 Hz), or suspended (1100 Hz) status tone.")
    for row in DATA:
        print(
            f'{row["hour"]}: occupancy {row["occupancy"]:g}%, '
            f'delay {row["delay"]:g} min, status {row["status"]}'
        )
    create_chart().viewport(offset=0).play()


if __name__ == "__main__":
    main()
