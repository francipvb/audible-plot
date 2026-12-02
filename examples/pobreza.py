"""Porcentaje ficticio de poblacion bajo la linea de pobreza, por ano."""

import argparse

from audible_plot import (
    AudibleChart,
    CategoryRenderer,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    NoiseRenderer,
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

# Incertidumbre ficticia normalizada, independiente del porcentaje de pobreza.
INCERTIDUMBRE = [0.2, 0.3, 0.25, 0.2, 0.35, 0.6, 0.45, 0.3, 0.25, 0.2]


def crear_grafico(modo="original"):
    filas = [
        {"pobreza": valor, "incertidumbre": incertidumbre}
        for (_, valor), incertidumbre in zip(DATOS, INCERTIDUMBRE, strict=True)
    ]
    source = IterableDataSource(iterable=(), initial_data=filas)
    escala = FixedBoundsStrategy(FloatBounds(0.0, 100.0))

    if modo == "categorias":
        def categoria(row):
            if row["pobreza"] < 25:
                return "bajo"
            if row["pobreza"] < 30:
                return "medio"
            return "alto"

        renderer = CategoryRenderer(
            categoria,
            {"bajo": 330.0, "medio": 440.0, "alto": 660.0},
        )
    elif modo == "ruido":
        renderer = NoiseRenderer(lambda _, row: row["incertidumbre"], seed=42)
    elif modo != "original":
        raise ValueError(f"Modo desconocido: {modo}")
    else:
        renderer = None

    if renderer is not None:
        return AudibleChart(
            "Pobreza anual simulada",
            source,
            pobreza=Track(
                name=modo,
                description="Datos simulados",
                renderer=renderer.volume(0.4),
            ),
        )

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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--modo", choices=("original", "categorias", "ruido"), default="original"
    )
    modo = parser.parse_args(argv).modo
    print("Pobreza ficticia: porcentaje de poblacion bajo la linea de pobreza.")
    descripciones = {
        "original": "Un porcentaje mayor produce un sonido mas agudo.",
        "categorias": "Tonos: bajo <25 %, medio 25–<30 %, alto >=30 %.",
        "ruido": "El volumen del ruido indica una incertidumbre ficticia independiente, de 0 a 1.",
    }
    print(f"Un ano por segundo. {descripciones[modo]}")
    for (ano, valor), incertidumbre in zip(DATOS, INCERTIDUMBRE, strict=True):
        extra = f"; incertidumbre ficticia: {incertidumbre:g}" if modo == "ruido" else ""
        print(f"{ano}: {valor:g} %{extra}")
    crear_grafico(modo).viewport(offset=0).play()


if __name__ == "__main__":
    main()
