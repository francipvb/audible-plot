"""Inflacion mensual ficticia expresada como variacion porcentual de precios."""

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


def crear_grafico():
    filas = [{"inflacion": valor} for _, valor in DATOS]
    source = IterableDataSource(iterable=(), initial_data=filas)
    escala = FixedBoundsStrategy(FloatBounds(0.0, 10.0))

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


def main():
    print("Inflacion mensual ficticia: variacion porcentual respecto del mes anterior.")
    print("Un mes por segundo; una inflacion mayor produce un sonido mas agudo.")
    for mes, valor in DATOS:
        print(f"{mes}: {valor:g} %")
    crear_grafico().viewport(offset=0).play()


if __name__ == "__main__":
    main()
