"""Temperaturas diarias ficticias: minima a la izquierda y maxima a la derecha."""

import argparse

from audible_plot import (
    AudibleChart,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    RangeRenderer,
    ThresholdRenderer,
    Track,
    TrendRenderer,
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


def crear_grafico(modo="original"):
    filas = [{"minima": minima, "maxima": maxima} for _, minima, maxima in DATOS]
    source = IterableDataSource(iterable=(), initial_data=filas)
    escala = FixedBoundsStrategy(FloatBounds(-10.0, 40.0))

    if modo == "tendencia":
        renderer = TrendRenderer(lambda row: row["maxima"], change_range=10.0)
    elif modo == "umbral":
        renderer = ThresholdRenderer(lambda row: row["maxima"], threshold=28.0)
    elif modo == "rango":
        renderer = RangeRenderer(
            lambda row: row["minima"], lambda row: row["maxima"], escala
        )
    elif modo != "original":
        raise ValueError(f"Modo desconocido: {modo}")
    else:
        renderer = None

    if renderer is not None:
        return AudibleChart(
            "Temperaturas diarias simuladas",
            source,
            temperatura=Track(
                name=modo,
                description="Temperatura simulada",
                renderer=renderer.volume(0.5),
            ),
        )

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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--modo",
        choices=("original", "tendencia", "umbral", "rango"),
        default="original",
    )
    modo = parser.parse_args(argv).modo
    descripciones = {
        "original": "Minima a la izquierda y maxima a la derecha; mayor temperatura, tono mas agudo.",
        "tendencia": "Barrido ascendente o descendente segun el cambio de la maxima; primer dia en silencio.",
        "umbral": "Avisos al entrar o salir de temperaturas maximas de al menos 28 °C.",
        "rango": "Minima a la izquierda y maxima a la derecha, con escala comun de -10 a 40 °C.",
    }
    print(f"Temperaturas ficticias; un dia por segundo. {descripciones[modo]}")
    for dia, minima, maxima in DATOS:
        print(f"{dia}: {minima:g} a {maxima:g} °C")
    crear_grafico(modo).viewport(offset=0).play()


if __name__ == "__main__":
    main()
