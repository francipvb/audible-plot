"""Inflacion mensual ficticia expresada como variacion porcentual de precios."""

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

# Mes y variacion porcentual respecto del mes anterior.
DATOS = [
    ("Enero", 2.0),
    ("Febrero", 2.5),
    ("Marzo", 3.2),
    ("Abril", 4.8),
    ("Mayo", 6.0),
    ("Junio", 5.3),
    ("Julio", 4.1),
    ("Agosto", 3.4),
    ("Septiembre", 2.8),
    ("Octubre", 2.2),
    ("Noviembre", 1.8),
    ("Diciembre", 1.5),
]


def crear_grafico(modo="original"):
    filas = [{"inflacion": valor} for _, valor in DATOS]
    source = IterableDataSource(iterable=(), initial_data=filas)
    escala = FixedBoundsStrategy(FloatBounds(0.0, 10.0))

    if modo == "pulsos":
        renderer = PulseRenderer(scaler("inflacion", escala))
    elif modo == "notas":
        renderer = QuantizedNoteRenderer(scaler("inflacion", escala))
    elif modo != "original":
        raise ValueError(f"Modo desconocido: {modo}")
    else:
        renderer = None

    if renderer is not None:
        return AudibleChart(
            "Inflacion mensual simulada",
            source,
            inflacion=Track(
                name=modo,
                description="Inflacion simulada",
                renderer=renderer.volume(0.3),
            ),
        )

    return AudibleChart(
        "Inflacion mensual simulada",
        source,
        inflacion=Track(
            name="Inflacion mensual",
            description="La variacion mensual controla la frecuencia.",
            renderer=WaveformRenderer(
                WaveformType.SAWTOOTH,
                FloatBounds(220.0, 880.0),
                mapper=scaler("inflacion", escala),
            ).volume(0.3),
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--modo", choices=("original", "pulsos", "notas"), default="original"
    )
    modo = parser.parse_args(argv).modo
    print("Inflacion mensual ficticia: variacion porcentual respecto del mes anterior.")
    descripciones = {
        "original": "Una inflacion mayor produce un sonido mas agudo.",
        "pulsos": "Una inflacion mayor produce mas pulsos, de 1 a 8 por mes.",
        "notas": "Una inflacion mayor selecciona notas mas agudas de una escala.",
    }
    print(f"Un mes por segundo; escala fija de 0 a 10 %. {descripciones[modo]}")
    for mes, valor in DATOS:
        print(f"{mes}: {valor:g} %")
    crear_grafico(modo).viewport(offset=0).play()


if __name__ == "__main__":
    main()
