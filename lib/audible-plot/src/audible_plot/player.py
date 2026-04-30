# pyright: strict

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from queue import Empty, Queue
import threading
from typing import Any, Hashable, Literal, Mapping, Sequence, cast

import numpy
import pyaudio

from .range import BoundsStrategy
from .rendering import DataRenderer, RenderParams
from .source import AbstractDataSource
from .typing import AudioBuffer, SupportsData


@dataclass(kw_only=True, frozen=True, slots=True)
class Renderer[T]:
    """Contenedor de un renderizador para una gráfica audible."""

    name: str
    description: str
    renderer: DataRenderer[T]
    bounds_strategy: BoundsStrategy[T]
    mapper: Callable[[dict[Hashable, Any]], T]


class Player:
    """Contenedor de renderizadores para una gráfica audible."""

    def __init__(
        self,
        source: AbstractDataSource,
        renderers: Mapping[str, Renderer[Any]],
        duration: float = 1.0,
        sample_rate: int = 44100,
        renderer_keys: Sequence[str] | None = None,
    ) -> None:
        self._source = source
        self._renderers = {
            key: _RendererWrapper(renderer, self._source)
            for key, renderer in renderers.items()
        }
        self._buffer = numpy.ndarray((0, 2), dtype=numpy.float32)
        self._duration = duration
        self._sample_rate = sample_rate
        self._renderer_keys = renderer_keys
        self._items = Queue[dict[Hashable, Any]]()
        self._data_thread = None
        self._stop_event = threading.Event()

    def render_row(
        self,
        duration: float,
        sample_rate: int,
        data: dict[Hashable, Any] | None,
        renderers: Sequence[str] | None = None,
    ) -> AudioBuffer:
        buffers: list[AudioBuffer] = []
        if not renderers:
            renderers = list(self._renderers.keys())

        if not set(renderers).issubset(self._renderers.keys()):
            # Si se especifican renderizadores que no existen, se lanza un error.
            missing = set(renderers) - set(self._renderers.keys())
            raise ValueError(
                f"Los siguientes renderizadores no existen: {', '.join(missing)}"
            )

        for renderer_key in renderers:
            renderer = self._renderers[renderer_key]
            if data is None:
                buffer = renderer.render_last(duration * 0.1, sample_rate)
            else:
                buffer = renderer.render(duration, sample_rate, data)
            buffers.append(buffer)

        if buffers:
            return cast(AudioBuffer, numpy.sum(buffers, axis=0) / len(buffers))
        else:
            return cast(
                AudioBuffer,
                numpy.zeros((int(duration * sample_rate), 2), dtype=numpy.float32),
            )

    def render(
        self, duration: float, sample_rate: int, renderers: Sequence[str]
    ) -> AudioBuffer:
        """Renderiza el buffer de audio para la gráfica audible."""
        data = self._source.data
        buffers: list[AudioBuffer] = []
        for _, row in data.iterrows():
            row_buffer = self.render_row(
                duration, sample_rate, row.to_dict(), renderers
            )
            buffers.append(row_buffer)

        if buffers:
            return cast(AudioBuffer, numpy.concatenate(buffers, axis=0))
        else:
            return numpy.ndarray((0, 2), dtype=numpy.float32)

    def _stream(
        self,
        input: bytes | None,
        frame_count: int,
        time_info: Mapping[str, float],
        status_flags: int,
    ) -> tuple[bytes | None, int]:
        """Callback para el stream de audio."""
        output = None
        if len(self._buffer) < frame_count:
            while len(self._buffer) < frame_count:
                try:
                    row = self._items.get_nowait()
                except Empty:
                    row_buffer = self.render_row(
                        self._duration, self._sample_rate, None, self._renderer_keys
                    )
                else:
                    row_buffer = self.render_row(
                        self._duration, self._sample_rate, row, self._renderer_keys
                    )
                self._buffer = numpy.concatenate((self._buffer, row_buffer), axis=0)

        if len(self._buffer) >= frame_count:
            output = self._buffer[:frame_count]
            self._buffer = self._buffer[frame_count:]
        else:
            output = self._buffer
            self._buffer = numpy.ndarray((0, 2), dtype=numpy.float32)

        return (output.tobytes(), pyaudio.paContinue)

    def play(self) -> None:
        """Inicia la reproducción de la gráfica audible."""
        p = pyaudio.PyAudio()
        if not self._is_streaming():
            self._start_streaming()
        stream = p.open(
            format=pyaudio.paFloat32,
            channels=2,
            rate=44100,
            output=True,
            stream_callback=self._stream,
            frames_per_buffer=1024,
        )
        stream.start_stream()

        try:
            while stream.is_active():
                pass
        except KeyboardInterrupt:
            pass
        finally:
            stream.stop_stream()
            stream.close()
            p.terminate()
            self._stop_streaming()

    def _start_streaming(self) -> None:
        """Inicia el stream de datos."""
        if self._is_streaming():
            raise RuntimeError("El stream de datos ya está activo.")

        def _thread_func():
            assert self._stop_event is not None
            for data in self._source:
                if self._stop_event.is_set():
                    break

                self._items.put(data)

            self._stop_event.clear()

        self._data_thread = threading.Thread(target=_thread_func, daemon=True)
        self._data_thread.start()

    def _stop_streaming(self) -> None:
        """Detiene el stream de datos."""
        if not self._is_streaming():
            return
        self._stop_event.set()
        if self._data_thread is not None:
            self._data_thread.join()
            self._data_thread = None

    def _is_streaming(self) -> bool:
        """Indica si el stream de datos está activo."""
        return self._data_thread is not None and self._data_thread.is_alive()

    def __del__(self) -> None:
        self._stop_streaming()


