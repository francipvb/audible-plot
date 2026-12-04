# `audible-plot`

`audible-plot` converts data rows into audio streams. Its API combines a
source (`DataSource`), one or more tracks (`Track`), and renderers
(`DataRenderer`).

## Data flow

1. A `DataSource` maintains current data and notifies listeners when it starts,
   receives a row, or stops.
2. `AudibleChart` associates the source with named tracks.
3. Each track can map a row to a renderable value and convert it into audio.
4. `chart.viewport(offset, size, follow)` creates a stream over a segment of
   rows. `play()` starts the source, plays the audio, and stops the source when
   playback ends.

Available sources include `IterableDataSource`, which accepts a synchronous or
asynchronous iterable and optional initial data. `follow=None` follows new rows
when the viewport has no fixed size or uses a negative offset whose size equals
its distance from the end. Use `follow=True` or `follow=False` to override this.
`ChartViewport.reset()` replays rows the viewport has already received.

For a one-off read without an audio device, call
`chart.read_samples(frames, offset=0, size=None, follow=None)`. It creates and
starts a viewport, returns a stereo NumPy array with up to the requested number
of frames, and stops the source even if reading fails. Each call creates a new
viewport and may consume or stop its source; use `viewport.start()`,
`viewport.read(frames)`, and `viewport.stop()` for incremental reads. Live
sources may cause reads to block, and generated samples do not reproduce
hardware timing or reveal output-device underruns.

## Example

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
        name="Value",
        description="The value controls the frequency.",
        renderer=WaveformRenderer(
            waveform_type=WaveformType.SINE,
            frequency=FloatBounds(220.0, 880.0),
            mapper=scaler("value"),
        ),
    ),
)

chart.viewport(offset=0).play()
```

For example, `chart.read_samples(2 * 44100)` reads two seconds of audio without
playing it. Samples have shape `(frames, 2)` and contain `float64` values.

`scaler("value")` normalizes values observed in the source, and the frequency
range maps them to audible frequencies. Rows are played in order; the example
uses local data, but a source can deliver data asynchronously.

## Main API

- `DataSource[T]`: asynchronous interface for data and subscriptions.
- `IterableDataSource[T]`: source built from an iterable, with optional initial data.
- `Track[S, T]`: name, description, renderer, and optional mapper from `S` to `T`.
- `WaveformRenderer[T]`: generates sine, square, sawtooth, triangle, or silent waves.
- `TrendRenderer`, `PulseRenderer`, `ThresholdRenderer`, `RangeRenderer`,
  `CategoryRenderer`, `QuantizedNoteRenderer`, and `NoiseRenderer`: additional
  ways to represent values, changes, and events, described below.
- `MinMaxStrategy` and `FixedBoundsStrategy`: compute or fix bounds used by mappers.
- `scaler(key, strategy=None)`: extracts and normalizes a value using the bounds.
- `AudibleChart[T]` and `ChartViewport[T]`: configure tracks and produce a
  playable stream; the viewport accepts positive and negative offsets, a size,
  and a follow option.

See [`audible-streams`](../audible-streams/README.md) for stream composition
and reading.

## Additional renderers

All implement `DataRenderer`, support `.pan()`, `.volume()`, and `Track`, and
generate exactly the requested number of samples. Normalized mappers receive
`(context, row)` and can be built with `scaler`; their finite results are
clamped to 0–1. Extractors receive a row and return an unnormalized value.
Non-finite extractor or mapper results and invalid configurations are rejected;
each mapper is responsible for validating its own inputs.

| Renderer | Input and sound | Options and behavior |
| --- | --- | --- |
| `TrendRenderer(extract, change_range=10.0, frequency=FloatBounds(220.0, 880.0))` | Change between rows as a pitch sweep. | Rises or falls from the middle of the range; `change_range` defines the change that reaches an endpoint. Silent without a previous row or when unchanged. |
| `PulseRenderer(mapper, min_pulses=1, max_pulses=8, frequency=440.0, duty_cycle=0.4)` | A normalized value determines the number of pulses per row. | Rounds to the nearest integer, with ties rounded up. Short blocks cap the count at `max(1, num_samples // 2)`; zero samples produce empty audio. |
| `ThresholdRenderer(extract, threshold, entry_frequency=880.0, exit_frequency=440.0, duration=0.15)` | A short signal when crossing an upper threshold. | Entry: previous < threshold ≤ current; exit: current < threshold ≤ previous. `duration` is the fraction of the row occupied by the signal; the remainder is silent. No signal without a previous row. |
| `RangeRenderer(lower, upper, bounds, frequency=FloatBounds(220.0, 880.0), smooth=False)` | Two simultaneous tones: lower bound on the left and upper bound on the right. | Uses the same bounds strategy for both values and rejects inverted intervals. With `smooth=True`, preserves waveform phase between sequential renders and slides frequency over the first 2% of each row. The default fades each row independently. The interval does not imply statistical uncertainty. |
| `CategoryRenderer(extract, frequencies)` | The category selects a sine tone from a category-to-frequency mapping. | Unknown categories raise `ValueError`. |
| `QuantizedNoteRenderer(mapper, notes=...)` | A normalized value selects a note from an ordered list of frequencies in Hz. | Defaults to C major from C4 to C5; rounds to the nearest index, with ties rounded up. |
| `NoiseRenderer(mapper, seed=None)` | White noise whose amplitude depends on a normalized, independent uncertainty value. | With a non-negative integer seed, generates the same texture for blocks of the same size, even after reset; without a seed, repeatability is not guaranteed. |

Configured frequencies must be positive and below half of 44,100 Hz. The
viewport still fixes each row's duration at one second. Event renderers remain
silent while a continuous track waits for new data.

The smooth range mode keeps oscillator state, like `WaveformRenderer`; use a
separate renderer instance for independent playback streams.

For example, to signal crossings of a maximum temperature:

```python
from audible_plot import ThresholdRenderer, Track

alert = Track(
    name="Temperature alert",
    description="Entry into and exit from the 28 °C threshold",
    renderer=ThresholdRenderer(lambda row: row["maximum"], threshold=28.0),
)
```

The [workspace examples](../../README.md#simulated-data-examples) demonstrate
all seven renderers with fictional data.

## Development

From the workspace root:

```powershell
uv sync
uv run python -m unittest discover -v
```

Tests use local sources and do not require an audio device. When changing a
source or viewport, test both initial data notification and delivery of new
rows. For rendering changes, also verify the shape and values of the buffer.

## Known limitations

- The viewport plays one row per second at 44.1 kHz; these values are not yet configurable.
- Tracks marked `is_continuous=True` repeat their last value without waiting
  for new data once a row has been rendered. Before the first row, or without
  continuous tracks, reads may still block while the source is active.
- This is sonification, not an on-screen graphical visualization.
- Playback with `.play()` requires PyAudio and an available output device.
