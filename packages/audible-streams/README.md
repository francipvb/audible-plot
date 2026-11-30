# `audible-streams`

`audible-streams` ofrece primitivas para crear y consumir audio como bloques estéreo de `float64`. Un stream se lee por cantidad de frames y se puede componer con otros streams.

## Generar y leer una onda

```python
from audible_streams import WaveformGenerator, WaveformType

tone = WaveformGenerator().chunk(
    waveform=WaveformType.SINE,
    samples=44100,
    f_start=440.0,
)
buffer = tone.read(1024)
print(buffer.shape)  # (1024, 2): frames estéreo
```

`WaveformGenerator.chunk()` crea una onda evaluada al leerla. Los tipos disponibles son `SINE`, `SQUARE`, `SAWTOOTH`, `TRIANGLE` y `SILENCE`.

## Componer y transformar

```python
from audible_streams import WaveformGenerator, WaveformType

generator = WaveformGenerator()
left = generator.chunk(WaveformType.SINE, 44100, 440.0).pan(-0.5).volume(0.25)
right = generator.chunk(WaveformType.TRIANGLE, 44100, 660.0).pan(0.5).volume(0.25)

(left + right).play()
```

- `stream + other` mezcla streams concurrentemente.
- `stream | other` concatena streams en secuencia.
- `.pan(value)` controla la posición estéreo y `.volume(value)` ajusta amplitud.
- `stream.read(frames)` devuelve hasta esa cantidad de frames como un array estéreo.

La mezcla promedia los buffers para ayudar a evitar clipping. `play()` abre la salida mediante PyAudio; para pruebas automatizadas conviene leer buffers y comprobar sus dimensiones/valores sin llamar a `play()`.

## Tipos principales

- `AudioStream`: interfaz de lectura y reproducción.
- `AudioChunk`, `MonoAudioChunk` y `WritableAudioChunk`: streams respaldados por buffers.
- `ConcatAudioStream`, `MixAudioStream` y `GeneratedAudioStream`: composición y generación.
- `WaveformGenerator` y `WaveformType`: síntesis de formas de onda.

## Desarrollo y requisitos

Desde la raíz del workspace:

```powershell
uv sync
uv run python -m unittest discover -v
```

El paquete requiere Python 3.12 o posterior, NumPy y PyAudio. La salida audible requiere además un dispositivo de audio configurado y disponible. Los tests del workspace no deben depender de hardware.

La frecuencia de salida de `AudioStream.play()` es actualmente 44,1 kHz y dos canales.