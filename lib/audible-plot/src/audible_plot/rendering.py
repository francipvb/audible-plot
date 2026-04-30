# pyright: strict
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum
from typing import Callable, Literal, cast

import numpy

from .range import Bounds, ValueBounds
from .typing import AudioBuffer

_VOLUME_BOUNDS = ValueBounds(0.0, 1.0)
_PAN_BOUNDS = ValueBounds(-1.0, 1.0)


@dataclass(frozen=True, slots=True)
class RenderParams[T]:
    """Parámetros para renderizar datos en una gráfica audible."""

    value: T
    bounds: Bounds[T]


class DataRenderer[T](ABC):
    """Clase base para renderizar datos en un formato específico."""

    @abstractmethod
    def render(
        self,
        duration: float,
        sample_rate: int,
        current: RenderParams[T],
        previous: RenderParams[T] | None = None,
    ) -> AudioBuffer:
        """Renderiza los datos. Este método debe ser implementado por las subclases."""
        raise NotImplementedError

    def map_from[R](
        self, mapper: Callable[[RenderParams[R]], RenderParams[T]]
    ) -> DataRenderer[R]:
        return MappedRenderer(self, mapper)

    def pan(
        self,
        pan: Callable[[T], float] | float | None = None,
        slide_time: float = 0.1,
    ) -> DataRenderer[T]:
        return PanRenderer(self, pan, slide_time)


class WaveformType(StrEnum):
    """Tipos de formas de onda disponibles para renderizar."""

    SINE = "sine"
    SQUARE = "square"
    SAWTOOTH = "sawtooth"
    TRIANGLE = "triangle"
    SILENCE = "silence"


class WaveformRenderer[T](DataRenderer[T]):
    """Renderizador de forma de onda que convierte un valor numérico en una forma de onda representada como un array de numpy."""

    def __init__(
        self,
        waveform_type: WaveformType,
        frequency: ValueBounds | float,
        mapper: Callable[[T], float] | None = None,
        slide_duration: float = 0.2,
    ):
        super().__init__()
        self._generator = WaveformGenerator(waveform_type)
        self._slide_duration = slide_duration
        self._frequency = frequency
        self._mapper = mapper

    def render(
        self,
        duration: float,
        sample_rate: int,
        current: RenderParams[T],
        previous: RenderParams[T] | None = None,
    ) -> AudioBuffer:
        current_frequency = self._map_frequency(current.value, current.bounds)
        if previous is not None:
            slide_duration = self._slide_duration * duration
            previous_frequency = self._map_frequency(previous.value, previous.bounds)
            slide_buffer = self._generator.generate(
                duration=slide_duration,
                sample_rate=sample_rate,
                f_start=previous_frequency,
                f_end=current_frequency,
            )
            main_buffer = self._generator.generate(
                duration=duration - slide_duration,
                sample_rate=sample_rate,
                f_start=current_frequency,
            )
        else:
            slide_buffer = numpy.ndarray((0,), dtype=numpy.float32)
            main_buffer = self._generator.generate(
                duration, sample_rate, current_frequency
            )
        main_buffer = numpy.concatenate([slide_buffer, main_buffer])
        return cast(
            numpy.ndarray[tuple[int, Literal[2]], numpy.dtypes.Float32DType],
            numpy.column_stack([main_buffer, main_buffer]),
        )

    def _map_frequency(self, value: T, bounds: Bounds[T]) -> float:
        """Convierte un valor numérico en una frecuencia dentro de los límites especificados."""
        if isinstance(self._frequency, float | int):
            # Frecuencia constante especificada, solo devolvemos.
            return float(self._frequency)
        if self._mapper is None:
            freq = self._frequency.equivalence(bounds.map(value))
        else:
            freq = self._mapper(value)

        return self._frequency.clamp(freq)


class WaveformGenerator:
    """Generador de formas de onda que produce un array de numpy con la forma de onda correspondiente a un valor numérico."""

    def __init__(self, waveform_type: WaveformType):
        self._waveform_type = waveform_type
        self._time = 0
        self._phase = 0.0

    def generate(
        self,
        duration: float,
        sample_rate: int,
        f_start: float,
        f_end: float | None = None,
    ) -> numpy.ndarray[tuple[int], numpy.dtypes.Float64DType]:
        num_samples = int(round(sample_rate * duration))
        if num_samples <= 0:
            return cast(
                numpy.ndarray[tuple[int], numpy.dtypes.Float64DType], numpy.zeros(0)
            )
        if self._waveform_type == WaveformType.SILENCE:
            return cast(
                numpy.ndarray[tuple[int], numpy.dtypes.Float64DType],
                numpy.zeros(num_samples),
            )
        if f_end is not None:
            frequencies = numpy.linspace(f_start, f_end, num_samples)
        else:
            frequencies = numpy.full(num_samples, f_start)

        path = (2 * numpy.pi * frequencies) / sample_rate
        phases = numpy.cumsum(path) + self._phase

        if self._waveform_type == WaveformType.SINE:
            waveform = numpy.sin(phases)
        elif self._waveform_type == WaveformType.SQUARE:
            waveform = numpy.sign(numpy.sin(phases))
        elif self._waveform_type == WaveformType.SAWTOOTH:
            waveform = 2 * (
                phases / (2 * numpy.pi) - numpy.floor(0.5 + phases / (2 * numpy.pi))
            )
        elif self._waveform_type == WaveformType.TRIANGLE:
            normalyzed_phases = phases / (2 * numpy.pi)
            sawtooth_wave = 2 * (
                normalyzed_phases - numpy.floor(0.5 + normalyzed_phases)
            )
            waveform = 2 * numpy.abs(sawtooth_wave) - 1
        else:
            raise ValueError(
                f"Tipo de forma de onda no soportado: {self._waveform_type}"
            )
        self._phase = phases[-1] % (2 * numpy.pi)
        self._time += duration
        return cast(numpy.ndarray[tuple[int], numpy.dtypes.Float64DType], waveform)


