"""Renderers for changes, events and alternative representations of data."""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Mapping, Sequence

import numpy
from audible_streams import (
    AudioStream,
    MixAudioStream,
    MonoAudioChunk,
    WaveformGenerator,
    WaveformType,
)
from audible_streams.constants import SAMPLE_RATE

from .range import BoundsStrategy, FloatBounds
from .rendering import DataRenderer, FloatMapper, RenderContext, WaveformRenderer


def _samples(num_samples: int) -> int:
    if not isinstance(num_samples, int) or num_samples < 0:
        raise ValueError("num_samples must be a non-negative integer.")
    return num_samples


def _finite(value: float, name: str) -> float:
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite.")
    return value


def _frequency(value: float) -> float:
    value = _finite(value, "frequency")
    if not 0 < value < SAMPLE_RATE / 2:
        raise ValueError("frequency must be positive and below the Nyquist frequency.")
    return value


def _frequencies(bounds: FloatBounds) -> FloatBounds:
    _frequency(bounds.min)
    _frequency(bounds.max)
    return bounds


def _normal(value: float) -> float:
    return min(1.0, max(0.0, _finite(value, "normalized value")))


def _tone(num_samples: int, start: float, end: float | None = None) -> numpy.ndarray:
    stream = WaveformGenerator().chunk(WaveformType.SINE, num_samples, start, end)
    return stream.read(num_samples)[:, 0]