class _RendererWrapper[T]:
    def __init__(self, renderer: Renderer[T], source: SupportsData) -> None:
        super().__init__()
        self._config = renderer
        self._source = source
        self._previous = None

    @property
    def config(self) -> Renderer[T]:
        return self._config

    @property
    def renderer(self) -> DataRenderer[T]:
        return self._config.renderer

    @property
    def mapper(self) -> Callable[[dict[Hashable, Any]], T]:
        return self._config.mapper

    @property
    def bounds_strategy(self) -> BoundsStrategy[T]:
        return self._config.bounds_strategy

    @property
    def name(self) -> str:
        return self._config.name

    @property
    def description(self) -> str:
        return self._config.description

    def render(
        self,
        duration: float,
        sample_rate: int,
        current: dict[Hashable, Any],
    ) -> AudioBuffer:
        value = self.mapper(current)
        bounds = self.bounds_strategy.compute(self._source)
        render_params = RenderParams(value, bounds)

        buffer = self.renderer.render(
            duration, sample_rate, render_params, self._previous
        )
        self._previous = render_params
        return self._validate_buffer(duration, sample_rate, buffer)

    def _validate_buffer(
        self, duration: float, sample_rate: int, buffer: AudioBuffer
    ) -> numpy.ndarray[tuple[int, Literal[2]], numpy.dtypes.Float32DType]:
        if len(buffer) != int(duration * sample_rate):
            raise ValueError(
                f"El renderizador '{self.name}' devolvió un buffer de longitud {len(buffer)}, pero se esperaba {int(duration * sample_rate)}."
            )

        if buffer.shape[1] != 2:
            raise ValueError(
                f"El renderizador '{self.name}' devolvió un buffer con {buffer.shape[1]} canales, pero se esperaban 2."
            )

        return cast(
            numpy.ndarray[tuple[int, Literal[2]], numpy.dtypes.Float32DType],
            buffer.astype(numpy.float32),
        )

    def render_last(self, duration: float, sample_rate: int) -> AudioBuffer:
        """Renderiza el buffer de audio para la última fila de datos."""
        if self._previous is None:
            return cast(
                AudioBuffer,
                numpy.zeros((int(duration * sample_rate), 2), dtype=numpy.float32),
            )
        buffer = self.renderer.render(duration, sample_rate, self._previous)
        return self._validate_buffer(duration, sample_rate, buffer)