class MappedRenderer[T, R](DataRenderer[T]):
    """Configuración para un renderizador de datos, que incluye el tipo de renderizador y sus parámetros."""

    def __init__(
        self,
        renderer: DataRenderer[R],
        mapper: Callable[[RenderParams[T]], RenderParams[R]],
    ) -> None:
        super().__init__()
        self._renderer = renderer
        self._mapper = mapper

    def render(
        self,
        duration: float,
        sample_rate: int,
        current: RenderParams[T],
        previous: RenderParams[T] | None = None,
    ) -> AudioBuffer:
        return self._renderer.render(
            duration,
            sample_rate,
            self._mapper(current),
            self._mapper(previous) if previous is not None else None,
        )


class CompositeRenderer[T](DataRenderer[T]):
    """Renderizador compuesto que combina múltiples renderizadores de datos en uno solo."""

    def __init__(self, renderers: list[DataRenderer[T]]):
        self._renderers = renderers

    def render(
        self,
        duration: float,
        sample_rate: int,
        current: RenderParams[T],
        previous: RenderParams[T] | None = None,
    ) -> AudioBuffer:
        buffers = [
            renderer.render(duration, sample_rate, current, previous)
            for renderer in self._renderers
        ]
        return numpy.sum(buffers, axis=0) / len(self._renderers)


class PanRenderer[T](DataRenderer[T]):
    """Un renderer que mapea un valor con el paneo del sonido."""

    def __init__(
        self,
        renderer: DataRenderer[T],
        pan: Callable[[T], float] | float | None = None,
        slide_time: float = 0.1,
    ):
        super().__init__()
        if slide_time > 1.0 or slide_time < 0.0:
            raise ValueError(
                "El parámetro `slide?time` tiene que estar en un rango entre `0.0` y `1.0`."
            )

        if isinstance(pan, int | float) and (pan > 1.0 or pan < -1.0):
            raise ValueError("El parámetro `pan` debe estar en el rango `1.0:1.0`.")

        self._renderer = renderer
        self._pan = pan
        self._slide_time = slide_time

    def _map_pan(self, value: T, bounds: Bounds[T]) -> float:
        pan_bounds = ValueBounds(-1.0, 1.0)
        if isinstance(self._pan, float | int):
            return float(self._pan)
        if callable(self._pan):
            pan = self._pan(value)
            return pan_bounds.clamp(pan)

        return pan_bounds.equivalence(bounds.map(value))

    def render(
        self,
        duration: float,
        sample_rate: int,
        current: RenderParams[T],
        previous: RenderParams[T] | None = None,
    ) -> AudioBuffer:
        slide_duration = duration * self._slide_time
        slide_frames = int(slide_duration * sample_rate)
        duration_frames = int(duration * sample_rate)
        inner = self._renderer.render(duration, sample_rate, current, previous)
        left, right = inner[:, 0], inner[:, 1]
        current_pan = self._map_pan(current.value, current.bounds)
        if previous is not None and slide_frames > 0:
            previous_pan = self._map_pan(previous.value, previous.bounds)
            sliding_pan = numpy.linspace(previous_pan, current_pan, slide_frames)
            current_pan_array = numpy.full(duration_frames - slide_frames, current_pan)
            pan = numpy.concatenate([sliding_pan, current_pan_array])
        else:
            pan = numpy.full(duration_frames, current_pan)

        buffer = numpy.column_stack(
            [
                left * numpy.cos((1 + pan) * numpy.pi / 4),
                right * numpy.sin((1 + pan) * numpy.pi / 4),
            ]
        )

        return cast(AudioBuffer, buffer)


class VolumeRenderer[T](DataRenderer[T]):
    def __init__(
        self,
        renderer: DataRenderer[T],
        volume: Callable[[T], float] | float | None = None,
        slide_time: float = 0.0,
    ):
        super().__init__()
        self._renderer = renderer
        self._volume = volume
        self._slide_time = slide_time

    def render(
        self,
        duration: float,
        sample_rate: int,
        current: RenderParams[T],
        previous: RenderParams[T] | None = None,
    ) -> AudioBuffer:
        duration_samples = int(duration * sample_rate)
        slide_duration = duration * self._slide_time
        slide_samples = int(sample_rate * slide_duration)
        inner = self._renderer.render(duration, sample_rate, current, previous)
        current_volume = self._map_volume(current.value, current.bounds)
        if previous is not None:
            previous_volume = self._map_volume(previous.value, previous.bounds)
            sliding_volume = numpy.linspace(
                start=previous_volume,
                stop=current_volume,
                num=slide_samples,
            )
            volume = numpy.concatenate(
                [
                    sliding_volume,
                    numpy.full(duration_samples - slide_samples, current_volume),
                ]
            )
        else:
            volume = numpy.full(duration_samples, current_volume)

        return cast(AudioBuffer, inner * volume)

    def _map_volume(self, value: T, bounds: Bounds[T]) -> float:
        if isinstance(self._volume, int | float):
            return self._volume

        if self._volume is None:
            volume = bounds.map(value)
        elif callable(self._volume):
            volume = self._volume(value)
        else:
            raise ValueError("El volumen configurado en el renderer es inválido.")

        return _VOLUME_BOUNDS.clamp(volume)
