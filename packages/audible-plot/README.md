# `audible-plot`

`audible-plot` convierte filas de datos en streams de audio. Su API combina una fuente (`DataSource`), una o más pistas (`Track`) y renderizadores (`DataRenderer`).

## Flujo de datos

1. Una `DataSource` mantiene datos actuales y notifica a listeners cuando empieza, recibe una fila o se detiene.
2. `AudibleChart` asocia la fuente con pistas con nombre.
3. Cada pista puede mapear una fila a un valor renderizable y convertirlo en audio.
4. `chart.viewport(offset, size, follow)` crea un stream sobre un segmento de filas. `play()` inicia la fuente, reproduce el audio y detiene la fuente al finalizar.

Las fuentes existentes incluyen `IterableDataSource`, que acepta un iterable normal o asíncrono y puede recibir un conjunto inicial de datos.
`follow=None` sigue las filas nuevas cuando el viewport no tiene tamaño fijo o usa un offset negativo cuyo tamaño coincide con su distancia desde el final. Puede forzarse con `follow=True` o `follow=False`.
`ChartViewport.reset()` vuelve a emitir las filas que el viewport ya recibió.

## Ejemplo

```python
from audible_plot import (
    AudibleChart,
    FloatBounds,
    IterableDataSource,
    Track,
    WaveformRenderer,
    scaler,
)
from audible_streams import WaveformType

source = IterableDataSource(
    iterable=(),
    initial_data=[{"value": 2.0}, {"value": 4.0}, {"value": 3.0}],
)

chart = AudibleChart(
    "Demo",
    source,
    value=Track(
        name="Valor",
        description="El valor controla la frecuencia.",
        renderer=WaveformRenderer(
            waveform_type=WaveformType.SINE,
            frequency=FloatBounds(220.0, 880.0),
            mapper=scaler("value"),
        ),
    ),
)

chart.viewport(offset=0).play()
```

`scaler("value")` normaliza los valores observados en la fuente y el rango de frecuencia los convierte en frecuencias audibles. Las filas se reproducen en orden; el ejemplo usa datos locales, pero una fuente puede entregar datos de forma asíncrona.

## API principal

- `DataSource[T]`: interfaz asíncrona para datos y suscripciones.
- `IterableDataSource[T]`: fuente construida desde un iterable, con datos iniciales opcionales.
- `Track[S, T]`: nombre, descripción, renderizador y mapeador opcional de `S` a `T`.
- `WaveformRenderer[T]`: genera ondas seno, cuadrada, diente de sierra, triangular o silencio.
- `MinMaxStrategy` y `FixedBoundsStrategy`: calculan o fijan límites usados por los mapeadores.
- `scaler(key, strategy=None)`: extrae un valor y lo normaliza según los límites.
- `AudibleChart[T]` y `ChartViewport[T]`: configuran las pistas y producen un stream reproducible; el viewport acepta offsets positivos y negativos, tamaño y opción de seguimiento.

Los detalles de composición y lectura de los streams están en [`audible-streams`](../audible-streams/README.md).

## Desarrollo

Desde la raíz del workspace:

```powershell
uv sync
uv run python -m unittest discover -v
```

Las pruebas usan fuentes locales y no necesitan un dispositivo de audio. Al cambiar una fuente o un viewport, prueba tanto la notificación de los datos iniciales como la entrega de filas nuevas. Para cambios de renderizado, verifica también el tamaño y los valores del buffer producido.

## Límites conocidos

- El viewport reproduce una fila por segundo a 44,1 kHz; esos valores aún no son configurables.
- Las pistas marcadas `is_continuous=True` repiten el último valor en intervalos de silencio entre filas.
- Se trata de sonificación, no de una visualización gráfica en pantalla.
- Para reproducir con `.play()` se necesita PyAudio y un dispositivo de salida disponible.