def _fade(signal: numpy.ndarray) -> numpy.ndarray:
    fade_samples = min(int(SAMPLE_RATE * 0.005), len(signal) // 2)
    if fade_samples:
        ramp = numpy.linspace(0.0, 1.0, fade_samples)
        signal[:fade_samples] *= ramp
        signal[-fade_samples:] *= ramp[::-1]
    return signal


def _chunk(signal: numpy.ndarray) -> AudioStream:
    return MonoAudioChunk(signal)


class TrendRenderer[T](DataRenderer[T]):
    """Render a change as a rising or falling sweep; no change is silent."""

    def __init__(
        self,
        extract: Callable[[T], float],
        *,
        change_range: float = 10.0,
        frequency: FloatBounds | None = None,
    ) -> None:
        self._extract = extract
        self._change_range = _finite(change_range, "change_range")
        if self._change_range <= 0:
            raise ValueError("change_range must be positive.")
        self._frequency = _frequencies(frequency or FloatBounds(220.0, 880.0))

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        n = _samples(num_samples)
        value = _finite(self._extract(current), "current value")
        if previous is None:
            return _chunk(numpy.zeros(n))
        old = _finite(self._extract(previous), "previous value")
        delta = value - old
        if not math.isfinite(delta):
            raise ValueError("change must be finite.")
        if delta == 0:
            return _chunk(numpy.zeros(n))
        middle = (self._frequency.min + self._frequency.max) / 2
        amount = min(abs(delta) / self._change_range, 1.0)
        end = middle + math.copysign(amount * self._frequency.range / 2, delta)
        return _chunk(_fade(_tone(n, middle, end)))


class PulseRenderer[T](DataRenderer[T]):
    """Map a normalized value to a bounded number of pulses per row."""

    def __init__(
        self,
        mapper: FloatMapper[T],
        *,
        min_pulses: int = 1,
        max_pulses: int = 8,
        frequency: float = 440.0,
        duty_cycle: float = 0.4,
    ) -> None:
        if (
            not isinstance(min_pulses, int)
            or not isinstance(max_pulses, int)
            or min_pulses < 1
            or max_pulses < min_pulses
        ):
            raise ValueError(
                "pulse limits must be integers with 1 <= min_pulses <= max_pulses."
            )
        duty_cycle = _finite(duty_cycle, "duty_cycle")
        if not 0 < duty_cycle < 1:
            raise ValueError("duty_cycle must be between 0 and 1.")
        self._mapper = mapper
        self._min = min_pulses
        self._max = max_pulses
        self._frequency = _frequency(frequency)
        self._duty = duty_cycle

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        n = _samples(num_samples)
        value = _normal(self._mapper(context, current))
        count = self._min + math.floor(value * (self._max - self._min) + 0.5)
        if n == 0:
            return _chunk(numpy.zeros(0))
        count = min(count, max(1, n // 2))
        signal = numpy.zeros(n)
        for i in range(count):
            start = i * n // count
            end = (i + 1) * n // count
            length = max(1, math.floor((end - start) * self._duty))
            signal[start : start + length] = _fade(_tone(length, self._frequency))
        return _chunk(signal)


class ThresholdRenderer[T](DataRenderer[T]):
    """Signal entry into and exit from values at or above a threshold."""

    def __init__(
        self,
        extract: Callable[[T], float],
        threshold: float,
        *,
        entry_frequency: float = 880.0,
        exit_frequency: float = 440.0,
        duration: float = 0.15,
    ) -> None:
        self._extract = extract
        self._threshold = _finite(threshold, "threshold")
        self._entry = _frequency(entry_frequency)
        self._exit = _frequency(exit_frequency)
        self._duration = _finite(duration, "duration")
        if not 0 < self._duration <= 1:
            raise ValueError("duration must be a fraction in (0, 1].")
        if self._entry == self._exit:
            raise ValueError("entry and exit frequencies must differ.")

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        n = _samples(num_samples)
        value = _finite(self._extract(current), "current value")
        signal = numpy.zeros(n)
        if previous is not None:
            old = _finite(self._extract(previous), "previous value")
            entering = old < self._threshold <= value
            exiting = value < self._threshold <= old
            if entering or exiting:
                length = min(n, math.ceil(n * self._duration))
                signal[:length] = _fade(
                    _tone(length, self._entry if entering else self._exit)
                )
        return _chunk(signal)


class RangeRenderer[T](DataRenderer[T]):
    """Represent a range with its lower tone on the left and upper tone on the right."""

    def __init__(
        self,
        lower: Callable[[T], float],
        upper: Callable[[T], float],
        bounds: BoundsStrategy[T, FloatBounds],
        *,
        frequency: FloatBounds | None = None,
        smooth: bool = False,
    ) -> None:
        self._lower = lower
        self._upper = upper
        self._bounds = bounds
        self._frequency = _frequencies(frequency or FloatBounds(220.0, 880.0))
        self._smooth = smooth
        self._smooth_tones = (
            (
                WaveformRenderer[float](WaveformType.SINE, self._frequency, slide_duration=0.02),
                WaveformRenderer[float](WaveformType.SINE, self._frequency, slide_duration=0.02),
            )
            if smooth
            else None
        )

    def for_session(self) -> DataRenderer[T]:
        return RangeRenderer(
            self._lower, self._upper, self._bounds,
            frequency=self._frequency, smooth=self._smooth,
        )

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        n = _samples(num_samples)
        lower = _finite(self._lower(current), "lower value")
        upper = _finite(self._upper(current), "upper value")
        if lower > upper:
            raise ValueError("lower value must not exceed upper value.")
        bounds = context.get_bounds(self._bounds)
        _finite(bounds.min, "bounds minimum")
        _finite(bounds.max, "bounds maximum")
        if bounds.min > bounds.max:
            raise ValueError("bounds minimum must not exceed maximum.")
        low_value = _normal(bounds.map(lower))
        high_value = _normal(bounds.map(upper))
        if self._smooth_tones is not None:
            low_previous = high_previous = None
            if previous is not None:
                previous_lower = _finite(self._lower(previous), "previous lower value")
                previous_upper = _finite(self._upper(previous), "previous upper value")
                if previous_lower > previous_upper:
                    raise ValueError("previous lower value must not exceed upper value.")
                low_previous = _normal(bounds.map(previous_lower))
                high_previous = _normal(bounds.map(previous_upper))
            low_tone, high_tone = self._smooth_tones
            return MixAudioStream(
                low_tone.render(context, n, low_value, low_previous).pan(-1.0),
                high_tone.render(context, n, high_value, high_previous).pan(1.0),
            )

        low_frequency = self._frequency.equivalence(low_value)
        high_frequency = self._frequency.equivalence(high_value)
        return MixAudioStream(
            _chunk(_fade(_tone(n, low_frequency))).pan(-1.0),
            _chunk(_fade(_tone(n, high_frequency))).pan(1.0),
        )


class CategoryRenderer[T, K: Hashable](DataRenderer[T]):
    """Map categories to explicit sine-tone frequencies."""

    def __init__(
        self, extract: Callable[[T], K], frequencies: Mapping[K, float]
    ) -> None:
        if not frequencies:
            raise ValueError("frequencies must not be empty.")
        self._extract = extract
        self._frequencies = {
            key: _frequency(value) for key, value in frequencies.items()
        }

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        n = _samples(num_samples)
        category = self._extract(current)
        if category not in self._frequencies:
            raise ValueError(f"Unknown category: {category!r}.")
        return _chunk(_fade(_tone(n, self._frequencies[category])))


class QuantizedNoteRenderer[T](DataRenderer[T]):
    """Map a normalized value to the nearest note in an ordered scale."""

    def __init__(
        self,
        mapper: FloatMapper[T],
        *,
        notes: Sequence[float] = (
            261.63,
            293.66,
            329.63,
            349.23,
            392.0,
            440.0,
            493.88,
            523.25,
        ),
    ) -> None:
        if not notes:
            raise ValueError("notes must not be empty.")
        self._mapper = mapper
        self._notes = tuple(_frequency(note) for note in notes)
        if any(a >= b for a, b in zip(self._notes, self._notes[1:])):
            raise ValueError("notes must be strictly increasing.")

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        n = _samples(num_samples)
        value = _normal(self._mapper(context, current))
        index = math.floor(value * (len(self._notes) - 1) + 0.5)
        return _chunk(_fade(_tone(n, self._notes[index])))


class NoiseRenderer[T](DataRenderer[T]):
    """Render normalized uncertainty as white-noise amplitude."""

    def __init__(self, mapper: FloatMapper[T], *, seed: int | None = None) -> None:
        if seed is not None and (not isinstance(seed, int) or seed < 0):
            raise ValueError("seed must be a non-negative integer or None.")
        self._mapper = mapper
        self._seed = seed

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        n = _samples(num_samples)
        intensity = _normal(self._mapper(context, current))
        signal = numpy.random.default_rng(self._seed).uniform(-intensity, intensity, n)
        return _chunk(_fade(signal))
