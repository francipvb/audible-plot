"""Play a continuous stream of fictional sensor readings."""

import asyncio
from collections.abc import AsyncIterator
from itertools import cycle
import random
from typing import TypedDict

from audible_plot import (
    AudibleChart,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    Track,
    WaveformRenderer,
    scaler,
)
from audible_streams import WaveformType


class Reading(TypedDict):
    index: int
    level: float
    duration: float


INITIAL_DATA: list[Reading] = [{"index": 0, "level": 20.0, "duration": 1.5}]
LIVE_VALUES = (
    (40.0, 2.5),
    (60.0, 1.5),
    (80.0, 3.0),
    (60.0, 2.0),
    (40.0, 1.5),
    (20.0, 2.0),
)


async def live_readings() -> AsyncIterator[Reading]:
    for index, (level, next_duration) in enumerate(cycle(LIVE_VALUES), start=1):
        duration = random.randint(5, 20) / 10
        await asyncio.sleep(duration)
        row: Reading = {"index": index, "level": level, "duration": next_duration}
        print(
            f"Live reading {row['index']}: {row['level']:g}% "
            f"(duration: {row['duration']:g}s)",
            flush=True,
        )
        duration = next_duration
        yield row


def create_chart() -> AudibleChart[Reading]:
    source = IterableDataSource(INITIAL_DATA, live_readings())
    scale = FixedBoundsStrategy(FloatBounds(0.0, 100.0))
    return AudibleChart(
        "Simulated live sensor",
        source,
        level=Track(
            name="Sensor level",
            description="Higher values produce a higher pitch.",
            renderer=WaveformRenderer(
                WaveformType.SINE,
                FloatBounds(220.0, 880.0),
                mapper=scaler("level", scale),
            ).volume(0.35),
            is_continuous=True,
        ),
    )


def main() -> None:
    print("Fictional sensor: variable reading durations; scale from 0 to 100%.")
    print(
        "A higher reading produces a higher pitch; the last value continues between readings."
    )
    print(
        "Duration is metadata, not the update delay or audio row length. "
        "Updates arrive after random delays of 0.5 to 2 seconds."
    )
    print("Press Ctrl+C to stop.")
    for row in INITIAL_DATA:
        print(
            f"Initial reading {row['index']}: {row['level']:g}% "
            f"(duration: {row['duration']:g}s)",
            flush=True,
        )
    create_chart().viewport(offset=0, follow=True).play()


if __name__ == "__main__":
    main()
