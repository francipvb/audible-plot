# pyright: strict
from __future__ import annotations

import math
import warnings
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable

import numpy
from audible_streams import AudioStream, MixAudioStream, WaveformGenerator, WaveformType

from .range import Bounds, BoundsStrategy, FloatBounds

_VOLUME_BOUNDS = FloatBounds(0.0, 1.0)
_ALLOWED_RANGE_BOUNDS = FloatBounds(0.0, 1.0)
_PAN_BOUNDS = FloatBounds(min=-1.0, max=1.0)

type FloatMapper[T] = Callable[[RenderContext, T], float]


class RendererWarning(UserWarning):
    pass


@runtime_checkable
class RenderContext(Protocol):
    """A render context holds contextual data related to the rendering process."""

    def get_bounds[B: Bounds[Any]](self, strategy: BoundsStrategy[Any, B]) -> B: ...


type WaveformTypeCallback[T] = Callable[[T], WaveformType]


class DataRenderer[T](ABC):
    """Base class for rendering data into a specific format."""

    def for_session(self) -> DataRenderer[T]:
        """Return a renderer for an independent playback session."""
        return self

    @abstractmethod
    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        """Render the data. Subclasses must implement this method."""
        raise NotImplementedError

    def map_from[R](self, mapper: Callable[[R], T]) -> DataRenderer[R]:
        return MappedRenderer(self, mapper)

    def pan(
        self,
        pan: FloatMapper[T] | float | None = None,
        slide_time: float = 0.1,
    ) -> DataRenderer[T]:
        return PanRenderer(self, pan, slide_time)

    def volume(
        self,
        volume: FloatMapper[T] | float,
        slide_time: float = 0.0,
    ) -> DataRenderer[T]:
        return VolumeRenderer(self, volume, slide_time)


class WaveformRenderer[T](DataRenderer[T]):
    """Convert a numeric value into a waveform represented by a NumPy array."""

    def __init__(
        self,
        waveform_type: WaveformType | WaveformTypeCallback[T],
        frequency: FloatBounds | float,
        mapper: FloatMapper[T] | None = None,
        slide_duration: float = 0.2,
    ):
        if isinstance(frequency, float | int) and mapper is not None:
            warnings.warn(
                "Mapper won't be used because a constant frequency was specified.",
                RendererWarning,
                stacklevel=2,
            )

        super().__init__()
        self._generator = WaveformGenerator()
        self._slide_duration = slide_duration
        self._frequency = frequency
        self._waveform_type = waveform_type
        self._mapper = mapper

    def for_session(self) -> DataRenderer[T]:
        return WaveformRenderer(
            self._waveform_type, self._frequency, self._mapper, self._slide_duration
        )

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        waveform_type = (
            self._waveform_type(current)
            if callable(self._waveform_type)
            else self._waveform_type
        )
        current_frequency = self._map_frequency(context, current)
        if previous is not None:
            slide_samples = math.ceil(self._slide_duration * num_samples)
            previous_frequency = self._map_frequency(context, previous)
            slide_buffer = self._generator.chunk(
                waveform=waveform_type,
                samples=slide_samples,
                f_start=previous_frequency,
                f_end=current_frequency,
            )
            main_buffer = self._generator.chunk(
                waveform=waveform_type,
                samples=num_samples - slide_samples,
                f_start=current_frequency,
            )
            return slide_buffer | main_buffer
        else:
            main_buffer = self._generator.chunk(
                waveform=waveform_type,
                samples=num_samples,
                f_start=current_frequency,
            )
            return main_buffer

    def _map_frequency(self, context: RenderContext, value: T) -> float:
        """Convert a numeric value to a frequency within the specified bounds."""
        if isinstance(self._frequency, float | int):
            return self._frequency

        f_value = 0.0
        match value:
            case float(x) | int(x):
                if self._mapper is not None:
                    f_value = self._mapper(context, x)
                else:
                    f_value = x
            case _ as other:
                if self._mapper is None:
                    raise TypeError("Mapper callback is `None` for `WaveformRenderer`.")
                f_value = self._mapper(context, other)

        return self._frequency.equivalence(f_value)


