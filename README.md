# Audible Plot

Audible Plot explores an alternative way to interpret data series: converting
their values and changes into sound. It is designed for sequential data, such
as market prices, and combines data sources and listeners, rendering tracks,
and audio streams.

The project is under development. `audible-streams` provides the audio
primitives, and `audible-plot` connects data sources to renderers. The chart
API is still evolving; see the known limitations below.

## Packages

- [`audible-plot`](packages/audible-plot/README.md): data sources, row and
  value mapping, bounds, and renderers that convert data into audio.
- [`audible-streams`](packages/audible-streams/README.md): audio buffers and
  streams, composition, volume and panning controls, and waveform generation.

The overall flow is:

```text
data source -> rows -> tracks and renderers -> mixed streams -> audio output
```

## Requirements

- Python 3.12 or later.
- [`uv`](https://docs.astral.sh/uv/).
- An audio output device and PyAudio's native requirements for playback.

To prepare the workspace, including the market example's dependencies, run:

```powershell
uv sync
```

## Minimal example

This example uses synthetic local data and does not need network access:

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
    [
        {"price": 100.0},
        {"price": 103.0},
        {"price": 98.0},
    ],
)

chart = AudibleChart(
    "Prices",
    source,
    price=Track(
        name="Price",
        description="Represent the price with a sine wave.",
        renderer=WaveformRenderer(
            waveform_type=WaveformType.SINE,
            frequency=FloatBounds(220.0, 880.0),
            mapper=scaler("price"),
        ),
    ),
)

