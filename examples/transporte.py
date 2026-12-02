"""Sonificacion de ocupacion, retraso y estado ficticios de transporte."""

from typing import Literal, TypedDict

from audible_plot import (
    AudibleChart,
    CategoryRenderer,
    FixedBoundsStrategy,
    FloatBounds,
    IterableDataSource,
    PulseRenderer,
    QuantizedNoteRenderer,
    Track,
    scaler,
)


class Servicio(TypedDict):
    hora: str
    ocupacion: float
    retraso: float
    estado: Literal["normal", "demorado", "suspendido"]


# Ocupacion en porcentaje y retraso en minutos, ambos ficticios.
DATOS: list[Servicio] = [
    {"hora": "07:00", "ocupacion": 20.0, "retraso": 0.0, "estado": "normal"},
    {"hora": "08:00", "ocupacion": 45.0, "retraso": 3.0, "estado": "normal"},
    {"hora": "09:00", "ocupacion": 75.0, "retraso": 12.0, "estado": "demorado"},
    {"hora": "10:00", "ocupacion": 90.0, "retraso": 24.0, "estado": "demorado"},
    {"hora": "11:00", "ocupacion": 0.0, "retraso": 30.0, "estado": "suspendido"},
    {"hora": "12:00", "ocupacion": 55.0, "retraso": 15.0, "estado": "demorado"},
    {"hora": "13:00", "ocupacion": 35.0, "retraso": 2.0, "estado": "normal"},
]


def crear_grafico() -> AudibleChart[Servicio]:
    source = IterableDataSource(iterable=(), initial_data=DATOS)
    escala_retraso = FixedBoundsStrategy(FloatBounds(0.0, 30.0))
    escala_ocupacion = FixedBoundsStrategy(FloatBounds(0.0, 100.0))

    return AudibleChart(
        "Transporte simulado",
        source,
        retraso=Track(
            name="Retraso",
            description="Un retraso mayor produce mas pulsos a la izquierda.",
            renderer=PulseRenderer(
                scaler("retraso", escala_retraso),
                min_pulses=1,
                max_pulses=6,
                frequency=180.0,
            ).pan(-0.8).volume(0.6),
        ),
        ocupacion=Track(
            name="Ocupacion",
            description="La ocupacion selecciona una nota a la derecha.",
            renderer=QuantizedNoteRenderer(
                scaler("ocupacion", escala_ocupacion),
                notes=(261.63, 329.63, 392.0, 523.25),
            ).pan(0.8).volume(0.5),
        ),
        estado=Track(
            name="Estado del servicio",
            description="Un tono distinto identifica cada estado.",
            renderer=CategoryRenderer(
                lambda row: row["estado"],
                {"normal": 700.0, "demorado": 900.0, "suspendido": 1100.0},
            ).volume(0.35),
        ),
    )


def main() -> None:
    print("Servicio ficticio de transporte: una hora por segundo.")
    print("Izquierda: 1–6 pulsos para retrasos de 0–30 minutos.")
    print("Derecha: notas ascendentes para ocupacion de 0–100 %.")
    print("Centro: tono de estado normal (700 Hz), demorado (900 Hz) o suspendido (1100 Hz).")
    for row in DATOS:
        print(
            f'{row["hora"]}: ocupacion {row["ocupacion"]:g} %, '
            f'retraso {row["retraso"]:g} min, estado {row["estado"]}'
        )
    crear_grafico().viewport(offset=0).play()


if __name__ == "__main__":
    main()
