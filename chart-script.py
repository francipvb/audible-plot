# %%
import random
import time

import audible_plot as ap
import pandas as pd
import numpy as np


# %%
class LiveNumbers(ap.LiveDataSource):
    def __init__(self):
        super().__init__(
            pd.DataFrame(
                {"counter": pd.Series(dtype=np.float64)},
                index=pd.Index([], name="x"),
            ),
        )
        self._counter = 0.0
        self._interval = 2.0

    def get_data(self):
        while True:
            self._counter += 1.0

            row = {"counter": random.randint(1, 50)}
            try:
                yield row
            except GeneratorExit:
                break
            time.sleep(self._interval / 10 * random.randint(1, 10))


# %%
source = LiveNumbers().map(
    lambda df: pd.DataFrame(
        {
            "sine": np.sin(df["counter"]),
            "cosine": np.cos(df["counter"]),
            "x": df["counter"],
        },
        index=df.index,
    )
)
sine_cosine_strategy = ap.FixedBoundsStrategy(-1, 1)
chart = ap.AudibleChart(
    "Test chart",
    source,
    sine=ap.Renderer(
        bounds_strategy=sine_cosine_strategy,
        mapper=lambda row: row.get("sine", 0.0),
        renderer=ap.WaveformRenderer(
            waveform_type=ap.WaveformType.SINE,
            frequency=ap.ValueBounds(220, 880),
            slide_duration=1.0,
        ).pan(-0.5),
        name="Sine renderer",
        description="Renderer para la columna 'sine' que utiliza una onda sinusoidal y mapea los valores de 'sine' a frecuencias entre 220 Hz y 880 Hz.",
    ),
    cosine=ap.Renderer(
        bounds_strategy=sine_cosine_strategy,
        mapper=lambda row: row.get("cosine", 0.0),
        renderer=ap.WaveformRenderer(
            waveform_type=ap.WaveformType.SQUARE,
            frequency=ap.ValueBounds(220, 880),
            slide_duration=1.0,
        ).pan(0.5),
        name="Cosine renderer",
        description="Renderer para la columna 'cosine' que utiliza una onda cuadrada y mapea los valores de 'cosine' a frecuencias entre 220 Hz y 880 Hz.",
    ),
    x=ap.Renderer(
        bounds_strategy=ap.ColumnMinMaxStrategy("x"),
        mapper=lambda row: row.get("x", 0.0),
        renderer=ap.WaveformRenderer(
            waveform_type=ap.WaveformType.SAWTOOTH,
            frequency=ap.ValueBounds(110, 440),
            slide_duration=1.0,
        ),
        name="X renderer",
        description="Renderer para la columna 'x' que utiliza una onda de sierra y mapea los valores de 'x' a frecuencias entre 110 Hz y 440 Hz.",
    ),
)

# %%
window = chart.window(10)
window.play(
    duration=0.2,
    renderers=[
        "sine",
        # "cosine",
        "x",
    ],
)
