"""Porcentaje ficticio de poblacion bajo la linea de pobreza, por ano."""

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


# Ano y porcentaje de la poblacion bajo la linea de pobreza.
DATOS = [
    (2015, 28.0),
    (2016, 27.0),
    (2017, 25.0),
    (2018, 24.0),
    (2019, 26.0),
    (2020, 32.0),
    (2021, 30.0),
    (2022, 27.0),
    (2023, 25.0),
    (2024, 23.0),
]


def crear_grafico():
    filas = [{"pobreza": valor} for _, valor in DATOS]
    source = IterableDataSource(iterable=(), initial_data=filas)
    escala = FixedBoundsStrategy(FloatBounds(0.0, 100.0))

    return AudibleChart(
        "Pobreza anual simulada",
        source,
        pobreza=Track(
            name="Poblacion bajo la linea de pobreza",
            description="El porcentaje de poblacion controla la frecuencia.",
            renderer=WaveformRenderer(
                WaveformType.TRIANGLE,
                FloatBounds(220.0, 880.0),
                mapper=scaler("pobreza", escala),
            ).volume(0.4),
        ),
    )


def main():
    print("Pobreza ficticia: porcentaje de poblacion bajo la linea de pobreza.")
    print("Un ano por segundo; un porcentaje mayor produce un sonido mas agudo.")
    for ano, valor in DATOS:
        print(f"{ano}: {valor:g} %")
    crear_grafico().viewport(offset=0).play()


if __name__ == "__main__":
    main()
