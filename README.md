# Audible Plot

Audible Plot explora una forma alternativa de interpretar series de datos: convertir sus valores y cambios en sonido. El proyecto está pensado para datos que llegan en secuencia —por ejemplo, precios de mercado— y combina fuentes/listeners, pistas de renderizado y streams de audio.

El proyecto está en desarrollo. `audible-streams` ya proporciona las primitivas de audio y `audible-plot` conecta fuentes de datos con renderizadores. La API de gráfico es nueva y todavía está evolucionando; las limitaciones conocidas están al final de este documento.

## Paquetes

- [`audible-plot`](packages/audible-plot/README.md): fuentes de datos, mapeo de filas y valores, límites y renderizadores para convertir datos en audio.
- [`audible-streams`](packages/audible-streams/README.md): buffers y streams de audio, composición, controles de volumen/paneo y generación de ondas.

El flujo general es:

```text
fuente de datos -> filas -> pistas y renderizadores -> mezcla de streams -> salida de audio
```

## Requisitos

- Python 3.12 o posterior.
- [`uv`](https://docs.astral.sh/uv/).
- Un dispositivo de salida de audio y los requisitos nativos de PyAudio para reproducir sonido.

Para preparar el workspace —incluidas las dependencias del ejemplo de mercado— ejecuta:

```powershell
uv sync
```

## Ejemplo mínimo

Este ejemplo usa datos locales sintéticos y no necesita conectividad de red:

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
    initial_data=[
        {"price": 100.0},
        {"price": 103.0},
        {"price": 98.0},
    ],
)

chart = AudibleChart(
    "Precios",
    source,
    price=Track(
        name="Precio",
        description="Representa el precio mediante una onda sinusoidal.",
        renderer=WaveformRenderer(
            waveform_type=WaveformType.SINE,
            frequency=FloatBounds(220.0, 880.0),
            mapper=scaler("price"),
        ),
    ),
)

chart.viewport(offset=0).play()
```

La reproducción necesita un dispositivo de audio. Actualmente cada fila genera un segundo de audio a 44,1 kHz.

## Ejemplos con datos simulados

Estos scripts usan datos ficticios locales: no representan mediciones de ningún lugar
ni necesitan conexión a Internet. Cada uno imprime los valores antes de reproducirlos
en orden, con un segundo por fila. Requieren una salida de audio.

```powershell
uv run python examples\temperatura.py
uv run python examples\inflacion.py
uv run python examples\pobreza.py
```

- Temperatura: siete días de mínimas y máximas en °C; mínimas a la izquierda y máximas
  a la derecha. Ambas comparten la escala fija de -10 a 40 °C.
- Inflación: doce variaciones porcentuales mensuales ficticias, con escala fija de
  0 a 10 %. No representa un índice de precios acumulado.
- Pobreza: diez porcentajes anuales ficticios de población bajo la línea de pobreza,
  con escala fija de 0 a 100 %.

En todos, un valor mayor produce un tono más agudo. Los valores fuera de la escala
fija se limitan a sus extremos; puedes editar los datos de cada script para experimentar.

## Desarrollo y pruebas

Desde la raíz del repositorio:

```powershell
uv run python -m unittest discover -v
```

La suite usa `unittest` y se puede ejecutar con datos sintéticos, sin iniciar el ejemplo de mercado ni abrir el dispositivo de audio. Añade pruebas focalizadas en `tests/` cuando cambies el ciclo de vida de una fuente, el viewport, el mapeo o el renderizado. Consulta los README de los paquetes para sus contratos y ejemplos.

## Ejemplo de datos de mercado

`btc-test.py` muestra una composición con OHLCV de Binance, indicadores de TA-Lib y varias pistas. Ejecuta el script desde la raíz después de instalar todas las dependencias:

```powershell
uv run python btc-test.py
```

Este ejemplo requiere conectividad de red y una salida de audio. También requiere las dependencias de datos y análisis configuradas en el proyecto raíz, incluida TA-Lib. No es necesario para instalar ni probar los paquetes.

## Estado y límites actuales

- El proyecto genera audio a partir de datos; todavía no incluye una interfaz de gráficos visuales.
- La duración por fila y la frecuencia de muestreo de la capa de gráfico están fijadas actualmente en un segundo y 44,1 kHz.
- Los renderizadores pueden producir tonos y ajustar su frecuencia, volumen y paneo. `Track.is_continuous` mantiene una pista sonando con su último valor mientras espera nuevos datos.
- El soporte de reproducción depende de PyAudio y de la configuración local del dispositivo de audio.
- `btc-test.py` es un ejemplo de integración en vivo, no una prueba automatizada ni un servicio de producción.
