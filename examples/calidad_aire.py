"""Sonificacion de mediciones ficticias de particulas en el aire."""

from typing import TypedDict

from audible_plot import (
    AudibleChart,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    NoiseRenderer,
    RangeRenderer,
    ThresholdRenderer,
    Track,
    TrendRenderer,
)


class Medicion(TypedDict):
    hora: str
    minimo: float
    maximo: float
    incertidumbre: float


# Concentraciones ficticias en microgramos por metro cubico y una incertidumbre
# independiente normalizada entre 0 y 1.
DATOS: list[Medicion] = [
    {"hora": "07:00", "minimo": 12.0, "maximo": 22.0, "incertidumbre": 0.15},
    {"hora": "08:00", "minimo": 20.0, "maximo": 40.0, "incertidumbre": 0.25},
    {"hora": "09:00", "minimo": 30.0, "maximo": 52.0, "incertidumbre": 0.4},
    {"hora": "10:00", "minimo": 42.0, "maximo": 66.0, "incertidumbre": 0.5},
    {"hora": "11:00", "minimo": 35.0, "maximo": 55.0, "incertidumbre": 0.35},
    {"hora": "12:00", "minimo": 28.0, "maximo": 47.0, "incertidumbre": 0.25},
    {"hora": "13:00", "minimo": 19.0, "maximo": 38.0, "incertidumbre": 0.2},
    {"hora": "14:00", "minimo": 11.0, "maximo": 24.0, "incertidumbre": 0.15},
]


def crear_grafico() -> AudibleChart[Medicion]:
    source = IterableDataSource(iterable=(), initial_data=DATOS)
    escala = FixedBoundsStrategy(FloatBounds(0.0, 100.0))

    return AudibleChart(
        "Calidad del aire simulada",
        source,
        rango=Track(
            name="Rango de concentracion",
            description="Minimo a la izquierda y maximo a la derecha.",
            renderer=RangeRenderer(
                lambda row: row["minimo"],
                lambda row: row["maximo"],
                escala,
                frequency=FloatBounds(220.0, 660.0),
            ).volume(0.7),
        ),
        tendencia=Track(
            name="Cambio de concentracion media",
            description="Barrido ascendente o descendente entre horas.",
            renderer=TrendRenderer(
                lambda row: (row["minimo"] + row["maximo"]) / 2,
                change_range=20.0,
                frequency=FloatBounds(660.0, 990.0),
            ).volume(0.5),
        ),
        umbral=Track(
            name="Cruce de umbral ilustrativo",
            description="Aviso al alcanzar o bajar de 50 microgramos por metro cubico.",
            renderer=ThresholdRenderer(
                lambda row: row["maximo"],
                threshold=50.0,
                entry_frequency=1320.0,
                exit_frequency=990.0,
            ).volume(0.8),
        ),
        incertidumbre=Track(
            name="Incertidumbre ficticia",
            description="La amplitud del ruido refleja la incertidumbre independiente.",
            renderer=NoiseRenderer(
                lambda _, row: row["incertidumbre"], seed=42
            ).volume(0.3),
        ),
    )


def main() -> None:
    print("Calidad del aire ficticia: una hora por segundo.")
    print("Rango: minimo a la izquierda y maximo a la derecha (escala 0–100 µg/m³).")
    print("Barrido: cambio de la media. Aviso: cruce del umbral ilustrativo de 50 µg/m³.")
    print("Ruido: incertidumbre ficticia independiente, de 0 a 1.")
    print("Los valores y el umbral son ejemplos; no son mediciones ni recomendaciones.")
    for row in DATOS:
        print(
            f'{row["hora"]}: {row["minimo"]:g}–{row["maximo"]:g} µg/m³; '
            f'incertidumbre {row["incertidumbre"]:g}'
        )
    crear_grafico().viewport(offset=0).play()


if __name__ == "__main__":
    main()