chart.viewport(offset=0).play()
```

Playback requires an audio device. Each row currently generates one second of
audio at 44.1 kHz.

## Simulated data examples

These scripts use fictional local data: they do not represent measurements of
any real place and do not require Internet access. Each prints its values
before playing them in order, at one second per row. An audio output is required.

```powershell
uv run python examples\temperature.py
uv run python examples\inflation.py
uv run python examples\poverty.py
```

- Temperature: seven days of lows and highs in degrees Celsius, with lows on
  the left and highs on the right. Both share a fixed scale from -10 to 40 °C.
- Inflation: twelve fictional monthly percentage changes, on a fixed scale
  from 0 to 10%. This is not a cumulative price index.
- Poverty: ten fictional annual percentages of the population below the
  poverty line, on a fixed scale from 0 to 100%.

In all three, a higher value produces a higher pitch. Values outside the fixed
scale are clamped to its endpoints; edit the data in each script to experiment.

You can select alternative sonification modes without changing the original data:

```powershell
uv run python examples\temperature.py --mode trend
uv run python examples\temperature.py --mode threshold
uv run python examples\temperature.py --mode range
uv run python examples\inflation.py --mode pulses
uv run python examples\inflation.py --mode notes
uv run python examples\poverty.py --mode categories
uv run python examples\poverty.py --mode noise
```

Trend indicates the direction of change; threshold signals when the high
temperature reaches or falls below 28 °C; and range presents the low and high
in separate channels. The inflation modes represent the value with pulses or
musical notes. The poverty modes use fictional categories or noise whose
intensity represents simulated uncertainty independent of the percentage.
Without `--mode`, the original sound is preserved. The previous `--modo`
option and Spanish mode names remain supported.

Other examples **combine tracks** with the additional renderers:

```powershell
uv run python examples\air_quality.py
uv run python examples\transport.py
```

- Air quality: a stereo range of particle concentrations, a trend, an alert
  when crossing an illustrative threshold, and fictional uncertainty noise.
- Transport: delay pulses, occupancy notes, and tones for service status.
  The data is fictional and each row represents an hour.

All values and thresholds are illustrative, not measurements or
recommendations. Headphones make stereo tracks easier to distinguish.

### Individual renderer examples

Each script focuses on one renderer, prints its fictional data, and plays one
second per row. Like the other examples, these require audio output.

```powershell
uv run python examples\tide_trend.py
uv run python examples\network_pulses.py
uv run python examples\moving_averages_threshold.py
uv run python examples\rainfall_range.py
uv run python examples\weather_categories.py
uv run python examples\electricity_notes.py
uv run python examples\sensor_noise.py
```

- `TrendRenderer`: changes in tidal level; the first value and unchanged
  values are silent.
- `PulseRenderer`: network traffic from 0 to 100 Mbps, with 1 to 6 pulses per row.
- `ThresholdRenderer`: difference between 2- and 3-period moving averages;
  signals when the fast average crosses the slow average in either direction.
  The first row and rows without crossings are silent.
- `RangeRenderer`: forecast rainfall interval, minimum on the left and maximum
  on the right, on a scale from 0 to 40 mm.
- `CategoryRenderer`: weather conditions associated with distinct tones.
- `QuantizedNoteRenderer`: electricity consumption from 0 to 100 kWh mapped
  to four ascending notes.
- `NoiseRenderer`: normalized sensor uncertainty, independent of a measurement;
  zero produces silence and greater uncertainty increases the noise amplitude.

### Live viewport example

```powershell
uv run python examples\realtime_viewport.py
```

This example plays a fictional sensor's initial reading, then prints and plays
new readings until interrupted with Ctrl+C. Updates arrive after random delays
between 0.5 and 2 seconds. The printed `duration` field is metadata; it does not
determine the next delay or change the viewport's one-second audio row. Higher
values produce higher pitches; a continuous track holds the last value between
readings. It runs locally without network access and requires an audio device.

Once a continuous track has a value, the viewport generates its audio without
waiting for the next update. Reads can still block before the first value or
when no track is continuous. Each row generates one second of audio, so faster
updates can accumulate a playback backlog.

## Development and testing

From the repository root:

```powershell
uv run python -m unittest discover -v
```

The suite uses `unittest` and synthetic data; it does not access live market
data or open an audio device. Add focused tests in `tests/` when changing a
source's lifecycle, the viewport, mapping, or rendering. See the package
READMEs for contracts and examples.

## Market data example

`examples\binance_btc_indicators.py` downloads recent BTC/USDT spot OHLCV
candles from Binance through CCXT and calculates indicators with pandas and
TA-Lib. Run it from the root after installing the workspace dependencies:

```powershell
uv run python examples\binance_btc_indicators.py
```

It fetches up to 120 30-minute candles, calculates indicators using earlier
candles for warm-up, and plays up to the last 24 candles at one second each.
Timestamps are candle opening times in UTC. The latest candle may still be
forming, so its close and indicators can change. This is a one-time snapshot,
not a live feed. The script does not check for gaps in the returned candles;
empty data, non-finite OHLCV values, insufficient indicator data and network
errors are reported.

- Bollinger bands use a 20-period simple moving average and two standard
  deviations. The left-panned track plays 330, 440, 550, or 660 Hz when the
  close is below the lower band, in the lower half, in the upper half, or
  above the upper band, respectively. Equality with the middle or upper band
  belongs to the upper half; equality with the lower band belongs to the
  lower half unless it also equals the middle.
- RSI(14) maps the 0–100 range to eight ascending notes on the right.
- A centered alert sounds at 1046.5 Hz when the MACD(12,26,9) histogram
  crosses from negative to nonnegative, and at 783.99 Hz when it falls below
  zero. The first played candle has no crossing alert.

The script prints each candle's close and indicator values before playback.
It requires network access and audio output, but no exchange credentials.
Indicators are illustrative, not trading advice.

## Current status and limitations

- The project generates audio from data; it does not yet include a visual chart UI.
- A chart owns one source and runner; its viewports share data but compute
  their own bounds. For manual viewport reads, stop the chart explicitly after
  stopping the viewports.
- Chart row duration and sample rate are currently fixed at one second and
  44.1 kHz.
- Renderers can produce tones and adjust their frequency, volume, and panning.
  `Track.is_continuous` keeps a track sounding with its last value while
  waiting for new data.
- Playback support depends on PyAudio and the local audio device configuration.
- The Binance example is a historical integration example, not a production
  trading service.
