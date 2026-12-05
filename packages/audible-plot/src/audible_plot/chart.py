# pyright: strict
from __future__ import annotations

import math
import queue
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

from audible_streams import (
    AudioBuffer,
    AudioStream,
    GeneratedAudioStream,
    MixAudioStream,
    WaveformGenerator,
    WaveformType,
)
from expression.system import Disposable

from .range import Bounds, BoundsStrategy
from .rendering import DataRenderer, RenderContext
from .runner import DataSourceRunner
from .source import DataListener, DataSource, RowMapper

_SAMPLE_RATE = 44100
_ROW_DURATION = 1.0
_IDLE_DURATION = 0.2


@dataclass(kw_only=True, frozen=True, slots=True)
class Track[S, T]:
    """Renderer configuration for an audible chart."""

    name: str
    description: str
    renderer: DataRenderer[T]
    mapper: RowMapper[S, T] | None = None
    is_continuous: bool = False


class AudibleChart[T]:
    """Configure data sources and tracks to generate an audible chart."""

    def __init__(
        self,
        title: str,
        source: DataSource[T],
        **renderers: Track[T, Any],
    ) -> None:
        self._title = title
        self._source = source
        self._renderers = renderers
        self._runner = DataSourceRunner(source)
        self._lifecycle_lock = threading.RLock()
        self._started = False

    @property
    def title(self) -> str:
        return self._title

    @property
    def source(self) -> DataSource[T]:
        return self._source

    @property
    def renderers(self) -> dict[str, Track[T, Any]]:
        return self._renderers.copy()

    @property
    def is_started(self) -> bool:
        with self._lifecycle_lock:
            return self._started

    def start(self) -> None:
        """Start the chart's shared source and runner."""
        with self._lifecycle_lock:
            self._start()

    def _start(self) -> None:
        if self._started:
            raise RuntimeError("Chart is already started.")
        self._runner.start()
        self._started = True

    def stop(self) -> None:
        """Stop the chart and its source, notifying all attached views."""
        with self._lifecycle_lock:
            if not self._runner.is_open:
                raise RuntimeError("Chart is not started.")
            try:
                self._runner.stop()
            finally:
                self._started = False

    def subscribe(self, listener: DataListener[T]) -> Disposable:
        """Subscribe to chart data without starting the source."""
        with self._lifecycle_lock:
            return self._runner.subscribe(listener)

    def _attach(self, listener: DataListener[T]) -> tuple[bool, Disposable]:
        with self._lifecycle_lock:
            subscription = self.subscribe(listener)
            started_here = not self._started
            try:
                if started_here:
                    self._start()
            except BaseException:
                subscription.dispose()
                raise
            return started_here, subscription

    def _detach(self, subscription: Disposable) -> None:
        with self._lifecycle_lock:
            subscription.dispose()

    def _stop_if_unused(self) -> None:
        with self._lifecycle_lock:
            if self._started and self._runner.listener_count == 0:
                self.stop()

    def viewport(
        self,
        offset: int,
        size: int | None = None,
        follow: bool | None = None,
    ) -> ChartViewport[T]:
        """Create an audio stream for a segment of the data."""
        return ChartViewport(self, offset, size, follow)

    def read_samples(
        self,
        frames: int,
        *,
        offset: int = 0,
        size: int | None = None,
        follow: bool | None = None,
    ) -> AudioBuffer:
        """Start a viewport, read up to ``frames`` stereo frames, and stop it."""
        if not isinstance(frames, int):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError("Frames must be an integer.")
        if frames < 0:
            raise ValueError("Frames must be non-negative.")

        viewport = self.viewport(offset, size, follow)
        started_here = viewport._start()  # pyright: ignore[reportPrivateUsage]
        try:
            return viewport.read(frames)
        finally:
            try:
                viewport.stop()
            finally:
                if started_here:
                    self._stop_if_unused()


