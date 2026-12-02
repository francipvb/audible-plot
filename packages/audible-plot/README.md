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
- `TrendRenderer`, `PulseRenderer`, `ThresholdRenderer`, `RangeRenderer`,
  `CategoryRenderer`, `QuantizedNoteRenderer` y `NoiseRenderer`: otras formas
  de representar valores, cambios y eventos, detalladas abajo.
- `MinMaxStrategy` y `FixedBoundsStrategy`: calculan o fijan límites usados por los mapeadores.
- `scaler(key, strategy=None)`: extrae un valor y lo normaliza según los límites.
- `AudibleChart[T]` y `ChartViewport[T]`: configuran las pistas y producen un stream reproducible; el viewport acepta offsets positivos y negativos, tamaño y opción de seguimiento.

Los detalles de composición y lectura de los streams están en [`audible-streams`](../audible-streams/README.md).

## Renderers adicionales

Todos implementan `DataRenderer`, admiten `.pan()`, `.volume()` y `Track`, y
generan exactamente el número de muestras solicitado. Los mapeadores normalizados
reciben `(context, fila)` y pueden construirse con `scaler`; sus resultados finitos
se limitan a 0–1. Los extractores reciben una fila y devuelven un valor sin
normalizar. Se rechazan resultados no finitos de extractores o mapeadores y
configuraciones inválidas; el mapeador es responsable de validar sus propias entradas.

| Renderer | Entrada y sonido | Opciones y comportamiento |
| --- | --- | --- |
| `TrendRenderer(extract, change_range=10.0, frequency=FloatBounds(220.0, 880.0))` | Cambio entre filas como barrido de tono. | Sube o baja desde el centro del rango; `change_range` define la variación que alcanza un extremo. Sin fila anterior o sin cambio hay silencio. |
| `PulseRenderer(mapper, min_pulses=1, max_pulses=8, frequency=440.0, duty_cycle=0.4)` | Un valor normalizado determina el número de pulsos en la fila. | Redondea al entero más cercano, con empates hacia arriba. Para bloques cortos limita el número a `max(1, num_samples // 2)`; cero muestras produce audio vacío. |
| `ThresholdRenderer(extract, threshold, entry_frequency=880.0, exit_frequency=440.0, duration=0.15)` | Señal breve al cruzar un umbral superior. | Entrada: anterior < umbral ≤ actual; salida: actual < umbral ≤ anterior. `duration` es la fracción de la fila ocupada por la señal; el resto es silencio. Sin fila anterior no hay señal. |
| `RangeRenderer(lower, upper, bounds, frequency=FloatBounds(220.0, 880.0))` | Dos tonos simultáneos: extremo inferior a la izquierda y superior a la derecha. | Usa la misma estrategia de límites para ambos valores y rechaza intervalos invertidos. El intervalo no implica una incertidumbre estadística. |
| `CategoryRenderer(extract, frequencies)` | La categoría selecciona un tono sinusoidal de un diccionario categoría–frecuencia. | Las categorías desconocidas producen `ValueError`. |
| `QuantizedNoteRenderer(mapper, notes=...)` | Un valor normalizado selecciona una nota de una lista ordenada de frecuencias en Hz. | Por defecto usa do mayor desde do4 hasta do5; redondea al índice más cercano, con empates hacia arriba. |
| `NoiseRenderer(mapper, seed=None)` | Ruido blanco cuya amplitud depende de un valor de incertidumbre normalizado e independiente. | Con una semilla entera no negativa, genera la misma textura para cada bloque de igual tamaño, incluso tras reiniciar; sin semilla no se garantiza repetibilidad. |

Las frecuencias configuradas deben ser positivas y menores que la mitad de
44.100 Hz. La duración de cada fila sigue fijada por el viewport en un segundo.
Los renderers de eventos permanecen silenciosos mientras una pista continua
espera datos nuevos.

Por ejemplo, para indicar cruces de una temperatura máxima:

```python
from audible_plot import ThresholdRenderer, Track

alerta = Track(
    name="Alerta de temperatura",
    description="Entrada y salida del umbral de 28 °C",
    renderer=ThresholdRenderer(lambda row: row["maxima"], threshold=28.0),
)
```

Los [ejemplos del workspace](../../README.md#ejemplos-con-datos-simulados)
muestran los siete renderers con datos ficticios.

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