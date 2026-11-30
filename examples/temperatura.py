"""Temperaturas diarias ficticias: minima a la izquierda y maxima a la derecha."""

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


# Dia, temperatura minima y temperatura maxima en grados Celsius.
DATOS = [
    ("Lunes", 8.0, 18.0),
    ("Martes", 9.0, 20.0),
    ("Miercoles", 11.0, 24.0),
    ("Jueves", 13.0, 28.0),
    ("Viernes", 15.0, 31.0),
    ("Sabado", 12.0, 25.0),
    ("Domingo", 7.0, 17.0),
]


def crear_grafico():
    filas = [{"minima": minima, "maxima": maxima} for _, minima, maxima in DATOS]
    source = IterableDataSource(iterable=(), initial_data=filas)
    escala = FixedBoundsStrategy(FloatBounds(-10.0, 40.0))

    return AudibleChart(
        "Temperaturas diarias simuladas",
        source,
        minima=Track(
            name="Temperatura minima",
            description="Onda sinusoidal a la izquierda.",
            renderer=WaveformRenderer(
                WaveformType.SINE,
                FloatBounds(220.0, 880.0),
                mapper=scaler("minima", escala),
            ).pan(-0.8).volume(0.35),
        ),
        maxima=Track(
            name="Temperatura maxima",
            description="Onda triangular a la derecha.",
            renderer=WaveformRenderer(
                WaveformType.TRIANGLE,
                FloatBounds(220.0, 880.0),
                mapper=scaler("maxima", escala),
            ).pan(0.8).volume(0.35),
        ),
    )


def main():
    print("Temperaturas ficticias: minima a la izquierda, maxima a la derecha.")
    print("Un dia por segundo; cuanto mayor la temperatura, mas agudo el sonido.")
    for dia, minima, maxima in DATOS:
        print(f"{dia}: {minima:g} a {maxima:g} °C")
    crear_grafico().viewport(offset=0).play()


if __name__ == "__main__":
    main()