class ChartViewport[T](GeneratedAudioStream, DataListener[T]):
    """Stream that converts source rows into audio."""

    def __init__(
        self,
        chart: AudibleChart[T],
        offset: int,
        size: int | None = None,
        follow: bool | None = None,
    ) -> None:
        if not isinstance(offset, int): # type: ignore
            raise TypeError("Viewport offset must be an integer.")
        if size is not None and not isinstance(size, int): # type: ignore
            raise TypeError("Viewport size must be an integer.")
        if size is not None and size < 0:
            raise ValueError("Viewport size must be non-negative.")

        super().__init__(self._generate)
        self._chart = chart
        self._offset = offset
        self._size = size
        self._follow = (
            follow
            if follow is not None
            else size is None or offset < 0 and size == abs(offset)
        )
        self._context = _ViewportContext[T]()
        self._events: queue.Queue[tuple[int, str, Any]] = queue.Queue()
        self._state_lock = threading.Lock()
        self._render_lock = threading.Lock()
        self._started = False
        self._subscription: Disposable | None = None
        self._renderers = {
            key: track.renderer.for_session() for key, track in chart.renderers.items()
        }
        self._known_data: list[T] = []
        self._start_index = max(offset, 0)
        self._slice_end = 0
        self._snapshot_end = 0
        self._row_count = 0
        self._has_snapshot = False
        self._event_epoch = 0
        self._finished = False
        self._previous_values: dict[str, Any] = {}

    async def on_new_data(self, data: Sequence[T]) -> None:
        values = list(data)

        with self._state_lock:
            if not self._has_snapshot:
                new_rows = values
                self._start_index = (
                    max(len(values) + self._offset, 0)
                    if self._offset < 0
                    else self._offset
                )
                self._snapshot_end = len(values)
                self._slice_end = (
                    len(values)
                    if self._size is None
                    else min(len(values), self._start_index + self._size)
                )
                self._has_snapshot = True
                self._context.data = values[self._start_index : self._slice_end]
            elif values[: len(self._known_data)] == self._known_data:
                new_rows = values[len(self._known_data) :]
                for index, row in enumerate(new_rows, start=self._row_count):
                    if self._includes_index(index):
                        self._context.append(row)
            else:
                self._event_epoch += 1
                self._clear_events()
                new_rows = values
                self._known_data = []
                self._row_count = 0
                self._start_index = (
                    max(len(values) + self._offset, 0)
                    if self._offset < 0
                    else self._offset
                )
                self._snapshot_end = len(values)
                self._slice_end = (
                    len(values)
                    if self._size is None
                    else min(len(values), self._start_index + self._size)
                )
                self._context.data = values[self._start_index : self._slice_end]

            first_index = self._row_count
            self._known_data.extend(new_rows)
            self._row_count += len(new_rows)
            for index, row in enumerate(new_rows, start=first_index):
                if self._includes_index(index):
                    self._events.put((self._event_epoch, "row", row))

    async def on_new_row(self, row: T) -> None:
        with self._state_lock:
            index = self._row_count
            self._row_count += 1
            self._known_data.append(row)
            if self._includes_index(index):
                self._context.append(row)
                self._events.put((self._event_epoch, "row", row))

    async def on_stop(self) -> None:
        with self._state_lock:
            self._finished = True
            self._events.put((self._event_epoch, "stop", None))

    def start(self) -> None:
        self._start()

    def _start(self) -> bool:
        if self._started:
            raise RuntimeError("Viewport is already started.")
        with self._state_lock:
            self._known_data = []
            self._row_count = 0
            self._start_index = max(self._offset, 0)
            self._slice_end = 0
            self._snapshot_end = 0
            self._has_snapshot = False
            self._finished = False
            self._context.data = []
        self.reset()
        started_here, self._subscription = self._chart._attach(self)  # pyright: ignore[reportPrivateUsage]
        self._started = True
        return started_here

    def reset(self) -> None:
        with self._render_lock:
            super().reset()
            self._context.reset()
            self._previous_values.clear()
            self._renderers = {
                key: track.renderer.for_session()
                for key, track in self._chart.renderers.items()
            }
            with self._state_lock:
                self._event_epoch += 1
                self._clear_events()
                for index, row in enumerate(self._known_data):
                    if self._includes_index(index):
                        self._events.put((self._event_epoch, "row", row))
                if self._finished:
                    self._events.put((self._event_epoch, "stop", None))

    def _clear_events(self) -> None:
        while True:
            try:
                self._events.get_nowait()
            except queue.Empty:
                return

    def stop(self) -> None:
        if not self._started:
            raise RuntimeError("Viewport is not started.")
        if self._subscription is None:
            raise RuntimeError("Viewport has no subscription.")
        try:
            self._chart._detach(self._subscription)  # pyright: ignore[reportPrivateUsage]
        finally:
            self._subscription = None
            self._started = False

    def play(self) -> None:
        started_here = self._start()
        try:
            super().play()
        finally:
            try:
                self.stop()
            finally:
                if started_here:
                    self._chart._stop_if_unused()  # pyright: ignore[reportPrivateUsage]

    def _includes_index(self, index: int) -> bool:
        if index < self._start_index:
            return False
        if index < self._slice_end:
            return True
        return self._follow and index >= self._snapshot_end

    def _generate(self) -> AudioStream | None:
        while True:
            with self._render_lock:
                can_render_idle = bool(self._previous_values) and any(
                    track.is_continuous
                    for track in self._chart.renderers.values()
                )
            if can_render_idle:
                try:
                    epoch, event, value = self._events.get_nowait()
                except queue.Empty:
                    with self._render_lock:
                        if not self._previous_values:
                            continue
                        return self._render_idle()
            else:
                epoch, event, value = self._events.get()

            with self._render_lock:
                with self._state_lock:
                    if epoch != self._event_epoch:
                        continue
                if event == "stop":
                    return None
                return self._render_row(value)

    def _render_row(self, row: T) -> AudioStream:
        num_samples = math.ceil(_ROW_DURATION * _SAMPLE_RATE)
        rendered: list[AudioStream] = []

        for key, track in self._chart.renderers.items():
            current = track.mapper(row) if track.mapper is not None else row
            previous = self._previous_values.get(key)
            rendered.append(
                self._renderers[key].render(
                    self._context,
                    num_samples,
                    current,
                    previous,
                )
            )
            self._previous_values[key] = current

        if not rendered:
            return WaveformGenerator().chunk(WaveformType.SILENCE, num_samples, 0.0)
        return MixAudioStream(*rendered)

    def _render_idle(self) -> AudioStream:
        num_samples = math.ceil(_IDLE_DURATION * _SAMPLE_RATE)
        rendered: list[AudioStream] = []
        for key, track in self._chart.renderers.items():
            previous = self._previous_values.get(key)
            if track.is_continuous and previous is not None:
                rendered.append(
                    self._renderers[key].render(
                        self._context,
                        num_samples,
                        previous,
                    )
                )
            else:
                rendered.append(
                    WaveformGenerator().chunk(
                        WaveformType.SILENCE,
                        num_samples,
                        0.0,
                    )
                )
        return MixAudioStream(*rendered)


class _ViewportContext[T](RenderContext):
    def __init__(self) -> None:
        self._bounds: dict[int, Bounds[Any]] = {}
        self._lock = threading.Lock()
        self._data: list[T] = []
        self._bounds_changed = False

    @property
    def data(self) -> list[T]:
        with self._lock:
            return self._data.copy()

    @data.setter
    def data(self, value: list[T]) -> None:
        with self._lock:
            self._data = value.copy()
            self._bounds.clear()
            self._bounds_changed = True

    def append(self, value: T) -> None:
        with self._lock:
            self._data.append(value)
            self._bounds.clear()
            self._bounds_changed = True

    def get_bounds[B: Bounds[Any]](self, strategy: BoundsStrategy[T, B]) -> B:
        strategy_id = id(strategy)
        with self._lock:
            if strategy_id not in self._bounds:
                self._bounds[strategy_id] = strategy.compute(self._data)
                self._bounds_changed = True
            return cast(B, self._bounds[strategy_id])

    def reset(self) -> None:
        with self._lock:
            self._bounds.clear()
            self._bounds_changed = False

    @property
    def bounds_changed(self) -> bool:
        with self._lock:
            changed = self._bounds_changed
            self._bounds_changed = False
            return changed
