# `audible-streams`

`audible-streams` provides primitives for creating and consuming audio as
stereo `float64` blocks. A stream is read by frame count and can be composed
with other streams.

## Generate and read a waveform

```python
from audible_streams import WaveformGenerator, WaveformType

tone = WaveformGenerator().chunk(
    waveform=WaveformType.SINE,
    samples=44100,
    f_start=440.0,
)
buffer = tone.read(1024)
print(buffer.shape)  # (1024, 2): stereo frames
```

`WaveformGenerator.chunk()` creates a waveform evaluated when read. Available
types are `SINE`, `SQUARE`, `SAWTOOTH`, `TRIANGLE`, and `SILENCE`.

## Compose and transform

```python
from audible_streams import WaveformGenerator, WaveformType

generator = WaveformGenerator()
left = generator.chunk(WaveformType.SINE, 44100, 440.0).pan(-0.5).volume(0.25)
right = generator.chunk(WaveformType.TRIANGLE, 44100, 660.0).pan(0.5).volume(0.25)

(left + right).play()
```

- `stream + other` mixes streams concurrently.
- `stream | other` concatenates streams in sequence.
- `.pan(value)` controls the stereo position and `.volume(value)` adjusts amplitude.
- `stream.read(frames)` returns up to that many frames as a stereo array.

Mixing averages the buffers to help avoid clipping. `play()` opens an output
through PyAudio; automated tests should read buffers and check their shapes and
values without calling `play()`.

## Main types

- `AudioStream`: reading and playback interface.
- `AudioChunk`, `MonoAudioChunk`, and `WritableAudioChunk`: buffer-backed streams.
- `ConcatAudioStream`, `MixAudioStream`, and `GeneratedAudioStream`: composition
  and generation.
- `WaveformGenerator` and `WaveformType`: waveform synthesis.

## Development and requirements

From the workspace root:

```powershell
uv sync
uv run python -m unittest discover -v
```

The package requires Python 3.12 or later, NumPy, and PyAudio. Audible output
also requires a configured and available audio device. Workspace tests should
not depend on hardware.

`AudioStream.play()` currently outputs two channels at 44.1 kHz.
