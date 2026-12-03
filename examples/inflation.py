"""Fictional monthly inflation expressed as a percentage change in prices."""

import argparse

from audible_plot import (
    AudibleChart,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    PulseRenderer,
    QuantizedNoteRenderer,
    Track,
    WaveformRenderer,
    scaler,
)
from audible_streams import WaveformType

# Month and percentage change from the previous month.
DATA = [
    ("January", 2.0),
    ("February", 2.5),
    ("March", 3.2),
    ("April", 4.8),
    ("May", 6.0),
    ("June", 5.3),
    ("July", 4.1),
    ("August", 3.4),
    ("September", 2.8),
    ("October", 2.2),
    ("November", 1.8),
    ("December", 1.5),
]
MODE_ALIASES = {"pulsos": "pulses", "notas": "notes"}


def create_chart(mode="original"):
    mode = MODE_ALIASES.get(mode, mode)
    rows = [{"inflation": value} for _, value in DATA]
    source = IterableDataSource(iterable=(), initial_data=rows)
    scale = FixedBoundsStrategy(FloatBounds(0.0, 10.0))

    if mode == "pulses":
        renderer = PulseRenderer(scaler("inflation", scale))
    elif mode == "notes":
        renderer = QuantizedNoteRenderer(scaler("inflation", scale))
    elif mode != "original":
        raise ValueError(f"Unknown mode: {mode}")
    else:
        renderer = None

    if renderer is not None:
        return AudibleChart(
            "Simulated monthly inflation",
            source,
            inflation=Track(
                name=mode,
                description="Simulated inflation",
                renderer=renderer.volume(0.3),
            ),
        )

    return AudibleChart(
        "Simulated monthly inflation",
        source,
        inflation=Track(
            name="Monthly inflation",
            description="The monthly change controls the frequency.",
            renderer=WaveformRenderer(
                WaveformType.SAWTOOTH,
                FloatBounds(220.0, 880.0),
                mapper=scaler("inflation", scale),
            ).volume(0.3),
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", "--modo",
        type=lambda value: MODE_ALIASES.get(value, value),
        choices=("original", "pulses", "notes"),
        default="original",
    )
    mode = parser.parse_args(argv).mode
    print("Fictional monthly inflation: percentage change from the previous month.")
    descriptions = {
        "original": "Higher inflation produces a higher pitch.",
        "pulses": "Higher inflation produces more pulses, from 1 to 8 per month.",
        "notes": "Higher inflation selects higher notes on a scale.",
    }
    print(f"One month per second; fixed scale from 0 to 10%. {descriptions[mode]}")
    for month, value in DATA:
        print(f"{month}: {value:g} %")
    create_chart(mode).viewport(offset=0).play()


if __name__ == "__main__":
    main()
