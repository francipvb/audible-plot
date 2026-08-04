# pyright: strict

from __future__ import annotations

import asyncio
import math
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .range import Bounds, BoundsStrategy
from .rendering import DataRenderer, RenderContext
from .source import DataListener, DataSource, RowMapper
from .streams import (
    AudioStream,
    ConcatAudioStream,
    GeneratedAudioStream,
    MixAudioStream,
)
from .synth import WaveformGenerator, WaveformType


@dataclass(kw_only=True, frozen=True, slots=True)
class Renderer[S, T]:
    """Contenedor de un renderizador para una gráfica audible."""

    name: str
    description: str
    renderer: DataRenderer[T]
    mapper: RowMapper[S, T] | None = None


class ManagedEventLoop(threading.Thread):
    """Hilo que ejecuta un bucle de eventos asyncio para manejar tareas asíncronas."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self._loop = asyncio.new_event_loop()
        self._started = threading.Event()
        self._loop.set_exception_handler(self._handle_exception)

    def _handle_exception(
        self, loop: asyncio.AbstractEventLoop, context: dict[str, Any]
    ):
        pass

    def run(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._started.set()
        self._loop.run_forever()

    def stop(self) -> None:
        self._loop.call_soon_threadsafe(self._loop.stop)

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        self._started.wait()
        return self._loop


class AudibleDataStream[T](DataListener[T], GeneratedAudioStream):
    """Contenedor de renderizadores para una gráfica audible."""

    def __init__(
        self,
        source: DataSource[T],
        renderers: Mapping[str, Renderer[T, Any]],
        duration: float = 1.0,
        idle_duration: float = 0.2,
        sample_rate: int = 44100,
    ) -> None:
        super().__init__()
        self._source = source
        self._renderers = {
            key: RendererWrapper(renderer, self._source)
            for key, renderer in renderers.items()
        }
        self._duration = duration
        self._idle_duration = idle_duration
        self._sample_rate = sample_rate

        self._items: asyncio.Queue[Sequence[T]] = asyncio.Queue()
        self._data_thread = ManagedEventLoop()
        self._context = _RenderContext(self._source)
        self._first_time = True

    async def _data_loop(self) -> None:
        async with await self._source.subscribe(self), self._source:
            while self._source.is_running:
                await asyncio.sleep(0.1)  # Evitar bucle ocupado

    async def on_new_data(self, data: Sequence[T]) -> None:
        if len(data) == 0:
            return
        await self._items.put(data)

    async def on_new_row(self, row: T) -> None:
        pass

    def _start_data_task(self) -> None:
        if not self._is_streaming():
            self._data_thread.start()
            asyncio.run_coroutine_threadsafe(self._data_loop(), self._data_thread.loop)

    def _stop_data_task(self) -> None:
        if self._is_streaming():
            assert self._data_thread is not None
            self._data_thread.stop()
            self._data_thread.join()

    def _is_streaming(self):
        return self._data_thread.is_alive() and self._data_thread.loop.is_running()

    def generate(self):
        self._start_data_task()
        if not self._is_streaming() and self._items.empty():
            return None
        try:
            item = self._items.get_nowait()
        except asyncio.QueueEmpty:
            return self._generate_idle()

        if not self._first_time:
            chunk = self._generate_for_value(item[-1])
        else:
            chunk = self._generate_from_scratch(item)
            self._first_time = False
        self._items.task_done()
        return chunk

    def _generate_for_value(self, item: T) -> AudioStream:
        renderers = list(self._renderers.values())

        buffers = [
            renderer.render(
                self._context, math.ceil(self._duration * self._sample_rate), item
            )
            for renderer in renderers
        ]

        return MixAudioStream(*buffers)

    def _generate_idle(self) -> AudioStream:
        renderers = [
            renderer.render_last(
                self._context, math.ceil(self._idle_duration * self._sample_rate)
            )
            for renderer in self._renderers.values()
        ]
        # Normalizar el buffer para evitar clipping
        return MixAudioStream(*renderers)

    def _generate_from_scratch(self, data: Sequence[T]) -> AudioStream:
        for renderer in self._renderers.values():
            renderer.reset_value()
        rendered_buffers: list[AudioStream] = []

        for row in data:
            rendered_buffers.append(self._generate_for_value(row))

        return ConcatAudioStream(*rendered_buffers)


class _RenderContext[T](RenderContext):
    def __init__(self, source: DataSource[T]):
        super().__init__()

        self._bounds: dict[int, Any] = {}
        self._lock = threading.Lock()
        self._source = source
        self._data = None
        self._bounds_changed = False

    def get_bounds[B: Bounds[Any]](self, strategy: BoundsStrategy[T, B]) -> B:
        strategy_id = id(strategy)
        if strategy_id not in self._bounds:
            with self._lock:
                bounds = strategy.compute(self._source.data)
                self._bounds[strategy_id] = bounds
                self._bounds_changed = True
        else:
            old = self._bounds[strategy_id]
            new = strategy.compute(self._source.data)
            if old != new:
                self._bounds[strategy_id] = new
                self._bounds_changed = True

        return self._bounds[strategy_id]

    def reset(self):
        with self._lock:
            self._bounds.clear()
            self._bounds_changed = False

    @property
    def bounds_changed(self):
        if self._bounds_changed:
            with self._lock:
                self._bounds_changed = False
                return True
        return self._bounds_changed


class RendererWrapper[S, T]:
    def __init__(self, renderer: Renderer[S, T], source: DataSource[S]) -> None:
        super().__init__()
        self._config = renderer
        self._source = source
        self._previous_value = None
        self._bounds = None
        self._bounds_changed = False
        self._lock = threading.Lock()

    def reset_value(self) -> None:
        """Resets the previous value to None, forcing the renderer to treat the next value as a new one."""
        with self._lock:
            self._previous_value = None

    def get_bounds(self) -> Bounds[T]:
        """Returns the precomputed bounds."""
        with self._lock:
            if self._bounds is None:
                raise ValueError("Bounds have not been precomputed yet.")
            self._bounds_changed = False
            return self._bounds

    @property
    def config(self) -> Renderer[S, T]:
        return self._config

    @property
    def renderer(self) -> DataRenderer[T]:
        return self._config.renderer

    @property
    def mapper(self):
        return self._config.mapper

    @property
    def name(self) -> str:
        return self._config.name

    @property
    def description(self) -> str:
        return self._config.description

    def _render(
        self, context: RenderContext, num_samples: int, current: T
    ) -> AudioStream:
        buffer = self.renderer.render(
            context, num_samples, current, self._previous_value
        )
        self._previous_value = current
        return buffer

    def render(self, context: RenderContext, num_frames: int, data: S) -> AudioStream:
        mapped = self.mapper(data) if self.mapper is not None else data
        return self._render(context, num_frames, mapped)  # type: ignore

    def render_last(self, context: RenderContext, num_samples: int) -> AudioStream:
        """Renderiza el buffer de audio para la última fila de datos."""
        if self._previous_value is None:
            synth = WaveformGenerator()
            return synth.chunk(WaveformType.SILENCE, num_samples, 400)

        buffer = self.renderer.render(context, num_samples, self._previous_value)
        return buffer

    @property
    def bounds_changed(self) -> bool:
        """Indica si los bounds han cambiado desde la última vez que se renderizó."""
        with self._lock:
            return self._bounds_changed