class MappedRenderer[T, R](DataRenderer[T]):
    """Wrap a data renderer with a mapper for its input."""

    def __init__(
        self,
        renderer: DataRenderer[R],
        mapper: Callable[[T], R],
    ) -> None:
        super().__init__()
        self._renderer = renderer
        self._mapper = mapper

    def for_session(self) -> DataRenderer[T]:
        return MappedRenderer(self._renderer.for_session(), self._mapper)

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        return self._renderer.render(
            context,
            num_samples,
            self._mapper(current),
            self._mapper(previous) if previous is not None else None,
        )


class CompositeRenderer[T](DataRenderer[T]):
    """Combine multiple data renderers into one."""

    def __init__(self, *renderers: DataRenderer[T]):
        self._renderers = renderers

    def for_session(self) -> DataRenderer[T]:
        return CompositeRenderer(*(renderer.for_session() for renderer in self._renderers))

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        buffers = [
            renderer.render(context, num_samples, current, previous)
            for renderer in self._renderers
        ]
        return MixAudioStream(*buffers)


class PanRenderer[T](DataRenderer[T]):
    """A renderer that maps a value to audio panning."""

    def __init__(
        self,
        renderer: DataRenderer[T],
        pan: FloatMapper[T] | float | None = None,
        slide_time: float = 0.1,
    ):
        if slide_time > 1.0 or slide_time < 0.0:
            raise ValueError(
                "El parámetro `slide?time` tiene que estar en un rango entre `0.0` y `1.0`."
            )

        if isinstance(pan, int | float) and (pan > 1.0 or pan < -1.0):
            raise ValueError("El parámetro `pan` debe estar en el rango `1.0:1.0`.")

        super().__init__()

        self._renderer = renderer
        self._pan = pan
        self._slide_time = slide_time

    def for_session(self) -> DataRenderer[T]:
        return PanRenderer(self._renderer.for_session(), self._pan, self._slide_time)

    def _map_pan(self, context: RenderContext, value: T) -> float:
        if isinstance(self._pan, float | int):
            return self._pan
        f_value = 0.0
        match value:
            case float(x) | int(x):
                if self._pan is None:
                    f_value = x
                else:
                    f_value = self._pan(context, x)
            case _ as x:
                if self._pan is None:
                    raise TypeError("Pan mapper is required for non numeric values.")
                f_value = self._pan(context, x)

        return _PAN_BOUNDS.equivalence(f_value)

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        buffer = self._renderer.render(context, num_samples, current, previous)
        pan = None
        if previous is not None:
            pan_frames = math.ceil(num_samples * self._slide_time)
            pan = self._map_pan(context, previous)
            pan_end = self._map_pan(context, current)
            pan = (
                numpy.linspace(pan, pan_end, pan_frames, endpoint=True)
                if pan_frames
                else pan_end
            )
        else:
            pan = self._map_pan(context, current)
        return buffer.pan(pan)


class VolumeRenderer[T](DataRenderer[T]):
    def __init__(
        self,
        renderer: DataRenderer[T],
        volume: FloatMapper[T] | float,
        slide_time: float = 0.0,
    ):
        super().__init__()
        self._renderer = renderer
        self._volume = volume
        self._slide_time = slide_time

    def for_session(self) -> DataRenderer[T]:
        return VolumeRenderer(self._renderer.for_session(), self._volume, self._slide_time)

    def render(
        self,
        context: RenderContext,
        num_samples: int,
        current: T,
        previous: T | None = None,
    ) -> AudioStream:
        slide_samples = math.ceil(num_samples * self._slide_time)
        current_volume = self._map_volume(context, current)
        volume = None
        if previous is not None:
            previous_volume = self._map_volume(context, previous)
            sliding_volume = numpy.linspace(
                start=(previous_volume, previous_volume),
                stop=(current_volume, current_volume),
                num=slide_samples,
            )
            volume = numpy.concatenate(
                [
                    sliding_volume,
                    numpy.full((num_samples - slide_samples, 2), current_volume),
                ],
                axis=0,
            )
        else:
            volume = current_volume

        rendered = self._renderer.render(context, num_samples, current, previous)
        return rendered.volume(volume)

    def _map_volume(self, context: RenderContext, value: T) -> float:
        if isinstance(self._volume, float | int):
            return self._volume
        vol = None
        match value:
            case float(x) | int(x):
                if self._volume is not None:
                    vol = self._volume(context, x)
                else:
                    vol = x
            case _ as other:
                if self._volume is None:
                    raise TypeError("Volume parameter is required for volume renderer.")
                vol = self._volume(context, other)

        return vol
